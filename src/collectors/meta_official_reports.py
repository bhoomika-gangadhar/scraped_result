"""Official Meta published quarterly/annual report data (2022-2026).

Stored in dedicated reference tables (`official_meta_wvcr` and
`official_meta_platform_insights`) so macro Meta disclosures stay completely
separate from scraped post-level rows in `fact_content`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.db import get_connection, init_db

# Meta Transparency Center — Widely Viewed Content Report (US Organic Facebook Feed Views)
WVCR_QUARTERS: list[dict[str, Any]] = [
    {"period": "2022 Q1", "year": 2022, "quarter": 1, "recommended_unconnected_pct": 11.7, "groups_joined_pct": 20.5, "native_no_links_pct": 84.3, "with_links_pct": 15.7, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2022 Q2", "year": 2022, "quarter": 2, "recommended_unconnected_pct": 12.2, "groups_joined_pct": 19.4, "native_no_links_pct": 90.2, "with_links_pct": 9.8, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2022 Q3", "year": 2022, "quarter": 3, "recommended_unconnected_pct": 15.2, "groups_joined_pct": 16.6, "native_no_links_pct": 92.3, "with_links_pct": 7.7, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2022 Q4", "year": 2022, "quarter": 4, "recommended_unconnected_pct": 16.8, "groups_joined_pct": 15.6, "native_no_links_pct": 92.5, "with_links_pct": 7.5, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2023 Q1", "year": 2023, "quarter": 1, "recommended_unconnected_pct": 18.8, "groups_joined_pct": 16.1, "native_no_links_pct": 93.2, "with_links_pct": 6.8, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2023 Q2", "year": 2023, "quarter": 2, "recommended_unconnected_pct": 18.8, "groups_joined_pct": 16.8, "native_no_links_pct": 93.8, "with_links_pct": 6.2, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2023 Q3", "year": 2023, "quarter": 3, "recommended_unconnected_pct": 23.7, "groups_joined_pct": 15.8, "native_no_links_pct": 95.0, "with_links_pct": 5.0, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2023 Q4", "year": 2023, "quarter": 4, "recommended_unconnected_pct": 25.8, "groups_joined_pct": 15.6, "native_no_links_pct": 95.2, "with_links_pct": 4.8, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2024 Q1", "year": 2024, "quarter": 1, "recommended_unconnected_pct": 26.7, "groups_joined_pct": 16.0, "native_no_links_pct": 96.5, "with_links_pct": 3.5, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2024 Q2", "year": 2024, "quarter": 2, "recommended_unconnected_pct": 29.6, "groups_joined_pct": 15.4, "native_no_links_pct": 96.7, "with_links_pct": 3.3, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2024 Q3", "year": 2024, "quarter": 3, "recommended_unconnected_pct": 31.9, "groups_joined_pct": 14.7, "native_no_links_pct": 97.0, "with_links_pct": 3.0, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2024 Q4", "year": 2024, "quarter": 4, "recommended_unconnected_pct": 33.6, "groups_joined_pct": 15.5, "native_no_links_pct": 97.9, "with_links_pct": 2.1, "friends_followed_pct": 15.5, "pages_followed_pct": 27.8},
    {"period": "2025 Q1", "year": 2025, "quarter": 1, "recommended_unconnected_pct": 35.7, "groups_joined_pct": 14.4, "native_no_links_pct": 97.3, "with_links_pct": 2.7, "friends_followed_pct": 14.4, "pages_followed_pct": 23.7},
    {"period": "2025 Q2", "year": 2025, "quarter": 2, "recommended_unconnected_pct": 35.2, "groups_joined_pct": 14.2, "native_no_links_pct": 97.8, "with_links_pct": 2.2, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2025 Q3", "year": 2025, "quarter": 3, "recommended_unconnected_pct": 37.4, "groups_joined_pct": 13.2, "native_no_links_pct": 98.1, "with_links_pct": 1.9, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2025 Q4", "year": 2025, "quarter": 4, "recommended_unconnected_pct": 41.0, "groups_joined_pct": 12.8, "native_no_links_pct": 98.5, "with_links_pct": 1.5, "friends_followed_pct": 12.8, "pages_followed_pct": 20.1},
    {"period": "2026 Q1", "year": 2026, "quarter": 1, "recommended_unconnected_pct": 39.0, "groups_joined_pct": 14.3, "native_no_links_pct": None, "with_links_pct": None, "friends_followed_pct": None, "pages_followed_pct": None},
    {"period": "2026 Q2", "year": 2026, "quarter": 2, "recommended_unconnected_pct": 36.6, "groups_joined_pct": 14.6, "native_no_links_pct": 98.9, "with_links_pct": 1.1, "friends_followed_pct": 20.2, "pages_followed_pct": None},
]

# Official Meta Newsroom / Meta-commissioned IPSOS India Studies / Meta Earnings Disclosures (2025-2026)
PLATFORM_INSIGHTS: list[dict[str, Any]] = [
    # India — Meta / IPSOS Reels & Video Studies
    {"insight_pk": "ig_in_cat_beauty", "platform": "instagram", "region": "India", "report_year": 2026, "metric_category": "Top Reels Categories", "metric_name": "Beauty & Makeup", "metric_value": 52.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Category engagement share on Instagram Reels in India"},
    {"insight_pk": "ig_in_cat_fashion", "platform": "instagram", "region": "India", "report_year": 2026, "metric_category": "Top Reels Categories", "metric_name": "Fashion & Trends", "metric_value": 52.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Category engagement share on Instagram Reels in India"},
    {"insight_pk": "ig_in_cat_lifestyle", "platform": "instagram", "region": "India", "report_year": 2026, "metric_category": "Top Reels Categories", "metric_name": "Lifestyle & Fitness", "metric_value": 42.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Category engagement share on Instagram Reels in India"},
    {"insight_pk": "ig_in_cat_comedy", "platform": "instagram", "region": "India", "report_year": 2026, "metric_category": "Top Reels Categories", "metric_name": "Comedy", "metric_value": 39.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Category engagement share on Instagram Reels in India"},
    {"insight_pk": "ig_in_cat_sports", "platform": "instagram", "region": "India", "report_year": 2026, "metric_category": "Top Reels Categories", "metric_name": "Sports", "metric_value": 38.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Category engagement share on Instagram Reels in India"},
    {"insight_pk": "meta_in_daily_video", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Reach & Usage", "metric_name": "Daily Video Watch Rate (National)", "metric_value": 97.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Surveyed users watching videos daily (Urban 98%, Rural 94%)"},
    {"insight_pk": "meta_in_urban_video", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Reach & Usage", "metric_name": "Daily Video Watch Rate (Urban)", "metric_value": 98.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Urban India daily video engagement"},
    {"insight_pk": "meta_in_rural_video", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Reach & Usage", "metric_name": "Daily Video Watch Rate (Rural / Bharat)", "metric_value": 94.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Rural India daily video engagement"},
    {"insight_pk": "ig_in_reels_pref", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Reach & Usage", "metric_name": "Prefer Reels Over Other Short Video", "metric_value": 92.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Surveyed India short-form video preference"},
    {"insight_pk": "ig_in_reels_daily", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Reach & Usage", "metric_name": "Reels Daily Usage (National)", "metric_value": 85.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "15 pts ahead nationally, 26 pts ahead in rural India"},
    {"insight_pk": "ig_in_creator_eng", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Engagement & Commerce", "metric_name": "Creator Engagement Lift vs Other Platforms", "metric_value": 33.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Higher engagement reported for creators on Instagram Reels"},
    {"insight_pk": "ig_in_prod_discovery", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Engagement & Commerce", "metric_name": "Product Discovery Driven by Reels", "metric_value": 81.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Share of surveyed India buyers discovering products via Reels"},
    {"insight_pk": "ig_in_purchase_lift", "platform": "instagram", "region": "India", "report_year": 2025, "metric_category": "India Engagement & Commerce", "metric_name": "Purchase Decision Influence via Reels", "metric_value": 47.0, "unit": "%", "source_name": "Meta / IPSOS India Study", "notes": "Final purchase influence attributed to Reels"},
    # Global — Meta Earnings & Official Disclosures
    {"insight_pk": "ig_gl_mau_2025", "platform": "instagram", "region": "Global", "report_year": 2025, "metric_category": "Global Scale & Time", "metric_name": "Instagram Monthly Active Users (B)", "metric_value": 3.0, "unit": "Billion", "source_name": "Meta Earnings / Newsroom", "notes": "Instagram surpassed 3 billion MAUs globally"},
    {"insight_pk": "ig_gl_dau_2026", "platform": "instagram", "region": "Global", "report_year": 2026, "metric_category": "Global Scale & Time", "metric_name": "Instagram Daily Active Users (B)", "metric_value": 2.0, "unit": "Billion", "source_name": "Meta Earnings Disclosure", "notes": "Instagram reached 2 billion DAUs globally"},
    {"insight_pk": "ig_gl_reels_time", "platform": "instagram", "region": "Global", "report_year": 2025, "metric_category": "Global Scale & Time", "metric_name": "Reels Share of Total Instagram Time Spent", "metric_value": 50.0, "unit": "%", "source_name": "Meta Earnings Call", "notes": "Reels represents ~50% of all time spent on Instagram"},
    {"insight_pk": "ig_gl_fresh_recs", "platform": "instagram", "region": "Global", "report_year": 2026, "metric_category": "AI Ranking & Distribution", "metric_name": "Recommended Reels < 24 Hours Old", "metric_value": 45.0, "unit": "%", "source_name": "Meta Earnings Call (2026)", "notes": "Share of recommended IG Reels uploaded within the past day"},
    {"insight_pk": "ig_gl_ai_lift_q1_26", "platform": "instagram", "region": "Global", "report_year": 2026, "metric_category": "AI Ranking & Distribution", "metric_name": "Reels Watch Time Lift from AI Ranking (Q1 2026)", "metric_value": 10.0, "unit": "%", "source_name": "Meta Q1 2026 Earnings Call", "notes": "Direct lift in Instagram Reels time spent from ranking improvements"},
    {"insight_pk": "ig_gl_ai_lift_q3_26", "platform": "instagram", "region": "Global", "report_year": 2026, "metric_category": "AI Ranking & Distribution", "metric_name": "Reels Watch Time Lift from Sequence Ranking (Q3 2026)", "metric_value": 4.0, "unit": "%", "source_name": "Meta Q3 2026 Earnings Call", "notes": "Over 4% lift from sequence-ranking Reels chains"},
    {"insight_pk": "meta_gl_reels_plays", "platform": "facebook", "region": "Global", "report_year": 2025, "metric_category": "Global Scale & Time", "metric_name": "Daily Reels Plays Across FB + IG (B)", "metric_value": 200.0, "unit": "Billion/day", "source_name": "Meta Earnings Call", "notes": "Combined Facebook + Instagram daily Reels plays"},
    {"insight_pk": "meta_gl_reels_reshares", "platform": "facebook", "region": "Global", "report_year": 2025, "metric_category": "Global Scale & Time", "metric_name": "Daily Reels DM Reshares (B)", "metric_value": 4.5, "unit": "Billion/day", "source_name": "Meta Earnings Call", "notes": "Daily Reels reshares via DMs across FB + IG"},
    {"insight_pk": "meta_gl_family_dap", "platform": "facebook", "region": "Global", "report_year": 2025, "metric_category": "Global Scale & Time", "metric_name": "Meta Family Daily Active People (B)", "metric_value": 3.58, "unit": "Billion", "source_name": "Meta FY 2025 Earnings Release", "notes": "Average DAP across Family of Apps (Dec 2025, +7% YoY)"},
]


def seed_official_meta_reports(db_path: Path) -> dict[str, int]:
    """Idempotently load verified Meta WVCR & Platform Insights reference tables into DuckDB."""
    init_db(db_path)
    wvcr_saved = 0
    insights_saved = 0

    with get_connection(db_path) as con:
        for row in WVCR_QUARTERS:
            con.execute(
                """
                INSERT INTO official_meta_wvcr (
                    period, year, quarter, recommended_unconnected_pct,
                    groups_joined_pct, native_no_links_pct, with_links_pct,
                    friends_followed_pct, pages_followed_pct, scope, source_report
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'US Organic Facebook Feed', 'Meta Widely Viewed Content Report')
                ON CONFLICT (period) DO UPDATE SET
                    recommended_unconnected_pct = EXCLUDED.recommended_unconnected_pct,
                    groups_joined_pct = EXCLUDED.groups_joined_pct,
                    native_no_links_pct = EXCLUDED.native_no_links_pct,
                    with_links_pct = EXCLUDED.with_links_pct,
                    friends_followed_pct = EXCLUDED.friends_followed_pct,
                    pages_followed_pct = EXCLUDED.pages_followed_pct
                """,
                [
                    row["period"],
                    row["year"],
                    row["quarter"],
                    row["recommended_unconnected_pct"],
                    row["groups_joined_pct"],
                    row["native_no_links_pct"],
                    row["with_links_pct"],
                    row["friends_followed_pct"],
                    row["pages_followed_pct"],
                ],
            )
            wvcr_saved += 1

        for ins in PLATFORM_INSIGHTS:
            con.execute(
                """
                INSERT INTO official_meta_platform_insights (
                    insight_pk, platform, region, report_year, metric_category,
                    metric_name, metric_value, unit, source_name, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (insight_pk) DO UPDATE SET
                    metric_value = EXCLUDED.metric_value,
                    report_year = EXCLUDED.report_year,
                    source_name = EXCLUDED.source_name,
                    notes = EXCLUDED.notes
                """,
                [
                    ins["insight_pk"],
                    ins["platform"],
                    ins["region"],
                    ins["report_year"],
                    ins["metric_category"],
                    ins["metric_name"],
                    ins["metric_value"],
                    ins["unit"],
                    ins["source_name"],
                    ins["notes"],
                ],
            )
            insights_saved += 1

    return {"wvcr_rows": wvcr_saved, "insight_rows": insights_saved}
