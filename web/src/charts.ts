import type { DayPoint, MonthPoint, SourceMeta } from "./types";
import { esc } from "./ui";
import { monthLabel, shortDay } from "./format";

const FALLBACK = "#96968f";

export function ribbon(
  periods: DayPoint[],
  sources: SourceMeta[],
  height = 170,
  unit: "week" | "day" = "week",
): string {
  if (!periods.length) return `<div class="empty">No timeline data yet.</div>`;
  const width = 920;
  const pad = { top: 8, right: 0, bottom: 24, left: 0 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const max = Math.max(1, ...periods.map((period) => period.total));
  const step = plotW / periods.length;
  const barW = Math.max(2, Math.min(14, step * 0.72));
  const active = sources.length ? sources : [{ id: "unknown", label: "Unknown", color: FALLBACK }];

  const bars = periods
    .map((period, index) => {
      const x = pad.left + index * step + (step - barW) / 2;
      let bottom = pad.top + plotH;
      let rects = "";
      for (const source of active) {
        const value = period.counts[source.id] || 0;
        if (!value) continue;
        const h = (value / max) * plotH;
        bottom -= h;
        rects += `<rect x="${x}" y="${bottom}" width="${barW}" height="${h}" fill="${esc(source.color || FALLBACK)}"/>`;
      }
      const detail = active.map((source) => `${source.label} ${period.counts[source.id] || 0}`).join(" · ");
      const label = `${shortDay(period.date)} · ${period.total} ${period.total === 1 ? "play" : "plays"} · ${detail}`;
      return `<g class="week" data-label="${esc(label)}">
        <rect x="${pad.left + index * step}" y="${pad.top}" width="${step}" height="${plotH}" fill="transparent"/>
        ${rects}
        <title>${esc(label)}</title>
      </g>`;
    })
    .join("");

  let lastYear = "";
  const xLabels = periods
    .map((period, index) => {
      const year = period.date.slice(0, 4);
      if (year !== lastYear || index === 0) {
        lastYear = year;
        return `<text x="${pad.left + index * step}" y="${height - 7}" class="axis">${period.date.slice(0, 4)}</text>`;
      }
      return "";
    })
    .join("");

  return `<div class="ribbon-wrap">
    <svg class="ribbon" viewBox="0 0 ${width} ${height}" role="img" aria-label="Plays over time, split by source">
      <line x1="${pad.left}" x2="${width - pad.right}" y1="${pad.top + plotH}" y2="${pad.top + plotH}" class="grid"/>
      ${bars}${xLabels}
    </svg>
    <div class="ribbon-readout" data-readout>Hover a ${unit} to inspect it.</div>
  </div>`;
}

export function bindRibbon(root: HTMLElement): void {
  const svg = root.querySelector<SVGSVGElement>(".ribbon");
  const readout = root.querySelector<HTMLElement>("[data-readout]");
  if (!svg || !readout) return;
  const weeks = Array.from(svg.querySelectorAll<SVGGElement>(".week"));
  const show = (target: Element) => {
    const group = target.closest<SVGGElement>(".week");
    if (!group) return;
    readout.textContent = group.dataset.label ?? "";
    weeks.forEach((week) => week.classList.toggle("is-active", week === group));
  };
  svg.addEventListener("pointermove", (event) => show(event.target as Element));
  svg.addEventListener("pointerdown", (event) => show(event.target as Element));
  svg.addEventListener("pointerleave", () => {
    weeks.forEach((week) => week.classList.remove("is-active"));
    readout.textContent = "Hover a period to inspect it.";
  });
}

export function heatmap(cells: number[][], max: number): string {
  const hours = Array.from({ length: 24 }, (_, i) => i);
  const dayNames = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const cellHtml = dayNames
    .map((day, row) =>
      cells[row]
        .map((value, hour) => {
          const intensity = max ? value / max : 0;
          const label = `${day} ${String(hour).padStart(2, "0")}:00 · ${value} ${value === 1 ? "play" : "plays"}`;
          return `<div class="heat-cell" style="--i:${intensity.toFixed(3)}" title="${esc(label)}" aria-label="${esc(label)}"></div>`;
        })
        .join(""),
    )
    .join("");
  return `<div class="heat-scroll">
    <div class="heatmap" role="img" aria-label="Listening heatmap by weekday and hour">
      <div class="heat-y">${dayNames.map((day) => `<span>${day}</span>`).join("")}</div>
      <div class="heat-grid">${cellHtml}</div>
      <div class="heat-x">${hours.map((h) => `<span>${h % 3 === 0 ? (h === 0 ? "12a" : h === 12 ? "12p" : h > 12 ? `${h - 12}p` : `${h}a`) : ""}</span>`).join("")}</div>
    </div>
  </div>`;
}

export function monthly(months: MonthPoint[], sources: SourceMeta[], height = 180): string {
  if (!months.length) return `<div class="empty">No monthly data yet.</div>`;
  const width = 920;
  const pad = { top: 8, right: 0, bottom: 24, left: 0 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const max = Math.max(1, ...months.map((month) => month.total));
  const step = plotW / months.length;
  const barW = Math.max(3, Math.min(34, step * 0.64));
  const active = sources.length ? sources : [{ id: "unknown", label: "Unknown", color: FALLBACK }];
  const bars = months
    .map((month, index) => {
      const x = pad.left + index * step + (step - barW) / 2;
      let bottom = pad.top + plotH;
      let rects = "";
      for (const source of active) {
        const value = month.counts[source.id] || 0;
        if (!value) continue;
        const h = (value / max) * plotH;
        bottom -= h;
        rects += `<rect x="${x}" y="${bottom}" width="${barW}" height="${h}" fill="${esc(source.color || FALLBACK)}"/>`;
      }
      return `<g><title>${esc(`${month.month}: ${month.total} plays`)}</title>${rects}</g>`;
    })
    .join("");
  const labels = months
    .map((month, index) =>
      index % (months.length > 18 ? 3 : 1) === 0
        ? `<text x="${pad.left + index * step + step / 2}" y="${height - 7}" text-anchor="middle" class="axis">${esc(monthLabel(month.month))}</text>`
        : "",
    )
    .join("");
  return `<svg class="monthly" viewBox="0 0 ${width} ${height}" role="img" aria-label="Monthly plays by source">
    <line x1="${pad.left}" x2="${width - pad.right}" y1="${pad.top + plotH}" y2="${pad.top + plotH}" class="grid"/>
    ${bars}${labels}
  </svg>`;
}
