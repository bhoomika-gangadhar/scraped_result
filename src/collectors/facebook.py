"""Facebook Graph API v21.0 collector for Page posts, videos/reels, and comments."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from src.config import BASE_DIR, load_category_mappings, resolve_unified_category
from src.db import get_connection


def load_facebook_pages(config_path: Path | None = None) -> list[dict[str, Any]]:
    """Load configured Facebook Pages with country and category metadata."""
    path = config_path or (BASE_DIR / "config" / "facebook_pages.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_fb_time(ts_str: str | None) -> datetime | None:
    if not ts_str:
        return None
    # Facebook timestamps look like "2026-12-01T19:00:00+0000"
    normalized = ts_str.replace("+0000", "+00:00").replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized).replace(tzinfo=None)
    except ValueError:
        return None


def _detect_fb_format(post: dict[str, Any]) -> str:
    attachments = post.get("attachments", {}).get("data", [])
    for att in attachments:
        media_type = str(att.get("media_type") or att.get("type") or "").lower()
        if "reel" in media_type or "video" in media_type:
            return "short_video" if "reel" in str(post.get("permalink_url", "")).lower() else "long_video"
    return "post"


def _resolve_page_tokens(client: httpx.Client, user_or_page_token: str) -> dict[str, str]:
    """Resolve Page Access Tokens from /me/accounts when a User Access Token is provided."""
    try:
        resp = client.get(
            "https://graph.facebook.com/v21.0/me/accounts",
            params={"fields": "id,access_token", "access_token": user_or_page_token},
        )
        if resp.status_code != 200:
            return {}
        return {
            str(item["id"]): str(item["access_token"])
            for item in resp.json().get("data", [])
            if item.get("id") and item.get("access_token")
        }
    except httpx.HTTPError:
        return {}


def collect_facebook_pages(
    access_token: str,
    db_path: Path,
    pages: list[dict[str, Any]] | None = None,
    max_posts_per_page: int = 20,
    max_comments_per_post: int = 25,
    client: httpx.Client | None = None,
) -> dict[str, int]:
    """Fetch Facebook Page posts and comments via Meta Graph API into DuckDB."""
    if not access_token:
        raise ValueError("Missing META_ACCESS_TOKEN in .env")

    page_configs = [
        p for p in (pages or load_facebook_pages()) if not str(p.get("page_id", "")).startswith("REPLACE_")
    ]
    if not page_configs:
        raise ValueError(
            "No valid page_id entries configured in config/facebook_pages.json"
        )

    mappings = load_category_mappings()
    snapshot_id = str(uuid.uuid4())
    collected_at = datetime.now(timezone.utc).replace(tzinfo=None)

    posts_saved = 0
    comments_saved = 0
    pages_skipped = 0

    own_client = client is None
    http = client or httpx.Client(timeout=20.0)
    try:
        page_tokens = _resolve_page_tokens(http, access_token)

        with get_connection(db_path) as con:
            for page in page_configs:
                page_id = str(page["page_id"])
                token = str(page.get("access_token") or page_tokens.get(page_id) or access_token)
                country_code = str(page.get("country_code", "IN")).upper()
                page_name = str(page.get("page_name") or page_id)
                raw_cat, unified_cat = resolve_unified_category(
                    "facebook", str(page.get("raw_category", "")), mappings
                )
                lang = str(page.get("language", "unknown"))

                post_resp = http.get(
                    f"https://graph.facebook.com/v21.0/{page_id}/posts",
                    params={
                        "fields": (
                            "id,message,story,created_time,permalink_url,shares,"
                            "reactions.summary(total_count),comments.summary(total_count),"
                            "attachments{media_type,type}"
                        ),
                        "limit": min(max(max_posts_per_page, 1), 100),
                        "access_token": token,
                    },
                )
                if post_resp.status_code in (400, 403, 404):
                    pages_skipped += 1
                    continue
                post_resp.raise_for_status()

                items = post_resp.json().get("data", [])
                for rank_idx, post in enumerate(items, start=1):
                    post_id = str(post["id"])
                    caption = (post.get("message") or post.get("story") or "").strip()
                    pub_dt = _parse_fb_time(post.get("created_time"))
                    fmt = _detect_fb_format(post)

                    likes = int(post.get("reactions", {}).get("summary", {}).get("total_count", 0))
                    comments_count = int(post.get("comments", {}).get("summary", {}).get("total_count", 0))
                    shares = int(post.get("shares", {}).get("count", 0))
                    views = int(post.get("views", 0) or 0)

                    con.execute(
                        """
                        INSERT INTO raw_social_posts VALUES (?, 'facebook', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'graph_api')
                        """,
                        [
                            snapshot_id,
                            post_id,
                            country_code,
                            page_name,
                            caption,
                            raw_cat,
                            fmt,
                            lang,
                            views,
                            likes,
                            comments_count,
                            shares,
                            pub_dt,
                            collected_at,
                        ],
                    )

                    content_pk = f"facebook:{country_code}:{post_id}"
                    con.execute(
                        """
                        INSERT INTO fact_content (
                            content_pk, platform, platform_content_id, country_code,
                            title, creator_name, raw_category, unified_category,
                            content_format, language, views, likes, comments_count, shares,
                            published_at, collected_at, is_demo, trending_rank
                        )
                        VALUES (?, 'facebook', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, FALSE, ?)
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
                            post_id,
                            country_code,
                            caption[:250] or f"{page_name} Post",
                            page_name,
                            raw_cat,
                            unified_cat,
                            fmt,
                            lang,
                            views,
                            likes,
                            comments_count,
                            shares,
                            pub_dt,
                            collected_at,
                            rank_idx,
                        ],
                    )
                    posts_saved += 1

                    if max_comments_per_post > 0 and comments_count > 0:
                        comments_saved += _fetch_post_comments(
                            http=http,
                            con=con,
                            post_id=post_id,
                            content_pk=content_pk,
                            country_code=country_code,
                            token=token,
                            limit=max_comments_per_post,
                            collected_at=collected_at,
                        )
    finally:
        if own_client:
            http.close()

    return {
        "pages_requested": len(page_configs),
        "pages_skipped": pages_skipped,
        "posts_saved": posts_saved,
        "comments_saved": comments_saved,
    }


