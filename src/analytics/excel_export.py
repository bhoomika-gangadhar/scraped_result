"""Multi-sheet formatted Excel (.xlsx) report exporters (Global and India-only)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.analytics.queries import (
    get_age_group_stats,
    get_comments_summary,
    get_continent_category_stats,
    get_country_category_stats,
    get_historical_yearly_stats,
    get_india_language_stats,
    get_meta_performance_summary,
    get_meta_top_items,
    get_platform_summary,
    get_ranked_content_comparison,
    get_sample_comments,
    get_scitech_topic_stats,
    get_side_by_side_category_ranks,
    get_top_content,
    get_top_creators,
    get_trending_vs_most_viewed_summary,
    get_world_category_stats,
    get_yearly_cohort_assessment,
    get_yearly_cohort_winners,
)

_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)


def _style_worksheet(ws, df: pd.DataFrame) -> None:
    """Apply clean header styling, freeze top row, and auto-fit column widths."""
    ws.freeze_panes = "A2"
    for col_idx, col_name in enumerate(df.columns, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")

        max_len = max(
            [len(str(col_name))] + [len(str(val)) for val in df[col_name].head(200).tolist()]
        )
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 48)


def _write_workbook(sheets: dict[str, pd.DataFrame], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for sheet_name, df in sheets.items():
            safe_name = sheet_name[:31]
            safe_df = df if not df.empty else pd.DataFrame({"info": ["No rows available"]})
            safe_df.to_excel(writer, sheet_name=safe_name, index=False)
            _style_worksheet(writer.sheets[safe_name], safe_df)
    return output_path


def export_excel_report(
    db_path: Path,
    output_path: Path,
    platform: str | None = None,
) -> Path:
    """Export World, Continent, India, Category, Trending vs Most Viewed, and Comment stats."""
    sheets: dict[str, pd.DataFrame] = {
        "Yearly_Winners_India": get_yearly_cohort_winners(db_path, scope="india", top_n=1000, platform=platform),
        "Yearly_Winners_World": get_yearly_cohort_winners(db_path, scope="world", top_n=1000, platform=platform),
        "Yearly_Cohort_India": get_yearly_cohort_assessment(db_path, scope="india", top_n=1000, platform=platform),
        "Yearly_Cohort_World": get_yearly_cohort_assessment(db_path, scope="world", top_n=1000, platform=platform),
        "SideBySide_India": get_side_by_side_category_ranks(db_path, scope="india", platform=platform),
        "SideBySide_World": get_side_by_side_category_ranks(db_path, scope="world", platform=platform),
        "SideBySide_Continents": get_side_by_side_category_ranks(db_path, scope="continent", platform=platform),
        "India_MV_vs_Trend_Cat": get_trending_vs_most_viewed_summary(
            db_path, scope="india", group_by="category", platform=platform
        ),
        "India_MV_vs_Trend_Type": get_trending_vs_most_viewed_summary(
            db_path, scope="india", group_by="content_type", platform=platform
        ),
        "Continent_MV_vs_Trend_Cat": get_trending_vs_most_viewed_summary(
            db_path, scope="continent", group_by="category", platform=platform
        ),
        "Continent_MV_vs_Trend_Type": get_trending_vs_most_viewed_summary(
            db_path, scope="continent", group_by="content_type", platform=platform
        ),
        "World_MV_vs_Trend_Cat": get_trending_vs_most_viewed_summary(
            db_path, scope="world", group_by="category", platform=platform
        ),
        "World_MV_vs_Trend_Type": get_trending_vs_most_viewed_summary(
            db_path, scope="world", group_by="content_type", platform=platform
        ),
        "World_Categories": get_world_category_stats(db_path, platform=platform),
        "Continent_Categories": get_continent_category_stats(db_path, platform=platform),
        "Country_Categories": get_country_category_stats(db_path, platform=platform),
        "Age_Groups_World": get_age_group_stats(db_path, scope="world", group_by="age_category", platform=platform),
        "Age_Groups_India": get_age_group_stats(db_path, scope="india", group_by="age_category", platform=platform),
        "Age_Groups_Continent": get_age_group_stats(db_path, scope="continent", group_by="age_only", platform=platform),
        "Comments_By_Continent": get_comments_summary(db_path, group_by="continent", platform=platform),
        "Comments_By_Country": get_comments_summary(db_path, group_by="country", platform=platform),
        "Comments_By_Category": get_comments_summary(db_path, group_by="category", platform=platform),
        "Comments_By_Platform": get_comments_summary(db_path, group_by="platform", platform=platform),
        "Platform_Summary": get_platform_summary(db_path),
        "Historical_Yearly_World": get_historical_yearly_stats(db_path, scope="world", platform=platform),
        "Historical_Yearly_India": get_historical_yearly_stats(db_path, scope="india", platform=platform),
        "SciTech_Topics_World": get_scitech_topic_stats(db_path, scope="world", platform=platform),
        "SciTech_Topics_India": get_scitech_topic_stats(db_path, scope="india", platform=platform),
        "Top_Creators": get_top_creators(db_path, scope="world", platform=platform, limit=100),
        "Top_Content": get_top_content(db_path, platform=platform, limit=250),
    }
    if platform in {"facebook", "instagram"}:
        sheets = {
            "Meta_Format_Summary": get_meta_performance_summary(db_path, platform=platform, scope="world", group_by="format"),
            "Meta_Category_Engagement": get_meta_performance_summary(db_path, platform=platform, scope="world", group_by="category"),
            "Meta_Category_x_Format": get_meta_performance_summary(db_path, platform=platform, scope="world", group_by="category_format"),
            "Meta_India_Category_x_Fmt": get_meta_performance_summary(db_path, platform=platform, scope="india", group_by="category_format"),
            "Meta_Top_By_Engagement": get_meta_top_items(db_path, platform=platform, scope="world", sort_by="engagement", limit=150),
            "Meta_Top_By_Views": get_meta_top_items(db_path, platform=platform, scope="world", sort_by="views", limit=150),
            **sheets,
        }
    return _write_workbook(sheets, output_path)


def export_india_excel_report(
    db_path: Path,
    output_path: Path,
    platform: str | None = None,
) -> Path:
    """Export a standalone India-only workbook comparing Trending and Most Viewed content."""
    sheets: dict[str, pd.DataFrame] = {
        "India_Yearly_Winners": get_yearly_cohort_winners(db_path, scope="india", top_n=1000, platform=platform),
        "India_Yearly_Cohorts": get_yearly_cohort_assessment(db_path, scope="india", top_n=1000, platform=platform),
        "India_SideBySide_Ranks": get_side_by_side_category_ranks(db_path, scope="india", platform=platform),
        "India_Category_Comparison": get_trending_vs_most_viewed_summary(
            db_path, scope="india", group_by="category", platform=platform
        ),
        "India_ContentType_Compare": get_trending_vs_most_viewed_summary(
            db_path, scope="india", group_by="content_type", platform=platform
        ),
        "India_Type_x_Category": get_trending_vs_most_viewed_summary(
            db_path, scope="india", group_by="both", platform=platform
        ),
        "India_Most_Viewed_Items": get_ranked_content_comparison(
            db_path, scope="india", sort_by="most_viewed", platform=platform, limit=100
        ),
        "India_Trending_Items": get_ranked_content_comparison(
            db_path, scope="india", sort_by="trending", platform=platform, limit=100
        ),
        "India_Languages": get_india_language_stats(db_path, platform=platform),
        "India_Age_Groups": get_age_group_stats(db_path, scope="india", group_by="age_only", platform=platform),
        "India_Age_x_Category": get_age_group_stats(db_path, scope="india", group_by="age_category", platform=platform),
        "India_Comments_Category": get_comments_summary(
            db_path, group_by="category", platform=platform, country_code="IN"
        ),
        "India_Top_Comments": get_sample_comments(
            db_path, platform=platform, country_code="IN", limit=100
        ),
    }
    if platform in {"facebook", "instagram"}:
        sheets = {
            "Meta_Format_Summary": get_meta_performance_summary(db_path, platform=platform, scope="world", group_by="format"),
            "Meta_Category_Engagement": get_meta_performance_summary(db_path, platform=platform, scope="world", group_by="category"),
            "Meta_Category_x_Format": get_meta_performance_summary(db_path, platform=platform, scope="world", group_by="category_format"),
            "Meta_India_Category_x_Fmt": get_meta_performance_summary(db_path, platform=platform, scope="india", group_by="category_format"),
            "Meta_Top_By_Engagement": get_meta_top_items(db_path, platform=platform, scope="world", sort_by="engagement", limit=150),
            "Meta_Top_By_Views": get_meta_top_items(db_path, platform=platform, scope="world", sort_by="views", limit=150),
            **sheets,
        }
    return _write_workbook(sheets, output_path)
