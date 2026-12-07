import type { Dashboard, Meta } from "../types";
import { clock, dateRange, n } from "../format";
import { esc } from "../ui";

export function renderStatus(
  meta: Meta,
  dash: Dashboard | null,
  status: Record<string, unknown> | null,
): { html: string; bind: (root: HTMLElement) => void } {
  if (meta.static) {
    return {
      html: `
      <div class="page-tools">
        <div>
          <span class="label">Status</span>
          <div class="counts">Public snapshot · generated ${esc(clock(meta.generated_at))} · ${esc(meta.timezone)}</div>
        </div>
      </div>
      <section class="sheet">
        <div class="section-bar"><div><span class="label">Public build</span><h2>What is here</h2></div><span class="section-note">${esc(meta.ranges.length)} ranges</span></div>
        <p class="mini-note" style="font-size:10.5px;line-height:1.55;color:var(--muted)">Only the allowlisted aggregate is published: play counts, track and album names, a 20-play recent list, and the library index used for playlist matching. The SQLite database, file paths, account names, and tokens stay on the laptop.</p>
        <div class="divider"></div>
        <div class="chips">${meta.ranges.map((r) => `<span class="chip-static">${esc(r.label)}</span>`).join("")}</div>
        <p class="mini-note">Private dashboard: <code>127.0.0.1:8765</code> · compare against custom ranges and Last.fm there.</p>
      </section>`,
      bind() {},
    };
  }

  const sources = (status?.sources as Array<Record<string, unknown>> | undefined) ?? [];
  const publish = status?.publish as Record<string, unknown> | undefined;
  const web = status?.web as Record<string, unknown> | undefined;
  const rows = sources
    .map(
      (source) => `<tr>
        <td><strong>${esc(String(source.label ?? source.id))}</strong></td>
        <td class="num">${n(Number(source.plays ?? 0))}</td>
        <td class="num">${n(Number(source.legacy ?? 0))}</td>
        <td class="num">${n(Number(source.tracks ?? 0))}</td>
        <td class="muted">${esc(String(source.first ?? "—").slice(0, 10))} → ${esc(String(source.last ?? "—").slice(0, 10))}</td>
        <td class="muted">${esc(clock(String(source.last_sync ?? "")))}</td>
        <td class="${source.status === "ok" ? "status-ok" : "status-error"}">${esc(String(source.status ?? "never"))}</td>
      </tr>`,
    )
    .join("");

  const messages = sources
    .filter((source) => source.message)
    .map((source) => `<p class="notice">${esc(source.id)}: ${esc(source.message)}</p>`)
    .join("");

  return {
    html: `
    <div class="page-tools">
      <div>
        <span class="label">Status</span>
        <div class="counts">Sources, local database, publish target. No credentials shown.</div>
      </div>
    </div>

    <section class="metrics">
      <div class="metric metric-lead">
        <span class="metric-label">Database</span>
        <strong class="metric-value" style="font-size:22px">local SQLite</strong>
        <span class="metric-note" title="${esc(String(status?.database ?? ""))}">${esc(String(status?.database ?? "—"))}</span>
      </div>
      <div class="metric"><span class="metric-label">Build</span><strong class="metric-value" style="font-size:22px">${esc(String(web?.built ? "built" : "missing"))}</strong><span class="metric-note" title="${esc(String(web?.dist ?? ""))}">${esc(String(web?.dist ?? ""))}</span></div>
      <div class="metric"><span class="metric-label">Publish</span><strong class="metric-value" style="font-size:22px">${esc(String(publish?.remote ? "remote" : "local"))}</strong><span class="metric-note">${esc(String(publish?.branch ?? "main"))}</span></div>
      <div class="metric"><span class="metric-label">Timezone</span><strong class="metric-value" style="font-size:22px">${esc(meta.timezone)}</strong><span class="metric-note">generated ${esc(clock(meta.generated_at))}</span></div>
    </section>

    <section class="sheet" style="margin-top:12px">
      <div class="section-bar">
        <div><span class="label">Sources</span><h2>Coverage</h2></div>
        <span class="section-note">recorded vs earlier</span>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>Source</th><th class="num">Plays</th><th class="num">Earlier</th><th class="num">Tracks</th><th>Coverage</th><th>Last sync</th><th>State</th></tr></thead>
          <tbody>${rows || `<tr><td colspan="7" class="empty">Run a sync to see source health.</td></tr>`}</tbody>
        </table>
      </div>
      ${messages}
    </section>

    <div class="grid grid-21">
      <section class="sheet">
        <div class="section-bar"><div><span class="label">Publish</span><h2>Target</h2></div><span class="section-note">static snapshot</span></div>
        <dl class="status-list">
          <dt>Directory</dt><dd><code>${esc(String(publish?.directory ?? ""))}</code></dd>
          <dt>Remote</dt><dd>${publish?.remote ? `<code>${esc(String(publish.remote))}</code>` : "not configured"}</dd>
          <dt>Branch</dt><dd><code>${esc(String(publish?.branch ?? "main"))}</code></dd>
        </dl>
        <p class="mini-note">Daily task runs <code>musestat daily</code>. Pages rebuilds after the push.</p>
      </section>

      <section class="sheet">
        <div class="section-bar"><div><span class="label">Rules</span><h2>What counts</h2></div></div>
        <ul class="rules">
          <li><strong>Recorded</strong> plays have a timestamp from a configured source.</li>
          <li><strong>Earlier</strong> counts are lifetime totals from sources that expose them without dates. All-time rankings only.</li>
          <li><strong>Ambiguous</strong> repeats share one timestamp; they count, but stay out of the hour grid.</li>
          <li><strong>Listening time</strong> uses known track lengths; earlier counts contribute none.</li>
        </ul>
      </section>
    </div>

    <section class="sheet" style="margin-top:12px">
      <div class="section-bar">
        <div><span class="label">Coverage note</span><h2>What is reliable</h2></div>
        <span class="section-note">${dash ? `${n(dash.summary.ambiguous_plays)} ambiguous / ${n(dash.summary.legacy)} earlier` : ""}</span>
      </div>
      <p class="mini-note" style="font-size:10.5px;line-height:1.55;color:var(--muted)">${dash ? `${esc(dateRange(dash.meta.coverage.start, dash.meta.coverage.end, dash.meta.timezone))}. ` : ""}Each source starts when its own history was enabled. Old totals are not turned into invented dates. If a source stops, the last successful snapshot stays available and sync status says what failed.</p>
      <p class="mini-note">Commands: <code>musestat sync</code> · <code>musestat serve</code> · <code>musestat daily</code> · <code>musestat doctor</code></p>
    </section>
    `,
    bind() {},
  };
}
