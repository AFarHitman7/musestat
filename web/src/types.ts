export interface RangeInfo {
  key: string;
  label: string;
  start: string;
  end: string;
  is_all: boolean;
}

export interface SourceMeta {
  id: string;
  label: string;
  color: string;
  type?: string;
}

export interface SourceInfo extends SourceMeta {
  plays: number;
  legacy: number;
  share: number;
  first?: string | null;
  last?: string | null;
  last_sync?: string | null;
  status?: string;
  message?: string;
}

export interface TrackRow {
  id: string;
  title: string;
  artist: string;
  album: string;
  genre: string;
  duration_s: number | null;
  plays: number;
  legacy: number;
  by_source: Record<string, number>;
  first_played: string | null;
  last_played: string | null;
}

export interface NameRow {
  name: string;
  plays: number;
  legacy: number;
  by_source: Record<string, number>;
  artist?: string;
}

export interface DayPoint {
  date: string;
  counts: Record<string, number>;
  total: number;
}

export interface MonthPoint {
  month: string;
  counts: Record<string, number>;
  total: number;
}

export interface RecentRow {
  at: string;
  day: string;
  time: string;
  title: string;
  artist: string;
  album: string;
  source: string;
  confidence: string;
}

export interface Dashboard {
  meta: {
    version: number;
    generated_at: string;
    timezone: string;
    range: RangeInfo;
    coverage: { start: string | null; end: string | null };
    sources: SourceMeta[];
  };
  summary: {
    plays: number;
    legacy: number;
    total_including_legacy: number;
    by_source: Record<string, number>;
    tracks: number;
    artists: number;
    albums: number;
    genres: number;
    active_days: number;
    listening_seconds: number;
    unknown_duration_plays: number;
    ambiguous_plays: number;
    longest_streak: number;
    current_streak: number;
    busiest_day: { date: string; plays: number } | null;
    average_per_active_day: number;
    first_played: string | null;
    last_played: string | null;
  };
  sources: SourceInfo[];
  series: {
    daily: DayPoint[];
    weekly: DayPoint[];
    monthly: MonthPoint[];
    hourly: number[];
    weekday: number[];
  };
  heatmap?: { max: number; cells: number[][] };
  top: {
    tracks: TrackRow[];
    artists: NameRow[];
    albums: NameRow[];
    genres: NameRow[];
  };
  recent: RecentRow[];
  years: { year: number; plays: number; top_artist: string; top_track: string; top_album: string }[];
}

export interface Wrapped {
  meta: Dashboard["meta"];
  year: number;
  summary: Dashboard["summary"];
  sources: SourceInfo[];
  top: Dashboard["top"];
  monthly: MonthPoint[];
  busiest_day: { date: string; plays: number } | null;
  longest_streak: number;
  new_artists: string[];
  new_artist_count: number;
  traits: { label: string; evidence: string }[];
  previous: { year: number; plays: number; top_artist: string; change_pct: number | null } | null;
}

export interface Meta {
  version: string;
  generated_at: string;
  timezone: string;
  ranges: { key: string; label: string }[];
  years: number[];
  sources: SourceMeta[];
  compare: boolean;
  static: boolean;
  recent_limit?: number;
}

export interface CompareIndex {
  generated_at: string;
  tracks: [string, string, string, number, number][];
  artists: [string, number, number][];
}

export interface CompareResult {
  kind: "playlist" | "profile";
  score: number;
  label: string;
  matched?: number;
  heard?: number;
  total?: number;
  unmatched_count?: number;
  unmatched?: { artist: string; title: string }[];
  unheard?: { title: string; artist: string; plays: number }[];
  heard_tracks?: { title: string; artist: string; plays: number }[];
  shared_artists?: (string | { name: string; your_share: number; their_share: number; you: number; them: number })[];
  overlap_count?: number;
  my_top?: { name: string; plays: number }[];
  their_top?: { name: string; plays: number }[];
  provider?: string;
  profile?: string;
  range?: string;
  explanation?: string;
}
