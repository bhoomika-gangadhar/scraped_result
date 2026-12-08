"""Interactive Streamlit Dashboard for India, Continents, and World Content + Comments Analytics."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import streamlit as st

from src.analytics.excel_export import export_excel_report, export_india_excel_report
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
    get_scitech_top_items,
    get_scitech_topic_stats,
    get_side_by_side_category_ranks,
    get_top_content,
    get_top_creators,
    get_trending_vs_most_viewed_summary,
    get_world_category_stats,
)
from src.collectors.demo_seed import seed_demo_data
from src.config import BASE_DIR, Settings, load_countries
from src.db import get_connection, init_db

st.set_page_config(page_title="Global & India Content Analytics", layout="wide")

settings = Settings()
db_path = settings.duckdb_path


@st.cache_resource
def _ensure_db_initialized(path_str: str) -> bool:
    init_db(Path(path_str))
    return True


_ensure_db_initialized(str(db_path))

st.title("India, Continents & World Content Consumption Analytics")
st.caption("Most Viewed vs. Trending Content Types, Categories, Age Groups & Multilingual Comments")

with st.sidebar:
    st.header("Controls & Filters")
    has_local_keys = bool(
        settings.youtube_api_key or settings.apify_api_token or settings.anthropic_api_key
    )
    if has_local_keys:
        with st.expander("Admin / Demo Data Tools", expanded=False):
            if st.button("Load / Refresh Demo Data"):
                res = seed_demo_data(db_path)
                st.success(f"Loaded {res['content_rows']} content items & {res['comment_rows']} comments.")
            if st.button("Clear Demo Rows (Live Only)"):
                with get_connection(db_path) as con:
                    con.execute("DELETE FROM fact_comments WHERE is_demo = TRUE; DELETE FROM fact_content WHERE is_demo = TRUE;")
                st.success("Demo rows removed.")

    platform_choice = st.selectbox("Platform", ["all", "youtube", "instagram", "facebook"], index=0)
    countries = load_countries()
    continents = ["all"] + sorted({c["continent"] for c in countries})
    continent_choice = st.selectbox("Continent", continents, index=0)

    filtered_countries = [
        c for c in countries if continent_choice == "all" or c["continent"] == continent_choice
    ]
    country_options = ["all"] + [f"{c['country_code']} - {c['country_name']}" for c in filtered_countries]
    default_idx = next((i for i, x in enumerate(country_options) if x.startswith("IN -")), 0)
    country_label = st.selectbox("Country (Deep-Dive)", country_options, index=default_idx)
    country_code = "all" if country_label == "all" else country_label.split(" - ")[0]

plat_arg = None if platform_choice == "all" else platform_choice
world_df = get_world_category_stats(db_path, platform=plat_arg)

if world_df.empty:
    st.info(
        "Your DuckDB database is currently empty. Click **Load / Refresh Demo Data** in the sidebar "
        "to explore the dashboard right away, or run `python -m src.pipeline collect-youtube`."
    )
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

tab_india, tab_hist, tab_creators, tab_scitech, tab_fb, tab_ig, tab_mv_trend, tab_age, tab_world, tab_country, tab_comments, tab_export = st.tabs(
    [
        "India Statistics",
        "Historical (Multi-Year)",
        "Top Creators",
        "Science & Tech Topics",
        "Facebook",
        "Instagram",
        "Most Viewed vs. Trending",
        "Age Groups",
        "World & Continents",
        "Country Deep-Dive",
        "Comments Analysis",
        "Excel Exports",
    ]
)


def _render_platform_tab(platform_name: str) -> None:
    """Render Meta-native Viewership, Engagement, and Format (Reels vs Posts) analytics."""
    label = platform_name.title()
    st.subheader(f"{label} Viewership, Format & Engagement Analytics")
    st.caption(
        f"Evaluated on {label} engagement & viewership criteria: Views (Reels/Videos), Likes, Comments, "
        "Shares, and Format comparison (Reels vs. Long Video vs. Image/Carousel Posts)."
    )

    scope_sel = st.radio(
        f"{label} Geography Scope",
        ["world", "india", "continent"],
        horizontal=True,
        key=f"{platform_name}_scope",
    )

    fmt_df = get_meta_performance_summary(db_path, platform=platform_name, scope=scope_sel, group_by="format")
    cat_df = get_meta_performance_summary(db_path, platform=platform_name, scope=scope_sel, group_by="category")
    cat_fmt_df = get_meta_performance_summary(
        db_path, platform=platform_name, scope=scope_sel, group_by="category_format"
    )

    if fmt_df.empty:
        st.info(
            f"No {label} records found for `{scope_sel}`. Run `python -m src.pipeline collect-apify "
            f"--platform {platform_name}` or switch geography scope."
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

    st.markdown(f"### 1. Format Winner: Reels vs. Video vs. Image/Carousel Posts ({scope_sel.title()})")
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
            color="region" if scope_sel == "continent" else "engagement_rate_on_views_pct",
            barmode="group",
            hover_data=["avg_views_per_video", "items_count"],
            title=f"{label}: Video/Reel Views & Engagement Rate by Format",
        )
        st.plotly_chart(fig_fmt_views, use_container_width=True)
    st.dataframe(fmt_df, use_container_width=True)

    st.markdown(f"### 2. Category Performance: Views & Total Engagement ({scope_sel.title()})")
    c_ch1, c_ch2 = st.columns(2)
    with c_ch1:
        fig_cat_views = px.bar(
            cat_df,
            x="unified_category",
            y="total_views",
            color="region" if scope_sel == "continent" else "engagement_rate_on_views_pct",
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
    top_meta_df = get_meta_top_items(db_path, platform=platform_name, scope=scope_sel, sort_by=meta_sort, limit=50)
    st.dataframe(top_meta_df, use_container_width=True)

    cr_meta_df = get_top_creators(db_path, scope=scope_sel, platform=platform_name, limit=25)
    if not cr_meta_df.empty:
        fig_cr_meta = px.bar(
            cr_meta_df.head(15),
            x="creator_name",
            y="total_likes" if meta_sort == "likes" else "total_views",
            color="unified_category",
            hover_data=["total_views", "total_likes", "total_comments", "content_items"],
            title=f"{label}: Top Creators ({scope_sel.title()})",
        )
        st.plotly_chart(fig_cr_meta, use_container_width=True)
        st.dataframe(cr_meta_df, use_container_width=True)

    st.markdown(f"### 4. {label} Comments Sentiment")
    cm_country = get_comments_summary(db_path, group_by="country", platform=platform_name)
    cm_cat = get_comments_summary(db_path, group_by="category", platform=platform_name)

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


with tab_india:
    st.subheader("Separate India Statistics (Trending vs. Most Viewed)")
    in_cat = get_trending_vs_most_viewed_summary(db_path, scope="india", group_by="category", platform=plat_arg)
    in_type = get_trending_vs_most_viewed_summary(db_path, scope="india", group_by="content_type", platform=plat_arg)
    in_both = get_trending_vs_most_viewed_summary(db_path, scope="india", group_by="both", platform=plat_arg)

    if in_cat.empty:
        st.warning("No India (`IN`) records found for the current platform filter.")
    else:
        in_views = int(in_cat["total_views"].sum())
        in_items = int(in_cat["content_items"].sum())
        in_top_cat = str(in_cat.iloc[0]["unified_category"])
        shorts_row = in_type[in_type["content_format"] == "short_video"]
        shorts_pct = float(shorts_row["view_share_pct"].iloc[0]) if not shorts_row.empty else 0.0
        in_cm_all = get_comments_summary(db_path, group_by="country", platform=plat_arg, country_code="IN")
        in_pos_pct = float(in_cm_all["positive_pct"].iloc[0]) if not in_cm_all.empty else 0.0

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("India Total Views", f"{in_views:,}")
        k2.metric("India Content Items", f"{in_items:,}")
        k3.metric("Top India Category", in_top_cat)
        k4.metric("India Shorts View Share", f"{shorts_pct:.1f}%")
        k5.metric("India Positive Comments", f"{in_pos_pct:.1f}%")

        c_left, c_right = st.columns(2)
        with c_left:
            in_melt = in_cat.melt(
                id_vars=["unified_category"],
                value_vars=["view_share_pct", "trending_share_pct"],
                var_name="Metric",
                value_name="Share (%)",
            )
            fig_in_cat = px.bar(
                in_melt,
                x="unified_category",
                y="Share (%)",
                color="Metric",
                barmode="group",
                title="India: Most Viewed Share (%) vs. Trending Count Share (%)",
            )
            st.plotly_chart(fig_in_cat, use_container_width=True)
        with c_right:
            fig_in_type = px.pie(
                in_type,
                names="content_format",
                values="total_views",
                title="India: Viewership Split by Content Type",
            )
            st.plotly_chart(fig_in_type, use_container_width=True)

        st.markdown("**India Side-by-Side Category Rank (Most Watched vs. Trending)**")
        st.dataframe(
            get_side_by_side_category_ranks(db_path, scope="india", platform=plat_arg),
            use_container_width=True,
        )

        india_group = st.radio(
            "India Breakdown Dimension",
            ["category", "content_type", "both"],
            horizontal=True,
            key="india_group_radio",
        )
        summary_df = in_cat if india_group == "category" else (in_type if india_group == "content_type" else in_both)
        st.markdown("**India Category & Content-Type Summary (Most Viewed vs. Trending)**")
        st.dataframe(summary_df, use_container_width=True)

        sort_mode = st.radio(
            "Rank India Content By",
            ["most_viewed", "trending"],
            format_func=lambda x: "Most Viewed (Total Views)" if x == "most_viewed" else "Trending Order (trending_rank)",
            horizontal=True,
        )
        in_items_df = get_ranked_content_comparison(
            db_path, scope="india", sort_by=sort_mode, platform=plat_arg, limit=50
        )
        st.dataframe(in_items_df, use_container_width=True)

        in_langs_df = get_india_language_stats(db_path, platform=plat_arg)
        in_cm_cat_df = get_comments_summary(db_path, group_by="category", platform=plat_arg, country_code="IN")

        l_col, cm_col = st.columns(2)
        with l_col:
            st.markdown("**India Language Breakdown**")
            if not in_langs_df.empty:
                fig_in_lang = px.bar(
                    in_langs_df.head(12),
                    x="language",
                    y="total_views",
                    color="india_view_share_pct",
                    title="India: Top Languages by Viewership",
                )
                st.plotly_chart(fig_in_lang, use_container_width=True)
            st.dataframe(in_langs_df, use_container_width=True)
        with cm_col:
            st.markdown("**India Comments Breakdown by Category**")
            if not in_cm_cat_df.empty:
                fig_in_cm = px.bar(
                    in_cm_cat_df,
                    x="unified_category",
                    y=["positive_pct", "neutral_pct", "negative_pct"],
                    barmode="stack",
                    title="India: Comment Sentiment (%) by Category",
                )
                st.plotly_chart(fig_in_cm, use_container_width=True)
            st.dataframe(in_cm_cat_df, use_container_width=True)

        in_creators_df = get_top_creators(db_path, scope="india", platform=plat_arg, limit=25)
        if not in_creators_df.empty:
            st.markdown("**Top Creators Driving India Viewership**")
            fig_in_cr = px.bar(
                in_creators_df.head(15),
                x="creator_name",
                y="total_views",
                color="unified_category",
                hover_data=["platform", "content_items"],
                title="Top 15 India Creators by Views & Category",
            )
            st.plotly_chart(fig_in_cr, use_container_width=True)
            st.dataframe(in_creators_df, use_container_width=True)

        in_export_path = BASE_DIR / "data" / "exports" / "india_content_report.xlsx"
        if st.button("Generate India-Only Excel Report"):
            export_india_excel_report(db_path, in_export_path, platform=plat_arg)
            st.success(f"Generated {in_export_path.name}")
        if in_export_path.exists():
            st.download_button(
                label="Download india_content_report.xlsx",
                data=in_export_path.read_bytes(),
                file_name="india_content_report.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

with tab_hist:
    st.subheader("Historical Multi-Year Viewership Analysis (Across Years)")
    st.caption("Viewership evolution by year across YouTube (2020–2026), Instagram (2018–2026), and Facebook (2017–2026).")
    hc1, hc2 = st.columns(2)
    with hc1:
        hist_scope = st.radio("History Scope", ["world", "india", "continent"], horizontal=True, key="hist_scope")
    with hc2:
        hist_dim = st.radio(
            "History Dimension",
            ["year_category", "year_format", "year_only"],
            horizontal=True,
            key="hist_dim",
        )

    hist_df = get_historical_yearly_stats(
        db_path,
        scope=hist_scope,
        group_by=hist_dim,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
    )
    if hist_df.empty:
        st.info("No historical timestamped records found for current filters.")
    else:
        yr_only_df = get_historical_yearly_stats(
            db_path,
            scope=hist_scope,
            group_by="year_only",
            platform=plat_arg,
            continent=None if continent_choice == "all" else continent_choice,
        )
        ch_h1, ch_h2 = st.columns(2)
        with ch_h1:
            fig_yr_vol = px.bar(
                yr_only_df,
                x="published_year",
                y="total_views",
                color="region",
                barmode="group",
                title=f"Total Tracked Views by Year ({hist_scope.title()})",
            )
            st.plotly_chart(fig_yr_vol, use_container_width=True)
        with ch_h2:
            if hist_dim != "year_only":
                color_dim = "unified_category" if hist_dim == "year_category" else "content_format"
                fig_yr_share = px.bar(
                    hist_df,
                    x="published_year",
                    y="yearly_view_share_pct",
                    color=color_dim,
                    barmode="stack",
                    facet_row="region" if hist_scope == "continent" and continent_choice == "all" else None,
                    title=f"Category / Format Share (%) Shift Across Years ({hist_scope.title()})",
                    height=720 if hist_scope == "continent" and continent_choice == "all" else 420,
                )
                st.plotly_chart(fig_yr_share, use_container_width=True)
            else:
                fig_yr_shorts = px.line(
                    yr_only_df,
                    x="published_year",
                    y="short_video_share_pct",
                    color="region",
                    markers=True,
                    title="Short-Video View Share (%) Across Years",
                )
                st.plotly_chart(fig_yr_shorts, use_container_width=True)

        st.dataframe(hist_df, use_container_width=True)

with tab_creators:
    st.subheader("Top Creators Leaderboard (Audit Who Drives Any Category)")
    cr_c1, cr_c2, cr_c3 = st.columns(3)
    with cr_c1:
        cr_scope = st.selectbox("Scope", ["world", "india", "continent"], index=1, key="cr_scope")
    with cr_c2:
        all_cats = ["all"] + sorted(world_df["unified_category"].dropna().unique().tolist())
        default_cat_idx = next((i for i, c in enumerate(all_cats) if c == "Education & How-To"), 0)
        cr_cat = st.selectbox("Category Filter", all_cats, index=default_cat_idx, key="cr_cat")
    with cr_c3:
        cr_limit = st.slider("Top N Creators", min_value=10, max_value=100, value=30, step=10)

    creators_df = get_top_creators(
        db_path,
        scope=cr_scope,
        category=None if cr_cat == "all" else cr_cat,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
        country_code=None if country_code == "all" else country_code,
        limit=cr_limit,
    )
    if creators_df.empty:
        st.info("No creator records match these filters.")
    else:
        cr_ch1, cr_ch2 = st.columns(2)
        with cr_ch1:
            fig_cr_views = px.bar(
                creators_df.head(20),
                x="creator_name",
                y="total_views",
                color="unified_category" if cr_cat == "all" else "platform",
                hover_data=["country_name", "content_items"],
                title=f"Top Creators by Views ({cr_scope.title()} | {cr_cat})",
            )
            st.plotly_chart(fig_cr_views, use_container_width=True)
        with cr_ch2:
            fig_cr_pie = px.pie(
                creators_df.head(12),
                names="creator_name",
                values="total_views",
                title="Viewership Concentration Among Top 12 Creators",
            )
            st.plotly_chart(fig_cr_pie, use_container_width=True)
        st.dataframe(creators_df, use_container_width=True)

with tab_scitech:
    st.subheader("Science & Tech: Most Watched Topics & Creators")
    sci_scope = st.radio("Science & Tech Scope", ["world", "india", "continent"], horizontal=True, key="sci_scope")
    sci_topics_df = get_scitech_topic_stats(
        db_path,
        scope=sci_scope,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
        by_year=False,
    )
    sci_yearly_df = get_scitech_topic_stats(
        db_path,
        scope=sci_scope,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
        by_year=True,
    )

    if sci_topics_df.empty:
        st.info("No Science & Tech records found for current filters.")
    else:
        sc1, sc2 = st.columns(2)
        with sc1:
            fig_sci_bar = px.bar(
                sci_topics_df,
                x="topic_label",
                y="total_views",
                color="region" if sci_scope == "continent" else "engagement_rate_pct",
                barmode="group",
                title=f"Most Watched Topics Under Science & Tech ({sci_scope.title()})",
            )
            st.plotly_chart(fig_sci_bar, use_container_width=True)
        with sc2:
            fig_sci_pie = px.pie(
                sci_topics_df,
                names="topic_label",
                values="total_views",
                title=f"Science & Tech Topic Share ({sci_scope.title()})",
            )
            st.plotly_chart(fig_sci_pie, use_container_width=True)

        if not sci_yearly_df.empty and "published_year" in sci_yearly_df.columns:
            fig_sci_yr = px.line(
                sci_yearly_df.dropna(subset=["published_year"]),
                x="published_year",
                y="total_views",
                color="topic_label",
                markers=True,
                title=f"Science & Tech Topics Over Years ({sci_scope.title()})",
            )
            st.plotly_chart(fig_sci_yr, use_container_width=True)

        st.dataframe(sci_topics_df, use_container_width=True)

        topic_opts = ["all"] + sorted(sci_topics_df["topic_label"].unique().tolist())
        sel_topic = st.selectbox("Filter Science & Tech Top Videos by Topic", topic_opts, index=0)
        st.dataframe(
            get_scitech_top_items(
                db_path,
                scope=sci_scope,
                topic_label=None if sel_topic == "all" else sel_topic,
                platform=plat_arg,
                limit=100,
            ),
            use_container_width=True,
        )

with tab_fb:
    _render_platform_tab("facebook")

with tab_ig:
    _render_platform_tab("instagram")

with tab_mv_trend:
    st.subheader("Most Viewed vs. Trending Comparison: India, Continents & Whole World")
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        scope_choice = st.selectbox("Scope", ["india", "continent", "world"], index=1)
    with col_s2:
        group_choice = st.selectbox("Group By", ["category", "content_type", "both"], index=0)

    comp_df = get_trending_vs_most_viewed_summary(
        db_path,
        scope=scope_choice,
        group_by=group_choice,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
    )

    if not comp_df.empty:
        mv_c1, mv_c2 = st.columns(2)
        with mv_c1:
            x_dim = "unified_category" if "unified_category" in comp_df.columns else "content_format"
            mv_melt = comp_df.melt(
                id_vars=["region", x_dim] + (["content_format"] if group_choice == "both" else []),
                value_vars=["view_share_pct", "trending_share_pct"],
                var_name="Share_Type",
                value_name="Share (%)",
            )
            fig_mv_bar = px.bar(
                mv_melt,
                x=x_dim,
                y="Share (%)",
                color="Share_Type",
                barmode="group",
                facet_row="region" if scope_choice == "continent" and continent_choice == "all" else None,
                title=f"View Share (%) vs. Trending Count Share (%) ({scope_choice.title()})",
                height=750 if scope_choice == "continent" and continent_choice == "all" else 420,
            )
            st.plotly_chart(fig_mv_bar, use_container_width=True)
        with mv_c2:
            fig_rank_scatter = px.scatter(
                comp_df,
                x="most_viewed_rank",
                y="trending_rank_order",
                size="total_views",
                color="region" if scope_choice == "continent" else x_dim,
                hover_name=x_dim,
                title="Most Viewed Rank vs. Trending Rank (Lower = Stronger)",
            )
            fig_rank_scatter.update_yaxes(autorange="reversed")
            fig_rank_scatter.update_xaxes(autorange="reversed")
            st.plotly_chart(fig_rank_scatter, use_container_width=True)

    st.markdown("**Side-by-Side Category Rank Table (Rank #1..N)**")
    sbs_mv = get_side_by_side_category_ranks(
        db_path,
        scope=scope_choice,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
    )
    st.dataframe(sbs_mv, use_container_width=True)

    st.markdown("**Detailed Metrics**")
    st.dataframe(comp_df, use_container_width=True)

    st.markdown("**Ranked Items (Showing Both `most_viewed_rank` and `trending_rank`)**")
    item_sort = st.radio(
        "Item Sort Order",
        ["most_viewed", "trending"],
        horizontal=True,
        key="global_item_sort",
    )
    ranked_items_df = get_ranked_content_comparison(
        db_path,
        scope=scope_choice,
        sort_by=item_sort,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
        limit=100,
    )
    st.dataframe(ranked_items_df, use_container_width=True)

with tab_age:
    st.subheader("Target Age-Group Viewership, Categories & Comment Sentiment")
    st.caption(
        "Target age groups are classified from content metadata (title, creator, category, format, madeForKids) "
        "by Claude Haiku 5.5—public social APIs do not expose private viewer age analytics."
    )
    age_scope = st.radio(
        "Age Group Scope",
        ["india", "continent", "world"],
        horizontal=True,
        key="age_scope_radio",
    )
    age_only_df = get_age_group_stats(
        db_path,
        scope=age_scope,
        group_by="age_only",
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
    )
    age_cat_df = get_age_group_stats(
        db_path,
        scope=age_scope,
        group_by="age_category",
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
    )
    age_country_df = get_age_group_stats(
        db_path,
        scope="world" if age_scope == "world" else age_scope,
        group_by="age_country",
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
    )

    if not age_only_df.empty:
        c_ag1, c_ag2 = st.columns(2)
        with c_ag1:
            fig_age_bar = px.bar(
                age_only_df,
                x="target_age_group",
                y="view_share_pct",
                color="region",
                barmode="group",
                title=f"Viewership Share (%) by Target Age Group ({age_scope.title()})",
            )
            st.plotly_chart(fig_age_bar, use_container_width=True)
        with c_ag2:
            if not age_cat_df.empty:
                fig_age_tree = px.bar(
                    age_cat_df,
                    x="target_age_group",
                    y="total_views",
                    color="unified_category",
                    title=f"Views by Target Age Group & Category ({age_scope.title()})",
                )
                st.plotly_chart(fig_age_tree, use_container_width=True)

        c_ag3, c_ag4 = st.columns(2)
        with c_ag3:
            sent_age_df = age_only_df.dropna(subset=["positive_comment_pct"])
            if not sent_age_df.empty:
                fig_age_sent = px.bar(
                    sent_age_df,
                    x="target_age_group",
                    y=["positive_comment_pct", "negative_comment_pct"],
                    barmode="group",
                    title="Positive vs. Negative Comment % by Target Age Group",
                )
                st.plotly_chart(fig_age_sent, use_container_width=True)
        with c_ag4:
            if not age_country_df.empty:
                fig_age_country = px.bar(
                    age_country_df,
                    x="country_name",
                    y="total_views",
                    color="target_age_group",
                    title="Country Viewership Split by Target Age Group",
                )
                st.plotly_chart(fig_age_country, use_container_width=True)

        st.markdown("**Age Group Summary (Viewership + Engagement + Comment Sentiment)**")
        st.dataframe(age_only_df, use_container_width=True)
        st.markdown("**Age Group x Category Breakdown**")
        st.dataframe(age_cat_df, use_container_width=True)
        st.markdown("**Country x Target Age Group Breakdown**")
        st.dataframe(age_country_df, use_container_width=True)

with tab_world:
    st.subheader("World Category Viewership Share")
    c1, c2 = st.columns(2)
    with c1:
        fig_world = px.bar(
            world_df,
            x="unified_category",
            y="world_view_share_pct",
            color="engagement_rate_pct",
            title="World Viewership Share (%) by Category",
            labels={"unified_category": "Category", "world_view_share_pct": "Share (%)"},
        )
        st.plotly_chart(fig_world, use_container_width=True)
    with c2:
        fig_plat = px.pie(
            plat_summary,
            names="platform",
            values="total_views",
            title="Platform Share of Tracked Views",
        )
        st.plotly_chart(fig_plat, use_container_width=True)

    st.subheader("Continent x Category Over-Index Heatmap (vs. World Average = 1.0)")
    cont_df = get_continent_category_stats(db_path, platform=plat_arg)
    if not cont_df.empty:
        pivot_idx = cont_df.pivot(
            index="continent", columns="unified_category", values="over_index_vs_world"
        ).fillna(0)
        fig_heat = px.imshow(
            pivot_idx,
            text_auto=True,
            aspect="auto",
            color_continuous_scale="RdBu",
            color_continuous_midpoint=1.0,
            title="Regional Category Over-Index (>1.0 means stronger than global average)",
        )
        st.plotly_chart(fig_heat, use_container_width=True)

        fig_cont_views = px.bar(
            cont_df,
            x="continent",
            y="total_views",
            color="unified_category",
            title="Continent Viewership Volume by Category",
        )
        st.plotly_chart(fig_cont_views, use_container_width=True)
        st.dataframe(cont_df, use_container_width=True)

with tab_country:
    st.subheader(f"Country Viewership vs. World ({country_label})")
    c_df = get_country_category_stats(
        db_path,
        platform=plat_arg,
        continent=None if continent_choice == "all" else continent_choice,
        country_code=None if country_code == "all" else country_code,
    )
    if not c_df.empty:
        if country_code != "all":
            cc1, cc2 = st.columns(2)
            with cc1:
                melted = c_df.melt(
                    id_vars=["unified_category"],
                    value_vars=["country_share_pct", "world_share_pct"],
                    var_name="Scope",
                    value_name="Share (%)",
                )
                fig_cmp = px.bar(
                    melted,
                    x="unified_category",
                    y="Share (%)",
                    color="Scope",
                    barmode="group",
                    title=f"{country_label} vs. World Category Share (%)",
                )
                st.plotly_chart(fig_cmp, use_container_width=True)
            with cc2:
                fig_oi = px.bar(
                    c_df,
                    x="unified_category",
                    y="over_index_vs_world",
                    color="engagement_rate_pct",
                    title=f"{country_label}: Category Over-Index vs. World (1.0 = Global Avg)",
                )
                fig_oi.add_hline(y=1.0, line_dash="dash", line_color="gray")
                st.plotly_chart(fig_oi, use_container_width=True)
        else:
            cc1, cc2 = st.columns(2)
            with cc1:
                fig_c_views = px.bar(
                    c_df,
                    x="country_name",
                    y="total_views",
                    color="unified_category",
                    title="Country Viewership Breakdown by Category",
                )
                st.plotly_chart(fig_c_views, use_container_width=True)
            with cc2:
                c_pivot = c_df.pivot(
                    index="country_name", columns="unified_category", values="country_share_pct"
                ).fillna(0)
                fig_c_heat = px.imshow(
                    c_pivot,
                    text_auto=True,
                    aspect="auto",
                    title="Country x Category Share (%) Heatmap",
                )
                st.plotly_chart(fig_c_heat, use_container_width=True)
        st.dataframe(c_df, use_container_width=True)

with tab_comments:
    st.subheader("Multilingual Comment Sentiment & Intent Analysis")
    col_a, col_b = st.columns(2)
    with col_a:
        cm_cont = get_comments_summary(db_path, group_by="continent", platform=plat_arg)
        if not cm_cont.empty:
            fig_sent = px.bar(
                cm_cont,
                x="continent",
                y=["positive_pct", "neutral_pct", "negative_pct"],
                title="Sentiment Split (%) by Continent",
                barmode="stack",
            )
            st.plotly_chart(fig_sent, use_container_width=True)
    with col_b:
        cm_cat = get_comments_summary(db_path, group_by="category", platform=plat_arg)
        if not cm_cat.empty:
            fig_intent = px.bar(
                cm_cat,
                x="unified_category",
                y=["praise_pct", "question_pct", "criticism_pct", "humor_pct", "debate_pct", "spam_pct"],
                title="Comment Intent Breakdown (%) by Category",
                barmode="stack",
            )
            st.plotly_chart(fig_intent, use_container_width=True)

    cm_plat = get_comments_summary(db_path, group_by="platform", platform=None)
    cm_country = get_comments_summary(db_path, group_by="country", platform=plat_arg)

    col_c, col_d = st.columns(2)
    with col_c:
        if not cm_plat.empty:
            fig_cm_plat = px.bar(
                cm_plat,
                x="platform",
                y=["positive_pct", "neutral_pct", "negative_pct"],
                barmode="stack",
                title="Comment Sentiment (%) by Platform",
            )
            st.plotly_chart(fig_cm_plat, use_container_width=True)
    with col_d:
        if not cm_country.empty:
            fig_cm_ctry = px.bar(
                cm_country,
                x="country_name",
                y=["positive_pct", "neutral_pct", "negative_pct"],
                barmode="stack",
                title="Comment Sentiment (%) by Country",
            )
            st.plotly_chart(fig_cm_ctry, use_container_width=True)

    st.subheader("Country-Level Comment Metrics")
    st.dataframe(cm_country, use_container_width=True)

    st.subheader("Top Liked Comments Sample")
    sample_cm = get_sample_comments(
        db_path,
        platform=plat_arg,
        country_code=None if country_code == "all" else country_code,
        limit=50,
    )
    st.dataframe(sample_cm, use_container_width=True)

with tab_export:
    st.subheader("Download Multi-Sheet Excel (.xlsx) Reports")
    export_dir = BASE_DIR / "data" / "exports"
    export_specs = [
        ("Combined Global + Continents + India", "global_content_report.xlsx", None, False),
        ("India-Only Report", "india_content_report.xlsx", plat_arg, True),
        ("YouTube-Only Report", "youtube_report.xlsx", "youtube", False),
        ("Facebook-Only Report", "facebook_report.xlsx", "facebook", False),
        ("Instagram-Only Report", "instagram_report.xlsx", "instagram", False),
    ]

    cols = st.columns(len(export_specs))
    for col, (label, fname, plat_filter, india_only) in zip(cols, export_specs):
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

    st.subheader("Top Content Items")
    st.dataframe(get_top_content(db_path, platform=plat_arg, limit=100), use_container_width=True)
