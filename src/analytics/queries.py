"""DuckDB analytical queries for Country, Continent, World, and Comments stats."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.db import get_connection


def _platform_clause(platform: str | None, alias: str = "") -> tuple[str, list[str]]:
    if not platform or platform.lower() == "all":
        return "", []
    col = f"{alias}.platform" if alias else "platform"
    return f"WHERE {col} = ?", [platform.lower()]


def get_world_category_stats(db_path: Path, platform: str | None = None) -> pd.DataFrame:
    """Category-level viewership, share %, and engagement across the whole world."""
    where_sql, params = _platform_clause(platform)
    sql = f"""
    WITH base AS (
        SELECT
            unified_category,
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments,
            SUM(shares) AS total_shares,
            SUM(CASE WHEN content_format = 'short_video' THEN views ELSE 0 END) AS short_video_views
        FROM vw_content_enriched
        {where_sql}
        GROUP BY unified_category
    ),
    totals AS (
        SELECT NULLIF(SUM(total_views), 0) AS grand_views FROM base
    )
    SELECT
        b.unified_category,
        b.content_items,
        b.total_views,
        ROUND(b.total_views * 100.0 / t.grand_views, 2) AS world_view_share_pct,
        ROUND(b.short_video_views * 100.0 / NULLIF(b.total_views, 0), 2) AS short_video_share_pct,
        b.total_likes,
        b.total_comments,
        b.total_shares,
        ROUND((b.total_likes + b.total_comments + b.total_shares) * 100.0 / NULLIF(b.total_views, 0), 3)
            AS engagement_rate_pct
    FROM base b
    CROSS JOIN totals t
    ORDER BY b.total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_continent_category_stats(db_path: Path, platform: str | None = None) -> pd.DataFrame:
    """Continent x Category viewership share and Over-Index vs World share."""
    where_sql, params = _platform_clause(platform)
    sql = f"""
    WITH world_cat AS (
        SELECT
            unified_category,
            SUM(views) * 100.0 / NULLIF(SUM(SUM(views)) OVER (), 0) AS world_share_pct
        FROM vw_content_enriched
        {where_sql}
        GROUP BY unified_category
    ),
    cont_cat AS (
        SELECT
            continent,
            unified_category,
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments
        FROM vw_content_enriched
        {where_sql}
        GROUP BY continent, unified_category
    ),
    cont_tot AS (
        SELECT continent, NULLIF(SUM(total_views), 0) AS cont_views
        FROM cont_cat
        GROUP BY continent
    )
    SELECT
        cc.continent,
        cc.unified_category,
        cc.content_items,
        cc.total_views,
        ROUND(cc.total_views * 100.0 / ct.cont_views, 2) AS continent_share_pct,
        ROUND(wc.world_share_pct, 2) AS world_share_pct,
        ROUND((cc.total_views * 100.0 / ct.cont_views) / NULLIF(wc.world_share_pct, 0), 2)
            AS over_index_vs_world,
        ROUND((cc.total_likes + cc.total_comments) * 100.0 / NULLIF(cc.total_views, 0), 3)
            AS engagement_rate_pct
    FROM cont_cat cc
    JOIN cont_tot ct ON cc.continent = ct.continent
    JOIN world_cat wc ON cc.unified_category = wc.unified_category
    ORDER BY cc.continent, cc.total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params * 2).df()


def get_country_category_stats(
    db_path: Path,
    platform: str | None = None,
    continent: str | None = None,
    country_code: str | None = None,
) -> pd.DataFrame:
    """Country x Category viewership, share %, and Over-Index vs World."""
    plat_where, plat_params = _platform_clause(platform)
    filters = []
    filter_params: list[str] = []
    if platform and platform.lower() != "all":
        filters.append("platform = ?")
        filter_params.append(platform.lower())
    if continent and continent.lower() != "all":
        filters.append("continent = ?")
        filter_params.append(continent)
    if country_code and country_code.lower() != "all":
        filters.append("country_code = ?")
        filter_params.append(country_code.upper())

    extra_where = ("WHERE " + " AND ".join(filters)) if filters else ""
    sql = f"""
    WITH world_cat AS (
        SELECT
            unified_category,
            SUM(views) * 100.0 / NULLIF(SUM(SUM(views)) OVER (), 0) AS world_share_pct
        FROM vw_content_enriched
        {plat_where}
        GROUP BY unified_category
    ),
    country_cat AS (
        SELECT
            country_code,
            country_name,
            continent,
            unified_category,
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments,
            SUM(shares) AS total_shares
        FROM vw_content_enriched
        {extra_where}
        GROUP BY country_code, country_name, continent, unified_category
    ),
    country_tot AS (
        SELECT country_code, NULLIF(SUM(total_views), 0) AS c_views
        FROM country_cat
        GROUP BY country_code
    )
    SELECT
        cc.country_code,
        cc.country_name,
        cc.continent,
        cc.unified_category,
        cc.content_items,
        cc.total_views,
        ROUND(cc.total_views * 100.0 / ct.c_views, 2) AS country_share_pct,
        ROUND(wc.world_share_pct, 2) AS world_share_pct,
        ROUND((cc.total_views * 100.0 / ct.c_views) / NULLIF(wc.world_share_pct, 0), 2)
            AS over_index_vs_world,
        ROUND((cc.total_likes + cc.total_comments + cc.total_shares) * 100.0 / NULLIF(cc.total_views, 0), 3)
            AS engagement_rate_pct
    FROM country_cat cc
    JOIN country_tot ct ON cc.country_code = ct.country_code
    JOIN world_cat wc ON cc.unified_category = wc.unified_category
    ORDER BY cc.continent, cc.country_name, cc.total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, plat_params + filter_params).df()


