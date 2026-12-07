from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def default_data_dir() -> Path:
    override = os.environ.get("MUSESTAT_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "MuseStat"
    return Path.home() / ".local" / "share" / "musestat"


def _default_navidrome_db() -> str:
    candidates: list[Path] = []
    if sys.platform == "win32":
        candidates += [
            Path("C:/Documents/Navidrome/navidrome.db"),
            Path(os.environ.get("APPDATA", "")) / "navidrome" / "navidrome.db",
            Path(os.environ.get("LOCALAPPDATA", "")) / "navidrome" / "navidrome.db",
            Path(os.environ.get("USERPROFILE", "")) / "navidrome" / "navidrome.db",
        ]
    else:
        candidates += [
            Path.home() / "navidrome" / "navidrome.db",
            Path("/var/lib/navidrome/navidrome.db"),
            Path("/data/navidrome.db"),
        ]
    for path in candidates:
        try:
            if path.is_file():
                return str(path).replace("\\", "/")
        except OSError:
            pass
    return "C:/Documents/Navidrome/navidrome.db"


@dataclass
class MusicBeeConfig:
    base_url: str = "http://127.0.0.1:8080"
    recent_days: int = 365


@dataclass
class NavidromeConfig:
    db_path: str = field(default_factory=_default_navidrome_db)
    user: str = ""


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8765


@dataclass
class PublishConfig:
    directory: str = ""
    remote: str = ""
    branch: str = "main"
    include_recent_days: int = 30
    include_recent_plays: int = 20


@dataclass
class CompareConfig:
    lastfm_api_key: str = ""


@dataclass
class SourceSpec:
    id: str
    type: str
    label: str = ""
    color: str = ""
    options: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True

    def resolved_color(self, fallback: str = "#131312") -> str:
        return self.color or fallback


SOURCE_PALETTE = ["#131312", "#d4472b", "#2f5fd0", "#207a61", "#8a5a2b", "#6f4bb5"]


@dataclass
class Config:
    data_dir: Path
    db_path: Path
    timezone: str = "Asia/Kolkata"
    musicbee: MusicBeeConfig = field(default_factory=MusicBeeConfig)
    navidrome: NavidromeConfig = field(default_factory=NavidromeConfig)
    sources: list[SourceSpec] = field(default_factory=list)
    server: ServerConfig = field(default_factory=ServerConfig)
    publish: PublishConfig = field(default_factory=PublishConfig)
    compare: CompareConfig = field(default_factory=CompareConfig)
    config_path: Path | None = None

    def resolved_sources(self) -> list[SourceSpec]:
        if self.sources:
            out = []
            for index, source in enumerate(self.sources):
                if not source.enabled:
                    continue
                if not source.label:
                    source.label = source.id
                if not source.color:
                    source.color = SOURCE_PALETTE[index % len(SOURCE_PALETTE)]
                out.append(source)
            return out
        return [
            SourceSpec(
                id="musicbee",
                type="mbxhub",
                label="MusicBee",
                color="#131312",
                options={
                    "base_url": self.musicbee.base_url,
                    "recent_days": self.musicbee.recent_days,
                },
            ),
            SourceSpec(
                id="navidrome",
                type="navidrome_db",
                label="Navidrome",
                color="#d4472b",
                options={
                    "db_path": self.navidrome.db_path,
                    "user": self.navidrome.user,
                },
            ),
        ]

    def source_by_id(self, source_id: str) -> SourceSpec | None:
        return next((source for source in self.resolved_sources() if source.id == source_id), None)

    @property
    def source_labels(self) -> list[str]:
        return [source.label for source in self.resolved_sources()]

    @property
    def publish_dir(self) -> Path:
        raw = self.publish.directory or str(self.data_dir / "publish")
        return Path(os.path.expandvars(os.path.expanduser(raw)))

    @property
    def web_dist(self) -> Path:
        return Path(__file__).resolve().parents[2] / "web" / "dist"


def _merge(obj: Any, data: dict[str, Any]) -> None:
    for key, value in data.items():
        attr = key.replace("-", "_")
        if not hasattr(obj, attr):
            continue
        current = getattr(obj, attr)
        if isinstance(value, dict) and not isinstance(current, Path):
            _merge(current, value)
        else:
            setattr(obj, attr, value)


def _source_from_dict(data: dict[str, Any], index: int) -> SourceSpec | None:
    source_id = str(data.get("id") or "").strip()
    source_type = str(data.get("type") or source_id).strip()
    if not source_id:
        return None
    options = data.get("options") or {}
    return SourceSpec(
        id=source_id,
        type=source_type,
        label=str(data.get("label") or source_id),
        color=str(data.get("color") or SOURCE_PALETTE[index % len(SOURCE_PALETTE)]),
        options=dict(options),
        enabled=bool(data.get("enabled", True)),
    )


def config_path() -> Path:
    override = os.environ.get("MUSESTAT_CONFIG")
    if override:
        return Path(override).expanduser()
    return default_data_dir() / "config.toml"


def load_config(path: Path | None = None, *, create: bool = False) -> Config:
    path = path or config_path()
    data_dir = path.parent
    cfg = Config(data_dir=data_dir, db_path=data_dir / "musestat.db", config_path=path)
    if path.is_file():
        with path.open("rb") as fh:
            data = tomllib.load(fh)
        if "general" in data:
            _merge(cfg, data["general"])
        for section in ("musicbee", "navidrome", "server", "publish", "compare"):
            if section in data:
                _merge(getattr(cfg, section), data[section])
        raw_sources = data.get("sources")
        if isinstance(raw_sources, list):
            cfg.sources = [
                source
                for index, item in enumerate(raw_sources)
                if isinstance(item, dict)
                for source in [_source_from_dict(item, index)]
                if source is not None
            ]
    if create:
        save_config(cfg, path)
    return cfg


def save_config(cfg: Config, path: Path | None = None) -> Path:
    path = path or cfg.config_path or (cfg.data_dir / "config.toml")
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# MuseStat configuration (generated).",
        "# Add, remove, or reorder sources here. See docs/SOURCES.md.",
        "",
        "[general]",
        f'timezone = "{cfg.timezone}"',
        "",
    ]
    for source in cfg.resolved_sources():
        lines += [
            "[[sources]]",
            f"id = {_toml_str(source.id)}",
            f"type = {_toml_str(source.type)}",
            f"label = {_toml_str(source.label)}",
            f"color = {_toml_str(source.color)}",
            f"enabled = {'true' if source.enabled else 'false'}",
        ]
        if source.options:
            lines.append("[sources.options]")
            for key, value in source.options.items():
                lines.append(f"{key} = {_toml_value(value)}")
        lines.append("")
    lines += [
        "[server]",
        f"host = {_toml_str(cfg.server.host)}",
        f"port = {int(cfg.server.port)}",
        "",
        "[publish]",
        f"directory = {_toml_str(str(cfg.publish_dir))}",
        f"remote = {_toml_str(cfg.publish.remote)}",
        f"branch = {_toml_str(cfg.publish.branch)}",
        f"include_recent_days = {int(cfg.publish.include_recent_days)}",
        f"include_recent_plays = {int(cfg.publish.include_recent_plays)}",
        "",
        "[compare]",
        f"lastfm_api_key = {_toml_str(cfg.compare.lastfm_api_key)}",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    return _toml_str(str(value))


def _toml_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
