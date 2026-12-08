"""Instagram & Facebook ingestion templates (CSV/JSON imports + Meta Graph API client)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from src.config import load_category_mappings, resolve_unified_category
from src.db import get_connection


def import_social_csv(
    csv_path: Path,
    platform: str,
    db_path: Path,
    comments_csv_path: Path | None = None,
) -> dict[str, int]:
    """Import Instagram or Facebook posts (and optional comments) from a CSV export.

    Expected post columns:
        post_id, country_code, creator_handle, title_or_caption, raw_category,
        content_format, language, views, likes, comments_count, shares, published_at
    """
    platform_norm = platform.strip().lower()
    if platform_norm not in {"instagram", "facebook"}:
        raise ValueError("platform must be 'instagram' or 'facebook'")

    df = pd.read_csv(csv_path)
    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)

    posts_saved = 0
    comments_saved = 0

    with get_connection(db_path) as con:
        for _, row in df.iterrows():
            post_id = str(row["post_id"])
            country_code = str(row["country_code"]).upper()
            raw_cat, unified_cat = resolve_unified_category(
                platform_norm, str(row.get("raw_category", "")), mappings
            )
            content_format = str(row.get("content_format", "short_video") or "short_video")
            views = int(row.get("views", 0) or 0)
            likes = int(row.get("likes", 0) or 0)
            comments_count = int(row.get("comments_count", 0) or 0)
            shares = int(row.get("shares", 0) or 0)
            pub_at = pd.to_datetime(row.get("published_at"), errors="coerce")
            pub_dt = pub_at.to_pydatetime().replace(tzinfo=None) if pd.notna(pub_at) else None

            con.execute(
                """
                INSERT INTO raw_social_posts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'csv_import')
                """,
                [
                    snapshot_id,
                    platform_norm,
                    post_id,
                    country_code,
                    str(row.get("creator_handle", "")),
                    str(row.get("title_or_caption", "")),
                    raw_cat,
                    content_format,
                    str(row.get("language", "unknown")),
                    views,
                    likes,
                    comments_count,
                    shares,
                    pub_dt,
                    collected_at,
                ],
            )

            content_pk = f"{platform_norm}:{country_code}:{post_id}"
            con.execute(
                """
                INSERT INTO fact_content (
                    content_pk, platform, platform_content_id, country_code,
                    title, creator_name, raw_category, unified_category,
                    content_format, language, views, likes, comments_count, shares,
                    published_at, collected_at, is_demo
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, FALSE)
                ON CONFLICT (content_pk) DO UPDATE SET
                    views = EXCLUDED.views,
                    likes = EXCLUDED.likes,
                    comments_count = EXCLUDED.comments_count,
                    shares = EXCLUDED.shares,
                    collected_at = EXCLUDED.collected_at,
                    is_demo = FALSE
                """,
                [
                    content_pk,
                    platform_norm,
                    post_id,
                    country_code,
                    str(row.get("title_or_caption", "")),
                    str(row.get("creator_handle", "")),
                    raw_cat,
                    unified_cat,
                    content_format,
                    str(row.get("language", "unknown")),
                    views,
                    likes,
                    comments_count,
                    shares,
                    pub_dt,
                    collected_at,
                ],
            )
            posts_saved += 1

        if comments_csv_path and comments_csv_path.exists():
            cdf = pd.read_csv(comments_csv_path)
            for _, crow in cdf.iterrows():
                c_id = str(crow["comment_id"])
                post_id = str(crow["post_id"])
                country_code = str(crow["country_code"]).upper()
                text = str(crow["comment_text"]).strip()
                if not text:
                    continue
                c_likes = int(crow.get("comment_likes", 0) or 0)
                pub_at = pd.to_datetime(crow.get("published_at"), errors="coerce")
                pub_dt = pub_at.to_pydatetime().replace(tzinfo=None) if pd.notna(pub_at) else None

                content_pk = f"{platform_norm}:{country_code}:{post_id}"
                comment_pk = f"{platform_norm}:{country_code}:{c_id}"
                con.execute(
                    """
                    INSERT INTO fact_comments (
                        comment_pk, content_pk, platform, country_code, comment_text,
                        comment_likes, reply_count, published_at, is_demo
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?, FALSE)
                    ON CONFLICT (comment_pk) DO UPDATE SET
                        comment_likes = EXCLUDED.comment_likes
                    """,
                    [comment_pk, content_pk, platform_norm, country_code, text, c_likes, pub_dt],
                )
                comments_saved += 1

    return {"posts_saved": posts_saved, "comments_saved": comments_saved}


def fetch_instagram_business_media(
    ig_user_id: str,
    access_token: str,
    country_code: str,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Template helper for Meta Graph API (Business Discovery / owned IG accounts).

    Requires a valid META_ACCESS_TOKEN with instagram_basic permissions.
    """
    if not access_token:
        raise ValueError("META_ACCESS_TOKEN is required for Meta Graph API calls")

    url = f"https://graph.facebook.com/v21.0/{ig_user_id}/media"
    params = {
        "fields": "id,caption,media_type,media_product_type,timestamp,like_count,comments_count",
        "limit": limit,
        "access_token": access_token,
    }
    with httpx.Client(timeout=20.0) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        items = resp.json().get("data", [])

    for item in items:
        item["country_code"] = country_code.upper()
    return items


