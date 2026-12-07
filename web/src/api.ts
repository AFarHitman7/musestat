import type { CompareIndex, CompareResult, Dashboard, Meta, Wrapped } from "./types";

let staticMode = false;
let meta: Meta | null = null;
declare global {
  interface Window {
    __MUSESTAT_STATIC__?: boolean;
  }
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export function isStatic(): boolean {
  return staticMode;
}

export async function loadMeta(force = false): Promise<Meta> {
  if (meta && !force) return meta;
  if (!window.__MUSESTAT_STATIC__) {
    try {
      meta = await getJson<Meta>("/api/meta");
      staticMode = false;
      return meta;
    } catch {
      /* fall through to the static snapshot */
    }
  }
  const index = await getJson<{
    version: number;
    static: boolean;
    generated_at: string;
    timezone: string;
    ranges: { key: string; label: string }[];
    years: number[];
    sources?: { id: string; label: string; color: string; type?: string }[];
    recent_limit?: number;
  }>("./data/index.json");
  meta = {
    version: String(index.version),
    generated_at: index.generated_at,
    timezone: index.timezone,
    ranges: index.ranges,
    years: index.years,
    sources: index.sources || [],
    compare: false,
    static: true,
    recent_limit: index.recent_limit,
  };
  staticMode = true;
  return meta;
}

export async function loadDashboard(range: string, source = "all"): Promise<Dashboard> {
  if (staticMode) {
    return getJson<Dashboard>(`./data/dashboard-${range.replace(":", "-")}.json`);
  }
  return getJson<Dashboard>(`/api/dashboard?range=${encodeURIComponent(range)}&source=${encodeURIComponent(source)}`);
}

export async function loadWrapped(year: number): Promise<Wrapped> {
  if (staticMode) {
    return getJson<Wrapped>(`./data/wrapped-${year}.json`);
  }
  return getJson<Wrapped>(`/api/wrapped?year=${year}`);
}

export async function compareTaste(payload: {
  mode: "text" | "url";
  value: string;
  range: string;
  source?: string;
}): Promise<CompareResult> {
  if (staticMode) {
    throw new Error("Taste matching needs the private dashboard. Start MuseStat on your laptop to compare.");
  }
  const response = await fetch("/api/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    let detail = "Comparison failed.";
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return response.json() as Promise<CompareResult>;
}

export async function loadStatus(): Promise<Record<string, unknown>> {
  if (staticMode) throw new Error("Status is only available on the private dashboard.");
  return getJson<Record<string, unknown>>("/api/status");
}

let compareIndex: CompareIndex | null = null;

export async function loadCompareIndex(): Promise<CompareIndex> {
  if (!staticMode) throw new Error("The local comparison API is available.");
  if (!compareIndex) compareIndex = await getJson<CompareIndex>("./data/compare.json");
  return compareIndex;
}