def get_platform_summary(
    db_path: Path,
    scope: str = "world",
    year: int | None = None,
) -> pd.DataFrame:
    """High-level volume comparison across YouTube, Instagram, and Facebook."""
    where_sql, params = _build_scope_where(scope=scope, year=year)
    sql = f"""
    SELECT
        platform,
        COUNT(DISTINCT country_code) AS countries_covered,
        COUNT(*) AS content_items,
        SUM(views) AS total_views,
        ROUND(SUM(views) * 100.0 / NULLIF(SUM(SUM(views)) OVER (), 0), 2) AS view_share_pct,
        SUM(likes) AS total_likes,
        SUM(comments_count) AS total_comments,
        SUM(shares) AS total_shares,
        ROUND((SUM(likes) + SUM(comments_count) + SUM(shares)) * 100.0 / NULLIF(SUM(views), 0), 3)
            AS avg_engagement_rate_pct
    FROM vw_content_enriched
    {where_sql}
    GROUP BY platform
    ORDER BY total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_comments_summary(
    db_path: Path,
    group_by: str = "continent",
    platform: str | None = None,
    country_code: str | None = None,
) -> pd.DataFrame:
    """Aggregate sentiment and intent metrics by continent, country, category, content_type, or platform."""
    allowed = {
        "continent": "continent",
        "country": "country_code, country_name, continent",
        "category": "unified_category",
        "content_type": "content_format",
        "platform": "platform",
        "geo_category": "continent, country_code, unified_category",
    }
    group_cols = allowed.get(group_by, "continent")

    filters = ["sentiment_label IS NOT NULL"]
    params: list[str] = []
    if platform and platform.lower() != "all":
        filters.append("platform = ?")
        params.append(platform.lower())
    if country_code and country_code.lower() != "all":
        filters.append("country_code = ?")
        params.append(country_code.upper())
    where_sql = "WHERE " + " AND ".join(filters)

    sql = f"""
    SELECT
        {group_cols},
        COUNT(*) AS analyzed_comments,
        ROUND(SUM(CASE WHEN sentiment_label = 'positive' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS positive_pct,
        ROUND(SUM(CASE WHEN sentiment_label = 'neutral' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS neutral_pct,
        ROUND(SUM(CASE WHEN sentiment_label = 'negative' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS negative_pct,
        ROUND(AVG(sentiment_score), 3) AS avg_sentiment_score,
        ROUND(
            SUM(sentiment_score * LN(1.0 + GREATEST(comment_likes, 0)))
            / NULLIF(SUM(LN(1.0 + GREATEST(comment_likes, 0))), 0),
            3
        ) AS like_weighted_sentiment,
        ROUND(SUM(CASE WHEN comment_intent = 'praise' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS praise_pct,
        ROUND(SUM(CASE WHEN comment_intent = 'question' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS question_pct,
        ROUND(SUM(CASE WHEN comment_intent = 'criticism' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS criticism_pct,
        ROUND(SUM(CASE WHEN comment_intent = 'humor' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS humor_pct,
        ROUND(SUM(CASE WHEN comment_intent = 'debate' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS debate_pct,
        ROUND(SUM(CASE WHEN comment_intent = 'spam' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS spam_pct
    FROM vw_comments_enriched
    {where_sql}
    GROUP BY {group_cols}
    ORDER BY analyzed_comments DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_top_content(db_path: Path, platform: str | None = None, limit: int = 100) -> pd.DataFrame:
    """Return top-viewed content items with geography and category metadata."""
    where_sql, params = _platform_clause(platform)
    sql = f"""
    SELECT
        platform,
        continent,
        country_code,
        country_name,
        unified_category,
        content_format,
        target_age_group,
        language,
        title,
        creator_name,
        views,
        likes,
        comments_count,
        shares,
        engagement_rate_pct,
        published_at,
        is_demo
    FROM vw_content_enriched
    {where_sql}
    ORDER BY views DESC
    LIMIT ?;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params + [limit]).df()


def _build_scope_where(
    scope: str = "world",
    platform: str | None = None,
    continent: str | None = None,
    year: int | None = None,
) -> tuple[str, list]:
    """Build WHERE clause and parameters for india, continent, or world scopes."""
    filters: list[str] = []
    params: list = []
    if scope == "india":
        filters.append("country_code = 'IN'")
    elif continent and continent.lower() != "all":
        filters.append("continent = ?")
        params.append(continent)

    if platform and platform.lower() != "all":
        filters.append("platform = ?")
        params.append(platform.lower())

    if year is not None:
        filters.append("published_year = ?")
        params.append(int(year))

    return ("WHERE " + " AND ".join(filters)) if filters else "", params


def get_platform_years(
    db_path: Path,
    platform: str | None = None,
    scope: str = "world",
    continent: str | None = None,
) -> list[int]:
    """Return sorted descending list of published years available for a platform and scope."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent)
    extra = "published_year IS NOT NULL"
    where_full = f"{where_sql} AND {extra}" if where_sql else f"WHERE {extra}"
    sql = f"""
    SELECT DISTINCT published_year
    FROM vw_content_enriched
    {where_full}
    ORDER BY published_year DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        df = con.execute(sql, params).df()
    if df.empty:
        return []
    return [int(y) for y in df["published_year"].tolist()]


def get_trending_vs_most_viewed_summary(
    db_path: Path,
    scope: str = "world",
    group_by: str = "category",
    platform: str | None = None,
    continent: str | None = None,
) -> pd.DataFrame:
    """Compare Most Viewed vs. Trending metrics by content_type, category, or both.

    Supports scope='india', scope='continent' (all or one continent), and scope='world'.
    """
    dim_map = {
        "category": ["unified_category"],
        "content_type": ["content_format"],
        "both": ["content_format", "unified_category"],
    }
    dims = dim_map.get(group_by, ["unified_category"])
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent)

    if scope == "continent":
        geo_select = "continent AS region"
        geo_group = ["continent"]
        partition_expr = "PARTITION BY region"
    elif scope == "india":
        geo_select = "'India' AS region"
        geo_group = []
        partition_expr = ""
    else:
        geo_select = "'World' AS region"
        geo_group = []
        partition_expr = ""

    group_cols = geo_group + dims
    group_sql = ", ".join(group_cols)
    dim_select = ", ".join(dims)
    over_clause = f"OVER ({partition_expr})" if partition_expr else "OVER ()"

    sql = f"""
    WITH agg AS (
        SELECT
            {geo_select},
            {dim_select},
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            ROUND(AVG(views), 0) AS avg_views_per_item,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments,
            SUM(shares) AS total_shares,
            COUNT(*) FILTER (WHERE trending_rank IS NOT NULL AND trending_rank <= 10) AS top10_trending_items,
            ROUND(AVG(trending_rank), 2) AS avg_trending_rank,
            MIN(trending_rank) AS best_trending_rank,
            ROUND((SUM(likes) + SUM(comments_count) + SUM(shares)) * 100.0 / NULLIF(SUM(views), 0), 3)
                AS engagement_rate_pct
        FROM vw_content_enriched
        {where_sql}
        GROUP BY {group_sql}
    ),
    ranked AS (
        SELECT
            *,
            ROUND(total_views * 100.0 / NULLIF(SUM(total_views) {over_clause}, 0), 2) AS view_share_pct,
            ROUND(content_items * 100.0 / NULLIF(SUM(content_items) {over_clause}, 0), 2) AS trending_share_pct,
            DENSE_RANK() OVER (
                {partition_expr + ' ' if partition_expr else ''}ORDER BY total_views DESC
            ) AS most_viewed_rank,
            DENSE_RANK() OVER (
                {partition_expr + ' ' if partition_expr else ''}
                ORDER BY COALESCE(avg_trending_rank, 9999.0) ASC, content_items DESC, total_views DESC
            ) AS trending_rank_order
        FROM agg
    )
    SELECT
        region,
        {dim_select},
        content_items,
        total_views,
        avg_views_per_item,
        view_share_pct,
        most_viewed_rank,
        top10_trending_items,
        best_trending_rank,
        avg_trending_rank,
        trending_share_pct,
        trending_rank_order,
        (most_viewed_rank - trending_rank_order) AS trending_vs_views_delta,
        total_likes,
        total_comments,
        total_shares,
        engagement_rate_pct
    FROM ranked
    ORDER BY region, most_viewed_rank ASC, trending_rank_order ASC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_ranked_content_comparison(
    db_path: Path,
    scope: str = "india",
    sort_by: str = "most_viewed",
    platform: str | None = None,
    continent: str | None = None,
    limit: int = 100,
) -> pd.DataFrame:
    """Return individual items ranked by both Trending order and Most Viewed order."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent)
    order_clause = (
        "COALESCE(trending_rank, 9999) ASC, views DESC"
        if sort_by == "trending"
        else "views DESC, COALESCE(trending_rank, 9999) ASC"
    )
    sql = f"""
    SELECT
        DENSE_RANK() OVER (ORDER BY views DESC) AS most_viewed_rank,
        trending_rank,
        platform,
        continent,
        country_code,
        country_name,
        content_format,
        unified_category,
        raw_category,
        target_age_group,
        language,
        title,
        creator_name,
        views,
        likes,
        comments_count,
        shares,
        engagement_rate_pct,
        published_at
    FROM vw_content_enriched
    {where_sql}
    ORDER BY {order_clause}
    LIMIT ?;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params + [limit]).df()


def get_india_language_stats(db_path: Path, platform: str | None = None) -> pd.DataFrame:
    """Break down India content and viewership by language."""
    where_sql, params = _build_scope_where(scope="india", platform=platform)
    sql = f"""
    WITH base AS (
        SELECT
            COALESCE(NULLIF(language, ''), 'unknown') AS language,
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments,
            ROUND(AVG(trending_rank), 2) AS avg_trending_rank
        FROM vw_content_enriched
        {where_sql}
        GROUP BY COALESCE(NULLIF(language, ''), 'unknown')
    )
    SELECT
        language,
        content_items,
        total_views,
        ROUND(total_views * 100.0 / NULLIF(SUM(total_views) OVER (), 0), 2) AS india_view_share_pct,
        avg_trending_rank,
        total_likes,
        total_comments,
        ROUND((total_likes + total_comments) * 100.0 / NULLIF(total_views, 0), 3) AS engagement_rate_pct
    FROM base
    ORDER BY total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_sample_comments(
    db_path: Path,
    platform: str | None = None,
    country_code: str | None = None,
    limit: int = 100,
) -> pd.DataFrame:
    """Return enriched sample comments for dashboard inspection."""
    filters = []
    params: list[str | int] = []
    if platform and platform.lower() != "all":
        filters.append("platform = ?")
        params.append(platform.lower())
    if country_code and country_code.lower() != "all":
        filters.append("country_code = ?")
        params.append(country_code.upper())
    where_sql = ("WHERE " + " AND ".join(filters)) if filters else ""

    sql = f"""
    SELECT
        platform,
        continent,
        country_code,
        unified_category,
        comment_text,
        comment_likes,
        detected_language,
        sentiment_label,
        sentiment_score,
        comment_intent,
        analysis_source
    FROM vw_comments_enriched
    {where_sql}
    ORDER BY comment_likes DESC
    LIMIT ?;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params + [limit]).df()


def get_age_group_stats(
    db_path: Path,
    scope: str = "world",
    group_by: str = "age_category",
    platform: str | None = None,
    continent: str | None = None,
) -> pd.DataFrame:
    """Aggregate viewership, share %, and comment sentiment by inferred Target Age Group."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent)
    geo_col = (
        "continent AS region"
        if scope == "continent"
        else ("'India' AS region" if scope == "india" else "'World' AS region")
    )
    geo_group = ["continent"] if scope == "continent" else []

    if group_by == "age_only":
        dims = ["target_age_group"]
    elif group_by == "age_country":
        dims = ["country_code", "country_name", "target_age_group"]
    else:
        dims = ["target_age_group", "unified_category"]

    group_sql = ", ".join(geo_group + dims)
    dim_select = ", ".join(dims)
    partition_clause = "PARTITION BY region" if scope == "continent" else ""
    over_clause = f"OVER ({partition_clause})" if partition_clause else "OVER ()"

    sql = f"""
    WITH comment_agg AS (
        SELECT
            content_pk,
            COUNT(*) FILTER (WHERE sentiment_label IS NOT NULL) AS analyzed_comments,
            AVG(sentiment_score) FILTER (WHERE sentiment_label IS NOT NULL) AS avg_sentiment_score,
            SUM(CASE WHEN sentiment_label = 'positive' THEN 1 ELSE 0 END) AS pos_cnt,
            SUM(CASE WHEN sentiment_label = 'negative' THEN 1 ELSE 0 END) AS neg_cnt
        FROM fact_comments
        GROUP BY content_pk
    ),
    base AS (
        SELECT
            {geo_col},
            {dim_select},
            COUNT(*) AS content_items,
            SUM(c.views) AS total_views,
            SUM(c.likes) AS total_likes,
            SUM(c.comments_count) AS total_comments,
            SUM(c.shares) AS total_shares,
            SUM(CASE WHEN c.content_format = 'short_video' THEN c.views ELSE 0 END) AS short_views,
            COALESCE(SUM(ca.analyzed_comments), 0) AS analyzed_comments,
            ROUND(
                SUM(COALESCE(ca.pos_cnt, 0)) * 100.0 / NULLIF(SUM(COALESCE(ca.analyzed_comments, 0)), 0),
                2
            ) AS positive_comment_pct,
            ROUND(
                SUM(COALESCE(ca.neg_cnt, 0)) * 100.0 / NULLIF(SUM(COALESCE(ca.analyzed_comments, 0)), 0),
                2
            ) AS negative_comment_pct
        FROM vw_content_enriched c
        LEFT JOIN comment_agg ca ON c.content_pk = ca.content_pk
        {where_sql}
        GROUP BY {group_sql}
    )
    SELECT
        region,
        {dim_select},
        content_items,
        total_views,
        ROUND(total_views * 100.0 / NULLIF(SUM(total_views) {over_clause}, 0), 2) AS view_share_pct,
        ROUND(short_views * 100.0 / NULLIF(total_views, 0), 2) AS short_video_share_pct,
        total_likes,
        total_comments,
        total_shares,
        ROUND((total_likes + total_comments + total_shares) * 100.0 / NULLIF(total_views, 0), 3)
            AS engagement_rate_pct,
        analyzed_comments,
        positive_comment_pct,
        negative_comment_pct
    FROM base
    ORDER BY region, total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_side_by_side_category_ranks(
    db_path: Path,
    scope: str = "world",
    platform: str | None = None,
    continent: str | None = None,
) -> pd.DataFrame:
    """Return Rank #1..N side-by-side comparison of Most Watched vs. Trending categories."""
    summary = get_trending_vs_most_viewed_summary(
        db_path, scope=scope, group_by="category", platform=platform, continent=continent
    )
    if summary.empty:
        return summary

    frames: list[pd.DataFrame] = []
    for region_name, grp in summary.groupby("region", sort=True):
        mv = (
            grp.sort_values(["most_viewed_rank", "total_views"], ascending=[True, False])
            [["most_viewed_rank", "unified_category", "total_views", "view_share_pct"]]
            .reset_index(drop=True)
            .rename(
                columns={
                    "most_viewed_rank": "Rank",
                    "unified_category": "Most_Watched_Category",
                    "total_views": "Most_Watched_Views",
                    "view_share_pct": "View_Share_Pct",
                }
            )
        )
        tr = (
            grp.sort_values(["trending_rank_order", "content_items"], ascending=[True, False])
            [["unified_category", "avg_trending_rank", "top10_trending_items", "content_items"]]
            .reset_index(drop=True)
            .rename(
                columns={
                    "unified_category": "Trending_Category",
                    "avg_trending_rank": "Avg_Trend_Pos",
                    "top10_trending_items": "Top10_Trending_Items",
                    "content_items": "Trending_Items_Count",
                }
            )
        )
        combined = pd.concat([mv, tr], axis=1)
        combined.insert(0, "Region", region_name)
        frames.append(combined)

    return pd.concat(frames, ignore_index=True)


def get_top_creators(
    db_path: Path,
    scope: str = "world",
    category: str | None = None,
    platform: str | None = None,
    continent: str | None = None,
    country_code: str | None = None,
    year: int | None = None,
    limit: int = 50,
) -> pd.DataFrame:
    """Return top creators ranked by total viewership, filterable by geography, category, platform, and year."""
    filters: list[str] = ["COALESCE(NULLIF(creator_name, ''), 'Unknown') <> 'Unknown'"]
    params: list[Any] = []

    if scope == "india":
        filters.append("country_code = 'IN'")
    elif country_code and country_code.lower() != "all":
        filters.append("country_code = ?")
        params.append(country_code.upper())
    elif continent and continent.lower() != "all":
        filters.append("continent = ?")
        params.append(continent)

    if platform and platform.lower() != "all":
        filters.append("platform = ?")
        params.append(platform.lower())
    if category and category.lower() != "all":
        filters.append("unified_category = ?")
        params.append(category)
    if year is not None:
        filters.append("published_year = ?")
        params.append(int(year))

    where_sql = "WHERE " + " AND ".join(filters)
    sql = f"""
    WITH base AS (
        SELECT
            creator_name,
            platform,
            country_code,
            country_name,
            continent,
            unified_category,
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            ROUND(AVG(views), 0) AS avg_views_per_item,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments,
            SUM(shares) AS total_shares,
            MIN(published_at) AS earliest_post,
            MAX(published_at) AS latest_post
        FROM vw_content_enriched
        {where_sql}
        GROUP BY creator_name, platform, country_code, country_name, continent, unified_category
    )
    SELECT
        creator_name,
        platform,
        country_code,
        country_name,
        continent,
        unified_category,
        content_items,
        total_views,
        avg_views_per_item,
        ROUND(total_views * 100.0 / NULLIF(SUM(total_views) OVER (), 0), 2) AS view_share_pct,
        total_likes,
        total_comments,
        ROUND((total_likes + total_comments + total_shares) * 100.0 / NULLIF(total_views, 0), 3)
            AS engagement_rate_pct,
        earliest_post,
        latest_post
    FROM base
    ORDER BY total_views DESC
    LIMIT ?;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params + [limit]).df()


def get_historical_yearly_stats(
    db_path: Path,
    scope: str = "world",
    group_by: str = "year_category",
    platform: str | None = None,
    continent: str | None = None,
) -> pd.DataFrame:
    """Return multi-year historical viewership stats across years (2017-2026)."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent)
    extra = "published_year IS NOT NULL"
    where_full = f"{where_sql} AND {extra}" if where_sql else f"WHERE {extra}"

    geo_col = (
        "continent AS region"
        if scope == "continent"
        else ("'India' AS region" if scope == "india" else "'World' AS region")
    )
    geo_group = ["continent"] if scope == "continent" else []

    if group_by == "year_only":
        dims = ["published_year"]
    elif group_by == "year_format":
        dims = ["published_year", "content_format"]
    else:
        dims = ["published_year", "unified_category"]

    group_sql = ", ".join(geo_group + dims)
    dim_select = ", ".join(dims)
    part_cols = (["region"] if scope == "continent" else []) + ["published_year"]
    part_sql = ", ".join(part_cols)

    sql = f"""
    WITH base AS (
        SELECT
            {geo_col},
            {dim_select},
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            ROUND(AVG(views), 0) AS avg_views_per_item,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments,
            SUM(CASE WHEN content_format = 'short_video' THEN views ELSE 0 END) AS short_views
        FROM vw_content_enriched
        {where_full}
        GROUP BY {group_sql}
    )
    SELECT
        region,
        {dim_select},
        content_items,
        total_views,
        avg_views_per_item,
        ROUND(total_views * 100.0 / NULLIF(SUM(total_views) OVER (PARTITION BY {part_sql}), 0), 2)
            AS yearly_view_share_pct,
        ROUND(short_views * 100.0 / NULLIF(total_views, 0), 2) AS short_video_share_pct,
        ROUND((total_likes + total_comments) * 100.0 / NULLIF(total_views, 0), 3) AS engagement_rate_pct
    FROM base
    ORDER BY published_year ASC, region ASC, total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_scitech_topic_stats(
    db_path: Path,
    scope: str = "world",
    platform: str | None = None,
    continent: str | None = None,
    by_year: bool = False,
) -> pd.DataFrame:
    """Aggregate most-watched topics inside Science & Tech."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent)
    sci_filter = "unified_category = 'Science & Tech'"
    where_full = f"{where_sql} AND {sci_filter}" if where_sql else f"WHERE {sci_filter}"

    geo_col = (
        "continent AS region"
        if scope == "continent"
        else ("'India' AS region" if scope == "india" else "'World' AS region")
    )
    geo_group = ["continent"] if scope == "continent" else []
    year_col = ["published_year"] if by_year else []
    group_sql = ", ".join(geo_group + year_col + ["COALESCE(NULLIF(topic_label, ''), 'General Tech')"])
    year_select = "published_year," if by_year else ""
    part_cols = (["region"] if scope == "continent" else []) + (["published_year"] if by_year else [])
    over_sql = f"OVER (PARTITION BY {', '.join(part_cols)})" if part_cols else "OVER ()"

    sql = f"""
    WITH base AS (
        SELECT
            {geo_col},
            {year_select}
            COALESCE(NULLIF(topic_label, ''), 'General Tech') AS topic_label,
            COUNT(*) AS content_items,
            SUM(views) AS total_views,
            ROUND(AVG(views), 0) AS avg_views_per_item,
            SUM(likes) AS total_likes,
            SUM(comments_count) AS total_comments
        FROM vw_content_enriched
        {where_full}
        GROUP BY {group_sql}
    )
    SELECT
        region,
        {year_select}
        topic_label,
        content_items,
        total_views,
        avg_views_per_item,
        ROUND(total_views * 100.0 / NULLIF(SUM(total_views) {over_sql}, 0), 2) AS topic_view_share_pct,
        ROUND((total_likes + total_comments) * 100.0 / NULLIF(total_views, 0), 3) AS engagement_rate_pct
    FROM base
    ORDER BY {'published_year ASC, ' if by_year else ''}total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_scitech_top_items(
    db_path: Path,
    scope: str = "world",
    topic_label: str | None = None,
    platform: str | None = None,
    limit: int = 100,
) -> pd.DataFrame:
    """Return top-viewed Science & Tech videos/posts filtered by topic."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform)
    filters = ["unified_category = 'Science & Tech'"]
    if topic_label and topic_label.lower() != "all":
        filters.append("COALESCE(NULLIF(topic_label, ''), 'General Tech') = ?")
        params.append(topic_label)
    extra = " AND ".join(filters)
    where_full = f"{where_sql} AND {extra}" if where_sql else f"WHERE {extra}"

    sql = f"""
    SELECT
        platform,
        country_code,
        country_name,
        published_year,
        COALESCE(NULLIF(topic_label, ''), 'General Tech') AS topic_label,
        content_format,
        creator_name,
        title,
        views,
        likes,
        comments_count,
        engagement_rate_pct,
        published_at
    FROM vw_content_enriched
    {where_full}
    ORDER BY views DESC
    LIMIT ?;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params + [limit]).df()


def get_meta_performance_summary(
    db_path: Path,
    platform: str,
    scope: str = "world",
    group_by: str = "format",
    continent: str | None = None,
    year: int | None = None,
) -> pd.DataFrame:
    """Analyze Meta (Facebook/Instagram) by Views, Likes, Comments, Shares, and Format."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent, year=year)
    geo_col = (
        "continent AS region"
        if scope == "continent"
        else ("'India' AS region" if scope == "india" else "'World' AS region")
    )
    geo_group = ["continent"] if scope == "continent" else []

    format_case = (
        "CASE content_format "
        "WHEN 'short_video' THEN 'Reels / Short Video' "
        "WHEN 'long_video' THEN 'Long Video' "
        "ELSE 'Image / Carousel Post' END"
    )

    if group_by == "category":
        select_dims = ["unified_category"]
        group_dims = ["unified_category"]
    elif group_by == "category_format":
        select_dims = ["unified_category", f"{format_case} AS format_label"]
        group_dims = ["unified_category", "content_format"]
    else:
        select_dims = [f"{format_case} AS format_label"]
        group_dims = ["content_format"]

    select_sql = ", ".join(select_dims)
    group_sql = ", ".join(geo_group + group_dims)
    part_clause = "OVER (PARTITION BY region)" if scope == "continent" else "OVER ()"
    rank_part = "PARTITION BY region " if scope == "continent" else ""

    sql = f"""
    WITH base AS (
        SELECT
            {geo_col},
            {select_sql},
            COUNT(*) AS items_count,
            COUNT(*) FILTER (WHERE views > 0) AS video_items_with_views,
            SUM(views) AS total_views,
            ROUND(COALESCE(AVG(views) FILTER (WHERE views > 0), 0), 0) AS avg_views_per_video,
            SUM(likes) AS total_likes,
            ROUND(AVG(likes), 0) AS avg_likes_per_item,
            SUM(comments_count) AS total_comments,
            ROUND(AVG(comments_count), 0) AS avg_comments_per_item,
            SUM(shares) AS total_shares,
            ROUND(AVG(shares), 0) AS avg_shares_per_item,
            SUM(likes + comments_count + shares) AS total_engagement,
            ROUND(AVG(likes + comments_count + shares), 0) AS avg_engagement_per_item,
            ROUND(
                SUM(CASE WHEN views > 0 THEN likes + comments_count + shares ELSE 0 END) * 100.0
                / NULLIF(SUM(views), 0),
                3
            ) AS engagement_rate_on_views_pct
        FROM vw_content_enriched
        {where_sql}
        GROUP BY {group_sql}
    )
    SELECT
        *,
        ROUND(total_views * 100.0 / NULLIF(SUM(total_views) {part_clause}, 0), 2) AS view_share_pct,
        ROUND(total_engagement * 100.0 / NULLIF(SUM(total_engagement) {part_clause}, 0), 2)
            AS engagement_share_pct,
        DENSE_RANK() OVER ({rank_part}ORDER BY total_views DESC) AS rank_by_views,
        DENSE_RANK() OVER ({rank_part}ORDER BY total_engagement DESC) AS rank_by_engagement
    FROM base
    ORDER BY region, total_engagement DESC, total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_meta_top_items(
    db_path: Path,
    platform: str,
    scope: str = "world",
    sort_by: str = "engagement",
    continent: str | None = None,
    year: int | None = None,
    limit: int = 50,
) -> pd.DataFrame:
    """Return top Facebook or Instagram items sorted by views, likes, comments, shares, or engagement."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, continent=continent, year=year)
    sort_map = {
        "views": "views DESC, (likes + comments_count + shares) DESC",
        "likes": "likes DESC, views DESC",
        "comments": "comments_count DESC, likes DESC",
        "shares": "shares DESC, likes DESC",
        "engagement": "(likes + comments_count + shares) DESC, views DESC",
    }
    order_clause = sort_map.get(sort_by, sort_map["engagement"])
    sql = f"""
    SELECT
        continent,
        country_code,
        country_name,
        unified_category,
        CASE content_format
            WHEN 'short_video' THEN 'Reels / Short Video'
            WHEN 'long_video' THEN 'Long Video'
            ELSE 'Image / Carousel Post'
        END AS format_label,
        creator_name,
        title,
        views,
        likes,
        comments_count,
        shares,
        (likes + comments_count + shares) AS total_engagement,
        engagement_rate_pct,
        published_at
    FROM vw_content_enriched
    {where_sql}
    ORDER BY {order_clause}
    LIMIT ?;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params + [limit]).df()


def get_yearly_cohort_assessment(
    db_path: Path,
    scope: str = "world",
    top_n: int | None = None,
    year: int | None = None,
    platform: str | None = None,
) -> pd.DataFrame:
    """Assess Most Viewed, Most Liked, Most Shared, and Most Engaged cohorts by category per year.

    When top_n is None (or <= 0), uses all available items in each year.
    """
    filters: list[str] = ["published_year IS NOT NULL"]
    params: list[Any] = []
    if scope == "india":
        filters.append("country_code = 'IN'")
    if year is not None:
        filters.append("published_year = ?")
        params.append(int(year))
    if platform and platform.lower() != "all":
        filters.append("platform = ?")
        params.append(platform.lower())

    where_sql = "WHERE " + " AND ".join(filters)
    region_label = "'India'" if scope == "india" else "'World'"
    use_cap = top_n is not None and top_n > 0
    cap_viewed = "WHERE rn_viewed <= ?" if use_cap else ""
    cap_liked = "WHERE rn_liked <= ?" if use_cap else ""
    cap_shared = "WHERE rn_shared <= ? AND shares > 0" if use_cap else "WHERE shares > 0"
    cap_engaged = "WHERE rn_engaged <= ?" if use_cap else ""
    cap_params = [top_n, top_n, top_n, top_n] if use_cap else []

    sql = f"""
    WITH base AS (
        SELECT
            published_year,
            unified_category,
            content_format,
            views,
            likes,
            shares,
            comments_count,
            (likes + comments_count + shares) AS engagement,
            ROW_NUMBER() OVER (PARTITION BY published_year ORDER BY views DESC, (likes + comments_count + shares) DESC) AS rn_viewed,
            ROW_NUMBER() OVER (PARTITION BY published_year ORDER BY likes DESC, views DESC) AS rn_liked,
            ROW_NUMBER() OVER (PARTITION BY published_year ORDER BY shares DESC, (likes + comments_count) DESC) AS rn_shared,
            ROW_NUMBER() OVER (PARTITION BY published_year ORDER BY (likes + comments_count + shares) DESC, views DESC) AS rn_engaged
        FROM vw_content_enriched
        {where_sql}
    ),
    unioned AS (
        SELECT 'Most Viewed' AS cohort, published_year, unified_category, content_format, views, likes, shares, comments_count, engagement
        FROM base {cap_viewed}
        UNION ALL
        SELECT 'Most Liked' AS cohort, published_year, unified_category, content_format, views, likes, shares, comments_count, engagement
        FROM base {cap_liked}
        UNION ALL
        SELECT 'Most Shared' AS cohort, published_year, unified_category, content_format, views, likes, shares, comments_count, engagement
        FROM base {cap_shared}
        UNION ALL
        SELECT 'Most Engaged' AS cohort, published_year, unified_category, content_format, views, likes, shares, comments_count, engagement
        FROM base {cap_engaged}
    ),
    agg AS (
        SELECT
            {region_label} AS region,
            published_year,
            cohort,
            unified_category,
            COUNT(*) AS items_in_cohort,
            SUM(views) AS total_views,
            SUM(likes) AS total_likes,
            SUM(shares) AS total_shares,
            SUM(comments_count) AS total_comments,
            SUM(engagement) AS total_engagement,
            COUNT(*) FILTER (WHERE content_format = 'short_video') AS reels_short_items,
            COUNT(*) FILTER (WHERE content_format = 'long_video') AS long_video_items,
            COUNT(*) FILTER (WHERE content_format = 'post') AS post_items
        FROM unioned
        GROUP BY published_year, cohort, unified_category
    )
    SELECT
        region,
        published_year,
        cohort,
        unified_category,
        items_in_cohort,
        ROUND(items_in_cohort * 100.0 / NULLIF(SUM(items_in_cohort) OVER (PARTITION BY published_year, cohort), 0), 2)
            AS cohort_item_share_pct,
        total_views,
        ROUND(total_views * 100.0 / NULLIF(SUM(total_views) OVER (PARTITION BY published_year, cohort), 0), 2)
            AS view_share_pct,
        total_likes,
        ROUND(total_likes * 100.0 / NULLIF(SUM(total_likes) OVER (PARTITION BY published_year, cohort), 0), 2)
            AS like_share_pct,
        total_shares,
        ROUND(total_shares * 100.0 / NULLIF(SUM(total_shares) OVER (PARTITION BY published_year, cohort), 0), 2)
            AS share_share_pct,
        total_comments,
        total_engagement,
        ROUND(total_engagement * 100.0 / NULLIF(SUM(total_engagement) OVER (PARTITION BY published_year, cohort), 0), 2)
            AS engagement_share_pct,
        reels_short_items,
        long_video_items,
        post_items
    FROM agg
    ORDER BY published_year DESC, cohort, total_engagement DESC, total_views DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params + cap_params).df()


def get_yearly_cohort_winners(
    db_path: Path,
    scope: str = "world",
    top_n: int | None = None,
    platform: str | None = None,
) -> pd.DataFrame:
    """Return #1 winning category per year for Most Viewed, Most Liked, Most Shared, and Most Engaged."""
    df = get_yearly_cohort_assessment(db_path, scope=scope, top_n=top_n, platform=platform)
    if df.empty:
        return df

    metric_col = {
        "Most Viewed": "total_views",
        "Most Liked": "total_likes",
        "Most Shared": "total_shares",
        "Most Engaged": "total_engagement",
    }
    rows: list[dict[str, Any]] = []
    for (region, yr), grp in df.groupby(["region", "published_year"], sort=False):
        entry: dict[str, Any] = {"region": region, "published_year": int(yr)}
        for cohort_name in ("Most Viewed", "Most Liked", "Most Shared", "Most Engaged"):
            sub = grp[grp["cohort"] == cohort_name]
            if sub.empty:
                entry[f"{cohort_name}_Top_Category"] = "No Share Data" if cohort_name == "Most Shared" else "-"
                entry[f"{cohort_name}_Items"] = 0
            else:
                top_row = sub.sort_values(metric_col[cohort_name], ascending=False).iloc[0]
                entry[f"{cohort_name}_Top_Category"] = top_row["unified_category"]
                entry[f"{cohort_name}_Items"] = int(sub["items_in_cohort"].sum())
        rows.append(entry)

    return pd.DataFrame(rows).sort_values("published_year", ascending=False).reset_index(drop=True)


def get_sample_coverage(
    db_path: Path,
    platform: str | None = None,
    scope: str = "world",
    year: int | None = None,
) -> dict[str, Any]:
    """Return sample size, unique creator count, country coverage, and date span for integrity checks."""
    where_sql, params = _build_scope_where(scope=scope, platform=platform, year=year)
    sql = f"""
    SELECT
        COUNT(*) AS items_count,
        COUNT(DISTINCT NULLIF(creator_name, '')) AS unique_creators,
        COUNT(DISTINCT country_code) AS countries_covered,
        MIN(published_at) AS min_published,
        MAX(published_at) AS max_published
    FROM vw_content_enriched
    {where_sql};
    """
    with get_connection(db_path, read_only=True) as con:
        row = con.execute(sql, params).fetchone()
    if not row:
        return {
            "items_count": 0,
            "unique_creators": 0,
            "countries_covered": 0,
            "min_published": None,
            "max_published": None,
        }
    return {
        "items_count": int(row[0] or 0),
        "unique_creators": int(row[1] or 0),
        "countries_covered": int(row[2] or 0),
        "min_published": str(row[3])[:10] if row[3] else None,
        "max_published": str(row[4])[:10] if row[4] else None,
    }


def get_official_meta_wvcr(
    db_path: Path,
    year: int | None = None,
    annual_summary: bool = False,
) -> pd.DataFrame:
    """Return Meta Widely Viewed Content Report (2022-2026) quarterly or yearly averages."""
    where_sql = "WHERE year = ?" if year is not None else ""
    params = [int(year)] if year is not None else []
    if annual_summary:
        sql = f"""
        SELECT
            year,
            COUNT(*) AS quarters_reported,
            ROUND(AVG(recommended_unconnected_pct), 2) AS avg_recommended_unconnected_pct,
            ROUND(AVG(groups_joined_pct), 2) AS avg_groups_joined_pct,
            ROUND(AVG(native_no_links_pct), 2) AS avg_native_no_links_pct,
            ROUND(AVG(with_links_pct), 2) AS avg_with_links_pct,
            ROUND(AVG(friends_followed_pct), 2) AS avg_friends_followed_pct,
            ROUND(AVG(pages_followed_pct), 2) AS avg_pages_followed_pct,
            MIN(scope) AS scope,
            MIN(source_report) AS source_report
        FROM official_meta_wvcr
        {where_sql}
        GROUP BY year
        ORDER BY year ASC;
        """
    else:
        sql = f"""
        SELECT *
        FROM official_meta_wvcr
        {where_sql}
        ORDER BY year ASC, quarter ASC;
        """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_official_meta_insights(
    db_path: Path,
    platform: str | None = None,
    region: str | None = None,
) -> pd.DataFrame:
    """Return verified Meta Newsroom, Meta/IPSOS India, and Meta Earnings disclosures."""
    filters: list[str] = []
    params: list[str] = []
    if platform and platform.lower() != "all":
        filters.append("platform = ?")
        params.append(platform.lower())
    if region and region.lower() != "all":
        filters.append("LOWER(region) = ?")
        params.append(region.lower())
    where_sql = ("WHERE " + " AND ".join(filters)) if filters else ""
    sql = f"""
    SELECT
        platform,
        region,
        report_year,
        metric_category,
        metric_name,
        metric_value,
        unit,
        source_name,
        notes
    FROM official_meta_platform_insights
    {where_sql}
    ORDER BY report_year DESC, region, metric_category, metric_value DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_google_trends_timeseries(
    db_path: Path,
    scope: str = "India",
    timeframe: str = "5 Years (2021-2026)",
    year: int | None = None,
    platform: str = "instagram",
) -> pd.DataFrame:
    """Return Google Trends search interest time series across categories for a platform."""
    filters = ["platform = ?", "scope = ?", "timeframe = ?"]
    params: list[Any] = [platform.lower(), scope, timeframe]
    if year is not None:
        filters.append("year = ?")
        params.append(int(year))
    where_sql = "WHERE " + " AND ".join(filters)
    sql = f"""
    SELECT dt, year, category, interest_score, source_file
    FROM google_trends_timeseries
    {where_sql}
    ORDER BY dt ASC, interest_score DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_google_trends_category_summary(
    db_path: Path,
    scope: str = "India",
    timeframe: str = "5 Years (2021-2026)",
    year: int | None = None,
    platform: str = "instagram",
) -> pd.DataFrame:
    """Return average and peak Google Trends interest per category for a platform."""
    filters = ["platform = ?", "scope = ?", "timeframe = ?"]
    params: list[Any] = [platform.lower(), scope, timeframe]
    if year is not None:
        filters.append("year = ?")
        params.append(int(year))
    where_sql = "WHERE " + " AND ".join(filters)
    sql = f"""
    SELECT
        category,
        COUNT(*) AS periods_count,
        ROUND(AVG(interest_score), 2) AS avg_search_interest,
        MAX(interest_score) AS peak_search_interest,
        MIN(interest_score) AS min_search_interest
    FROM google_trends_timeseries
    {where_sql}
    GROUP BY category
    ORDER BY avg_search_interest DESC, peak_search_interest DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, params).df()


def get_google_trends_regions(
    db_path: Path,
    timeframe: str = "5 Years (2021-2026)",
    scope: str = "India",
    platform: str = "instagram",
) -> pd.DataFrame:
    """Return Google Trends state/region category share (%) table for a platform."""
    sql = """
    SELECT region, category, share_pct, source_file
    FROM google_trends_regions
    WHERE platform = ? AND scope = ? AND timeframe = ?
    ORDER BY region, share_pct DESC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, [platform.lower(), scope, timeframe]).df()


def get_google_trends_related(
    db_path: Path,
    search_kind: str = "rising",
    item_type: str = "queries",
    scope: str = "India",
    platform: str = "instagram",
) -> pd.DataFrame:
    """Return Google Trends rising/top related queries or topics for a platform."""
    sql = """
    SELECT term, search_interest, increase_label, timeframe, source_file
    FROM google_trends_related
    WHERE platform = ? AND scope = ? AND search_kind = ? AND item_type = ?
    ORDER BY search_interest DESC, term ASC;
    """
    with get_connection(db_path, read_only=True) as con:
        return con.execute(sql, [platform.lower(), scope, search_kind, item_type]).df()


def get_google_trends_timeframes(
    db_path: Path,
    scope: str = "India",
    platform: str = "instagram",
) -> list[str]:
    """Return sorted distinct Google Trends timeframes available for a platform and scope."""
    sql = """
    SELECT DISTINCT timeframe
    FROM google_trends_timeseries
    WHERE platform = ? AND scope = ?
    ORDER BY timeframe ASC;
    """
    with get_connection(db_path, read_only=True) as con:
        df = con.execute(sql, [platform.lower(), scope]).df()
    return [str(x) for x in df["timeframe"].tolist()] if not df.empty else ["5 Years (2021-2026)"]






