import type { Wrapped } from "../types";
import { monthly } from "../charts";
import { hours, n, shortDay } from "../format";
import { empty, esc, sourceDot } from "../ui";

export function renderWrapped(
  w: Wrapped,
  years: number[],
  onYear: (year: number) => void,
): { html: string; bind: (root: HTMLElement) => void } {
  const sources = w.sources.length ? w.sources : w.meta.sources;
  const yearButtons = years
    .map(
      (year) =>
        `<button class="year-pill ${year === w.year ? "is-active" : ""}" data-year="${year}" type="button">${year}</button>`,
    )
    .join("");

  const top5 = w.top.tracks
    .slice(0, 5)
    .map(
      (track, index) => `<li class="wrapped-track">
        <span class="wrapped-rank">${String(index + 1).padStart(2, "0")}</span>
        <span class="wrapped-track-main"><strong>${esc(track.title)}</strong><span>${esc(track.artist)}</span></span>
        <b>${n(track.plays + track.legacy)}</b>
      </li>`,
    )
    .join("");

  const artists = w.top.artists
    .slice(0, 5)
    .map((a, i) => `<li><span>${String(i + 1).padStart(2, "0")}</span><span>${esc(a.name)}</span><b>${n(a.plays + a.legacy)}</b></li>`)
    .join("");

  const traits = w.traits
    .map((t) => `<div class="trait"><strong>${esc(t.label)}</strong><span>${esc(t.evidence)}</span></div>`)
    .join("");

  const prev = w.previous
    ? w.previous.plays < 20
      ? `${n(w.previous.plays)} plays in ${w.previous.year}; comparison is noisy.`
      : `${w.previous.plays > w.summary.plays ? "Down" : "Up"} ${Math.abs(w.previous.change_pct ?? 0).toFixed(0)}% from ${n(w.previous.plays)} plays in ${w.previous.year}.`
    : "No earlier year to compare.";

  const newArtists = w.new_artists.slice(0, 14).map((a) => `<span>${esc(a)}</span>`).join("");
  const split = w.sources
    .map(
      (s) => `<span>${sourceDot(s.id, s.label, s.color)} ${n(s.plays)}</span>`,
    )
    .join("");

  const monthMax = Math.max(1, ...w.monthly.map((m) => m.total));
  const posterMonths = w.monthly
    .map(
      (month) => `<span>
        ${sources.map((source) => `<i style="background:${esc(source.color)};height:${((month.counts[source.id] || 0) / monthMax) * 100}%"></i>`).join("")}
      </span>`,
    )
    .join("");
  const monthLabels = w.monthly
    .map((month) => `<span>${esc(month.month.slice(5))}</span>`)
    .join("");

  const topSource = [...w.sources].sort((a, b) => b.plays - a.plays)[0];

  return {
    html: `
    <div class="wrapped-top">
      <div>
        <span class="label">Year in review</span>
        <div class="counts" style="font-family:var(--mono);font-size:10px;color:var(--muted);margin-top:3px">${n(w.summary.plays)} plays · ${n(w.summary.tracks)} tracks · ${hours(w.summary.listening_seconds)}</div>
      </div>
      <div class="year-pills" role="group" aria-label="Choose a year">${yearButtons}</div>
    </div>

    <div class="wrapped-layout">
      <article class="sleeve" id="wrapped-poster">
        <div class="sleeve-top"><span>YEAR IN SOUND</span><span>01—12 / ${w.year}</span></div>
        <div class="sleeve-year">${w.year}</div>
        <div class="sleeve-meta">
          <span><b>${n(w.summary.plays)}</b> plays</span>
          <span><b>${hours(w.summary.listening_seconds)}</b></span>
          <span><b>${n(w.summary.artists)}</b> artists</span>
        </div>
        <div class="sleeve-months" aria-hidden="true">${posterMonths}</div>
        <div class="sleeve-months-labels" aria-hidden="true">${monthLabels}</div>
        <div class="sleeve-facts">
          <div>
            <span class="label">Top album</span>
            <strong>${esc(w.top.albums[0]?.name ?? "—")}</strong>
            <span>${w.top.albums[0] ? `${n(w.top.albums[0].plays + w.top.albums[0].legacy)} plays` : ""}</span>
          </div>
          <div>
            <span class="label">Top genre</span>
            <strong>${esc(w.top.genres[0]?.name ?? "—")}</strong>
            <span>${w.top.genres[0] ? `${n(w.top.genres[0].plays + w.top.genres[0].legacy)} plays` : ""}</span>
          </div>
        </div>
        <div class="sleeve-artist">
          <span class="label">Most played artist</span>
          <strong>${esc(w.top.artists[0]?.name ?? "—")}</strong>
        </div>
        <div class="sleeve-foot">
          <div class="sleeve-sources">${split}</div>
          <span>${n(w.summary.plays)} PLAYS</span>
        </div>
      </article>

      <div class="wrapped-side">
        <section class="sheet">
          <div class="section-bar">
            <div><span class="label">Top five</span><h2>Tracks</h2></div>
            <span class="section-note">plays + earlier</span>
          </div>
          <ol class="wrapped-tracks">${top5 || empty("No plays this year.")}</ol>
        </section>
        <div class="traits">${traits || `<div class="trait"><strong>Quiet year</strong><span>Not enough plays to read a pattern.</span></div>`}</div>
      </div>
    </div>

    <section class="metrics metrics-five" style="margin-top:12px">
      <div class="metric metric-lead">
        <span class="metric-label">Plays</span>
        <strong class="metric-value">${n(w.summary.plays)}</strong>
        <span class="metric-note">${w.year} · ${n(w.summary.legacy)} earlier</span>
      </div>
      <div class="metric"><span class="metric-label">Hours</span><strong class="metric-value">${hours(w.summary.listening_seconds)}</strong><span class="metric-note">known lengths</span></div>
      <div class="metric"><span class="metric-label">Active days</span><strong class="metric-value">${n(w.summary.active_days)}</strong><span class="metric-note">${n(w.summary.tracks)} tracks</span></div>
      <div class="metric"><span class="metric-label">Longest streak</span><strong class="metric-value">${n(w.longest_streak)} d</strong><span class="metric-note">consecutive</span></div>
      <div class="metric"><span class="metric-label">Top source</span><strong class="metric-value" style="font-size:22px">${esc(topSource?.label ?? "—")}</strong><span class="metric-note">${topSource ? `${topSource.share}% of plays` : ""}</span></div>
    </section>

    <div class="grid grid-21">
      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">Calendar</span><h2>Month by month</h2></div>
          <div class="legend">${sources.map((source) => `<span class="legend-item">${sourceDot(source.id, source.label, source.color)}</span>`).join("")}</div>
        </div>
        ${monthly(w.monthly, sources, 200)}
        <div class="ribbon-foot"><span>${esc(prev)}</span><span>${n(w.summary.plays)} plays</span></div>
      </section>

      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">Artists</span><h2>Top artists</h2></div>
          <span class="section-note">top five</span>
        </div>
        <ol class="mini-ranked">${artists || empty("No artists yet.")}</ol>
      </section>
    </div>

    <div class="grid grid-21">
      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">New</span><h2>First-time artists</h2></div>
          <span class="section-note">${n(w.new_artist_count)} total</span>
        </div>
        <div class="name-list">${newArtists || empty("No new artists recorded.")}</div>
        ${w.new_artist_count > 14 ? `<p class="mini-note">+${n(w.new_artist_count - 14)} more first listens</p>` : ""}
      </section>

      <section class="sheet">
        <div class="section-bar">
          <div><span class="label">Peak</span><h2>Busiest day</h2></div>
          <span class="section-note">${w.busiest_day ? esc(shortDay(w.busiest_day.date)) : "—"}</span>
        </div>
        <div class="peak">
          <strong>${w.busiest_day ? n(w.busiest_day.plays) : "0"}</strong>
          <span>plays</span>
        </div>
        <button class="button button-secondary" id="share-card" type="button">Download PNG</button>
        <p class="mini-note">A 1080 × 1350 PNG share card. Nothing is uploaded.</p>
      </section>
    </div>
    `,
    bind(root) {
      root.querySelectorAll<HTMLButtonElement>(".year-pill").forEach((button) => {
        button.addEventListener("click", () => onYear(Number(button.dataset.year)));
      });
      root.querySelector<HTMLButtonElement>("#share-card")?.addEventListener("click", () => {
        drawShareCard(w).catch((error) => alert(String(error)));
      });
    },
  };
}

