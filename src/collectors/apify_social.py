"""Apify-backed collectors for public Facebook Pages and Instagram Reels/Posts + comments."""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from src.config import BASE_DIR, load_category_mappings, resolve_unified_category
from src.db import get_connection


def load_apify_sources(config_path: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    """Load curated public Facebook & Instagram sources with country and category metadata."""
    path = config_path or (BASE_DIR / "config" / "apify_sources.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_dt(val: Any) -> datetime | None:
    if not val:
        return None
    if isinstance(val, (int, float)):
        return datetime.fromtimestamp(float(val), tz=timezone.utc).replace(tzinfo=None)
    s = str(val).strip().replace("Z", "+00:00").replace("+0000", "+00:00")
    try:
        return datetime.fromisoformat(s).replace(tzinfo=None)
    except ValueError:
        return None


def _run_apify_actor(
    http: httpx.Client,
    actor_id: str,
    token: str,
    payload: dict[str, Any],
    max_wait_polls: int = 20,
) -> list[dict[str, Any]]:
    """Start an Apify Actor asynchronously, wait for completion, and download its dataset items."""
    headers = {"Authorization": f"Bearer {token}"}
    start_url = f"https://api.apify.com/v2/acts/{actor_id}/runs"
    start_resp = http.post(start_url, headers=headers, params={"waitForFinish": 60}, json=payload)
    start_resp.raise_for_status()
    run_data = start_resp.json().get("data", {})
    run_id = run_data.get("id")
    status = run_data.get("status")

    polls = 0
    while run_id and status in {"READY", "RUNNING"} and polls < max_wait_polls:
        polls += 1
        poll_resp = http.get(
            f"https://api.apify.com/v2/actor-runs/{run_id}",
            headers=headers,
            params={"waitForFinish": 60},
        )
        poll_resp.raise_for_status()
        status = poll_resp.json().get("data", {}).get("status")

    if not run_id:
        return []

    items_resp = http.get(
        f"https://api.apify.com/v2/actor-runs/{run_id}/dataset/items",
        headers=headers,
        params={"format": "json"},
    )
    items_resp.raise_for_status()
    data = items_resp.json()
    return data if isinstance(data, list) else []


def _match_source(item: dict[str, Any], sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Match an Apify result item back to its configured country/category source."""
    candidates = [
        str(item.get("inputUrl") or ""),
        str(item.get("facebookUrl") or ""),
        str(item.get("url") or ""),
        str(item.get("ownerUsername") or ""),
        str(item.get("pageName") or ""),
    ]
    joined = " ".join(candidates).lower()
    for src in sources:
        slug = src["url"].rstrip("/").split("/")[-1].lower()
        name = src.get("name", "").lower()
        if (slug and slug in joined) or (name and name in joined):
            return src
    return sources[0]


def _save_post_and_comments(
    con: Any,
    snapshot_id: str,
    platform: str,
    post_id: str,
    country_code: str,
    creator_name: str,
    title: str,
    raw_cat: str,
    unified_cat: str,
    content_format: str,
    language: str,
    views: int,
    likes: int,
    comments_count: int,
    shares: int,
    pub_dt: datetime | None,
    collected_at: datetime,
    rank_idx: int,
    inline_comments: list[dict[str, Any]],
    max_comments: int,
) -> int:
    con.execute(
        """
        INSERT INTO raw_social_posts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'apify')
        """,
        [
            snapshot_id,
            platform,
            post_id,
            country_code,
            creator_name,
            title,
            raw_cat,
            content_format,
            language,
            views,
            likes,
            comments_count,
            shares,
            pub_dt,
            collected_at,
        ],
    )

    content_pk = f"{platform}:{country_code}:{post_id}"
    con.execute(
        """
        INSERT INTO fact_content (
            content_pk, platform, platform_content_id, country_code,
            title, creator_name, raw_category, unified_category,
            content_format, language, views, likes, comments_count, shares,
            published_at, collected_at, is_demo, trending_rank
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, FALSE, ?)
        ON CONFLICT (content_pk) DO UPDATE SET
            views = EXCLUDED.views,
            likes = EXCLUDED.likes,
            comments_count = EXCLUDED.comments_count,
            shares = EXCLUDED.shares,
            collected_at = EXCLUDED.collected_at,
            is_demo = FALSE,
            trending_rank = EXCLUDED.trending_rank
        """,
        [
            content_pk,
            platform,
            post_id,
            country_code,
            title[:250] or f"{creator_name} Post",
            creator_name,
            raw_cat,
            unified_cat,
            content_format,
            language,
            views,
            likes,
            comments_count,
            shares,
            pub_dt,
            collected_at,
            rank_idx,
        ],
    )

    saved_comments = 0
    for idx, cm in enumerate(inline_comments[:max_comments]):
        text = str(cm.get("text") or cm.get("message") or "").strip()
        if not text:
            continue
        c_id = str(cm.get("id") or f"{post_id}_c_{idx}")
        c_likes = int(cm.get("likesCount") or cm.get("likes") or cm.get("like_count") or 0)
        c_author = str(cm.get("ownerUsername") or cm.get("authorName") or "")
        c_dt = _parse_dt(cm.get("timestamp") or cm.get("date"))

        con.execute(
            """
            INSERT INTO raw_comments (
                comment_id, platform, content_id, country_code, author_name,
                comment_text, like_count, reply_count, published_at, collected_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            ON CONFLICT (comment_id) DO UPDATE SET
                like_count = EXCLUDED.like_count,
                collected_at = EXCLUDED.collected_at
            """,
            [c_id, platform, post_id, country_code, c_author, text, c_likes, c_dt, collected_at],
        )

        comment_pk = f"{platform}:{country_code}:{c_id}"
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
            [comment_pk, content_pk, platform, country_code, text, c_likes, c_dt],
        )
        saved_comments += 1

    return saved_comments


def collect_apify_instagram(
    api_token: str,
    db_path: Path,
    sources: list[dict[str, Any]] | None = None,
    max_posts_per_account: int = 8,
    max_comments_per_post: int = 15,
    client: httpx.Client | None = None,
) -> dict[str, int]:
    """Collect public Instagram Reels/Posts and latestComments via Apify."""
    if not api_token:
        raise ValueError("Missing APIFY_API_TOKEN in .env")

    ig_sources = sources or load_apify_sources().get("instagram", [])
    if not ig_sources:
        return {"accounts_requested": 0, "posts_saved": 0, "comments_saved": 0}

    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)
    rank_counters: dict[str, int] = defaultdict(int)

    own_client = client is None
    http = client or httpx.Client(timeout=300.0)
    try:
        items = _run_apify_actor(
            http=http,
            actor_id="apify~instagram-scraper",
            token=api_token,
            payload={
                "resultsType": "posts",
                "directUrls": [s["url"] for s in ig_sources],
                "resultsLimit": max(1, max_posts_per_account),
            },
        )
    finally:
        if own_client:
            http.close()

    posts_saved = 0
    comments_saved = 0

    with get_connection(db_path) as con:
        for item in items:
            if item.get("error") or item.get("errorDescription"):
                continue
            raw_id = item.get("shortCode") or item.get("id")
            if not raw_id:
                continue

            src = _match_source(item, ig_sources)
            cc = str(src["country_code"]).upper()
            rank_counters[cc] += 1
            raw_cat, unified_cat = resolve_unified_category("instagram", src.get("raw_category"), mappings)

            post_id = str(raw_id)
            caption = str(item.get("caption") or "").strip()
            creator = str(item.get("ownerUsername") or src.get("name") or "")
            item_type = str(item.get("type") or "").lower()
            prod_type = str(item.get("productType") or "").lower()
            fmt = "short_video" if ("video" in item_type or prod_type == "clips") else "post"

            views = int(item.get("videoPlayCount") or item.get("videoViewCount") or item.get("playCount") or 0)
            likes = int(item.get("likesCount") or 0)
            comments_cnt = int(item.get("commentsCount") or 0)
            pub_dt = _parse_dt(item.get("timestamp"))
            inline_comments = item.get("latestComments") or []

            comments_saved += _save_post_and_comments(
                con=con,
                snapshot_id=snapshot_id,
                platform="instagram",
                post_id=post_id,
                country_code=cc,
                creator_name=creator,
                title=caption,
                raw_cat=raw_cat,
                unified_cat=unified_cat,
                content_format=fmt,
                language=str(src.get("language", "unknown")),
                views=views,
                likes=likes,
                comments_count=comments_cnt,
                shares=0,
                pub_dt=pub_dt,
                collected_at=collected_at,
                rank_idx=rank_counters[cc],
                inline_comments=inline_comments,
                max_comments=max_comments_per_post,
            )
            posts_saved += 1

    return {
        "accounts_requested": len(ig_sources),
        "posts_saved": posts_saved,
        "comments_saved": comments_saved,
    }


def collect_apify_facebook(
    api_token: str,
    db_path: Path,
    sources: list[dict[str, Any]] | None = None,
    max_posts_per_page: int = 8,
    max_comments_per_post: int = 15,
    fetch_comments_actor: bool = True,
    max_comment_posts: int = 20,
    client: httpx.Client | None = None,
) -> dict[str, int]:
    """Collect public Facebook Page posts/Reels (and optional comments) via Apify."""
    if not api_token:
        raise ValueError("Missing APIFY_API_TOKEN in .env")

    fb_sources = sources or load_apify_sources().get("facebook", [])
    if not fb_sources:
        return {"pages_requested": 0, "posts_saved": 0, "comments_saved": 0}

    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)
    rank_counters: dict[str, int] = defaultdict(int)

    own_client = client is None
    http = client or httpx.Client(timeout=300.0)
    try:
        items = _run_apify_actor(
            http=http,
            actor_id="apify~facebook-posts-scraper",
            token=api_token,
            payload={
                "startUrls": [{"url": s["url"]} for s in fb_sources],
                "resultsLimit": max(1, max_posts_per_page),
            },
        )

        # Fetch comments for top posts that have comments when inline comments aren't included
        extra_comments_by_url: dict[str, list[dict[str, Any]]] = defaultdict(list)
        if fetch_comments_actor and max_comments_per_post > 0:
            candidate_urls = [
                str(it.get("url"))
                for it in sorted(
                    items,
                    key=lambda x: int(x.get("comments") or x.get("commentsCount") or 0),
                    reverse=True,
                )
                if it.get("url") and not it.get("topComments") and int(it.get("comments") or it.get("commentsCount") or 0) > 0
            ][:max_comment_posts]

            if candidate_urls:
                try:
                    c_items = _run_apify_actor(
                        http=http,
                        actor_id="apify~facebook-comments-scraper",
                        token=api_token,
                        payload={
                            "startUrls": [{"url": u} for u in candidate_urls],
                            "resultsLimit": max_comments_per_post,
                        },
                    )
                    for c_it in c_items:
                        p_url = str(c_it.get("facebookUrl") or c_it.get("inputUrl") or "")
                        if p_url:
                            extra_comments_by_url[p_url].append(c_it)
                except httpx.HTTPError:
                    pass
    finally:
        if own_client:
            http.close()

    posts_saved = 0
    comments_saved = 0

    with get_connection(db_path) as con:
        for item in items:
            if item.get("error") or item.get("errorDescription"):
                continue
            post_url = str(item.get("url") or "")
            raw_id = item.get("postId") or item.get("id") or post_url
            caption = str(item.get("text") or item.get("message") or item.get("title") or "").strip()
            views = int(item.get("viewsCount") or item.get("videoViewCount") or item.get("views") or 0)
            likes = int(item.get("likes") or item.get("reactionsCount") or 0)
            comments_cnt = int(item.get("comments") or item.get("commentsCount") or 0)
            shares = int(item.get("shares") or item.get("sharesCount") or 0)
            if not raw_id or (views == 0 and likes == 0 and comments_cnt == 0 and shares == 0 and not caption):
                continue

            src = _match_source(item, fb_sources)
            cc = str(src["country_code"]).upper()
            rank_counters[cc] += 1
            raw_cat, unified_cat = resolve_unified_category("facebook", src.get("raw_category"), mappings)

            post_id = str(raw_id)
            creator = str(item.get("pageName") or src.get("name") or "")

            media_list = item.get("media") or []
            has_video = bool(item.get("isVideo")) or any(
                "video" in str(m.get("__typename", "")).lower() for m in media_list if isinstance(m, dict)
            )
            if "/reel/" in post_url.lower():
                fmt = "short_video"
            elif has_video:
                fmt = "long_video"
            else:
                fmt = "post"

            pub_dt = _parse_dt(item.get("time") or item.get("timestamp"))
            inline_comments = item.get("topComments") or extra_comments_by_url.get(post_url, [])

            comments_saved += _save_post_and_comments(
                con=con,
                snapshot_id=snapshot_id,
                platform="facebook",
                post_id=post_id,
                country_code=cc,
                creator_name=creator,
                title=caption,
                raw_cat=raw_cat,
                unified_cat=unified_cat,
                content_format=fmt,
                language=str(src.get("language", "unknown")),
                views=views,
                likes=likes,
                comments_count=comments_cnt,
                shares=shares,
                pub_dt=pub_dt,
                collected_at=collected_at,
                rank_idx=rank_counters[cc],
                inline_comments=inline_comments,
                max_comments=max_comments_per_post,
            )
            posts_saved += 1

    return {
        "pages_requested": len(fb_sources),
        "posts_saved": posts_saved,
        "comments_saved": comments_saved,
    }
