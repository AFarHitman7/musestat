import type { Dashboard, TrackRow } from "../types";
import { bindRibbon, ribbon } from "../charts";
import { clock, dateRange, hours, n, shortDay } from "../format";
import { esc, sourceDot } from "../ui";

export function renderOverview(d: Dashboard): { html: string; bind: (root: HTMLElement) => void } {
  const s = d.summary;
  const r = d.meta.range;
  const useDaily = r.key === "7d" || r.key === "30d";
  const timeline = useDaily ? d.series.daily : d.series.weekly;
  const coverage = dateRange(d.meta.coverage.start, d.meta.coverage.end, d.meta.timezone);
  const topTracks = d.top.tracks.slice(0, 10);
  const maxTrack = Math.max(1, ...topTracks.map((t) => t.plays + t.legacy));
  const sources = d.sources.length ? d.sources : d.meta.sources;
  const trackRows = topTracks.map((track, index) => trackRow(track, index, maxTrack, sources)).join("");
  const recent = d.recent.slice(0, 8);
  let lastDay = "";
  const recentRows = recent
    .map((play) => {
      const header = play.day === lastDay ? "" : `<li class="recent-day">${esc(shortDay(play.day))}</li>`;
      lastDay = play.day;
      return `${header}<li class="recent-row">
        <span class="recent-time">${esc(play.time)}</span>
        <span class="recent-main"><strong>${esc(play.title)}</strong><span>${esc(play.artist)}</span></span>
        <span class="recent-source">${sourceDot(play.source, undefined, d.meta.sources.find((spec) => spec.id === play.source)?.color)}</span>
      </li>`;
    })
    .join("");

  const sourceLine = d.sources
    .map((source) => `<span>${sourceDot(source.id, source.label, source.color)} <b>${n(source.plays)}</b></span>`)
    .join("");

  return {
    html: `
    <div class="page-meta">
      <span>${esc(r.label)}</span>
      <span>${esc(coverage)}</span>
      <span>Updated ${esc(clock(d.meta.generated_at))}</span>
    </div>

    <section class="summary">
      <div class="summary-main">
        <strong>${n(s.plays)}</strong>
        <span class="summary-after">recorded plays${s.legacy ? ` · ${n(s.legacy)} earlier counts` : ""}</span>
      </div>
      <div class="summary-stats">
        <div><span>Tracks</span><b>${n(s.tracks)}</b></div>
        <div><span>Artists</span><b>${n(s.artists)}</b></div>
        <div><span>Listening</span><b>${hours(s.listening_seconds)}</b></div>
        <div><span>Active days</span><b>${n(s.active_days)}</b></div>
      </div>
    </section>

    <section class="sheet" style="margin-top:22px">
      <div class="section-bar">
        <div><h2>Activity</h2></div>
        <div class="section-tools">
          <div class="legend">
            ${sources.map((source) => `<span class="legend-item">${sourceDot(source.id, source.label, source.color)}</span>`).join("")}
          </div>
          <span class="section-note">${useDaily ? "daily" : "weekly"} · peak ${esc(busiest(d))}</span>
        </div>
      </div>
      ${ribbon(timeline, sources, 170, useDaily ? "day" : "week")}
      <div class="ribbon-foot">
        <span>${n(s.active_days)} active days · ${n(s.current_streak)} day streak / ${n(s.longest_streak)} longest</span>
        <span>${n(s.plays)} recorded</span>
      </div>
    </section>

    <div class="grid grid-21">
      <section class="sheet">
        <div class="section-bar">
          <div><h2>Top tracks</h2></div>
          <span class="section-note">${n(s.tracks)} tracks</span>
        </div>
        <ol class="track-list">${trackRows || `<li class="empty">No tracks in this period.</li>`}</ol>
      </section>

      <section class="sheet">
        <div class="section-bar">
          <div><h2>Recent</h2></div>
        </div>
        <ul class="recent-list">${recentRows || `<li class="empty">Nothing yet.</li>`}</ul>
      </section>
    </div>

    <div class="source-line">
      ${sourceLine}
      <span>${hours(s.listening_seconds)}</span>
    </div>
    `,
    bind(root) {
      bindRibbon(root);
    },
  };
}

function trackRow(track: TrackRow, index: number, max: number, sources: { id: string; color: string }[]): string {
  const total = track.plays + track.legacy;
  const width = Math.max(2, (total / max) * 100);
  const segments = sources.map((source) => ({ color: source.color, value: total ? ((track.by_source[source.id] || 0) / total) * 100 : 0 }));
  const legacy = total ? (track.legacy / total) * 100 : 0;
  return `<li class="track-row">
    <span class="rank">${String(index + 1).padStart(2, "0")}</span>
    <span class="track-main">
      <strong>${esc(track.title)}</strong>
      <span>${esc(track.artist)}${track.album ? ` / ${esc(track.album)}` : ""}</span>
    </span>
    <span class="track-bar" aria-hidden="true" style="width:${width}%">
      ${segments.map((segment) => `<span style="background:${esc(segment.color)};width:${segment.value}%"></span>`).join("")}
      <span class="track-bar-legacy" style="width:${legacy}%"></span>
    </span>
    <span class="track-plays">
      <strong>${n(total)}</strong>
      <small>${track.legacy ? `+${n(track.legacy)} earlier` : "plays"}</small>
    </span>
  </li>`;
}

function busiest(d: Dashboard): string {
  const b = d.summary.busiest_day;
  return b ? `${shortDay(b.date)} · ${n(b.plays)}` : "none";
}