def _first_present(row: dict[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for key in keys:
        if key in row and pd.notna(row[key]) and str(row[key]).strip() != "":
            return row[key]
    return default


def import_social_dataset(
    file_path: Path,
    platform: str,
    db_path: Path,
    default_country_code: str = "US",
    default_category: str = "entertainment",
) -> dict[str, Any]:
    """Import bulk real FB/IG datasets from CSV, JSON, JSONL, or Parquet (Bright Data / CrowdTangle / Apify)."""
    platform_norm = platform.strip().lower()
    if platform_norm not in {"instagram", "facebook"}:
        raise ValueError("platform must be 'instagram' or 'facebook'")

    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(file_path)
    elif suffix in {".json", ".jsonl"}:
        df = pd.read_json(file_path, lines=(suffix == ".jsonl"))
    elif suffix == ".parquet":
        df = pd.read_parquet(file_path)
    else:
        raise ValueError(f"Unsupported bulk dataset format: {suffix}")

    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)
    posts_saved = 0
    rows_skipped = 0

    with get_connection(db_path) as con:
        for raw_row in df.to_dict(orient="records"):
            post_id = _first_present(raw_row, ("post_id", "id", "shortCode", "shortcode", "url", "post_url"))
            if not post_id:
                rows_skipped += 1
                continue

            views = int(float(_first_present(raw_row, ("views", "video_views", "videoViewCount", "videoPlayCount", "play_count"), 0) or 0))
            likes = int(float(_first_present(raw_row, ("likes", "likesCount", "like_count", "reactions", "total_interactions"), 0) or 0))
            comments_count = int(float(_first_present(raw_row, ("comments_count", "commentsCount", "comments", "comment_count"), 0) or 0))
            shares = int(float(_first_present(raw_row, ("shares", "sharesCount", "share_count"), 0) or 0))
            if views == 0 and likes == 0 and comments_count == 0 and shares == 0:
                rows_skipped += 1
                continue

            cc = str(_first_present(raw_row, ("country_code", "country"), default_country_code)).upper()[:2]
            creator = str(_first_present(raw_row, ("creator_handle", "creator_name", "ownerUsername", "page_name", "user_name", "user_posted"), "Unknown"))
            caption = str(_first_present(raw_row, ("title_or_caption", "title", "caption", "description", "message", "text"), ""))
            raw_cat_val = str(_first_present(raw_row, ("raw_category", "unified_category", "category", "page_category"), default_category))
            raw_cat, unified_cat = resolve_unified_category(platform_norm, raw_cat_val, mappings)

            fmt_raw = str(_first_present(raw_row, ("content_format", "media_type", "type", "productType"), "post")).lower()
            if any(tok in fmt_raw for tok in ("reel", "clips", "short")):
                content_format = "short_video"
            elif "video" in fmt_raw:
                content_format = "long_video"
            else:
                content_format = "post"

            lang = str(_first_present(raw_row, ("language", "lang"), "unknown"))
            pub_raw = _first_present(raw_row, ("published_at", "created_at", "timestamp", "date_posted", "date"))
            pub_at = pd.to_datetime(pub_raw, errors="coerce", utc=True)
            pub_dt = pub_at.to_pydatetime().replace(tzinfo=None) if pd.notna(pub_at) else None
            if pub_dt is None:
                rows_skipped += 1
                continue

            post_id_str = str(post_id)[:180]
            content_pk = f"{platform_norm}:{cc}:{post_id_str}"
            con.execute(
                """
                INSERT INTO fact_content (
                    content_pk, platform, platform_content_id, country_code,
                    title, creator_name, raw_category, unified_category,
                    content_format, language, views, likes, comments_count, shares,
                    published_at, collected_at, is_demo
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, FALSE)
                ON CONFLICT (content_pk) DO UPDATE SET
                    views = GREATEST(fact_content.views, EXCLUDED.views),
                    likes = GREATEST(fact_content.likes, EXCLUDED.likes),
                    comments_count = GREATEST(fact_content.comments_count, EXCLUDED.comments_count),
                    shares = GREATEST(fact_content.shares, EXCLUDED.shares),
                    collected_at = EXCLUDED.collected_at,
                    is_demo = FALSE
                """,
                [
                    content_pk,
                    platform_norm,
                    post_id_str,
                    cc,
                    caption[:500],
                    creator[:120],
                    raw_cat,
                    unified_cat,
                    content_format,
                    lang,
                    views,
                    likes,
                    comments_count,
                    shares,
                    pub_dt,
                    collected_at,
                ],
            )
            posts_saved += 1

    return {"posts_saved": posts_saved, "rows_skipped": rows_skipped, "snapshot_id": snapshot_id}
