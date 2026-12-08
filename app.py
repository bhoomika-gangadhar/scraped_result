"""Interactive Streamlit Dashboard for YouTube, Facebook, Instagram, and Combined All-Platform Analytics."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import streamlit as st

from src.analytics.excel_export import export_excel_report, export_india_excel_report
from src.analytics.queries import (
    get_age_group_stats,
    get_comments_summary,
    get_country_category_stats,
    get_google_trends_category_summary,
    get_google_trends_regions,
    get_google_trends_related,
    get_google_trends_timeframes,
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
    get_sample_comments,
    get_sample_coverage,
    get_scitech_top_items,
    get_scitech_topic_stats,
    get_side_by_side_category_ranks,
    get_top_content,
    get_top_creators,
    get_trending_vs_most_viewed_summary,
    get_world_category_stats,
    get_yearly_cohort_assessment,
    get_yearly_cohort_winners,
)
from src.collectors.demo_seed import seed_demo_data
from src.collectors.google_trends import ingest_google_trends_dir
from src.collectors.meta_official_reports import seed_official_meta_reports
from src.config import BASE_DIR, Settings, load_countries
from src.db import get_connection, init_db

st.set_page_config(
    page_title="Global & India Content Analytics",
    layout="wide",
    initial_sidebar_state="collapsed",
)

settings = Settings()
db_path = settings.duckdb_path


@st.cache_resource
def _ensure_db_initialized(path_str: str) -> bool:
    p = Path(path_str)
    if p.exists():
        try:
            with get_connection(p, read_only=True) as con:
                cnt_meta = con.execute("SELECT COUNT(*) FROM official_meta_wvcr").fetchone()[0]
                cnt_ig = con.execute(
                    "SELECT COUNT(*) FROM google_trends_timeseries WHERE platform = 'instagram'"
                ).fetchone()[0]
                cnt_fb = con.execute(
                    "SELECT COUNT(*) FROM google_trends_timeseries WHERE platform = 'facebook'"
                ).fetchone()[0]
                if cnt_meta > 0 and cnt_ig > 0 and cnt_fb > 0:
                    return True
        except Exception:
            pass
    init_db(p)
    seed_official_meta_reports(p)
    ingest_google_trends_dir(db_path=p)
    return True


_ensure_db_initialized(str(db_path))

st.title("India & World Social Content Analytics")
st.caption("Dedicated views for YouTube, Facebook, Instagram, and Combined All-Platform Benchmarks")

world_df = get_world_category_stats(db_path, platform=None)

if world_df.empty:
    st.info(
        "Your DuckDB database is currently empty. Run `python -m src.pipeline collect-youtube` "
        "or load demo data below."
    )
    if st.button("Load Demo Data"):
        res = seed_demo_data(db_path)
        st.success(f"Loaded {res['content_rows']} content items & {res['comment_rows']} comments.")
        st.rerun()
    st.stop()

plat_summary = get_platform_summary(db_path)
total_views = int(world_df["total_views"].sum())
total_items = int(world_df["content_items"].sum())
top_category = str(world_df.iloc[0]["unified_category"])

m1, m2, m3, m4 = st.columns(4)
m1.metric("World Tracked Views", f"{total_views:,}")
m2.metric("World Content Items", f"{total_items:,}")
m3.metric("Top World Category", top_category)
m4.metric("Platforms Active", f"{len(plat_summary)}")

tab_yt, tab_fb, tab_ig, tab_all, tab_meta_reports, tab_trends = st.tabs(
    [
        "YouTube",
        "Facebook",
        "Instagram",
        "All Platforms",
        "Meta Official Reports (Quarterly)",
        "Google Trends (Search Interest)",
    ]
)


def _render_coverage_guard(platform_name: str | None, scope: str, year: int | None) -> None:
    """Display transparent sample size, creator coverage, and a warning when sample size is small."""
    cov = get_sample_coverage(db_path, platform=platform_name, scope=scope, year=year)
    items = cov["items_count"]
    creators = cov["unique_creators"]
    countries = cov["countries_covered"]
    span = (
        f"{cov['min_published']} to {cov['max_published']}"
        if cov["min_published"] and cov["max_published"]
        else "N/A"
    )
    label = platform_name.title() if platform_name else "All Platforms"
    yr_txt = "All Years" if year is None else str(year)

    if items == 0:
        return
    if items < 300 or creators < 15:
        st.warning(
            f"**Small Sample Size Warning ({label} · {scope.title()} · {yr_txt}):** "
            f"Only **{items:,} posts** across **{creators:,} creators** ({countries} countries, `{span}`) "
            "are currently in the database for this slice. Do not generalize this small snapshot as "
            "platform-wide population trends without ingesting a larger dataset (e.g. expanded Apify runs, "
            "Meta Graph API, Bright Data / CrowdTangle exports via `import_social_dataset`)."
        )
    else:
        st.caption(
            f"Sample Coverage ({label} · {scope.title()} · {yr_txt}): **{items:,} posts/videos** "
            f"across **{creators:,} creators** ({countries} countries · `{span}`)."
        )


def _render_meta_tab(platform_name: str) -> None:
    """Render Meta-native Viewership, Engagement, Format (Reels vs Posts), Creators, and Sentiment."""
    label = platform_name.title()
    st.subheader(f"{label} Viewership, Format & Engagement Analytics")
    st.caption(
        f"Evaluated on {label} engagement & viewership criteria: Views (Reels/Videos), Likes, Comments, "
        "Shares, and Format comparison (Reels vs. Long Video vs. Image/Carousel Posts)."
    )

    ctrl_col1, ctrl_col2 = st.columns(2)
    with ctrl_col1:
        scope_sel = st.radio(
            f"{label} Scope",
            ["world", "india"],
            horizontal=True,
            key=f"{platform_name}_scope",
        )
    available_years = get_platform_years(db_path, platform=platform_name, scope=scope_sel)
    year_options: list[str | int] = ["All Years"] + available_years
    with ctrl_col2:
        year_sel = st.selectbox(
            f"{label} Year",
            year_options,
            index=0,
            key=f"{platform_name}_year",
        )
    year_arg: int | None = None if year_sel == "All Years" else int(year_sel)
    year_label = "All Years" if year_arg is None else str(year_arg)
    if available_years:
        st.caption(
            f"Available {label} years in DB ({scope_sel.title()}): "
            + ", ".join(str(y) for y in available_years)
        )
    _render_coverage_guard(platform_name, scope_sel, year_arg)

    fmt_df = get_meta_performance_summary(
        db_path, platform=platform_name, scope=scope_sel, group_by="format", year=year_arg
    )
    cat_df = get_meta_performance_summary(
        db_path, platform=platform_name, scope=scope_sel, group_by="category", year=year_arg
    )
    cat_fmt_df = get_meta_performance_summary(
        db_path, platform=platform_name, scope=scope_sel, group_by="category_format", year=year_arg
    )

    if fmt_df.empty:
        st.info(
            f"No {label} records loaded for `{scope_sel}` (`{year_label}`). "
            "Switch scope/year or collect data first."
        )
        return

    p_views = int(fmt_df["total_views"].sum())
    p_likes = int(fmt_df["total_likes"].sum())
    p_cm = int(fmt_df["total_comments"].sum())
    p_shares = int(fmt_df["total_shares"].sum())
    p_items = int(fmt_df["items_count"].sum())
    reels_rows = fmt_df[fmt_df["format_label"] == "Reels / Short Video"]
    reels_view_pct = float(reels_rows["view_share_pct"].sum()) if not reels_rows.empty else 0.0

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(f"{label} Video/Reel Views", f"{p_views:,}")
    k2.metric(f"{label} Total Likes", f"{p_likes:,}")
    k3.metric(f"{label} Total Comments", f"{p_cm:,}")
    if platform_name == "facebook":
        k4.metric("Total Shares", f"{p_shares:,}")
    else:
        k4.metric("Reels Share of Views", f"{reels_view_pct:.1f}%")
    k5.metric("Posts & Reels", f"{p_items:,}")

    st.markdown(f"### 1. Format Winner: Reels vs. Video vs. Image/Carousel Posts ({scope_sel.title()} · {year_label})")
    f_ch1, f_ch2 = st.columns(2)
    with f_ch1:
        fig_fmt_eng = px.bar(
            fmt_df,
            x="format_label",
            y=["avg_likes_per_item", "avg_comments_per_item", "avg_shares_per_item"],
            barmode="group",
            title=f"{label}: Avg Likes, Comments & Shares per Item by Format",
        )
        st.plotly_chart(fig_fmt_eng, use_container_width=True)
    with f_ch2:
        fig_fmt_views = px.bar(
            fmt_df,
            x="format_label",
            y="total_views",
            color="engagement_rate_on_views_pct",
            barmode="group",
            hover_data=["avg_views_per_video", "items_count"],
            title=f"{label}: Video/Reel Views & Engagement Rate by Format",
        )
        st.plotly_chart(fig_fmt_views, use_container_width=True)
    st.dataframe(fmt_df, use_container_width=True)

    st.markdown(f"### 2. Category Performance: Views & Total Engagement ({scope_sel.title()} · {year_label})")
    c_ch1, c_ch2 = st.columns(2)
    with c_ch1:
        fig_cat_views = px.bar(
            cat_df,
            x="unified_category",
            y="total_views",
            color="engagement_rate_on_views_pct",
            barmode="group",
            hover_data=["avg_views_per_video", "total_likes", "total_comments"],
            title=f"{label}: Which Category Gets More Views?",
        )
        st.plotly_chart(fig_cat_views, use_container_width=True)
    with c_ch2:
        fig_cat_fmt = px.bar(
            cat_fmt_df,
            x="unified_category",
            y="total_engagement",
            color="format_label",
            barmode="group",
            hover_data=["total_views", "avg_likes_per_item", "avg_comments_per_item"],
            title=f"{label}: Category Engagement (Likes+Comments+Shares) by Format",
        )
        st.plotly_chart(fig_cat_fmt, use_container_width=True)

    meta_dim_view = st.radio(
        f"{label} Summary Table",
        ["category_format", "category"],
        format_func=lambda x: "Category x Format (Reels vs. Posts)" if x == "category_format" else "Category Totals",
        horizontal=True,
        key=f"{platform_name}_meta_dim",
    )
    st.dataframe(cat_fmt_df if meta_dim_view == "category_format" else cat_df, use_container_width=True)

    st.markdown(f"### 3. Top {label} Creators & Best Performing Posts/Reels")
    sort_opts = ["engagement", "views", "likes", "comments"] + (["shares"] if platform_name == "facebook" else [])
    meta_sort = st.radio(
        f"Rank Top {label} Items By",
        sort_opts,
        horizontal=True,
        key=f"{platform_name}_sort",
    )
    top_meta_df = get_meta_top_items(
        db_path, platform=platform_name, scope=scope_sel, sort_by=meta_sort, year=year_arg, limit=50
    )
    st.dataframe(top_meta_df, use_container_width=True)

    cr_meta_df = get_top_creators(db_path, scope=scope_sel, platform=platform_name, year=year_arg, limit=25)
    if not cr_meta_df.empty:
        fig_cr_meta = px.bar(
            cr_meta_df.head(15),
            x="creator_name",
            y="total_likes" if meta_sort == "likes" else "total_views",
            color="unified_category",
            hover_data=["total_views", "total_likes", "total_comments", "content_items"],
            title=f"{label}: Top Creators ({scope_sel.title()} · {year_label})",
        )
        st.plotly_chart(fig_cr_meta, use_container_width=True)
        st.dataframe(cr_meta_df, use_container_width=True)

    st.markdown(f"### 4. {label} Comments Sentiment")
    cm_country = get_comments_summary(
        db_path,
        group_by="country",
        platform=platform_name,
        country_code="IN" if scope_sel == "india" else None,
    )
    cm_cat = get_comments_summary(
        db_path,
        group_by="category",
        platform=platform_name,
        country_code="IN" if scope_sel == "india" else None,
    )

    c1, c2 = st.columns(2)
    with c1:
        if not cm_country.empty:
            fig_cm_c = px.bar(
                cm_country,
                x="country_name",
                y=["positive_pct", "neutral_pct", "negative_pct"],
                barmode="stack",
                title=f"{label}: Comment Sentiment (%) by Country",
            )
            st.plotly_chart(fig_cm_c, use_container_width=True)
        st.dataframe(cm_country, use_container_width=True)
    with c2:
        if not cm_cat.empty:
            fig_cm_cat = px.bar(
                cm_cat,
                x="unified_category",
                y=["positive_pct", "neutral_pct", "negative_pct"],
                barmode="stack",
                title=f"{label}: Comment Sentiment (%) by Category",
            )
            st.plotly_chart(fig_cm_cat, use_container_width=True)
        st.dataframe(cm_cat, use_container_width=True)

    st.caption(
        "For official quarterly Meta macro reports (Widely Viewed Content Report 2022 Q1–2026 Q2, "
        "Meta/IPSOS India & quarterly earnings), open the **Meta Official Reports (Quarterly)** tab."
    )


def _render_google_trends_platform(gt_platform: str) -> None:
    """Render Google Trends analytics for either 'instagram' (IG) or 'facebook' (FB)."""
    label = "Instagram (IG)" if gt_platform == "instagram" else "Facebook (FB)"
    check_df = get_google_trends_timeseries(
        db_path, scope="India", timeframe="5 Years (2021-2026)", platform=gt_platform
    )
    if check_df.empty:
        check_df = get_google_trends_timeseries(
            db_path, scope="India", timeframe="1 Year (2025-2026)", platform=gt_platform
        )
    if check_df.empty:
        check_df = get_google_trends_timeseries(
            db_path, scope="Worldwide", timeframe="5 Years (2021-2026)", platform=gt_platform
        )
    if check_df.empty:
        st.info(
            f"No **{label}** Google Trends CSV files loaded yet. Place your CSV exports under "
            f"`data/google_trends_results/{gt_platform}/` (e.g. `time_series_*.csv`, `by_region_*.csv`, "
            "`searched_with_*.csv`) and click below or run `python -m src.pipeline load-google-trends`."
        )
        if st.button(f"Scan & Import {label} Google Trends Files", key=f"btn_gt_import_{gt_platform}"):
            res = ingest_google_trends_dir(db_path=db_path)
            st.success(f"Imported Google Trends files: {res}")
            st.rerun()
        return

    gt1, gt2, gt3 = st.columns(3)
    with gt1:
        gt_scope = st.radio(
            f"{label} Scope",
            ["India", "Worldwide"],
            horizontal=True,
            key=f"{gt_platform}_gt_scope",
        )
    tf_opts = get_google_trends_timeframes(db_path, scope=gt_scope, platform=gt_platform)
    with gt2:
        gt_tf = st.selectbox(f"{label} Timeframe", tf_opts, index=0, key=f"{gt_platform}_gt_tf")
    yr_opts_gt: list[str | int] = (
        ["All Years", 2026, 2025]
        if gt_tf.startswith("1 Year")
        else ["All Years", 2026, 2025, 2024, 2023, 2022, 2021]
    )
    with gt3:
        gt_year_sel = st.selectbox(
            f"{label} Filter Year",
            yr_opts_gt,
            index=0,
            key=f"{gt_platform}_gt_year",
        )
    gt_yr_arg = None if gt_year_sel == "All Years" else int(gt_year_sel)

    ts_df = get_google_trends_timeseries(
        db_path, scope=gt_scope, timeframe=gt_tf, year=gt_yr_arg, platform=gt_platform
    )
    cat_sum_df = get_google_trends_category_summary(
        db_path, scope=gt_scope, timeframe=gt_tf, year=gt_yr_arg, platform=gt_platform
    )

    if ts_df.empty:
        st.info(f"No {label} Google Trends records match `{gt_scope}` · `{gt_tf}` · `{gt_year_sel}`.")
        return

    top_c1 = str(cat_sum_df.iloc[0]["category"]) if not cat_sum_df.empty else "N/A"
    top_avg1 = float(cat_sum_df.iloc[0]["avg_search_interest"]) if not cat_sum_df.empty else 0.0
    top_c2 = str(cat_sum_df.iloc[1]["category"]) if len(cat_sum_df) > 1 else "N/A"
    top_avg2 = float(cat_sum_df.iloc[1]["avg_search_interest"]) if len(cat_sum_df) > 1 else 0.0
    peak_row = cat_sum_df.sort_values("peak_search_interest", ascending=False).iloc[0]

    gk1, gk2, gk3, gk4 = st.columns(4)
    gk1.metric("#1 Searched Category", top_c1, delta=f"Avg index {top_avg1:.1f}/100")
    gk2.metric("#2 Searched Category", top_c2, delta=f"Avg index {top_avg2:.1f}/100")
    gk3.metric("Highest Single Peak", str(peak_row["category"]), delta=f"Peak {peak_row['peak_search_interest']:.0f}")
    gk4.metric("Periods Analyzed", f"{int(cat_sum_df['periods_count'].max()):,}")

    st.markdown(f"### 1. {label} Category Search Interest Over Time ({gt_scope} · {gt_tf})")
    gtc1, gtc2 = st.columns([2, 1])
    with gtc1:
        fig_gt_line = px.line(
            ts_df,
            x="dt",
            y="interest_score",
            color="category",
            title=f"{label} Google Trends Over Time ({gt_scope} · {gt_tf})",
        )
        st.plotly_chart(fig_gt_line, use_container_width=True)
    with gtc2:
        fig_gt_bar = px.bar(
            cat_sum_df,
            x="category",
            y="avg_search_interest",
            color="peak_search_interest",
            title=f"{label} Category Avg & Peak Interest ({gt_scope} · {gt_year_sel})",
        )
        st.plotly_chart(fig_gt_bar, use_container_width=True)
    st.dataframe(cat_sum_df, use_container_width=True)

    reg_df = get_google_trends_regions(db_path, timeframe=gt_tf, scope=gt_scope, platform=gt_platform)
    if not reg_df.empty:
        geo_unit = "Indian States/UTs" if gt_scope == "India" else "Countries"
        st.divider()
        st.markdown(
            f"### 2. {label} {gt_scope} Regional Share Breakdown ({gt_tf} · {reg_df['region'].nunique()} {geo_unit})"
        )
        reg_pivot = reg_df.pivot(index="region", columns="category", values="share_pct").fillna(0)
        fig_reg_heat = px.imshow(
            reg_pivot,
            text_auto=True,
            aspect="auto",
            height=900 if len(reg_pivot) > 30 else 650,
            title=f"{label} {gt_scope} Search Share (%) by Category ({gt_tf})",
        )
        st.plotly_chart(fig_reg_heat, use_container_width=True)
        st.dataframe(reg_pivot.reset_index(), use_container_width=True)

    rel_check_r = get_google_trends_related(
        db_path, search_kind="rising", item_type="queries", scope=gt_scope, platform=gt_platform
    )
    rel_check_t = get_google_trends_related(
        db_path, search_kind="top", item_type="queries", scope=gt_scope, platform=gt_platform
    )
    if not rel_check_r.empty or not rel_check_t.empty:
        st.divider()
        st.markdown(f"### 3. {label} {gt_scope} Related Rising & Top Searches")
        rk1, rk2 = st.columns(2)
        with rk1:
            gt_kind = st.radio(
                "Search Ranking",
                ["rising", "top"],
                horizontal=True,
                key=f"{gt_platform}_gt_kind",
            )
        with rk2:
            gt_item = st.radio(
                "Item Type",
                ["queries", "topics"],
                horizontal=True,
                key=f"{gt_platform}_gt_item",
            )
        rel_df = get_google_trends_related(
            db_path, search_kind=gt_kind, item_type=gt_item, scope=gt_scope, platform=gt_platform
        )
        if not rel_df.empty:
            fig_rel = px.bar(
                rel_df.head(20),
                x="search_interest",
                y="term",
                color="increase_label",
                orientation="h",
                title=f"{label} {gt_scope} Google Trends: {gt_kind.title()} Related {gt_item.title()} (Top 20)",
            )
            fig_rel.update_yaxes(autorange="reversed")
            st.plotly_chart(fig_rel, use_container_width=True)
            st.dataframe(rel_df, use_container_width=True)


with tab_yt:
    st.subheader("YouTube Analytics: Historical Trends, Creators, Science & Tech, Demographics & Sentiment")
    yt_c1, yt_c2 = st.columns(2)
    with yt_c1:
        yt_scope = st.radio("YouTube Scope", ["india", "world"], horizontal=True, key="yt_scope")
    yt_years = get_platform_years(db_path, platform="youtube", scope=yt_scope)
    yt_year_opts: list[str | int] = ["All Years"] + yt_years
    with yt_c2:
        yt_year_sel = st.selectbox(
            "YouTube Year (Cohort & Top Creators)",
            yt_year_opts,
            index=0,
            key="yt_year",
        )
    yt_year_arg: int | None = None if yt_year_sel == "All Years" else int(yt_year_sel)
    yt_year_label = "All Years" if yt_year_arg is None else str(yt_year_arg)
    _render_coverage_guard("youtube", yt_scope, yt_year_arg)

    yt_cat_df = get_trending_vs_most_viewed_summary(
        db_path, scope=yt_scope, group_by="category", platform="youtube"
    )
    yt_type_df = get_trending_vs_most_viewed_summary(
        db_path, scope=yt_scope, group_by="content_type", platform="youtube"
    )
    yt_both_df = get_trending_vs_most_viewed_summary(
        db_path, scope=yt_scope, group_by="both", platform="youtube"
    )

    if yt_cat_df.empty:
        st.warning(f"No YouTube records found for `{yt_scope}`.")
    else:
        yt_views = int(yt_cat_df["total_views"].sum())
        yt_items = int(yt_cat_df["content_items"].sum())
        yt_top_cat = str(yt_cat_df.iloc[0]["unified_category"])
        yt_shorts_row = yt_type_df[yt_type_df["content_format"] == "short_video"]
        yt_shorts_pct = float(yt_shorts_row["view_share_pct"].iloc[0]) if not yt_shorts_row.empty else 0.0
        yt_cm_ovr = get_comments_summary(
            db_path,
            group_by="platform",
            platform="youtube",
            country_code="IN" if yt_scope == "india" else None,
        )
        yt_pos_pct = float(yt_cm_ovr["positive_pct"].iloc[0]) if not yt_cm_ovr.empty else 0.0

        yk1, yk2, yk3, yk4, yk5 = st.columns(5)
        yk1.metric(f"YouTube Views ({yt_scope.title()})", f"{yt_views:,}")
        yk2.metric("YouTube Videos", f"{yt_items:,}")
        yk3.metric("Top YouTube Category", yt_top_cat)
        yk4.metric("Shorts View Share", f"{yt_shorts_pct:.1f}%")
        yk5.metric("Positive Comments", f"{yt_pos_pct:.1f}%")

        st.divider()
        st.markdown(f"### 1. Historical Yearly Assessment (2020–2026) · {yt_scope.title()} · {yt_year_label}")
        yt_winners_df = get_yearly_cohort_winners(
            db_path, scope=yt_scope, top_n=None, platform="youtube"
        )
        yt_cohort_df = get_yearly_cohort_assessment(
            db_path, scope=yt_scope, top_n=None, year=yt_year_arg, platform="youtube"
        )
        yt_hist_df = get_historical_yearly_stats(
            db_path, scope=yt_scope, group_by="year_category", platform="youtube"
        )

        if not yt_winners_df.empty:
            st.markdown("**Yearly #1 YouTube Category Winners (Most Viewed, Liked & Engaged)**")
            st.dataframe(yt_winners_df, use_container_width=True)

        yc_l, yc_r = st.columns(2)
        with yc_l:
            if not yt_hist_df.empty:
                fig_yt_hist = px.line(
                    yt_hist_df,
                    x="published_year",
                    y="total_views",
                    color="unified_category",
                    markers=True,
                    title=f"YouTube Category Views Over Years ({yt_scope.title()})",
                )
                st.plotly_chart(fig_yt_hist, use_container_width=True)
        with yc_r:
            if not yt_cohort_df.empty:
                mv_only = yt_cohort_df[yt_cohort_df["cohort"] == "Most Viewed"]
                if not mv_only.empty:
                    fig_yt_coh = px.bar(
                        mv_only,
                        x="published_year",
                        y="cohort_item_share_pct",
                        color="unified_category",
                        barmode="stack",
                        title=f"YouTube Most Viewed Category Share (%) by Year ({yt_scope.title()})",
                    )
                    st.plotly_chart(fig_yt_coh, use_container_width=True)

        if not yt_cohort_df.empty:
            st.dataframe(yt_cohort_df, use_container_width=True)

        st.divider()
        st.markdown(f"### 2. Most Viewed vs. Trending & Language Breakdown ({yt_scope.title()})")
        yc1, yc2 = st.columns(2)
        with yc1:
            yt_melt = yt_cat_df.melt(
                id_vars=["unified_category"],
                value_vars=["view_share_pct", "trending_share_pct"],
                var_name="Metric",
                value_name="Share (%)",
            )
            fig_yt_mv = px.bar(
                yt_melt,
                x="unified_category",
                y="Share (%)",
                color="Metric",
                barmode="group",
                title=f"YouTube: Most Viewed Share (%) vs. Trending Share (%) ({yt_scope.title()})",
            )
            st.plotly_chart(fig_yt_mv, use_container_width=True)
        with yc2:
            fig_yt_fmt = px.pie(
                yt_type_df,
                names="content_format",
                values="total_views",
                title=f"YouTube: Viewership Split by Format ({yt_scope.title()})",
            )
            st.plotly_chart(fig_yt_fmt, use_container_width=True)

        yt_dim = st.radio(
            "YouTube Summary Breakdown",
            ["category", "content_type", "both"],
            horizontal=True,
            key="yt_dim_radio",
        )
        st.dataframe(
            yt_cat_df if yt_dim == "category" else (yt_type_df if yt_dim == "content_type" else yt_both_df),
            use_container_width=True,
        )

        st.markdown("**Side-by-Side Category Rank (Most Viewed vs. Trending)**")
        st.dataframe(
            get_side_by_side_category_ranks(db_path, scope=yt_scope, platform="youtube"),
            use_container_width=True,
        )

        yt_item_sort = st.radio(
            "Rank YouTube Videos By",
            ["most_viewed", "trending"],
            format_func=lambda x: "Most Viewed (Total Views)" if x == "most_viewed" else "Trending Order (trending_rank)",
            horizontal=True,
            key="yt_item_sort",
        )
        st.dataframe(
            get_ranked_content_comparison(
                db_path, scope=yt_scope, sort_by=yt_item_sort, platform="youtube", limit=50
            ),
            use_container_width=True,
        )

        if yt_scope == "india":
            yt_langs_df = get_india_language_stats(db_path, platform="youtube")
            if not yt_langs_df.empty:
                st.markdown("**India YouTube Language Breakdown**")
                fig_yt_lang = px.bar(
                    yt_langs_df.head(12),
                    x="language",
                    y="total_views",
                    color="india_view_share_pct",
                    title="India YouTube: Top Languages by Viewership",
                )
                st.plotly_chart(fig_yt_lang, use_container_width=True)
                st.dataframe(yt_langs_df, use_container_width=True)

        st.divider()
        st.markdown(f"### 3. Top YouTube Creators Leaderboard ({yt_scope.title()} · {yt_year_label})")
        ycr1, ycr2 = st.columns(2)
        with ycr1:
            all_yt_cats = ["all"] + sorted(yt_cat_df["unified_category"].dropna().unique().tolist())
            default_cat_idx = next((i for i, c in enumerate(all_yt_cats) if c == "Education & How-To"), 0)
            yt_cr_cat = st.selectbox("YouTube Creator Category Filter", all_yt_cats, index=default_cat_idx, key="yt_cr_cat")
        with ycr2:
            yt_cr_limit = st.slider("Top N YouTube Creators", min_value=10, max_value=100, value=30, step=10, key="yt_cr_limit")

        yt_creators_df = get_top_creators(
            db_path,
            scope=yt_scope,
            category=None if yt_cr_cat == "all" else yt_cr_cat,
            platform="youtube",
            year=yt_year_arg,
            limit=yt_cr_limit,
        )
        if yt_creators_df.empty:
            st.info("No YouTube creator records match these filters.")
        else:
            cr_l, cr_r = st.columns(2)
            with cr_l:
                fig_yt_cr = px.bar(
                    yt_creators_df.head(20),
                    x="creator_name",
                    y="total_views",
                    color="unified_category",
                    hover_data=["country_name", "content_items"],
                    title=f"Top YouTube Creators ({yt_scope.title()} · {yt_cr_cat} · {yt_year_label})",
                )
                st.plotly_chart(fig_yt_cr, use_container_width=True)
            with cr_r:
                fig_yt_cr_pie = px.pie(
                    yt_creators_df.head(12),
                    names="creator_name",
                    values="total_views",
                    title="Viewership Concentration Among Top 12 YouTube Creators",
                )
                st.plotly_chart(fig_yt_cr_pie, use_container_width=True)
            st.dataframe(yt_creators_df, use_container_width=True)

        st.divider()
        st.markdown(f"### 4. YouTube Science & Tech: Most Watched Topics & Videos ({yt_scope.title()})")
        sci_topics_df = get_scitech_topic_stats(
            db_path, scope=yt_scope, platform="youtube", by_year=False
        )
        sci_yearly_df = get_scitech_topic_stats(
            db_path, scope=yt_scope, platform="youtube", by_year=True
        )
        if sci_topics_df.empty:
            st.info("No YouTube Science & Tech records found for current scope.")
        else:
            sc1, sc2 = st.columns(2)
            with sc1:
                fig_sci_bar = px.bar(
                    sci_topics_df,
                    x="topic_label",
                    y="total_views",
                    color="engagement_rate_pct",
                    title=f"Most Watched Topics Under Science & Tech ({yt_scope.title()})",
                )
                st.plotly_chart(fig_sci_bar, use_container_width=True)
            with sc2:
                fig_sci_pie = px.pie(
                    sci_topics_df,
                    names="topic_label",
                    values="total_views",
                    title=f"Science & Tech Topic Share ({yt_scope.title()})",
                )
                st.plotly_chart(fig_sci_pie, use_container_width=True)

            if not sci_yearly_df.empty and "published_year" in sci_yearly_df.columns:
                fig_sci_yr = px.line(
                    sci_yearly_df.dropna(subset=["published_year"]),
                    x="published_year",
                    y="total_views",
                    color="topic_label",
                    markers=True,
                    title=f"Science & Tech Topics Over Years ({yt_scope.title()})",
                )
                st.plotly_chart(fig_sci_yr, use_container_width=True)

            st.dataframe(sci_topics_df, use_container_width=True)
            topic_opts = ["all"] + sorted(sci_topics_df["topic_label"].unique().tolist())
            sel_topic = st.selectbox("Filter Science & Tech Top Videos by Topic", topic_opts, index=0, key="yt_sci_topic")
            st.dataframe(
                get_scitech_top_items(
                    db_path,
                    scope=yt_scope,
                    topic_label=None if sel_topic == "all" else sel_topic,
                    platform="youtube",
                    limit=100,
                ),
                use_container_width=True,
            )

        st.divider()
        st.markdown(f"### 5. YouTube Target Age Groups ({yt_scope.title()})")
        st.caption(
            "Target age groups are classified from content metadata (title, creator, category, format, madeForKids) "
            "by Claude Haiku 5.5—public social APIs do not expose private viewer age analytics."
        )
        age_only_df = get_age_group_stats(db_path, scope=yt_scope, group_by="age_only", platform="youtube")
        age_cat_df = get_age_group_stats(db_path, scope=yt_scope, group_by="age_category", platform="youtube")
        if not age_only_df.empty:
            ag1, ag2 = st.columns(2)
            with ag1:
                fig_age_bar = px.bar(
                    age_only_df,
                    x="target_age_group",
                    y="view_share_pct",
                    color="engagement_rate_pct",
                    title=f"YouTube Viewership Share (%) by Target Age Group ({yt_scope.title()})",
                )
                st.plotly_chart(fig_age_bar, use_container_width=True)
            with ag2:
                if not age_cat_df.empty:
                    fig_age_cat = px.bar(
                        age_cat_df,
                        x="target_age_group",
                        y="total_views",
                        color="unified_category",
                        title=f"YouTube Views by Target Age Group & Category ({yt_scope.title()})",
                    )
                    st.plotly_chart(fig_age_cat, use_container_width=True)
            st.dataframe(age_only_df, use_container_width=True)
            st.dataframe(age_cat_df, use_container_width=True)

        st.divider()
        st.markdown("### 6. YouTube Country Deep-Dive & Multilingual Comment Sentiment")
        countries = load_countries()
        country_options = ["all"] + [f"{c['country_code']} - {c['country_name']}" for c in countries]
        default_ctry_idx = next((i for i, x in enumerate(country_options) if x.startswith("IN -")), 0)
        yt_country_label = st.selectbox("YouTube Country Deep-Dive", country_options, index=default_ctry_idx, key="yt_country")
        yt_cc = None if yt_country_label == "all" else yt_country_label.split(" - ")[0]

        yt_c_df = get_country_category_stats(db_path, platform="youtube", country_code=yt_cc)
        if not yt_c_df.empty:
            if yt_cc:
                cc1, cc2 = st.columns(2)
                with cc1:
                    melted_c = yt_c_df.melt(
                        id_vars=["unified_category"],
                        value_vars=["country_share_pct", "world_share_pct"],
                        var_name="Scope",
                        value_name="Share (%)",
                    )
                    fig_cmp_c = px.bar(
                        melted_c,
                        x="unified_category",
                        y="Share (%)",
                        color="Scope",
                        barmode="group",
                        title=f"YouTube: {yt_country_label} vs. World Category Share (%)",
                    )
                    st.plotly_chart(fig_cmp_c, use_container_width=True)
                with cc2:
                    fig_oi_c = px.bar(
                        yt_c_df,
                        x="unified_category",
                        y="over_index_vs_world",
                        color="engagement_rate_pct",
                        title=f"YouTube: {yt_country_label} Category Over-Index vs. World (1.0 = Avg)",
                    )
                    fig_oi_c.add_hline(y=1.0, line_dash="dash", line_color="gray")
                    st.plotly_chart(fig_oi_c, use_container_width=True)
            else:
                fig_c_views = px.bar(
                    yt_c_df,
                    x="country_name",
                    y="total_views",
                    color="unified_category",
                    title="YouTube: Country Viewership Breakdown by Category",
                )
                st.plotly_chart(fig_c_views, use_container_width=True)
            st.dataframe(yt_c_df, use_container_width=True)

        yt_cm_cat = get_comments_summary(db_path, group_by="category", platform="youtube", country_code=yt_cc)
        yt_cm_ctry = get_comments_summary(db_path, group_by="country", platform="youtube", country_code=yt_cc)
        cm1, cm2 = st.columns(2)
        with cm1:
            if not yt_cm_cat.empty:
                fig_yt_intent = px.bar(
                    yt_cm_cat,
                    x="unified_category",
                    y=["praise_pct", "question_pct", "criticism_pct", "humor_pct", "debate_pct", "spam_pct"],
                    barmode="stack",
                    title=f"YouTube Comment Intent (%) by Category ({yt_country_label})",
                )
                st.plotly_chart(fig_yt_intent, use_container_width=True)
        with cm2:
            if not yt_cm_ctry.empty:
                fig_yt_sent = px.bar(
                    yt_cm_ctry,
                    x="country_name",
                    y=["positive_pct", "neutral_pct", "negative_pct"],
                    barmode="stack",
                    title="YouTube Comment Sentiment (%) by Country",
                )
                st.plotly_chart(fig_yt_sent, use_container_width=True)

        st.markdown("**Top Liked YouTube Comments Sample**")
        st.dataframe(
            get_sample_comments(db_path, platform="youtube", country_code=yt_cc, limit=50),
            use_container_width=True,
        )


with tab_fb:
    _render_meta_tab("facebook")


with tab_ig:
    _render_meta_tab("instagram")


with tab_all:
    st.subheader("All Platforms Combined (YouTube + Facebook + Instagram)")
    st.caption("Unified cross-platform comparison, yearly cohorts, category benchmarks, creators, and Excel reports.")

    ac1, ac2, ac3 = st.columns(3)
    with ac1:
        all_scope = st.radio("All-Platforms Scope", ["world", "india"], horizontal=True, key="all_scope")
    all_years = get_platform_years(db_path, platform=None, scope=all_scope)
    with ac2:
        all_year_sel = st.selectbox(
            "Filter Year",
            ["All Years"] + all_years,
            index=0,
            key="all_year",
        )
    with ac3:
        all_top_n_input = st.number_input(
            "Yearly Cohort Top N Cap (0 = All Available Items)",
            min_value=0,
            max_value=50000,
            value=0,
            step=100,
            key="all_top_n",
        )
    all_year_arg: int | None = None if all_year_sel == "All Years" else int(all_year_sel)
    all_year_label = "All Years" if all_year_arg is None else str(all_year_arg)
    all_top_n = None if int(all_top_n_input) == 0 else int(all_top_n_input)
    _render_coverage_guard(None, all_scope, all_year_arg)

    plat_scoped_df = get_platform_summary(db_path, scope=all_scope, year=all_year_arg)
    if plat_scoped_df.empty:
        st.info(f"No cross-platform records match `{all_scope}` · `{all_year_label}`.")
    else:
        ap_views = int(plat_scoped_df["total_views"].sum())
        ap_items = int(plat_scoped_df["content_items"].sum())
        ap_likes = int(plat_scoped_df["total_likes"].sum())
        ap_comments = int(plat_scoped_df["total_comments"].sum())
        ap_shares = int(plat_scoped_df["total_shares"].sum())

        ak1, ak2, ak3, ak4, ak5 = st.columns(5)
        ak1.metric(f"Combined Views ({all_scope.title()})", f"{ap_views:,}")
        ak2.metric("Combined Items", f"{ap_items:,}")
        ak3.metric("Combined Likes", f"{ap_likes:,}")
        ak4.metric("Combined Comments", f"{ap_comments:,}")
        ak5.metric("Combined Shares", f"{ap_shares:,}")

        st.markdown(f"### 1. Platform Comparison: YouTube vs. Facebook vs. Instagram ({all_scope.title()} · {all_year_label})")
        pc1, pc2 = st.columns(2)
        with pc1:
            fig_plat_bar = px.bar(
                plat_scoped_df,
                x="platform",
                y="total_views",
                color="avg_engagement_rate_pct",
                hover_data=["content_items", "total_likes", "total_comments", "total_shares"],
                title=f"Total Views & Engagement Rate by Platform ({all_scope.title()} · {all_year_label})",
            )
            st.plotly_chart(fig_plat_bar, use_container_width=True)
        with pc2:
            fig_plat_pie = px.pie(
                plat_scoped_df,
                names="platform",
                values="total_views",
                title=f"Viewership Share Across All 3 Platforms ({all_scope.title()} · {all_year_label})",
            )
            st.plotly_chart(fig_plat_pie, use_container_width=True)
        st.dataframe(plat_scoped_df, use_container_width=True)

    st.divider()
    st.markdown(f"### 2. Combined Yearly Cohort Assessment ({all_scope.title()} · {all_year_label})")
    all_winners_df = get_yearly_cohort_winners(db_path, scope=all_scope, top_n=all_top_n, platform=None)
    all_cohort_df = get_yearly_cohort_assessment(
        db_path, scope=all_scope, top_n=all_top_n, year=all_year_arg, platform=None
    )
    if not all_cohort_df.empty:
        if not all_winners_df.empty:
            st.markdown("**Yearly #1 Category Winners Across All Platforms**")
            st.dataframe(all_winners_df, use_container_width=True)

        cc_l, cc_r = st.columns(2)
        with cc_l:
            plot_df = (
                all_cohort_df
                if all_year_arg is not None
                else all_cohort_df.groupby(["cohort", "unified_category"], as_index=False)[
                    ["items_in_cohort", "total_views", "total_engagement"]
                ].sum()
            )
            fig_all_coh = px.bar(
                plot_df,
                x="unified_category",
                y="engagement_share_pct" if all_year_arg is not None else "items_in_cohort",
                color="cohort",
                barmode="group",
                title=(
                    f"All Platforms ({all_scope.title()} · {all_year_label}): Category Share (%) Across 4 Cohorts"
                    if all_year_arg is not None
                    else f"All Platforms ({all_scope.title()} · All Years): Category Item Counts Across 4 Cohorts"
                ),
            )
            st.plotly_chart(fig_all_coh, use_container_width=True)
        with cc_r:
            all_coh_trend = st.selectbox(
                "Cohort for Multi-Year Trend",
                ["Most Viewed", "Most Liked", "Most Shared", "Most Engaged"],
                index=0,
                key="all_coh_trend",
            )
            all_trend_sub = all_cohort_df[all_cohort_df["cohort"] == all_coh_trend]
            if not all_trend_sub.empty:
                fig_all_yr = px.bar(
                    all_trend_sub,
                    x="published_year",
                    y="cohort_item_share_pct",
                    color="unified_category",
                    barmode="stack",
                    title=f"All Platforms ({all_scope.title()}): {all_coh_trend} Category Share (%) Across Years",
                )
                st.plotly_chart(fig_all_yr, use_container_width=True)
        st.dataframe(all_cohort_df, use_container_width=True)

    st.divider()
    st.markdown(f"### 3. Cross-Platform Category & Format Benchmarks ({all_scope.title()})")
    all_cat_comp = get_trending_vs_most_viewed_summary(
        db_path, scope=all_scope, group_by="category", platform=None
    )
    all_fmt_comp = get_trending_vs_most_viewed_summary(
        db_path, scope=all_scope, group_by="content_type", platform=None
    )
    if not all_cat_comp.empty:
        bc1, bc2 = st.columns(2)
        with bc1:
            fig_all_cat = px.bar(
                all_cat_comp,
                x="unified_category",
                y="view_share_pct",
                color="engagement_rate_pct",
                title=f"Combined All-Platform View Share (%) by Category ({all_scope.title()})",
            )
            st.plotly_chart(fig_all_cat, use_container_width=True)
        with bc2:
            if not all_fmt_comp.empty:
                fig_all_fmt = px.pie(
                    all_fmt_comp,
                    names="content_format",
                    values="total_views",
                    title=f"Combined Viewership Split by Content Format ({all_scope.title()})",
                )
                st.plotly_chart(fig_all_fmt, use_container_width=True)

        st.dataframe(
            get_side_by_side_category_ranks(db_path, scope=all_scope, platform=None),
            use_container_width=True,
        )
        st.dataframe(
            get_ranked_content_comparison(db_path, scope=all_scope, sort_by="most_viewed", platform=None, limit=50),
            use_container_width=True,
        )

    st.divider()
    st.markdown(f"### 4. Combined Top Creators & Comment Sentiment ({all_scope.title()} · {all_year_label})")
    all_creators_df = get_top_creators(
        db_path, scope=all_scope, platform=None, year=all_year_arg, limit=25
    )
    all_cm_plat = get_comments_summary(
        db_path,
        group_by="platform",
        platform=None,
        country_code="IN" if all_scope == "india" else None,
    )
    cr_c, cm_c = st.columns(2)
    with cr_c:
        if not all_creators_df.empty:
            fig_all_cr = px.bar(
                all_creators_df.head(15),
                x="creator_name",
                y="total_views",
                color="platform",
                hover_data=["unified_category", "content_items"],
                title=f"Top Creators Across All Platforms ({all_scope.title()} · {all_year_label})",
            )
            st.plotly_chart(fig_all_cr, use_container_width=True)
    with cm_c:
        if not all_cm_plat.empty:
            fig_all_cm = px.bar(
                all_cm_plat,
                x="platform",
                y=["positive_pct", "neutral_pct", "negative_pct"],
                barmode="stack",
                title=f"Comment Sentiment (%) Across All Platforms ({all_scope.title()})",
            )
            st.plotly_chart(fig_all_cm, use_container_width=True)

    if not all_creators_df.empty:
        st.dataframe(all_creators_df, use_container_width=True)

    st.divider()
    st.markdown("### 5. Download Multi-Sheet Excel (.xlsx) Reports")
    export_dir = BASE_DIR / "data" / "exports"
    export_specs = [
        ("Combined Global + India", "global_content_report.xlsx", None, False),
        ("India-Only Report", "india_content_report.xlsx", None, True),
        ("YouTube-Only Report", "youtube_report.xlsx", "youtube", False),
        ("Facebook-Only Report", "facebook_report.xlsx", "facebook", False),
        ("Instagram-Only Report", "instagram_report.xlsx", "instagram", False),
    ]
    exp_cols = st.columns(len(export_specs))
    for col, (label, fname, plat_filter, india_only) in zip(exp_cols, export_specs):
        fpath = export_dir / fname
        with col:
            if st.button(f"Generate {label}", key=f"btn_{fname}"):
                if india_only:
                    export_india_excel_report(db_path, fpath, platform=plat_filter)
                else:
                    export_excel_report(db_path, fpath, platform=plat_filter)
                st.success(f"Ready: {fname}")
            if fpath.exists():
                st.download_button(
                    label=f"Download {fname}",
                    data=fpath.read_bytes(),
                    file_name=fname,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key=f"dl_{fname}",
                )

    st.markdown("**Top Global Content Items Across All Platforms**")
    st.dataframe(get_top_content(db_path, platform=None, limit=100), use_container_width=True)


with tab_meta_reports:
    st.subheader("Official Meta Reports (Quarterly & Annual Macro Disclosures, 2022–2026)")
    st.info(
        "**Data Basis Notice — Quarterly Official Meta Reports:** All data in this tab is compiled strictly "
        "from **Meta's official quarterly reports** (*Meta Transparency Center — Widely Viewed Content Report, "
        "Q1 2022 – Q2 2026*), **Meta Quarterly Earnings Disclosures**, and **Meta-commissioned IPSOS India "
        "Research Studies**. These quarterly macro benchmarks are kept completely separate from scraped post-level "
        "rows in the other tabs."
    )

    mc1, mc2, mc3 = st.columns(3)
    with mc1:
        meta_off_res = st.radio(
            "Report Granularity",
            ["Quarterly Reports (2022 Q1–2026 Q2)", "Annual Summary (Yearly Avg)"],
            horizontal=True,
            key="meta_off_res",
        )
    with mc2:
        meta_off_year = st.selectbox(
            "Filter Year",
            ["All Years", 2026, 2025, 2024, 2023, 2022],
            index=0,
            key="meta_off_year",
        )
    with mc3:
        meta_off_region = st.radio(
            "IPSOS / Earnings Region",
            ["All", "India", "Global"],
            horizontal=True,
            key="meta_off_region",
        )

    off_yr_arg = None if meta_off_year == "All Years" else int(meta_off_year)
    off_is_annual = meta_off_res.startswith("Annual")

    mk1, mk2, mk3, mk4 = st.columns(4)
    mk1.metric("FB Recommended Views (Q2 2026)", "36.6%", delta="Peak 41.0% (Q4 2025)")
    mk2.metric("FB Native Posts Without Links (Q2 2026)", "98.9%", delta="Up from 84.3% (Q1 2022)")
    mk3.metric("IG Reels Time Share (Global)", "~50%", delta="200B+ daily plays (FB+IG)")
    mk4.metric("India Daily Video Watch Rate (IPSOS)", "97%", delta="92% prefer Reels")

    st.markdown("### 1. Facebook Quarterly Widely Viewed Content Report (US Organic Feed, 2022 Q1 – 2026 Q2)")
    wvcr_df = get_official_meta_wvcr(db_path, year=off_yr_arg, annual_summary=off_is_annual)
    if not wvcr_df.empty:
        x_col = "year" if off_is_annual else "period"
        y_cols = (
            ["avg_recommended_unconnected_pct", "avg_groups_joined_pct", "avg_with_links_pct", "avg_native_no_links_pct"]
            if off_is_annual
            else ["recommended_unconnected_pct", "groups_joined_pct", "with_links_pct"]
        )
        fig_wvcr = px.line(
            wvcr_df,
            x=x_col,
            y=y_cols,
            markers=True,
            title=f"Meta Official Quarterly Report: Feed Views Split ({meta_off_res})",
        )
        st.plotly_chart(fig_wvcr, use_container_width=True)
        st.dataframe(wvcr_df, use_container_width=True)

    st.divider()
    st.markdown("### 2. Official Meta Quarterly Earnings & IPSOS India Studies (Instagram & Facebook)")
    reg_arg = None if meta_off_region == "All" else meta_off_region
    ins_df = get_official_meta_insights(db_path, platform=None, region=reg_arg)
    if not ins_df.empty:
        cats_sub = ins_df[ins_df["metric_category"] == "Top Reels Categories"]
        pct_sub = ins_df[(ins_df["metric_category"] != "Top Reels Categories") & (ins_df["unit"] == "%")]
        ic1, ic2 = st.columns(2)
        with ic1:
            if not cats_sub.empty:
                fig_off_cats = px.bar(
                    cats_sub,
                    x="metric_name",
                    y="metric_value",
                    color="metric_value",
                    title="Meta / IPSOS India Report: Most Engaged Instagram Reels Categories (%)",
                )
                st.plotly_chart(fig_off_cats, use_container_width=True)
        with ic2:
            if not pct_sub.empty:
                fig_off_pct = px.bar(
                    pct_sub,
                    x="metric_name",
                    y="metric_value",
                    color="region",
                    title="Official Meta Quarterly & IPSOS Benchmarks (%)",
                )
                st.plotly_chart(fig_off_pct, use_container_width=True)
        st.dataframe(ins_df, use_container_width=True)


with tab_trends:
    st.subheader("Google Trends Search Interest (IG & FB)")
    st.info(
        "**Data Basis Notice — Google Trends:** Normalized **Google Search Interest (0–100)** and "
        "**Regional Share (%)** across categories (`food`, `music`, `technology`, `travel`, `beauty`, "
        "`fashion`, `comedy`, `fitness`) from CSV exports under `data/google_trends_results/`, organized by platform."
    )
    gt_tab_ig, gt_tab_fb = st.tabs(["IG", "FB"])
    with gt_tab_ig:
        _render_google_trends_platform("instagram")
    with gt_tab_fb:
        _render_google_trends_platform("facebook")
