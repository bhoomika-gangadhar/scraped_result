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


SCITECH_TOPICS: dict[str, str] = {
    "AI & Machine Learning": "artificial intelligence OR ChatGPT OR AI tools OR machine learning",
    "Smartphones & Gadgets": "smartphone review OR iPhone OR Samsung Galaxy OR tech unboxing",
    "Space & Astronomy": "ISRO OR NASA OR SpaceX OR space documentary OR black hole",
    "EVs & Future Mobility": "electric car OR Tesla OR EV battery OR electric scooter",
    "Coding & Software": "programming tutorial OR python coding OR web development OR software engineer",
    "Robotics & Hardware": "humanoid robot OR semiconductor OR GPU OR quantum computing",
    "Science Explainers": "science experiment OR physics explained OR engineering marvel",
}


def _upsert_youtube_item(
    con: Any,
    item: dict[str, Any],
    region_code: str,
    snapshot_id: str,
    collected_at: datetime,
    mappings: dict[str, Any],
    trending_rank: int | None = None,
    topic_label: str | None = None,
    force_category: str | None = None,
) -> tuple[str, int]:
    """Insert/upsert one YouTube video into raw_youtube_videos and fact_content."""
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
    if force_category:
        unified_cat = force_category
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
            trending_rank,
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
            published_at, collected_at, is_demo, trending_rank, topic_label
        )
        VALUES (?, 'youtube', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, FALSE, ?, ?)
        ON CONFLICT (content_pk) DO UPDATE SET
            views = GREATEST(fact_content.views, EXCLUDED.views),
            likes = GREATEST(fact_content.likes, EXCLUDED.likes),
            comments_count = GREATEST(fact_content.comments_count, EXCLUDED.comments_count),
            collected_at = EXCLUDED.collected_at,
            is_demo = FALSE,
            trending_rank = COALESCE(EXCLUDED.trending_rank, fact_content.trending_rank),
            topic_label = COALESCE(EXCLUDED.topic_label, fact_content.topic_label),
            target_age_group = CASE
                WHEN fact_content.target_age_group IN ('All Ages', 'General (13+)')
                THEN EXCLUDED.target_age_group
                ELSE fact_content.target_age_group
            END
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
            trending_rank,
            topic_label,
        ],
    )
    return content_pk, comment_cnt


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
                content_pk, comment_cnt = _upsert_youtube_item(
                    con=con,
                    item=item,
                    region_code=region_code,
                    snapshot_id=snapshot_id,
                    collected_at=collected_at,
                    mappings=mappings,
                    trending_rank=rank_idx,
                )
                videos_saved += 1

                if max_comments_per_video > 0 and comment_cnt > 0:
                    comments_saved += _fetch_video_comments(
                        youtube=youtube,
                        con=con,
                        video_id=item["id"],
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


def _search_and_fetch_videos(
    youtube: Any,
    region_code: str,
    max_results: int = 50,
    published_after: str | None = None,
    published_before: str | None = None,
    query: str | None = None,
    video_category_id: str | None = None,
) -> list[dict[str, Any]]:
    """Run paginated YouTube search.list ordered by viewCount and hydrate full stats via videos.list."""
    video_ids: list[str] = []
    seen_ids: set[str] = set()
    page_token: str | None = None

    while len(video_ids) < max_results:
        batch_size = min(max(max_results - len(video_ids), 1), 50)
        search_kwargs: dict[str, Any] = {
            "part": "id",
            "type": "video",
            "regionCode": region_code,
            "order": "viewCount",
            "maxResults": batch_size,
        }
        if published_after:
            search_kwargs["publishedAfter"] = published_after
        if published_before:
            search_kwargs["publishedBefore"] = published_before
        if query:
            search_kwargs["q"] = query
        if video_category_id:
            search_kwargs["videoCategoryId"] = video_category_id
        if page_token:
            search_kwargs["pageToken"] = page_token

        s_resp = youtube.search().list(**search_kwargs).execute()
        for it in s_resp.get("items", []):
            vid = it.get("id", {}).get("videoId")
            if vid and vid not in seen_ids:
                seen_ids.add(vid)
                video_ids.append(vid)
        page_token = s_resp.get("nextPageToken")
        if not page_token:
            break

    if not video_ids:
        return []

    hydrated: list[dict[str, Any]] = []
    for start in range(0, len(video_ids), 50):
        chunk = video_ids[start : start + 50]
        v_resp = (
            youtube.videos()
            .list(part="snippet,contentDetails,statistics,status", id=",".join(chunk))
            .execute()
        )
        hydrated.extend(v_resp.get("items", []))
    return hydrated


def collect_youtube_history(
    api_key: str,
    db_path: Path,
    years: list[int] | None = None,
    country_codes: list[str] | None = None,
    max_videos_per_year: int = 50,
) -> dict[str, int]:
    """Collect multi-year historical most-viewed YouTube videos (viewership only, no comments)."""
    if not api_key or api_key == "your_youtube_api_key_here":
        raise ValueError("Missing valid YOUTUBE_API_KEY in .env")

    youtube = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    target_years = years or [2020, 2021, 2022, 2023, 2024, 2025, 2026]
    targets = [c.upper() for c in (country_codes or ["IN", "US", "GB", "BR", "JP", "NG", "AU"])]
    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)

    videos_saved = 0
    queries_run = 0

    with get_connection(db_path) as con:
        for cc in targets:
            for yr in target_years:
                queries_run += 1
                try:
                    items = _search_and_fetch_videos(
                        youtube=youtube,
                        region_code=cc,
                        max_results=max_videos_per_year,
                        published_after=f"{yr}-01-01T00:00:00Z",
                        published_before=f"{yr}-12-31T23:59:59Z",
                    )
                except HttpError as exc:
                    if exc.resp.status in (400, 404):
                        continue
                    raise

                for item in items:
                    _upsert_youtube_item(
                        con=con,
                        item=item,
                        region_code=cc,
                        snapshot_id=snapshot_id,
                        collected_at=collected_at,
                        mappings=mappings,
                        trending_rank=None,
                    )
                    videos_saved += 1

    return {"queries_run": queries_run, "videos_saved": videos_saved}


