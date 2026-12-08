"""YouTube Data API v3 collector for regional trending videos and top comments."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from src.config import load_category_mappings, load_countries, resolve_unified_category
from src.db import get_connection

_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def parse_iso_duration_seconds(duration_iso: str | None) -> int:
    """Convert ISO-8601 duration (e.g. PT3M45S) into total seconds."""
    if not duration_iso:
        return 0
    match = _DURATION_RE.match(duration_iso.strip())
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def _parse_ts(ts_str: str | None) -> datetime | None:
    if not ts_str:
        return None
    return datetime.fromisoformat(ts_str.replace("Z", "+00:00")).replace(tzinfo=None)


def collect_youtube_trending(
    api_key: str,
    db_path: Path,
    country_codes: list[str] | None = None,
    max_videos_per_country: int = 25,
    max_comments_per_video: int = 30,
) -> dict[str, int]:
    """Fetch YouTube mostPopular videos and top comments across target countries."""
    if not api_key or api_key == "your_youtube_api_key_here":
        raise ValueError("Missing valid YOUTUBE_API_KEY in .env")

    youtube = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    all_countries = [c["country_code"] for c in load_countries()]
    targets = [c.upper() for c in (country_codes or all_countries)]
    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)

    videos_saved = 0
    comments_saved = 0
    skipped_countries: list[str] = []

    with get_connection(db_path) as con:
        for region_code in targets:
            items: list[dict[str, Any]] = []
            page_token: str | None = None
            while len(items) < max_videos_per_country:
                remaining = max_videos_per_country - len(items)
                try:
                    req_params: dict[str, Any] = {
                        "part": "snippet,contentDetails,statistics,status",
                        "chart": "mostPopular",
                        "regionCode": region_code,
                        "maxResults": min(max(remaining, 1), 50),
                    }
                    if page_token:
                        req_params["pageToken"] = page_token
                    resp = youtube.videos().list(**req_params).execute()
                except HttpError as exc:
                    # Some region codes occasionally fail or lack trending charts
                    if exc.resp.status in (400, 404):
                        if not items:
                            skipped_countries.append(region_code)
                        break
                    raise

                page_items = resp.get("items", [])
                if not page_items:
                    break
                items.extend(page_items)
                page_token = resp.get("nextPageToken")
                if not page_token:
                    break

            for rank_idx, item in enumerate(items[:max_videos_per_country], start=1):
                video_id = item["id"]
                snippet = item.get("snippet", {})
                stats = item.get("statistics", {})
                details = item.get("contentDetails", {})
                status = item.get("status", {})

                dur_iso = details.get("duration")
                dur_sec = parse_iso_duration_seconds(dur_iso)
                content_format = "short_video" if 0 < dur_sec <= 60 else "long_video"
                made_for_kids = bool(status.get("madeForKids", False))
                target_age = "Kids (<13)" if made_for_kids else "General (13+)"

                cat_id = snippet.get("categoryId")
                raw_cat, unified_cat = resolve_unified_category("youtube", cat_id, mappings)
                views = int(stats.get("viewCount", 0))
                likes = int(stats.get("likeCount", 0))
                comment_cnt = int(stats.get("commentCount", 0))
                pub_at = _parse_ts(snippet.get("publishedAt"))
                lang = snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or "unknown"

                con.execute(
                    """
                    INSERT INTO raw_youtube_videos (
                        snapshot_id, video_id, region_code, title, channel_title,
                        category_id, duration_iso, duration_seconds, default_language,
                        view_count, like_count, comment_count, made_for_kids,
                        published_at, collected_at, raw_json, trending_rank
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        snapshot_id,
                        video_id,
                        region_code,
                        snippet.get("title", ""),
                        snippet.get("channelTitle", ""),
                        cat_id,
                        dur_iso,
                        dur_sec,
                        lang,
                        views,
                        likes,
                        comment_cnt,
                        made_for_kids,
                        pub_at,
                        collected_at,
                        json.dumps(item),
                        rank_idx,
                    ],
                )

                content_pk = f"youtube:{region_code}:{video_id}"
                con.execute(
                    """
                    INSERT INTO fact_content (
                        content_pk, platform, platform_content_id, country_code,
                        title, creator_name, raw_category, unified_category,
                        content_format, target_age_group, language,
                        views, likes, comments_count, shares,
                        published_at, collected_at, is_demo, trending_rank
                    )
                    VALUES (?, 'youtube', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, FALSE, ?)
                    ON CONFLICT (content_pk) DO UPDATE SET
                        views = EXCLUDED.views,
                        likes = EXCLUDED.likes,
                        comments_count = EXCLUDED.comments_count,
                        collected_at = EXCLUDED.collected_at,
                        is_demo = FALSE,
                        trending_rank = EXCLUDED.trending_rank
                    """,
                    [
                        content_pk,
                        video_id,
                        region_code,
                        snippet.get("title", ""),
                        snippet.get("channelTitle", ""),
                        raw_cat,
                        unified_cat,
                        content_format,
                        target_age,
                        lang,
                        views,
                        likes,
                        comment_cnt,
                        pub_at,
                        collected_at,
                        rank_idx,
                    ],
                )
                videos_saved += 1

                if max_comments_per_video > 0 and comment_cnt > 0:
                    comments_saved += _fetch_video_comments(
                        youtube=youtube,
                        con=con,
                        video_id=video_id,
                        content_pk=content_pk,
                        region_code=region_code,
                        max_results=max_comments_per_video,
                        collected_at=collected_at,
                    )

    return {
        "countries_requested": len(targets),
        "countries_skipped": len(skipped_countries),
        "videos_saved": videos_saved,
        "comments_saved": comments_saved,
    }


