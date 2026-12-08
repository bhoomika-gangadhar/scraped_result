"""Batched content target age-group classifier powered by Anthropic Claude Haiku."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import anthropic

from src.db import get_connection

_JSON_ARRAY_RE = re.compile(r"\[[\s\S]*\]")

AGE_BUCKETS = (
    "Kids (<13)",
    "Teens & Gen Z (13-24)",
    "Young Adults (25-34)",
    "Adults (35-44)",
    "Broad / All Ages",
)

CONTENT_AGE_PROMPT = (
    "You classify social media videos/posts by their PRIMARY target audience age group based on "
    "title, creator, category, format, and country. Output ONLY a JSON array of objects with exact keys: "
    '"id" (int) and "age_group" (one of: "Kids (<13)", "Teens & Gen Z (13-24)", '
    '"Young Adults (25-34)", "Adults (35-44)", "Broad / All Ages"). '
    "Use Kids (<13) for cartoons/rhymes/toys; Teens & Gen Z (13-24) for gaming, anime, youth vlogs, "
    "pop/rap shorts, meme comedy; Young Adults (25-34) for careers, tech reviews, fitness, lifestyle, "
    "trending music/film; Adults (35-44) for politics, finance, hard news, documentaries; "
    "Broad / All Ages for major cricket/football highlights, blockbuster trailers, mainstream hits. "
    "No markdown, no commentary."
)


def _parse_age_json(raw_text: str) -> list[dict[str, Any]]:
    cleaned = raw_text.strip()
    match = _JSON_ARRAY_RE.search(cleaned)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            pass

    recovered: list[dict[str, Any]] = []
    for obj_match in re.finditer(r"\{[^{}]*\}", cleaned):
        try:
            obj = json.loads(obj_match.group(0))
            if isinstance(obj, dict) and "id" in obj:
                recovered.append(obj)
        except json.JSONDecodeError:
            continue
    return recovered


def classify_content_age_groups(
    db_path: Path,
    anthropic_api_key: str,
    model: str = "claude-haiku-5-5",
    batch_size: int = 40,
    max_items: int = 1500,
    only_unclassified: bool = True,
    client: Any | None = None,
) -> dict[str, Any]:
    """Classify target_age_group for content rows in fact_content using Claude Haiku."""
    where_clause = (
        "WHERE target_age_group IN ('All Ages', 'General (13+)')" if only_unclassified else ""
    )
    with get_connection(db_path) as con:
        rows = con.execute(
            f"""
            SELECT content_pk, platform, country_code, unified_category, content_format, creator_name, title
            FROM fact_content
            {where_clause}
            ORDER BY views DESC
            LIMIT ?
            """,
            [max_items],
        ).fetchall()

    if not rows:
        return {
            "total_items": 0,
            "classified": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
        }

    if client is None:
        if not anthropic_api_key or anthropic_api_key == "your_anthropic_api_key_here":
            raise ValueError("Missing valid ANTHROPIC_API_KEY in .env")
        client = anthropic.Anthropic(api_key=anthropic_api_key)

    total_in = 0
    total_out = 0
    updates: list[tuple[str, str]] = []

    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        lines = [
            f"{idx}: [{plat}|{cc}|{cat}|{fmt}] {creator} - {str(title)[:120]}"
            for idx, (_, plat, cc, cat, fmt, creator, title) in enumerate(batch)
        ]
        user_prompt = "Classify target age group:\n" + "\n".join(lines)

        req_kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": 4096,
            "system": [
                {
                    "type": "text",
                    "text": CONTENT_AGE_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": user_prompt}],
        }
        if "haiku-5" in model:
            req_kwargs["thinking"] = {"type": "disabled"}

        message = client.messages.create(**req_kwargs)
        usage = getattr(message, "usage", None)
        if usage:
            total_in += getattr(usage, "input_tokens", 0) or 0
            total_out += getattr(usage, "output_tokens", 0) or 0

        raw_reply = "".join(
            block.text for block in message.content if getattr(block, "type", None) == "text"
        )
        by_id: dict[int, str] = {}
        for item in _parse_age_json(raw_reply):
            if "id" in item and "age_group" in item:
                try:
                    ag = str(item["age_group"])
                    if ag in AGE_BUCKETS:
                        by_id[int(item["id"])] = ag
                except (TypeError, ValueError):
                    continue

        for idx, (content_pk, *_) in enumerate(batch):
            if idx in by_id:
                updates.append((by_id[idx], content_pk))

    if updates:
        with get_connection(db_path) as con:
            con.executemany(
                "UPDATE fact_content SET target_age_group = ? WHERE content_pk = ?",
                updates,
            )

    est_cost = (total_in * 0.10 + total_out * 0.50) / 1_000_000.0
    return {
        "total_items": len(rows),
        "classified": len(updates),
        "input_tokens": total_in,
        "output_tokens": total_out,
        "estimated_cost_usd": round(est_cost, 6),
    }


SCITECH_TOPIC_LABELS = (
    "AI & Machine Learning",
    "Smartphones & Gadgets",
    "Space & Astronomy",
    "EVs & Future Mobility",
    "Coding & Software",
    "Robotics & Hardware",
    "Gaming & Consumer Tech",
    "Science Explainers",
    "Other Tech",
)

SCITECH_TOPIC_PROMPT = (
    "You tag Science & Tech videos/posts into their primary sub-topic. "
    "Output ONLY a JSON array of objects with exact keys: "
    '"id" (int) and "topic" (one of: "AI & Machine Learning", "Smartphones & Gadgets", '
    '"Space & Astronomy", "EVs & Future Mobility", "Coding & Software", "Robotics & Hardware", '
    '"Gaming & Consumer Tech", "Science Explainers", "Other Tech"). No markdown, no commentary.'
)


def classify_scitech_topics(
    db_path: Path,
    anthropic_api_key: str,
    model: str = "claude-haiku-5-5",
    batch_size: int = 40,
    max_items: int = 1000,
    client: Any | None = None,
) -> dict[str, Any]:
    """Tag untagged Science & Tech content items with granular sub-topics using Claude Haiku."""
    with get_connection(db_path) as con:
        rows = con.execute(
            """
            SELECT content_pk, platform, country_code, creator_name, title
            FROM fact_content
            WHERE unified_category = 'Science & Tech'
              AND (topic_label IS NULL OR topic_label = '')
            ORDER BY views DESC
            LIMIT ?
            """,
            [max_items],
        ).fetchall()

    if not rows:
        return {
            "total_items": 0,
            "classified": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
        }

    if client is None:
        if not anthropic_api_key or anthropic_api_key == "your_anthropic_api_key_here":
            raise ValueError("Missing valid ANTHROPIC_API_KEY in .env")
        client = anthropic.Anthropic(api_key=anthropic_api_key)

    total_in = 0
    total_out = 0
    updates: list[tuple[str, str]] = []

    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        lines = [
            f"{idx}: [{plat}|{cc}] {creator} - {str(title)[:150]}"
            for idx, (_, plat, cc, creator, title) in enumerate(batch)
        ]
        user_prompt = "Classify Science & Tech sub-topic:\n" + "\n".join(lines)

        req_kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": 4096,
            "system": [
                {
                    "type": "text",
                    "text": SCITECH_TOPIC_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": user_prompt}],
        }
        if "haiku-5" in model:
            req_kwargs["thinking"] = {"type": "disabled"}

        message = client.messages.create(**req_kwargs)
        usage = getattr(message, "usage", None)
        if usage:
            total_in += getattr(usage, "input_tokens", 0) or 0
            total_out += getattr(usage, "output_tokens", 0) or 0

        raw_reply = "".join(
            block.text for block in message.content if getattr(block, "type", None) == "text"
        )
        by_id: dict[int, str] = {}
        for item in _parse_age_json(raw_reply):
            if "id" in item and "topic" in item:
                try:
                    topic = str(item["topic"])
                    if topic in SCITECH_TOPIC_LABELS:
                        by_id[int(item["id"])] = topic
                except (TypeError, ValueError):
                    continue

        for idx, (content_pk, *_) in enumerate(batch):
            if idx in by_id:
                updates.append((by_id[idx], content_pk))

    if updates:
        with get_connection(db_path) as con:
            con.executemany(
                "UPDATE fact_content SET topic_label = ? WHERE content_pk = ?",
                updates,
            )

    est_cost = (total_in * 0.10 + total_out * 0.50) / 1_000_000.0
    return {
        "total_items": len(rows),
        "classified": len(updates),
        "input_tokens": total_in,
        "output_tokens": total_out,
        "estimated_cost_usd": round(est_cost, 6),
    }
