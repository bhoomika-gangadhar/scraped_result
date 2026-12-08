"""DuckDB database initialization, staging tables, and unified Star Schema."""

from __future__ import annotations

from contextlib import contextmanager
import time
from pathlib import Path
from typing import Any, Iterator

import duckdb

from src.config import load_countries

SCHEMA_SQL = """
-- Stage 1: Platform-specific raw/staging tables
CREATE TABLE IF NOT EXISTS raw_youtube_videos (
    snapshot_id VARCHAR,
    video_id VARCHAR,
    region_code VARCHAR,
    title VARCHAR,
    channel_title VARCHAR,
    category_id VARCHAR,
    duration_iso VARCHAR,
    duration_seconds INTEGER,
    default_language VARCHAR,
    view_count BIGINT,
    like_count BIGINT,
    comment_count BIGINT,
    made_for_kids BOOLEAN,
    published_at TIMESTAMP,
    collected_at TIMESTAMP,
    raw_json VARCHAR
);

CREATE TABLE IF NOT EXISTS raw_social_posts (
    snapshot_id VARCHAR,
    platform VARCHAR,
    post_id VARCHAR,
    country_code VARCHAR,
    creator_handle VARCHAR,
    title_or_caption VARCHAR,
    raw_category VARCHAR,
    content_format VARCHAR,
    language VARCHAR,
    view_count BIGINT,
    like_count BIGINT,
    comment_count BIGINT,
    share_count BIGINT,
    published_at TIMESTAMP,
    collected_at TIMESTAMP,
    source_type VARCHAR
);

CREATE TABLE IF NOT EXISTS raw_comments (
    comment_id VARCHAR PRIMARY KEY,
    platform VARCHAR,
    content_id VARCHAR,
    country_code VARCHAR,
    author_name VARCHAR,
    comment_text VARCHAR,
    like_count BIGINT,
    reply_count BIGINT,
    published_at TIMESTAMP,
    collected_at TIMESTAMP
);

-- Stage 2: Unified Star Schema (Dimensions + Facts)
CREATE TABLE IF NOT EXISTS dim_geography (
    country_code VARCHAR PRIMARY KEY,
    country_name VARCHAR NOT NULL,
    continent VARCHAR NOT NULL,
    internet_users_millions DOUBLE NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_content (
    content_pk VARCHAR PRIMARY KEY,
    platform VARCHAR NOT NULL,
    platform_content_id VARCHAR NOT NULL,
    country_code VARCHAR NOT NULL,
    title VARCHAR,
    creator_name VARCHAR,
    raw_category VARCHAR,
    unified_category VARCHAR NOT NULL,
    content_format VARCHAR NOT NULL,
    target_age_group VARCHAR DEFAULT 'All Ages',
    language VARCHAR,
    views BIGINT DEFAULT 0,
    likes BIGINT DEFAULT 0,
    comments_count BIGINT DEFAULT 0,
    shares BIGINT DEFAULT 0,
    published_at TIMESTAMP,
    collected_at TIMESTAMP NOT NULL,
    is_demo BOOLEAN DEFAULT FALSE,
    trending_rank INTEGER,
    topic_label VARCHAR
);

ALTER TABLE raw_youtube_videos ADD COLUMN IF NOT EXISTS trending_rank INTEGER;
ALTER TABLE fact_content ADD COLUMN IF NOT EXISTS trending_rank INTEGER;
ALTER TABLE fact_content ADD COLUMN IF NOT EXISTS topic_label VARCHAR;

CREATE TABLE IF NOT EXISTS fact_comments (
    comment_pk VARCHAR PRIMARY KEY,
    content_pk VARCHAR NOT NULL,
    platform VARCHAR NOT NULL,
    country_code VARCHAR NOT NULL,
    comment_text VARCHAR NOT NULL,
    comment_likes BIGINT DEFAULT 0,
    reply_count BIGINT DEFAULT 0,
    detected_language VARCHAR,
    sentiment_label VARCHAR,
    sentiment_score DOUBLE,
    comment_intent VARCHAR,
    analysis_source VARCHAR DEFAULT 'pending',
    published_at TIMESTAMP,
    analyzed_at TIMESTAMP,
    is_demo BOOLEAN DEFAULT FALSE
);

CREATE OR REPLACE VIEW vw_content_enriched AS
SELECT
    c.*,
    EXTRACT(YEAR FROM c.published_at)::INTEGER AS published_year,
    g.country_name,
    g.continent,
    g.internet_users_millions,
    CASE
        WHEN c.views > 0 THEN ROUND((c.likes + c.comments_count + c.shares) * 100.0 / c.views, 3)
        ELSE 0.0
    END AS engagement_rate_pct
FROM fact_content c
JOIN dim_geography g ON c.country_code = g.country_code;

CREATE OR REPLACE VIEW vw_comments_enriched AS
SELECT
    cm.*,
    g.country_name,
    g.continent,
    ct.unified_category,
    ct.content_format,
    ct.title AS content_title
FROM fact_comments cm
JOIN dim_geography g ON cm.country_code = g.country_code
LEFT JOIN fact_content ct ON cm.content_pk = ct.content_pk;

CREATE TABLE IF NOT EXISTS official_meta_wvcr (
    period VARCHAR PRIMARY KEY,
    year INTEGER NOT NULL,
    quarter INTEGER NOT NULL,
    recommended_unconnected_pct DOUBLE,
    groups_joined_pct DOUBLE,
    native_no_links_pct DOUBLE,
    with_links_pct DOUBLE,
    friends_followed_pct DOUBLE,
    pages_followed_pct DOUBLE,
    scope VARCHAR NOT NULL,
    source_report VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS official_meta_platform_insights (
    insight_pk VARCHAR PRIMARY KEY,
    platform VARCHAR NOT NULL,
    region VARCHAR NOT NULL,
    report_year INTEGER NOT NULL,
    metric_category VARCHAR NOT NULL,
    metric_name VARCHAR NOT NULL,
    metric_value DOUBLE NOT NULL,
    unit VARCHAR NOT NULL,
    source_name VARCHAR NOT NULL,
    notes VARCHAR
);

CREATE TABLE IF NOT EXISTS google_trends_timeseries (
    platform VARCHAR NOT NULL DEFAULT 'instagram',
    scope VARCHAR NOT NULL,
    timeframe VARCHAR NOT NULL,
    dt DATE NOT NULL,
    year INTEGER NOT NULL,
    category VARCHAR NOT NULL,
    interest_score DOUBLE NOT NULL,
    source_file VARCHAR NOT NULL,
    PRIMARY KEY (platform, scope, timeframe, dt, category)
);

CREATE TABLE IF NOT EXISTS google_trends_regions (
    platform VARCHAR NOT NULL DEFAULT 'instagram',
    scope VARCHAR NOT NULL,
    timeframe VARCHAR NOT NULL,
    region VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    share_pct DOUBLE NOT NULL,
    source_file VARCHAR NOT NULL,
    PRIMARY KEY (platform, scope, timeframe, region, category)
);

CREATE TABLE IF NOT EXISTS google_trends_related (
    platform VARCHAR NOT NULL DEFAULT 'instagram',
    scope VARCHAR NOT NULL,
    timeframe VARCHAR NOT NULL,
    search_kind VARCHAR NOT NULL,
    item_type VARCHAR NOT NULL,
    term VARCHAR NOT NULL,
    search_interest DOUBLE NOT NULL,
    increase_label VARCHAR,
    source_file VARCHAR NOT NULL,
    PRIMARY KEY (platform, scope, timeframe, search_kind, item_type, term)
);
"""


