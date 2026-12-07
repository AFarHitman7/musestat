import type { Dashboard, NameRow, TrackRow } from "../types";
import { heatmap, monthly } from "../charts";
import { hours, n, shortDay } from "../format";
import { empty, esc, sourceDot } from "../ui";

export function renderExplore(d: Dashboard): { html: string; bind: (root: HTMLElement) => void } {
  const artists = d.top.artists.slice(0, 14);
  const maxArtist = Math.max(1, ...artists.map((a) => a.plays + a.legacy));
  const albums = d.top.albums.slice(0, 14);
  const maxAlbum = Math.max(1, ...albums.map((a) => a.plays + a.legacy));
  const genres = d.top.genres.slice(0, 14);
  const tracks = d.top.tracks;
  const sources = d.sources.length ? d.sources : d.meta.sources;

  const artistRows = artists
    .map(
      (artist, index) => `<li class="artist-row">
        <span class="rank">${String(index + 1).padStart(2, "0")}</span>
        <span class="artist-name">${esc(artist.name)}</span>
        ${nameBar(artist, maxArtist, sources)}
        <span class="artist-plays">${n(artist.plays + artist.legacy)}</span>
      </li>`,
    )
    .join("");

  const albumRows = albums
    .map(
      (album, index) => `<tr>
        <td class="rank">${String(index + 1).padStart(2, "0")}</td>
        <td><span class="album-title">${esc(album.name)}</span><span class="album-artist">${esc(album.artist ?? "")}</span></td>
        <td style="width:30%">${nameBar(album, maxAlbum, sources)}</td>
        <td class="num">${n(album.plays + album.legacy)}</td>
      </tr>`,
    )
    .join("");

  const genreRows = genres
    .map((genre) => `<div class="genre-row"><span>${esc(genre.name)}</span><b>${n(genre.plays + genre.legacy)}</b></div>`)
    .join("");

  const trackRows = tracks.map((track) => trackTableRow(track, sources)).join("");

  const dayNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const maxWeekday = Math.max(1, ...d.series.weekday);
  const weekdayBars = d.series.weekday
    .map(
      (value, index) => `<div class="weekday-row">
        <span>${dayNames[index]}</span>
        <div class="weekday-bar"><i style="width:${(value / maxWeekday) * 100}%"></i></div>
        <b>${n(value)}</b>
      </div>`,
    )
    .join("");

  const recent = d.recent
    .slice(0, 12)
    .map((play) => {
      return `<li class="recent-row">
        <span class="recent-time">${esc(shortDay(play.day))} ${esc(play.time)}</span>
        <span class="recent-main"><strong>${esc(play.title)}</strong><span>${esc(play.artist)}${play.album ? ` / ${esc(play.album)}` : ""}</span></span>
        <span class="recent-source">${sourceDot(play.source, undefined, sources.find((spec) => spec.id === play.source)?.color)}</span>
      </li>`;
    })
    .join("");

  const yearRows = d.years
    .map(
      (year) => `<div class="year-row">
        <strong>${year.year}</strong>
        <span>${esc(year.top_artist)} / ${esc(year.top_track)}</span>
        <b>${n(year.plays)}</b>
      </div>`,
    )
    .join("");

  return {
    html: `
    <div class="page-tools">
      <div>
        <span class="label">Explore</span>
        <div class="counts">${n(d.summary.plays)} plays · ${n(d.summary.tracks)} tracks · ${n(d.summary.artists)} artists · ${n(d.summary.albums)} albums · ${hours(d.summary.listening_seconds)}</div>
      </div>
      <label class="search">
        <span>FILTER</span>
        <input id="track-search" type="search" placeholder="track, artist, album" autocomplete="off" />
      </label>
    </div>

    <div class="grid grid-21">
      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">Artists</span><h2>Most played</h2></div>
          <span class="section-note">plays + earlier counts</span>
        </div>
        <ol style="list-style:none;margin:0;padding:0">${artistRows || `<li class="empty">No artists yet.</li>`}</ol>
      </section>

      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">Clock</span><h2>Listening by weekday</h2></div>
          <span class="section-note">${n(d.summary.ambiguous_plays)} ambiguous</span>
        </div>
        <div class="weekday-chart">${weekdayBars}</div>
        <div class="divider"></div>
        ${d.heatmap ? heatmap(d.heatmap.cells, d.heatmap.max) : empty("Hour detail is only in the private dashboard.")}
      </section>
    </div>

    <section class="sheet" style="margin-top:12px">
      <div class="section-bar">
        <div><span class="label">Albums</span><h2>Most played</h2></div>
        <span class="section-note">${n(d.top.albums.length)} ranked</span>
      </div>
      <div class="table-scroll">
        <table class="data-table album-table">
          <thead><tr><th>#</th><th>Album</th><th></th><th class="num">Plays</th></tr></thead>
          <tbody>${albumRows || `<tr><td colspan="4" class="empty">No albums yet.</td></tr>`}</tbody>
        </table>
      </div>
    </section>

    <section class="sheet" style="margin-top:26px">
      <div class="section-bar">
        <div><h2>Monthly plays</h2></div>
        <div class="legend">
          ${sources.map((source) => `<span class="legend-item">${sourceDot(source.id, source.label, source.color)}</span>`).join("")}
        </div>
      </div>
      ${monthly(d.series.monthly, sources, 180)}
      <div class="ribbon-foot">
        <span>${n(d.summary.plays)} plays · ${hours(d.summary.listening_seconds)}</span>
        <span>${d.years.length} ${d.years.length === 1 ? "year" : "years"}</span>
      </div>
    </section>

    <div class="grid grid-21">
      <section class="sheet">
        <div class="section-bar">
          <div><h2>Genres</h2></div>
          <span class="section-note">${n(d.top.genres.length)} tags</span>
        </div>
        <div class="genre-grid">${genreRows || `<div class="empty">No genre tags yet.</div>`}</div>
      </section>

      <section class="sheet">
        <div class="section-bar">
          <div><h2>Years</h2></div>
          <span class="section-note">${d.years.length} years</span>
        </div>
        <div class="year-grid">${yearRows || `<div class="empty">No years yet.</div>`}</div>
      </section>
    </div>

    <section class="sheet" style="margin-top:12px">
      <div class="section-bar">
        <div><span class="label">Tracks</span><h2>Ledger</h2></div>
        <span class="section-note" id="track-count">${n(tracks.length)} ranked</span>
      </div>
      <div class="table-scroll table-tall">
        <table class="data-table">
          <thead><tr><th>Track</th><th>Album</th><th>Sources</th><th class="num">Plays</th></tr></thead>
          <tbody id="track-body">${trackRows || `<tr><td colspan="4" class="empty">No tracks yet.</td></tr>`}</tbody>
        </table>
      </div>
    </section>

    <div class="grid grid-21">
      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">Recent</span><h2>Latest plays</h2></div>
          <span class="section-note">${n(d.recent.length)} shown</span>
        </div>
        <ul class="recent-list">${recent || `<li class="empty">Nothing yet.</li>`}</ul>
      </section>

      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">Coverage</span><h2>Sources</h2></div>
          <span class="section-note">recorded only</span>
        </div>
        <table class="source-table">
          <thead><tr><th>Source</th><th class="num">Plays</th><th class="num">Earlier</th><th>Status</th></tr></thead>
          <tbody>${d.sources
            .map(
              (source) => `<tr>
                <td><span class="source-chip">${sourceDot(source.id, source.label, source.color)}</span></td>
                <td class="num">${n(source.plays)}</td>
                <td class="num">${n(source.legacy)}</td>
                <td class="${source.status === "ok" ? "status-ok" : "status-error"}">${esc(source.status ?? "never")}</td>
              </tr>`,
            )
            .join("")}</tbody>
        </table>
      </section>
    </div>
    `,
    bind(root) {
      const input = root.querySelector<HTMLInputElement>("#track-search");
      const body = root.querySelector<HTMLElement>("#track-body");
      const count = root.querySelector<HTMLElement>("#track-count");
      if (!input || !body || !count) return;
      const rows = Array.from(body.querySelectorAll<HTMLTableRowElement>("tr[data-search]"));
      input.addEventListener("input", () => {
        const query = input.value.trim().toLowerCase();
        let visible = 0;
        for (const row of rows) {
          const show = !query || (row.dataset.search ?? "").includes(query);
          row.hidden = !show;
          if (show) visible += 1;
        }
        count.textContent = `${visible} of ${rows.length} ranked`;
      });
    },
  };
}