def collect_scitech_topics(
    api_key: str,
    db_path: Path,
    country_codes: list[str] | None = None,
    max_videos_per_topic: int = 35,
    published_after: str = "2021-01-01T00:00:00Z",
) -> dict[str, int]:
    """Collect most-watched YouTube videos across specific Science & Tech topics (no comments)."""
    if not api_key or api_key == "your_youtube_api_key_here":
        raise ValueError("Missing valid YOUTUBE_API_KEY in .env")

    youtube = build("youtube", "v3", developerKey=api_key, cache_discovery=False)
    targets = [c.upper() for c in (country_codes or ["IN", "US"])]
    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)

    videos_saved = 0
    queries_run = 0

    with get_connection(db_path) as con:
        for cc in targets:
            for topic_name, q in SCITECH_TOPICS.items():
                queries_run += 1
                try:
                    items = _search_and_fetch_videos(
                        youtube=youtube,
                        region_code=cc,
                        max_results=max_videos_per_topic,
                        published_after=published_after,
                        query=q,
                        video_category_id="28",
                    )
                except HttpError as exc:
                    if exc.resp.status in (400, 404):
                        continue
                    raise

                for item in items:
                    _upsert_youtube_item(
                        con=con,
                        item=item,
                        region_code=cc,
                        snapshot_id=snapshot_id,
                        collected_at=collected_at,
                        mappings=mappings,
                        trending_rank=None,
                        topic_label=topic_name,
                        force_category="Science & Tech",
                    )
                    videos_saved += 1

    return {"queries_run": queries_run, "videos_saved": videos_saved}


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
