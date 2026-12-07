import type { CompareIndex, CompareResult } from "./types";
import { loadCompareIndex } from "./api";

interface Entry {
  artist: string;
  title: string;
}

interface Prepared {
  byName: Map<string, number[]>;
  byLoose: Map<string, number[]>;
  byTitle: Map<string, number[]>;
  byLooseTitle: Map<string, number[]>;
  tracks: CompareIndex["tracks"];
}

const EDITION = /\b(remaster(ed)?|deluxe|expanded|special edition|anniversary edition|mono|stereo|single version|album version|radio edit|bonus track|explicit|clean)\b/g;
const LOOSE = /\b(19|20)\d{2}\b|\b(remaster(ed)?|deluxe|expanded|edition|mono|stereo|version|mix|bonus|explicit|clean)\b/g;

export function norm(value: string): string {
  return (value || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

function titleKey(value: string): string {
  return norm(norm(value).replace(EDITION, " "));
}

function looseTitle(value: string): string {
  return titleKey(value).replace(LOOSE, " ").replace(/\s+/g, " ").trim();
}

function artistVariants(value: string): string[] {
  const full = norm(value);
  const out = new Set<string>();
  if (full) out.add(full);
  for (const part of (value || "").split(/[;,]| feat\.?| featuring /i)) {
    const key = norm(part);
    if (key) out.add(key);
  }
  return [...out];
}

function prepare(index: CompareIndex): Prepared {
  const prepared: Prepared = {
    byName: new Map(),
    byLoose: new Map(),
    byTitle: new Map(),
    byLooseTitle: new Map(),
    tracks: index.tracks,
  };
  const push = (map: Map<string, number[]>, key: string, value: number) => {
    const list = map.get(key);
    if (list) list.push(value);
    else map.set(key, [value]);
  };
  index.tracks.forEach((track, position) => {
    const [title, artist] = track;
    for (const variant of artistVariants(artist)) {
      push(prepared.byName, `${variant}\u0000${titleKey(title)}`, position);
      push(prepared.byLoose, `${variant}\u0000${looseTitle(title)}`, position);
    }
    push(prepared.byTitle, titleKey(title), position);
    push(prepared.byLooseTitle, looseTitle(title), position);
  });
  return prepared;
}

function total(track: CompareIndex["tracks"][number]): number {
  return (track[3] || 0) + (track[4] || 0);
}

function choose(candidates: number[] | undefined, prepared: Prepared): number | null {
  if (!candidates || !candidates.length) return null;
  return candidates.reduce((best, current) =>
    total(prepared.tracks[current]) > total(prepared.tracks[best]) ? current : best,
  );
}

export function parseTrackList(value: string): Entry[] {
  const text = (value || "").trim();
  if (!text) throw new Error("Paste a playlist or upload a file with at least one track.");
  const lines = text.split(/\r?\n/);
  const first = lines[0] || "";
  const delimiter = first.includes("\t") ? "\t" : first.includes(",") ? "," : "";
  if (delimiter) {
    const header = first.split(delimiter).map((part) => part.trim().toLowerCase());
    const artistColumn = header.findIndex((part) => ["artist", "artist name", "artist(s)"].includes(part));
    const titleColumn = header.findIndex((part) => ["title", "track", "track name", "song", "name"].includes(part));
    if (artistColumn >= 0 && titleColumn >= 0) {
      return dedupe(
        lines
          .slice(1)
          .map((line) => line.split(delimiter))
          .filter((row) => row.length > Math.max(artistColumn, titleColumn))
          .map((row) => ({ artist: row[artistColumn].trim(), title: row[titleColumn].trim() }))
          .filter((entry) => entry.title),
      );
    }
  }
  const entries: Entry[] = [];
  for (const raw of lines) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    let parts: string[];
    if (line.includes("\t")) parts = line.split("\t").map((part) => part.trim()).filter(Boolean);
    else if (line.includes(" | ")) parts = line.split(" | ").map((part) => part.trim()).filter(Boolean);
    else parts = line.split(/\s+[-\u2013\u2014]\s+/).map((part) => part.trim());
    if (parts.length >= 2) entries.push({ artist: parts[0], title: parts[1] });
    else entries.push({ artist: "", title: parts[0] || "" });
  }
  return dedupe(entries);
}

function dedupe(entries: Entry[]): Entry[] {
  const seen = new Set<string>();
  const out: Entry[] = [];
  for (const entry of entries) {
    const key = `${norm(entry.artist)}\u0000${titleKey(entry.title)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(entry);
  }
  if (!out.length) throw new Error("No tracks were found in that list.");
  if (out.length > 2000) throw new Error("That playlist is too large. Try 2000 tracks or fewer.");
  return out;
}

export function matchPlaylist(index: CompareIndex, entries: Entry[]): CompareResult {
  const prepared = prepare(index);
  const found = new Map<number, { title: string; artist: string; album: string; plays: number }>();
  const unmatched: { artist: string; title: string }[] = [];
  for (const entry of entries) {
    let position: number | null = null;
    for (const variant of artistVariants(entry.artist)) {
      position = choose(prepared.byName.get(`${variant}\u0000${titleKey(entry.title)}`), prepared);
      if (position === null) {
        position = choose(prepared.byLoose.get(`${variant}\u0000${looseTitle(entry.title)}`), prepared);
      }
      if (position !== null) break;
    }
    if (position === null && !entry.artist) {
      position = choose(prepared.byTitle.get(titleKey(entry.title)), prepared);
      if (position === null) {
        const loose = prepared.byLooseTitle.get(looseTitle(entry.title));
        if (loose && loose.length === 1) position = loose[0];
      }
    }
    if (position === null) {
      unmatched.push({ artist: entry.artist, title: entry.title });
      continue;
    }
    const track = index.tracks[position];
    found.set(position, {
      title: track[0],
      artist: track[1],
      album: track[2],
      plays: total(track),
    });
  }
  const unique = [...found.values()];
  const heard = unique.filter((track) => track.plays > 0);
  const score = unique.length ? Math.round((heard.length / unique.length) * 1000) / 10 : 0;
  const artists = [...new Set(heard.map((track) => track.artist))].sort();
  return {
    kind: "playlist",
    score,
    label: `${heard.length} of ${unique.length} tracks heard`,
    matched: unique.length,
    heard: heard.length,
    total: entries.length,
    unmatched_count: unmatched.length,
    unmatched: unmatched.slice(0, 25),
    unheard: unique.filter((track) => track.plays === 0).slice(0, 25),
    heard_tracks: heard.slice(0, 25),
    shared_artists: artists.slice(0, 20),
    range: "all",
    explanation: "Share of recognizable tracks you have played (all-time public snapshot).",
  };
}

interface ProfileArtist {
  name: string;
  plays: number;
}

function sharedProfile(index: CompareIndex, theirRows: ProfileArtist[]): CompareResult {
  const mine = index.artists.slice(0, 50).map(([name, plays]) => ({ name, plays: plays + 0 }));
  const theirs = theirRows.slice(0, 50);
  const myTotal = mine.reduce((sum, row) => sum + row.plays, 0) || 1;
  const theirTotal = theirs.reduce((sum, row) => sum + row.plays, 0) || 1;
  const myMap = new Map(mine.map((row) => [norm(row.name), { ...row, share: row.plays / myTotal }]));
  const theirMap = new Map(theirs.map((row) => [norm(row.name), { ...row, share: row.plays / theirTotal }]));
  const theirVariants = new Map<string, string>();
  for (const [key, row] of theirMap) {
    for (const variant of artistVariants(row.name)) theirVariants.set(variant, key);
  }
  let score = 0;
  const shared: {
    name: string;
    your_share: number;
    their_share: number;
    you: number;
    them: number;
  }[] = [];
  const used = new Set<string>();
  for (const [key, mineRow] of myMap) {
    let theirKey = theirMap.has(key) ? key : "";
    if (!theirKey) {
      for (const variant of artistVariants(mineRow.name)) {
        const candidate = theirVariants.get(variant);
        if (candidate) {
          theirKey = candidate;
          break;
        }
      }
    }
    if (!theirKey || used.has(theirKey)) continue;
    used.add(theirKey);
    const theirRow = theirMap.get(theirKey);
    if (!theirRow) continue;
    const share = Math.min(mineRow.share, theirRow.share);
    score += share;
    shared.push({
      name: theirRow.name,
      your_share: Math.round(mineRow.share * 1000) / 10,
      their_share: Math.round(theirRow.share * 1000) / 10,
      you: mineRow.plays,
      them: theirRow.plays,
    });
  }
  shared.sort((a, b) => Math.min(b.your_share, b.their_share) - Math.min(a.your_share, a.their_share));
  return {
    kind: "profile",
    score: Math.round(score * 1000) / 10,
    label: `${shared.length} shared artists`,
    shared_artists: shared.slice(0, 20),
    overlap_count: shared.length,
    my_top: mine.slice(0, 10),
    their_top: theirs.slice(0, 10),
    range: "all",
    explanation: "Overlap of artist shares (top 50 each, public all-time).",
  };
}

async function fetchJson(url: string): Promise<any> {
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    if (response.status === 404) throw new Error("That playlist or profile is private or does not exist.");
    if (response.status === 429) throw new Error("The provider rate-limited this request. Try again in a minute.");
    throw new Error(`The provider returned HTTP ${response.status}.`);
  }
  return response.json();
}

function parseUrl(value: string): { kind: "playlist" | "profile"; provider: string; id: string } {
  const text = (value || "").trim();
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    throw new Error("Links must start with http:// or https://");
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("Links must start with http:// or https://");
  }
  const host = url.hostname.toLowerCase();
  if (!["listenbrainz.org", "www.listenbrainz.org", "last.fm", "www.last.fm", "open.spotify.com", "spotify.com"].includes(host)) {
    throw new Error("Supported links: public ListenBrainz playlists and profiles, Last.fm profiles, and Spotify track lists only.");
  }
  if (host.includes("spotify")) {
    throw new Error("Spotify restricts public playlist contents to the playlist owner. Export the playlist as CSV or paste an Artist – Track list instead.");
  }
  const playlist = text.match(/listenbrainz\.org\/playlist\/([0-9a-fA-F-]{36})/);
  if (playlist) return { kind: "playlist", provider: "listenbrainz", id: playlist[1] };
  const user = text.match(/listenbrainz\.org\/user\/([^/?#]+)/);
  if (user) return { kind: "profile", provider: "listenbrainz", id: decodeURIComponent(user[1]) };
  const lastfm = text.match(/last\.fm\/user\/([^/?#]+)/);
  if (lastfm) return { kind: "profile", provider: "lastfm", id: decodeURIComponent(lastfm[1]) };
  throw new Error("That link doesn't contain a supported playlist or profile.");
}

export async function compareStatic(payload: {
  mode: "text" | "url";
  value: string;
}): Promise<CompareResult> {
  const index = await loadCompareIndex();
  if (payload.mode === "text") return matchPlaylist(index, parseTrackList(payload.value));
  const target = parseUrl(payload.value);
  if (target.provider === "lastfm") {
    throw new Error("Last.fm profiles need a free API key, which the public snapshot does not hold. Use a public ListenBrainz profile.");
  }
  if (target.kind === "profile") {
    const data = await fetchJson(
      `https://api.listenbrainz.org/1/stats/user/${encodeURIComponent(target.id)}/artists?range=all_time&count=50&offset=0`,
    );
    const rows: ProfileArtist[] = (data.payload?.artists ?? [])
      .map((row: any) => ({ name: row.artist_name || "", plays: Number(row.listen_count) || 0 }))
      .filter((row: ProfileArtist) => row.name);
    if (!rows.length) throw new Error("That profile has no public listening statistics yet.");
    return sharedProfile(index, rows);
  }
  const data = await fetchJson(`https://api.listenbrainz.org/1/playlist/${target.id}`);
  const entries: Entry[] = (data.playlist?.track ?? [])
    .map((row: any) => ({ artist: row.creator || "", title: row.title || "" }))
    .filter((row: Entry) => row.title);
  if (!entries.length) throw new Error("That ListenBrainz playlist has no readable tracks.");
  return matchPlaylist(index, entries);
}
