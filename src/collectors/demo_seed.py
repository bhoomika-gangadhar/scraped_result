"""Realistic multi-continent demo dataset seeder for testing analytics and dashboards."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.config import load_countries
from src.db import get_connection

_CONTINENT_CATEGORY_WEIGHTS = {
    "Asia": {
        "Music": 1.6,
        "Entertainment & Film": 1.5,
        "Sports": 1.4,
        "Education & How-To": 1.3,
        "Gaming": 1.3,
        "Comedy": 1.1,
        "News & Politics": 1.0,
        "Science & Tech": 1.1,
        "Creator & Vlogs": 1.0,
        "Kids & Family": 1.2,
    },
    "North America": {
        "Gaming": 1.4,
        "Creator & Vlogs": 1.5,
        "Sports": 1.3,
        "Science & Tech": 1.4,
        "Music": 1.2,
        "Comedy": 1.2,
        "Entertainment & Film": 1.2,
        "News & Politics": 1.1,
        "Education & How-To": 1.0,
        "Kids & Family": 1.0,
    },
    "Europe": {
        "Music": 1.3,
        "Sports": 1.5,
        "News & Politics": 1.3,
        "Gaming": 1.2,
        "Science & Tech": 1.2,
        "Education & How-To": 1.1,
        "Entertainment & Film": 1.1,
        "Creator & Vlogs": 1.0,
        "Comedy": 1.0,
        "Kids & Family": 0.9,
    },
    "South America": {
        "Music": 1.7,
        "Sports": 1.6,
        "Comedy": 1.4,
        "Gaming": 1.3,
        "Creator & Vlogs": 1.2,
        "Entertainment & Film": 1.1,
        "News & Politics": 1.0,
        "Education & How-To": 0.9,
        "Science & Tech": 0.9,
        "Kids & Family": 1.1,
    },
    "Africa": {
        "Music": 1.8,
        "Sports": 1.5,
        "Comedy": 1.4,
        "News & Politics": 1.3,
        "Entertainment & Film": 1.2,
        "Education & How-To": 1.2,
        "Creator & Vlogs": 1.0,
        "Gaming": 0.8,
        "Science & Tech": 0.9,
        "Kids & Family": 0.9,
    },
    "Oceania": {
        "Sports": 1.5,
        "Creator & Vlogs": 1.4,
        "Comedy": 1.3,
        "Gaming": 1.3,
        "Science & Tech": 1.2,
        "Music": 1.1,
        "Education & How-To": 1.1,
        "Entertainment & Film": 1.1,
        "News & Politics": 1.0,
        "Kids & Family": 0.9,
    },
}

_SAMPLE_COMMENTS = {
    "IN": [
        ("Bhai next level content! Dil jeet liya 🔥", "hi-en", "positive", 0.91, "praise"),
        ("Can you please explain the second step in Hindi too?", "en", "neutral", 0.05, "question"),
        ("Too many ads and clickbait title yaar, disappointed", "hi-en", "negative", -0.72, "criticism"),
        ("IPL highlights never get old haha 😂", "en", "positive", 0.82, "humor"),
        ("Check my channel for free subscribers!!", "en", "neutral", 0.0, "spam"),
    ],
    "DEFAULT": [
        ("Absolutely loved the breakdown, super clear and helpful!", "en", "positive", 0.89, "praise"),
        ("Wait how did they pull this off at 3:20? Need a tutorial", "en", "neutral", 0.1, "question"),
        ("Feels super repetitive lately, quality dropped off", "en", "negative", -0.68, "criticism"),
        ("The ending caught me completely off guard lol 😂", "en", "positive", 0.74, "humor"),
        ("Mainstream media never covers this properly, huge debate incoming", "en", "negative", -0.35, "debate"),
    ],
}


def seed_demo_data(db_path: Path, seed: int = 42, leave_comments_pending: bool = False) -> dict[str, int]:
    """Populate DuckDB with synthetic multi-platform, multi-continent demo records."""
    rng = random.Random(seed)
    countries = load_countries()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    platforms = ["youtube", "instagram", "facebook"]
    formats_by_platform = {
        "youtube": ["short_video", "long_video"],
        "instagram": ["short_video", "post"],
        "facebook": ["short_video", "post"],
    }
    age_by_cat = {
        "Kids & Family": "Kids (<13)",
        "Gaming": "Gen Z (13-24)",
        "Music": "Gen Z & Millennials (13-34)",
        "Education & How-To": "Students & Young Adults (16-30)",
        "Science & Tech": "Young Adults & Pros (18-44)",
        "News & Politics": "Adults (25-54)",
        "Sports": "All Ages (13-54)",
        "Comedy": "Gen Z & Millennials (13-34)",
        "Entertainment & Film": "All Ages (13-44)",
        "Creator & Vlogs": "Gen Z (13-24)",
    }

    content_rows = 0
    comment_rows = 0

    with get_connection(db_path) as con:
        for country in countries:
            cc = country["country_code"]
            continent = country["continent"]
            scale = max(country["internet_users_millions"] / 50.0, 0.4)
            cat_weights = _CONTINENT_CATEGORY_WEIGHTS[continent]
            country_lang = "hi" if cc == "IN" else ("pt" if cc == "BR" else ("ja" if cc == "JP" else "en"))

            for platform in platforms:
                for category, weight in cat_weights.items():
                    fmt = rng.choice(formats_by_platform[platform])
                    base_views = rng.randint(120_000, 1_800_000) * weight * scale
                    if cc == "IN" and category in {"Music", "Sports", "Education & How-To"}:
                        base_views *= 1.35
                    if platform == "instagram":
                        base_views *= 0.65
                    elif platform == "facebook":
                        base_views *= 0.55

                    views = int(base_views)
                    likes = int(views * rng.uniform(0.03, 0.09))
                    comments_cnt = int(views * rng.uniform(0.002, 0.008))
                    shares = int(views * rng.uniform(0.004, 0.02)) if platform != "youtube" else 0
                    pub_at = now - timedelta(days=rng.randint(0, 6), hours=rng.randint(0, 23))
                    content_pk = f"demo:{platform}:{cc}:{category.lower().replace(' ', '_')}"

                    con.execute(
                        """
                        INSERT INTO fact_content (
                            content_pk, platform, platform_content_id, country_code,
                            title, creator_name, raw_category, unified_category,
                            content_format, target_age_group, language,
                            views, likes, comments_count, shares,
                            published_at, collected_at, is_demo
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE)
                        ON CONFLICT (content_pk) DO UPDATE SET
                            views = EXCLUDED.views,
                            likes = EXCLUDED.likes,
                            comments_count = EXCLUDED.comments_count,
                            shares = EXCLUDED.shares,
                            collected_at = EXCLUDED.collected_at
                        """,
                        [
                            content_pk,
                            platform,
                            f"{cc}_{category[:4]}_{platform[:2]}",
                            cc,
                            f"[{cc} {platform.title()}] Top {category} Trend",
                            f"{cc}_{category.split()[0]}_Creator",
                            category,
                            category,
                            fmt,
                            age_by_cat.get(category, "General (13+)"),
                            country_lang,
                            views,
                            likes,
                            comments_cnt,
                            shares,
                            pub_at,
                            now,
                        ],
                    )
                    content_rows += 1

                    samples = _SAMPLE_COMMENTS.get(cc, _SAMPLE_COMMENTS["DEFAULT"])
                    for idx, (txt, lang, sent, score, intent) in enumerate(samples):
                        c_pk = f"demo_c:{platform}:{cc}:{category[:4]}:{idx}"
                        c_likes = rng.randint(2, 950)
                        con.execute(
                            """
                            INSERT INTO fact_comments (
                                comment_pk, content_pk, platform, country_code, comment_text,
                                comment_likes, reply_count, detected_language,
                                sentiment_label, sentiment_score, comment_intent,
                                analysis_source, published_at, analyzed_at, is_demo
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE)
                            ON CONFLICT (comment_pk) DO NOTHING
                            """,
                            [
                                c_pk,
                                content_pk,
                                platform,
                                cc,
                                txt,
                                c_likes,
                                rng.randint(0, 15),
                                None if leave_comments_pending else lang,
                                None if leave_comments_pending else sent,
                                None if leave_comments_pending else score,
                                None if leave_comments_pending else intent,
                                "pending" if leave_comments_pending else "demo_seed",
                                pub_at + timedelta(hours=1),
                                None if leave_comments_pending else now,
                            ],
                        )
                        comment_rows += 1

    return {"content_rows": content_rows, "comment_rows": comment_rows}