function nameBar(row: NameRow, max: number, sources: { id: string; color: string }[]): string {
  const total = row.plays + row.legacy;
  return `<span class="name-bar" aria-hidden="true">
    <span class="name-bar-fill" style="width:${Math.max(2, (total / max) * 100)}%">
      ${sources.map((source) => `<i style="background:${esc(source.color)};width:${total ? ((row.by_source[source.id] || 0) / total) * 100 : 0}%"></i>`).join("")}
    </span>
  </span>`;
}

function trackTableRow(track: TrackRow, sources: { id: string; color: string }[]): string {
  const total = track.plays + track.legacy;
  const search = `${track.title} ${track.artist} ${track.album}`.toLowerCase();
  const dots = sources.filter((source) => (track.by_source[source.id] || 0) > 0).map((source) => sourceDot(source.id, undefined, source.color)).join("");
  return `<tr data-search="${esc(search)}">
    <td><strong>${esc(track.title)}</strong><span class="album-artist">${esc(track.artist)}</span></td>
    <td class="muted">${esc(track.album)}</td>
    <td><span class="source-pair">${dots}${track.legacy ? `<span class="dot" style="background:var(--line-strong)" title="Earlier count"></span>` : ""}</span></td>
    <td class="num">${track.legacy ? `<strong>${n(total)}</strong><span class="album-artist">${n(track.plays)} logged</span>` : n(total)}</td>
  </tr>`;
}