async function drawShareCard(w: Wrapped): Promise<void> {
  await document.fonts.ready;
  const canvas = document.createElement("canvas");
  canvas.width = 1080;
  canvas.height = 1350;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas is unavailable.");
  ctx.fillStyle = "#fdfdfc";
  ctx.fillRect(0, 0, 1080, 1350);
  ctx.fillStyle = "#d4472b";
  ctx.fillRect(0, 0, 1080, 8);

  ctx.fillStyle = "#131312";
  ctx.font = "500 22px 'IBM Plex Mono', monospace";
  ctx.fillText("YEAR IN SOUND", 64, 88);
  ctx.font = "500 22px 'IBM Plex Mono', monospace";
  ctx.fillText(`01—12 / ${w.year}`, 820, 88);

  ctx.font = "600 230px 'Instrument Sans Variable', 'Instrument Sans', sans-serif";
  ctx.fillText(String(w.year), 52, 300);

  ctx.font = "500 28px 'IBM Plex Mono', monospace";
  ctx.fillStyle = "#676761";
  ctx.fillText(`${n(w.summary.plays)} plays / ${hours(w.summary.listening_seconds)} / ${n(w.summary.artists)} artists`, 64, 356);

  ctx.fillStyle = "#131312";
  ctx.font = "500 20px 'IBM Plex Mono', monospace";
  ctx.fillText("MOST PLAYED", 64, 430);
  ctx.font = "600 40px 'Instrument Sans Variable', 'Instrument Sans', sans-serif";
  ctx.fillText(trim(w.top.artists[0]?.name ?? "—", 30), 64, 480);

  ctx.strokeStyle = "#b8b7ac";
  ctx.beginPath();
  ctx.moveTo(64, 520);
  ctx.lineTo(1016, 520);
  ctx.stroke();

  ctx.fillStyle = "#676761";
  ctx.font = "500 20px 'IBM Plex Mono', monospace";
  ctx.fillText("TOP TRACKS", 64, 570);
  w.top.tracks.slice(0, 5).forEach((track, index) => {
    const y = 625 + index * 92;
    ctx.fillStyle = "#96968f";
    ctx.font = "400 22px 'IBM Plex Mono', monospace";
    ctx.fillText(String(index + 1).padStart(2, "0"), 64, y);
    ctx.fillStyle = "#131312";
    ctx.font = "600 32px 'Instrument Sans Variable', 'Instrument Sans', sans-serif";
    ctx.fillText(trim(track.title, 38), 116, y);
    ctx.fillStyle = "#676761";
    ctx.font = "400 22px 'IBM Plex Mono', monospace";
    ctx.fillText(trim(`${track.artist} / ${n(track.plays + track.legacy)}`, 52), 116, y + 28);
  });

  let sourceX = 64;
  for (const source of w.sources) {
    ctx.fillStyle = source.color || "#96968f";
    ctx.fillRect(sourceX, 1140, 14, 14);
    ctx.fillStyle = "#131312";
    ctx.font = "500 22px 'IBM Plex Mono', monospace";
    ctx.fillText(`${n(source.plays)} ${source.label}`, sourceX + 28, 1154);
    sourceX += Math.max(220, ctx.measureText(`${n(source.plays)} ${source.label}`).width + 60);
  }

  ctx.fillStyle = "#96968f";
  ctx.font = "400 20px 'IBM Plex Mono', monospace";
  ctx.fillText(`Busiest day: ${w.busiest_day ? shortDay(w.busiest_day.date) : "—"} / ${w.longest_streak} day streak`, 64, 1230);
  ctx.fillText("NO STREAMING ACCOUNT", 64, 1290);

  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("Could not render the share card.");
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `year-in-sound-${w.year}.png`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

function trim(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}
