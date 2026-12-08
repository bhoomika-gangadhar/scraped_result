"""Configuration loader for API keys, paths, countries, and category mappings."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables and defaults."""

    youtube_api_key: str = os.getenv("YOUTUBE_API_KEY", "").strip()
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "").strip()
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5").strip() or "claude-haiku-5-5"
    apify_api_token: str = os.getenv("APIFY_API_TOKEN", "").strip()
    meta_access_token: str = os.getenv("META_ACCESS_TOKEN", "").strip()
    duckdb_path: Path = BASE_DIR / os.getenv("DUCKDB_PATH", "data/content_analytics.duckdb")
    max_videos_per_country: int = int(os.getenv("MAX_VIDEOS_PER_COUNTRY", "25"))
    max_comments_per_video: int = int(os.getenv("MAX_COMMENTS_PER_VIDEO", "30"))
    anthropic_batch_size: int = int(os.getenv("ANTHROPIC_BATCH_SIZE", "35"))


def load_countries(config_path: Path | None = None) -> list[dict[str, Any]]:
    """Return the configured list of prominent countries and continent metadata."""
    path = config_path or (BASE_DIR / "config" / "countries.json")
    return json.loads(path.read_text(encoding="utf-8"))


def load_category_mappings(config_path: Path | None = None) -> dict[str, Any]:
    """Return YouTube category IDs and social alias mappings to unified categories."""
    path = config_path or (BASE_DIR / "config" / "categories.json")
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_unified_category(
    platform: str,
    raw_category: str | None,
    mappings: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Map a platform-specific category ID or label into (raw_name, unified_category)."""
    cfg = mappings or load_category_mappings()
    if platform == "youtube" and raw_category:
        yt_entry = cfg.get("youtube_category_map", {}).get(str(raw_category))
        if yt_entry:
            return yt_entry["raw_name"], yt_entry["unified_category"]

    cleaned = (raw_category or "").strip()
    lowered = cleaned.lower()
    for alias, unified in cfg.get("social_category_aliases", {}).items():
        if alias in lowered:
            return cleaned or alias.title(), unified

    return cleaned or "Uncategorized", "Other"
