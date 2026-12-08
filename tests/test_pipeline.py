"""End-to-end tests for DuckDB schema, collectors, Haiku analyzer, queries, and Excel export."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import openpyxl

import httpx

from src.analytics.excel_export import export_excel_report, export_india_excel_report
from src.analytics.queries import (
    get_age_group_stats,
    get_comments_summary,
    get_continent_category_stats,
    get_country_category_stats,
    get_google_trends_category_summary,
    get_google_trends_regions,
    get_google_trends_related,
    get_google_trends_timeseries,
    get_historical_yearly_stats,
    get_india_language_stats,
    get_meta_performance_summary,
    get_meta_top_items,
    get_official_meta_insights,
    get_official_meta_wvcr,
    get_platform_summary,
    get_platform_years,
    get_ranked_content_comparison,
    get_sample_coverage,
    get_scitech_topic_stats,
    get_top_creators,
    get_trending_vs_most_viewed_summary,
    get_world_category_stats,
    get_yearly_cohort_assessment,
    get_yearly_cohort_winners,
)
from src.collectors.apify_social import collect_apify_facebook, collect_apify_instagram
from src.collectors.demo_seed import seed_demo_data
from src.collectors.facebook import collect_facebook_pages
from src.collectors.meta_templates import import_social_csv
from src.collectors.youtube import parse_iso_duration_seconds
from src.config import BASE_DIR
from src.db import get_connection, init_db
from src.nlp.comment_analyzer import analyze_pending_comments
from src.nlp.content_classifier import classify_content_age_groups, classify_scitech_topics


class _FakeAnthropicMessages:
    def create(self, **kwargs):
        user_msg = kwargs["messages"][0]["content"]
        lines = [ln for ln in user_msg.splitlines()[1:] if ":" in ln]
        payload = []
        for ln in lines:
            idx = int(ln.split(":", 1)[0].strip())
            payload.append(
                {
                    "id": idx,
                    "lang": "hi-en",
                    "sentiment": "positive",
                    "score": 0.85,
                    "intent": "praise",
                }
            )
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            usage=SimpleNamespace(input_tokens=200, output_tokens=120),
        )


class _FakeAnthropicClient:
    def __init__(self) -> None:
        self.messages = _FakeAnthropicMessages()


def test_parse_iso_duration():
    assert parse_iso_duration_seconds("PT45S") == 45
    assert parse_iso_duration_seconds("PT3M15S") == 195
    assert parse_iso_duration_seconds("PT1H2M5S") == 3725
    assert parse_iso_duration_seconds(None) == 0


def test_end_to_end_demo_analytics_and_excel(tmp_path: Path):
    db_path = tmp_path / "test.duckdb"
    init_db(db_path)

    res = seed_demo_data(db_path, seed=7, leave_comments_pending=False)
    assert res["content_rows"] > 100
    assert res["comment_rows"] > 500

    ig_res = import_social_csv(BASE_DIR / "data" / "templates" / "instagram_sample.csv", "instagram", db_path)
    fb_res = import_social_csv(BASE_DIR / "data" / "templates" / "facebook_sample.csv", "facebook", db_path)
    assert ig_res["posts_saved"] == 2
    assert fb_res["posts_saved"] == 2

    world_df = get_world_category_stats(db_path)
    assert not world_df.empty
    assert round(float(world_df["world_view_share_pct"].sum()), 1) == 100.0

    cont_df = get_continent_category_stats(db_path)
    assert set(cont_df["continent"].unique()) == {
        "Asia",
        "North America",
        "Europe",
        "South America",
        "Africa",
        "Oceania",
    }

    india_df = get_country_category_stats(db_path, country_code="IN")
    assert not india_df.empty
    assert set(india_df["country_code"].unique()) == {"IN"}

    plat_df = get_platform_summary(db_path)
    assert set(plat_df["platform"].unique()) == {"youtube", "instagram", "facebook"}

    cm_cont = get_comments_summary(db_path, group_by="continent")
    assert not cm_cont.empty
    assert "like_weighted_sentiment" in cm_cont.columns

    xlsx_path = tmp_path / "report.xlsx"
    export_excel_report(db_path, xlsx_path)
    assert xlsx_path.exists()

    wb = openpyxl.load_workbook(xlsx_path)
    assert "World_Categories" in wb.sheetnames
    assert "Continent_Categories" in wb.sheetnames
    assert "Country_Categories" in wb.sheetnames
    assert "Comments_By_Continent" in wb.sheetnames
    assert "India_MV_vs_Trend_Cat" in wb.sheetnames
    assert "Continent_MV_vs_Trend_Cat" in wb.sheetnames
    assert "World_MV_vs_Trend_Type" in wb.sheetnames
    assert "SideBySide_India" in wb.sheetnames
    assert "SideBySide_World" in wb.sheetnames
    assert "SideBySide_Continents" in wb.sheetnames

    for scope in ("india", "continent", "world"):
        for group_by in ("category", "content_type", "both"):
            comp = get_trending_vs_most_viewed_summary(db_path, scope=scope, group_by=group_by)
            assert not comp.empty
            assert "most_viewed_rank" in comp.columns
            assert "trending_rank_order" in comp.columns
            assert "trending_vs_views_delta" in comp.columns

    in_ranked = get_ranked_content_comparison(db_path, scope="india", sort_by="most_viewed")
    assert not in_ranked.empty
    assert set(in_ranked["country_code"].unique()) == {"IN"}

    in_langs = get_india_language_stats(db_path)
    assert not in_langs.empty

    in_xlsx = tmp_path / "india_report.xlsx"
    export_india_excel_report(db_path, in_xlsx)
    assert in_xlsx.exists()
    in_wb = openpyxl.load_workbook(in_xlsx)
    assert "India_Category_Comparison" in in_wb.sheetnames
    assert "India_SideBySide_Ranks" in in_wb.sheetnames
    assert "India_ContentType_Compare" in in_wb.sheetnames
    assert "India_Most_Viewed_Items" in in_wb.sheetnames
    assert "India_Trending_Items" in in_wb.sheetnames


def test_comment_analyzer_batching_and_prefilter(tmp_path: Path):
    db_path = tmp_path / "nlp.duckdb"
    init_db(db_path)

    with get_connection(db_path) as con:
        con.execute(
            """
            INSERT INTO fact_content (
                content_pk, platform, platform_content_id, country_code,
                unified_category, content_format, views, collected_at
            ) VALUES ('yt:IN:v1', 'youtube', 'v1', 'IN', 'Music', 'short_video', 10000, CURRENT_TIMESTAMP)
            """
        )
        con.execute(
            """
            INSERT INTO fact_comments (comment_pk, content_pk, platform, country_code, comment_text, comment_likes)
            VALUES
                ('c1', 'yt:IN:v1', 'youtube', 'IN', '🔥🔥🔥', 50),
                ('c2', 'yt:IN:v1', 'youtube', 'IN', 'Check my channel https://spam.example', 1),
                ('c3', 'yt:IN:v1', 'youtube', 'IN', 'Bhai mast gaana hai!', 120)
            """
        )

    summary = analyze_pending_comments(
        db_path=db_path,
        anthropic_api_key="dummy",
        model="claude-haiku-5-5",
        batch_size=10,
        client=_FakeAnthropicClient(),
    )
    assert summary["total_pending"] == 3
    assert summary["local_filtered"] == 2
    assert summary["llm_analyzed"] == 1
    assert summary["estimated_cost_usd"] > 0


def test_facebook_graph_collector(tmp_path: Path):
    db_path = tmp_path / "fb.duckdb"
    init_db(db_path)

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/me/accounts" in url:
            return httpx.Response(200, json={"data": [{"id": "12345", "access_token": "page_tok"}]})
        if "/12345/posts" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "12345_999",
                            "message": "India vs Australia match highlights",
                            "created_time": "2026-12-01T14:00:00+0000",
                            "permalink_url": "https://www.facebook.com/reel/999",
                            "shares": {"count": 120},
                            "reactions": {"summary": {"total_count": 4500}},
                            "comments": {"summary": {"total_count": 2}},
                            "attachments": {"data": [{"media_type": "video"}]},
                        }
                    ]
                },
            )
        if "/12345_999/comments" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "c_fb_1",
                            "message": "What a thrilling match!",
                            "created_time": "2026-12-01T14:15:00+0000",
                            "like_count": 35,
                            "comment_count": 3,
                        }
                    ]
                },
            )
        return httpx.Response(404, json={})

    mock_client = httpx.Client(transport=httpx.MockTransport(_handler))
    res = collect_facebook_pages(
        access_token="user_tok",
        db_path=db_path,
        pages=[
            {
                "page_id": "12345",
                "page_name": "India Cricket",
                "country_code": "IN",
                "raw_category": "sports",
                "language": "en",
            }
        ],
        client=mock_client,
    )
    assert res["posts_saved"] == 1
    assert res["comments_saved"] == 1

    with get_connection(db_path) as con:
        row = con.execute(
            "SELECT platform, country_code, unified_category, content_format, shares FROM fact_content"
        ).fetchone()
        assert row == ("facebook", "IN", "Sports", "short_video", 120)


def test_apify_facebook_and_instagram_collectors(tmp_path: Path):
    db_path = tmp_path / "apify.duckdb"
    init_db(db_path)

    def _apify_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "/acts/apify~instagram-scraper/runs" in url:
            return httpx.Response(201, json={"data": {"id": "run_ig", "status": "SUCCEEDED"}})
        if "/actor-runs/run_ig/dataset/items" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "shortCode": "IG_ABC1",
                        "inputUrl": "https://www.instagram.com/tseries.official/",
                        "ownerUsername": "tseries.official",
                        "caption": "New Hindi hit song reel!",
                        "type": "Video",
                        "productType": "clips",
                        "videoPlayCount": 950000,
                        "likesCount": 62000,
                        "commentsCount": 410,
                        "timestamp": "2026-12-03T12:00:00.000Z",
                        "latestComments": [
                            {
                                "id": "ig_c1",
                                "text": "Bahut badhiya gaana hai!",
                                "likesCount": 42,
                                "ownerUsername": "fan1",
                            }
                        ],
                    },
                    {
                        "error": "restricted_page",
                        "inputUrl": "https://www.instagram.com/tseries.official/",
                    },
                ],
            )
        if "/acts/apify~facebook-posts-scraper/runs" in url:
            return httpx.Response(201, json={"data": {"id": "run_fb", "status": "SUCCEEDED"}})
        if "/actor-runs/run_fb/dataset/items" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "postId": "FB_POST_1",
                        "url": "https://www.facebook.com/IndianCricketTeam/posts/FB_POST_1",
                        "facebookUrl": "https://www.facebook.com/IndianCricketTeam/",
                        "pageName": "Indian Cricket Team",
                        "text": "Match highlights from Mumbai",
                        "isVideo": True,
                        "viewsCount": 1400000,
                        "likes": 85000,
                        "comments": 1200,
                        "shares": 3400,
                        "time": "2026-12-03T15:00:00.000Z",
                    }
                ],
            )
        if "/acts/apify~facebook-comments-scraper/runs" in url:
            return httpx.Response(201, json={"data": {"id": "run_fb_c", "status": "SUCCEEDED"}})
        if "/actor-runs/run_fb_c/dataset/items" in url:
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "fb_c1",
                        "facebookUrl": "https://www.facebook.com/IndianCricketTeam/posts/FB_POST_1",
                        "text": "What a win India!",
                        "likesCount": 99,
                    }
                ],
            )
        return httpx.Response(404, json=[])

    mock_http = httpx.Client(transport=httpx.MockTransport(_apify_handler))

    ig_res = collect_apify_instagram(
        api_token="apify_tok",
        db_path=db_path,
        sources=[
            {
                "url": "https://www.instagram.com/tseries.official/",
                "name": "T-Series",
                "country_code": "IN",
                "raw_category": "music",
                "language": "hi",
            }
        ],
        client=mock_http,
    )
    assert ig_res["posts_saved"] == 1
    assert ig_res["comments_saved"] == 1

    fb_res = collect_apify_facebook(
        api_token="apify_tok",
        db_path=db_path,
        sources=[
            {
                "url": "https://www.facebook.com/IndianCricketTeam/",
                "name": "Indian Cricket Team",
                "country_code": "IN",
                "raw_category": "sports",
                "language": "en",
            }
        ],
        client=mock_http,
    )
    assert fb_res["posts_saved"] == 1
    assert fb_res["comments_saved"] == 1

    with get_connection(db_path) as con:
        rows = con.execute(
            "SELECT platform, unified_category, content_format, views FROM fact_content ORDER BY platform"
        ).fetchall()
    assert rows == [
        ("facebook", "Sports", "long_video", 1400000),
        ("instagram", "Music", "short_video", 950000),
    ]


class _FakeAgeMessages:
    def create(self, **kwargs):
        user_msg = kwargs["messages"][0]["content"]
        lines = [ln for ln in user_msg.splitlines()[1:] if ":" in ln]
        payload = [{"id": int(ln.split(":", 1)[0].strip()), "age_group": "Teens & Gen Z (13-24)"} for ln in lines]
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            usage=SimpleNamespace(input_tokens=150, output_tokens=80),
        )


def test_content_age_classifier_and_age_queries(tmp_path: Path):
    db_path = tmp_path / "age.duckdb"
    init_db(db_path)

    with get_connection(db_path) as con:
        con.execute(
            """
            INSERT INTO fact_content (
                content_pk, platform, platform_content_id, country_code,
                title, creator_name, unified_category, content_format,
                target_age_group, views, collected_at
            ) VALUES (
                'yt:IN:g1', 'youtube', 'g1', 'IN',
                'BGMI Pro Clutch Gameplay', 'GamerIN', 'Gaming', 'short_video',
                'General (13+)', 500000, CURRENT_TIMESTAMP
            )
            """
        )

    res = classify_content_age_groups(
        db_path=db_path,
        anthropic_api_key="dummy",
        model="claude-haiku-5-5",
        client=SimpleNamespace(messages=_FakeAgeMessages()),
    )
    assert res["classified"] == 1

    age_df = get_age_group_stats(db_path, scope="india", group_by="age_category")
    assert not age_df.empty
    assert age_df.iloc[0]["target_age_group"] == "Teens & Gen Z (13-24)"


class _FakeTopicMessages:
    def create(self, **kwargs):
        user_msg = kwargs["messages"][0]["content"]
        lines = [ln for ln in user_msg.splitlines()[1:] if ":" in ln]
        payload = [{"id": int(ln.split(":", 1)[0].strip()), "topic": "AI & Machine Learning"} for ln in lines]
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            usage=SimpleNamespace(input_tokens=100, output_tokens=60),
        )


def test_historical_creators_and_scitech_topics(tmp_path: Path):
    db_path = tmp_path / "hist.duckdb"
    init_db(db_path)

    with get_connection(db_path) as con:
        con.execute(
            """
            INSERT INTO fact_content (
                content_pk, platform, platform_content_id, country_code,
                title, creator_name, unified_category, content_format,
                views, published_at, collected_at
            ) VALUES
                ('yt:IN:s1', 'youtube', 's1', 'IN', 'ChatGPT & AI Explained', 'TechGuru', 'Science & Tech', 'long_video', 900000, TIMESTAMP '2023-05-01 10:00:00', CURRENT_TIMESTAMP),
                ('ig:IN:e1', 'instagram', 'e1', 'IN', 'JEE Physics Revision', 'physicswallah', 'Education & How-To', 'short_video', 2500000, TIMESTAMP '2025-02-10 12:00:00', CURRENT_TIMESTAMP)
            """
        )

    res = classify_scitech_topics(
        db_path=db_path,
        anthropic_api_key="dummy",
        model="claude-haiku-5-5",
        client=SimpleNamespace(messages=_FakeTopicMessages()),
    )
    assert res["classified"] == 1

    hist_df = get_historical_yearly_stats(db_path, scope="india", group_by="year_category")
    assert set(hist_df["published_year"].tolist()) == {2023, 2025}

    cr_df = get_top_creators(db_path, scope="india", category="Education & How-To")
    assert cr_df.iloc[0]["creator_name"] == "physicswallah"

    sci_df = get_scitech_topic_stats(db_path, scope="india")
    assert sci_df.iloc[0]["topic_label"] == "AI & Machine Learning"

    meta_fmt = get_meta_performance_summary(db_path, platform="instagram", scope="india", group_by="format")
    assert meta_fmt.iloc[0]["format_label"] == "Reels / Short Video"
    meta_top = get_meta_top_items(db_path, platform="instagram", scope="india", sort_by="engagement")
    assert meta_top.iloc[0]["creator_name"] == "physicswallah"

    yc_df = get_yearly_cohort_assessment(db_path, scope="india", top_n=None)
    assert not yc_df.empty
    assert set(yc_df["cohort"].unique()) >= {"Most Viewed", "Most Liked", "Most Engaged"}
    yw_df = get_yearly_cohort_winners(db_path, scope="india", top_n=None)
    assert set(yw_df["published_year"].tolist()) == {2023, 2025}

    ig_years = get_platform_years(db_path, platform="instagram", scope="india")
    assert ig_years == [2025]
    meta_fmt_2025 = get_meta_performance_summary(
        db_path, platform="instagram", scope="india", group_by="format", year=2025
    )
    assert int(meta_fmt_2025["items_count"].sum()) >= 1
    meta_fmt_empty = get_meta_performance_summary(
        db_path, platform="instagram", scope="india", group_by="format", year=2020
    )
    assert meta_fmt_empty.empty
    meta_top_2025 = get_meta_top_items(db_path, platform="instagram", scope="india", year=2025)
    assert not meta_top_2025.empty
    cr_2025 = get_top_creators(db_path, scope="india", platform="instagram", year=2025)
    assert not cr_2025.empty
    plat_2025 = get_platform_summary(db_path, scope="india", year=2025)
    assert not plat_2025.empty
    assert "view_share_pct" in plat_2025.columns

    cov = get_sample_coverage(db_path, platform="instagram", scope="india", year=2025)
    assert cov["items_count"] >= 1
    assert cov["unique_creators"] >= 1

    from src.collectors.meta_templates import import_social_dataset

    jsonl_path = tmp_path / "bulk_fb.jsonl"
    jsonl_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "fb_bulk_1",
                        "page_name": "ISRO",
                        "country_code": "IN",
                        "message": "Chandrayaan mission highlight",
                        "page_category": "science",
                        "type": "Reel",
                        "video_views": 4200000,
                        "reactions": 310000,
                        "comments": 14000,
                        "shares": 28000,
                        "created_at": "2024-08-23T12:00:00Z",
                    }
                ),
                json.dumps({"id": "fb_empty_stub", "likes": 0, "views": 0, "created_at": "2024-01-01"}),
            ]
        ),
        encoding="utf-8",
    )
    bulk_res = import_social_dataset(jsonl_path, platform="facebook", db_path=db_path)
    assert bulk_res["posts_saved"] == 1
    assert bulk_res["rows_skipped"] == 1

    from src.collectors.meta_official_reports import seed_official_meta_reports

    off_res = seed_official_meta_reports(db_path)
    assert off_res["wvcr_rows"] >= 18
    assert off_res["insight_rows"] >= 20
    wvcr_annual = get_official_meta_wvcr(db_path, annual_summary=True)
    assert set(wvcr_annual["year"].tolist()) >= {2022, 2023, 2024, 2025, 2026}
    ig_in_ins = get_official_meta_insights(db_path, platform="instagram", region="India")
    assert not ig_in_ins.empty

    from src.collectors.google_trends import ingest_google_trends_dir

    gt_res = ingest_google_trends_dir(db_path=db_path)
    assert gt_res["files_processed"] == 25
    assert gt_res["timeseries_rows"] > 3000
    assert gt_res["region_rows"] >= (36 * 8 * 2) + (36 * 8) + (67 * 8) + (36 * 8) + (70 * 8)
    assert gt_res["related_rows"] == 150 + 300
    gt_ts = get_google_trends_timeseries(
        db_path, scope="India", timeframe="5 Years (2021-2026)", platform="instagram"
    )
    assert not gt_ts.empty
    gt_sum = get_google_trends_category_summary(
        db_path, scope="Worldwide", timeframe="5 Years (2021-2026)", platform="instagram"
    )
    assert gt_sum.iloc[0]["category"] == "food"
    gt_reg = get_google_trends_regions(db_path, timeframe="5 Years (2021-2026)", platform="instagram")
    assert gt_reg["region"].nunique() == 36
    gt_rel = get_google_trends_related(
        db_path, search_kind="rising", item_type="queries", platform="instagram"
    )
    assert len(gt_rel) == 50
    fb_gt_sum = get_google_trends_category_summary(
        db_path, scope="Worldwide", timeframe="5 Years (2021-2026)", platform="facebook"
    )
    assert fb_gt_sum.iloc[0]["category"] == "news"
    fb_reg_ww = get_google_trends_regions(
        db_path, timeframe="5 Years (2021-2026)", scope="Worldwide", platform="facebook"
    )
    assert fb_reg_ww["region"].nunique() == 67
    fb_rel_ww = get_google_trends_related(
        db_path, search_kind="rising", item_type="queries", scope="Worldwide", platform="facebook"
    )
    assert len(fb_rel_ww) == 50
    yt_gt_in = get_google_trends_category_summary(
        db_path, scope="India", timeframe="5 Years (2021-2026)", platform="youtube"
    )
    assert not yt_gt_in.empty
    yt_reg_ww = get_google_trends_regions(
        db_path, timeframe="5 Years (2021-2026)", scope="Worldwide", platform="youtube"
    )
    assert yt_reg_ww["region"].nunique() == 70