def _fetch_post_comments(
    http: httpx.Client,
    con: Any,
    post_id: str,
    content_pk: str,
    country_code: str,
    token: str,
    limit: int,
    collected_at: datetime,
) -> int:
    resp = http.get(
        f"https://graph.facebook.com/v21.0/{post_id}/comments",
        params={
            "fields": "id,message,created_time,like_count,comment_count",
            "order": "ranked",
            "limit": min(limit, 100),
            "access_token": token,
        },
    )
    if resp.status_code in (400, 403, 404):
        return 0
    resp.raise_for_status()

    inserted = 0
    for c in resp.json().get("data", []):
        c_id = str(c.get("id", ""))
        text = str(c.get("message") or "").strip()
        if not c_id or not text:
            continue

        c_likes = int(c.get("like_count", 0) or 0)
        replies = int(c.get("comment_count", 0) or 0)
        pub_dt = _parse_fb_time(c.get("created_time"))

        con.execute(
            """
            INSERT INTO raw_comments (
                comment_id, platform, content_id, country_code, author_name,
                comment_text, like_count, reply_count, published_at, collected_at
            )
            VALUES (?, 'facebook', ?, ?, '', ?, ?, ?, ?, ?)
            ON CONFLICT (comment_id) DO UPDATE SET
                like_count = EXCLUDED.like_count,
                reply_count = EXCLUDED.reply_count,
                collected_at = EXCLUDED.collected_at
            """,
            [c_id, post_id, country_code, text, c_likes, replies, pub_dt, collected_at],
        )

        comment_pk = f"facebook:{country_code}:{c_id}"
        con.execute(
            """
            INSERT INTO fact_comments (
                comment_pk, content_pk, platform, country_code, comment_text,
                comment_likes, reply_count, published_at, is_demo
            )
            VALUES (?, ?, 'facebook', ?, ?, ?, ?, ?, FALSE)
            ON CONFLICT (comment_pk) DO UPDATE SET
                comment_likes = EXCLUDED.comment_likes,
                reply_count = EXCLUDED.reply_count
            """,
            [comment_pk, content_pk, country_code, text, c_likes, replies, pub_dt],
        )
        inserted += 1

    return inserted
