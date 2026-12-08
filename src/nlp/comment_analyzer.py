"""Batched multilingual comment analyzer powered by Anthropic Claude Haiku."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import anthropic

from src.db import get_connection

_JSON_ARRAY_RE = re.compile(r"\[[\s\S]*\]")
_POS_EMOJI = set("🔥❤️😍👏😂🙌💯✨🎉👍🥳🤩")
_NEG_EMOJI = set("😡🤬👎💔😭🤮😢🤦😒")
_URL_OR_PROMO_RE = re.compile(r"(https?://|subscribe to my|check my channel|free followers)", re.I)

SYSTEM_PROMPT = (
    "You are a fast multilingual social media comment classifier (including Hinglish, Tanglish, "
    "romanized text, and emojis). For each numbered comment, output ONLY a JSON array of objects "
    'with exact keys: "id" (int), "lang" (ISO code like en, hi, hi-en, es, pt, ja, ar), '
    '"sentiment" ("positive" | "neutral" | "negative"), '
    '"score" (float -1.0 to 1.0), '
    '"intent" ("praise" | "criticism" | "question" | "humor" | "debate" | "spam"). '
    "No markdown, no commentary."
)


def fast_heuristic_classify(text: str) -> dict[str, Any] | None:
    """Classify obvious emoji-only or spam comments locally to save Anthropic tokens."""
    stripped = text.strip()
    if not stripped:
        return {"lang": "unknown", "sentiment": "neutral", "score": 0.0, "intent": "spam"}

    if _URL_OR_PROMO_RE.search(stripped):
        return {"lang": "en", "sentiment": "neutral", "score": 0.0, "intent": "spam"}

    alpha_chars = sum(1 for ch in stripped if ch.isalpha())
    if alpha_chars == 0:
        pos_hits = sum(1 for ch in stripped if ch in _POS_EMOJI)
        neg_hits = sum(1 for ch in stripped if ch in _NEG_EMOJI)
        if pos_hits > neg_hits:
            return {"lang": "emoji", "sentiment": "positive", "score": 0.75, "intent": "praise"}
        if neg_hits > pos_hits:
            return {"lang": "emoji", "sentiment": "negative", "score": -0.75, "intent": "criticism"}
        return {"lang": "emoji", "sentiment": "neutral", "score": 0.0, "intent": "praise"}

    return None


def _parse_haiku_json(raw_text: str) -> list[dict[str, Any]]:
    """Extract JSON array from model response safely, recovering valid objects on truncation."""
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


def analyze_pending_comments(
    db_path: Path,
    anthropic_api_key: str,
    model: str = "claude-haiku-5-5",
    batch_size: int = 35,
    max_comments: int = 1000,
    platform: str | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """Analyze pending comments in fact_comments using local pre-filter + Claude Haiku."""
    plat_filter = ""
    params: list[Any] = []
    if platform and platform.lower() != "all":
        plat_filter = "AND platform = ?"
        params.append(platform.lower())
    params.append(max_comments)

    with get_connection(db_path) as con:
        rows = con.execute(
            f"""
            SELECT comment_pk, comment_text
            FROM fact_comments
            WHERE (analysis_source = 'pending' OR sentiment_label IS NULL)
              {plat_filter}
            ORDER BY comment_likes DESC
            LIMIT ?
            """,
            params,
        ).fetchall()

    if not rows:
        return {
            "total_pending": 0,
            "local_filtered": 0,
            "llm_analyzed": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
        }

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    local_updates: list[tuple[Any, ...]] = []
    llm_queue: list[tuple[str, str]] = []

    for comment_pk, text in rows:
        heuristic = fast_heuristic_classify(text)
        if heuristic:
            local_updates.append(
                (
                    heuristic["lang"],
                    heuristic["sentiment"],
                    float(heuristic["score"]),
                    heuristic["intent"],
                    "local_prefilter",
                    now,
                    comment_pk,
                )
            )
        else:
            llm_queue.append((comment_pk, text[:350]))

    total_in_tokens = 0
    total_out_tokens = 0
    llm_updates: list[tuple[Any, ...]] = []

    if llm_queue:
        if client is None:
            if not anthropic_api_key or anthropic_api_key == "your_anthropic_api_key_here":
                raise ValueError("Missing valid ANTHROPIC_API_KEY in .env")
            client = anthropic.Anthropic(api_key=anthropic_api_key)

        for start in range(0, len(llm_queue), batch_size):
            batch = llm_queue[start : start + batch_size]
            payload_lines = [f"{idx}: {txt}" for idx, (_, txt) in enumerate(batch)]
            user_prompt = "Classify these comments:\n" + "\n".join(payload_lines)

            request_kwargs: dict[str, Any] = {
                "model": model,
                "max_tokens": 4096,
                "system": [
                    {
                        "type": "text",
                        "text": SYSTEM_PROMPT,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                "messages": [{"role": "user", "content": user_prompt}],
            }
            if "haiku-5" in model:
                request_kwargs["thinking"] = {"type": "disabled"}

            message = client.messages.create(**request_kwargs)

            usage = getattr(message, "usage", None)
            if usage:
                total_in_tokens += getattr(usage, "input_tokens", 0) or 0
                total_out_tokens += getattr(usage, "output_tokens", 0) or 0

            raw_reply = "".join(
                block.text for block in message.content if getattr(block, "type", None) == "text"
            )
            results_by_id: dict[int, dict[str, Any]] = {}
            for item in _parse_haiku_json(raw_reply):
                if "id" in item:
                    try:
                        results_by_id[int(item["id"])] = item
                    except (TypeError, ValueError):
                        continue

            for idx, (comment_pk, _) in enumerate(batch):
                res = results_by_id.get(idx)
                if not res:
                    continue
                sent = str(res.get("sentiment", "neutral")).lower()
                if sent not in {"positive", "neutral", "negative"}:
                    sent = "neutral"
                intent = str(res.get("intent", "praise")).lower()
                if intent not in {"praise", "criticism", "question", "humor", "debate", "spam"}:
                    intent = "praise"
                score = max(-1.0, min(1.0, float(res.get("score", 0.0) or 0.0)))
                lang = str(res.get("lang", "unknown"))[:12]

                llm_updates.append((lang, sent, score, intent, model, now, comment_pk))

    with get_connection(db_path) as con:
        all_updates = local_updates + llm_updates
        if all_updates:
            con.executemany(
                """
                UPDATE fact_comments
                SET detected_language = ?,
                    sentiment_label = ?,
                    sentiment_score = ?,
                    comment_intent = ?,
                    analysis_source = ?,
                    analyzed_at = ?
                WHERE comment_pk = ?
                """,
                all_updates,
            )

    # Haiku 5.5 base pricing: $0.10 / 1M input, $0.50 / 1M output
    est_cost = (total_in_tokens * 0.10 + total_out_tokens * 0.50) / 1_000_000.0
    return {
        "total_pending": len(rows),
        "local_filtered": len(local_updates),
        "llm_analyzed": len(llm_updates),
        "input_tokens": total_in_tokens,
        "output_tokens": total_out_tokens,
        "estimated_cost_usd": round(est_cost, 6),
    }
