import "@fontsource-variable/instrument-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./style.css";

import type { Dashboard, Meta } from "./types";
import { isStatic, loadDashboard, loadMeta, loadStatus, loadWrapped } from "./api";
import { clock } from "./format";
import { esc } from "./ui";
import { renderOverview } from "./views/overview";
import { renderExplore } from "./views/explore";
import { renderWrapped } from "./views/wrapped";
import { renderCompare } from "./views/compare";
import { renderStatus } from "./views/status";

type ViewName = "overview" | "explore" | "wrapped" | "compare" | "status";

const VIEWS: ViewName[] = ["overview", "explore", "wrapped", "compare", "status"];

const state = {
  view: "overview" as ViewName,
  range: "all",
  source: "all" as string,
  year: null as number | null,
};

let meta: Meta;
let renderToken = 0;
const cache = new Map<string, Dashboard>();

const app = document.querySelector<HTMLDivElement>("#app")!;

function route(): ViewName {
  const name = location.hash.replace(/^#\/?/, "").split("?")[0] as ViewName;
  return VIEWS.includes(name) ? name : "overview";
}

function label(view: ViewName): string {
  return { overview: "Overview", explore: "Explore", wrapped: "Wrapped", compare: "Compare", status: "Status" }[view];
}

function frame(): string {
  const tabs = VIEWS.map(
    (view) => `<a href="#/${view}" class="${view === state.view ? "is-active" : ""}" data-nav="${view}">${label(view)}</a>`,
  ).join("");

  return `
  <div class="app">
    <header class="site-head">
      <div class="head-inner">
        <nav class="nav" aria-label="Views">${tabs}</nav>
        <div class="controls">
          <label class="control" id="range-control"><span>Range</span><select id="range-select" aria-label="Date range"></select></label>
          <label class="control" id="source-control"><span>Source</span><select id="source-select" aria-label="Source"></select></label>
        </div>
      </div>
    </header>
    <main id="view" class="view" aria-live="polite"></main>
    <footer class="footer">
      <span><b data-source-footer>Listening sources</b></span>
      <span data-foot-meta></span>
    </footer>
  </div>`;
}

function paintControls(): void {
  const range = document.querySelector<HTMLSelectElement>("#range-select");
  if (range) {
    range.innerHTML = meta.ranges
      .map((r) => `<option value="${esc(r.key)}" ${r.key === state.range ? "selected" : ""}>${esc(r.label)}</option>`)
      .join("");
    range.onchange = () => {
      state.range = range.value;
      paintControls();
      void render();
    };
  }

  const source = document.querySelector<HTMLSelectElement>("#source-select");
  const sourceControl = document.querySelector<HTMLElement>("#source-control");
  const rangeControl = document.querySelector<HTMLElement>("#range-control");
  if (rangeControl) {
    rangeControl.hidden =
      state.view === "wrapped" || (meta.static && (state.view === "compare" || state.view === "status"));
  }
  if (!meta.sources.some((spec) => spec.id === state.source)) state.source = "all";
  if (source && sourceControl) {
    if (meta.static || state.view === "wrapped" || meta.sources.length < 2) {
      sourceControl.hidden = true;
    } else {
      sourceControl.hidden = false;
      source.innerHTML = (
        [["all", "All"], ...meta.sources.map((spec) => [spec.id, spec.label])] as [string, string][]
      )
        .map(([id, text]) => `<option value="${id}" ${state.source === id ? "selected" : ""}>${text}</option>`)
        .join("");
      source.onchange = () => {
        state.source = source.value || "all";
        paintControls();
        void render();
      };
    }
  }

  document.querySelectorAll<HTMLElement>("[data-nav]").forEach((link) => {
    const active = link.dataset.nav === state.view;
    link.classList.toggle("is-active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });

  const footMeta = document.querySelector<HTMLElement>("[data-foot-meta]");
  if (footMeta) {
    footMeta.textContent = `${meta.static ? "Snapshot" : "Live"} · ${clock(meta.generated_at)} · ${meta.timezone}`;
  }
  const sourceFooter = document.querySelector<HTMLElement>("[data-source-footer]");
  if (sourceFooter) sourceFooter.textContent = meta.sources.map((spec) => spec.label).join(" + ") || "Listening sources";
}

async function dashboard(range: string, source: string): Promise<Dashboard> {
  const key = `${range}|${source}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const data = await loadDashboard(range, source);
  cache.set(key, data);
  return data;
}

async function render(): Promise<void> {
  const token = ++renderToken;
  const viewEl = document.querySelector<HTMLElement>("#view");
  if (!viewEl) return;
  viewEl.innerHTML = `<div class="skeleton">Reading the ledger…</div>`;
  paintControls();
  try {
    if (state.view === "compare") {
      const { html, bind } = renderCompare(meta, state.range, state.source);
      if (token !== renderToken) return;
      viewEl.innerHTML = html;
      bind(viewEl);
      return;
    }
    if (state.view === "wrapped") {
      const year = state.year ?? meta.years[0] ?? new Date().getFullYear();
      const wrapped = await loadWrapped(year);
      if (token !== renderToken) return;
      const { html, bind } = renderWrapped(wrapped, meta.years, (next) => {
        state.year = next;
        void render();
      });
      viewEl.innerHTML = html;
      bind(viewEl);
      return;
    }
    if (state.view === "status") {
      const [dash, status] = await Promise.all([
        dashboard(state.range, state.source),
        isStatic() ? Promise.resolve(null) : loadStatus().catch(() => null),
      ]);
      if (token !== renderToken) return;
      const { html, bind } = renderStatus(meta, dash, status);
      viewEl.innerHTML = html;
      bind(viewEl);
      return;
    }
    const dash = await dashboard(state.range, state.source);
    if (token !== renderToken) return;
    if (state.view === "explore") {
      const { html, bind } = renderExplore(dash);
      viewEl.innerHTML = html;
      bind(viewEl);
      return;
    }
    const { html, bind } = renderOverview(dash);
    viewEl.innerHTML = html;
    bind(viewEl);
  } catch (error) {
    if (token !== renderToken) return;
    viewEl.innerHTML = `<div class="error-panel"><h2>Could not read the ledger.</h2><p>${esc(error instanceof Error ? error.message : String(error))}</p></div>`;
  }
}

async function boot(): Promise<void> {
  try {
    meta = await loadMeta();
  } catch (error) {
    app.innerHTML = `<div class="skeleton" style="padding:40px;text-align:center">Could not load metadata.<br>${esc(error instanceof Error ? error.message : String(error))}</div>`;
    return;
  }
  if (!location.hash) history.replaceState(null, "", "#/overview");
  state.view = route();
  if (meta.years.length) state.year = meta.years[0];
  if (!meta.ranges.some((range) => range.key === "all")) {
    state.range = meta.ranges[0]?.key ?? "all";
  }
  app.innerHTML = frame();
  paintControls();
  await render();
  window.addEventListener("hashchange", () => {
    const next = route();
    if (next === state.view) return;
    state.view = next;
    void render();
  });
}

void boot();