def _fetch_video_comments(
    youtube: Any,
    con: Any,
    video_id: str,
    content_pk: str,
    region_code: str,
    max_results: int,
    collected_at: datetime,
) -> int:
    """Pull top relevance-ordered comments for a video; skip if comments are disabled."""
    try:
        resp = (
            youtube.commentThreads()
            .list(
                part="snippet",
                videoId=video_id,
                order="relevance",
                textFormat="plainText",
                maxResults=min(max_results, 100),
            )
            .execute()
        )
    except HttpError as exc:
        if exc.resp.status in (400, 403, 404, 500, 503):
            return 0
        raise

    inserted = 0
    for thread in resp.get("items", []):
        top = thread.get("snippet", {}).get("topLevelComment", {})
        c_id = top.get("id")
        c_snip = top.get("snippet", {})
        text = (c_snip.get("textDisplay") or "").strip()
        if not c_id or not text:
            continue

        c_likes = int(c_snip.get("likeCount", 0))
        replies = int(thread.get("snippet", {}).get("totalReplyCount", 0))
        pub_at = _parse_ts(c_snip.get("publishedAt"))

        con.execute(
            """
            INSERT INTO raw_comments (
                comment_id, platform, content_id, country_code, author_name,
                comment_text, like_count, reply_count, published_at, collected_at
            )
            VALUES (?, 'youtube', ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (comment_id) DO UPDATE SET
                like_count = EXCLUDED.like_count,
                reply_count = EXCLUDED.reply_count,
                collected_at = EXCLUDED.collected_at
            """,
            [
                c_id,
                video_id,
                region_code,
                c_snip.get("authorDisplayName", ""),
                text,
                c_likes,
                replies,
                pub_at,
                collected_at,
            ],
        )

        comment_pk = f"youtube:{region_code}:{c_id}"
        con.execute(
            """
            INSERT INTO fact_comments (
                comment_pk, content_pk, platform, country_code, comment_text,
                comment_likes, reply_count, published_at, is_demo
            )
            VALUES (?, ?, 'youtube', ?, ?, ?, ?, ?, FALSE)
            ON CONFLICT (comment_pk) DO UPDATE SET
                comment_likes = EXCLUDED.comment_likes,
                reply_count = EXCLUDED.reply_count
            """,
            [
                comment_pk,
                content_pk,
                region_code,
                text,
                c_likes,
                replies,
                pub_at,
            ],
        )
        inserted += 1

    return inserted