@contextmanager
def get_connection(db_path: Path, read_only: bool = False) -> Iterator[duckdb.DuckDBPyConnection]:
    """Open a DuckDB connection with retry and guaranteed close on exit."""
    if not read_only:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    con: duckdb.DuckDBPyConnection | None = None
    for _ in range(20):
        try:
            con = duckdb.connect(str(db_path), read_only=read_only)
            break
        except duckdb.IOException as exc:
            last_err = exc
            time.sleep(0.1)
    if con is None:
        assert last_err is not None
        raise last_err
    try:
        yield con
    finally:
        con.close()


def init_db(db_path: Path, countries: list[dict[str, Any]] | None = None) -> None:
    """Create schema tables/views and seed dim_geography."""
    country_rows = countries or load_countries()
    with get_connection(db_path) as con:
        con.execute(SCHEMA_SQL)
        for row in country_rows:
            con.execute(
                """
                INSERT INTO dim_geography (country_code, country_name, continent, internet_users_millions)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (country_code) DO UPDATE SET
                    country_name = EXCLUDED.country_name,
                    continent = EXCLUDED.continent,
                    internet_users_millions = EXCLUDED.internet_users_millions
                """,
                [
                    row["country_code"],
                    row["country_name"],
                    row["continent"],
                    float(row["internet_users_millions"]),
                ],
            )
