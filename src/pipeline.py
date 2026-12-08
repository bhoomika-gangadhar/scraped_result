"""CLI entrypoint for initializing DB, collecting data, analyzing comments, and exporting Excel."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.analytics.excel_export import export_excel_report, export_india_excel_report
from src.collectors.apify_social import collect_apify_facebook, collect_apify_instagram
from src.collectors.demo_seed import seed_demo_data
from src.collectors.facebook import collect_facebook_pages
from src.collectors.google_trends import ingest_google_trends_dir
from src.collectors.meta_official_reports import seed_official_meta_reports
from src.collectors.meta_templates import import_social_csv, import_social_dataset
from src.collectors.youtube import (
    collect_scitech_topics,
    collect_youtube_history,
    collect_youtube_trending,
)
from src.config import BASE_DIR, Settings
from src.db import init_db
from src.nlp.comment_analyzer import analyze_pending_comments
from src.nlp.content_classifier import classify_content_age_groups, classify_scitech_topics


def main() -> None:
    settings = Settings()
    parser = argparse.ArgumentParser(description="Global Content & Comments Analytics Pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize DuckDB schema and seed geography dimensions")

    sub.add_parser("load-official-meta", help="Load verified Official Meta WVCR & IPSOS/Earnings reports (2022-2026)")

    gt_p = sub.add_parser("load-google-trends", help="Import Google Trends CSV exports under data/google_trends_results")
    gt_p.add_argument("--dir", type=Path, default=BASE_DIR / "data" / "google_trends_results")

    demo_p = sub.add_parser("demo", help="Load realistic multi-continent demo data")
    demo_p.add_argument("--pending-comments", action="store_true", help="Leave comments un-analyzed for testing Haiku")

    yt_p = sub.add_parser("collect-youtube", help="Collect YouTube mostPopular videos & comments")
    yt_p.add_argument("--countries", type=str, default="", help="Comma-separated country codes (e.g. IN,US,GB)")
    yt_p.add_argument("--max-videos", type=int, default=settings.max_videos_per_country)
    yt_p.add_argument("--max-comments", type=int, default=settings.max_comments_per_video)

    yth_p = sub.add_parser("collect-youtube-history", help="Collect multi-year historical YouTube viewership (no comments)")
    yth_p.add_argument("--years", type=str, default="2020,2021,2022,2023,2024,2025,2026")
    yth_p.add_argument("--countries", type=str, default="IN,US,GB,BR,JP,NG,AU")
    yth_p.add_argument("--max-videos", type=int, default=50)

    sci_p = sub.add_parser("collect-scitech-topics", help="Collect top-viewed YouTube videos by Science & Tech topic")
    sci_p.add_argument("--countries", type=str, default="IN,US")
    sci_p.add_argument("--max-videos", type=int, default=35)
    sci_p.add_argument("--published-after", type=str, default="2021-01-01T00:00:00Z")

    fb_p = sub.add_parser("collect-facebook", help="Collect Facebook Page posts & comments via Meta Graph API")
    fb_p.add_argument("--max-posts", type=int, default=20)
    fb_p.add_argument("--max-comments", type=int, default=25)

    apify_p = sub.add_parser("collect-apify", help="Collect public Facebook and/or Instagram data via Apify")
    apify_p.add_argument("--platform", choices=["facebook", "instagram", "all"], default="all")
    apify_p.add_argument("--max-posts", type=int, default=8)
    apify_p.add_argument("--max-comments", type=int, default=15)
    apify_p.add_argument("--no-fb-comments", action="store_true", help="Skip separate Facebook comments actor run")

    imp_p = sub.add_parser("import-social", help="Import Instagram or Facebook CSV export")
    imp_p.add_argument("--platform", required=True, choices=["instagram", "facebook"])
    imp_p.add_argument("--csv", required=True, type=Path)
    imp_p.add_argument("--comments-csv", type=Path, default=None)

    bulk_p = sub.add_parser(
        "import-dataset",
        help="Import bulk FB/IG datasets from CSV, JSON, JSONL, or Parquet (Bright Data / CrowdTangle / Apify)",
    )
    bulk_p.add_argument("--platform", required=True, choices=["instagram", "facebook"])
    bulk_p.add_argument("--file", required=True, type=Path)
    bulk_p.add_argument("--default-country", type=str, default="US")
    bulk_p.add_argument("--default-category", type=str, default="entertainment")

    nlp_p = sub.add_parser("analyze-comments", help="Classify pending comments using Claude Haiku")
    nlp_p.add_argument("--max-comments", type=int, default=1000)
    nlp_p.add_argument("--batch-size", type=int, default=settings.anthropic_batch_size)
    nlp_p.add_argument("--model", type=str, default=settings.anthropic_model)
    nlp_p.add_argument("--platform", choices=["all", "youtube", "facebook", "instagram"], default="all")

    age_p = sub.add_parser("classify-content", help="Classify target age groups for content using Claude Haiku")
    age_p.add_argument("--max-items", type=int, default=1500)
    age_p.add_argument("--batch-size", type=int, default=40)
    age_p.add_argument("--model", type=str, default=settings.anthropic_model)
    age_p.add_argument("--reclassify-all", action="store_true")

    scit_p = sub.add_parser("classify-scitech-topics", help="Tag Science & Tech content sub-topics using Claude Haiku")
    scit_p.add_argument("--max-items", type=int, default=1000)
    scit_p.add_argument("--batch-size", type=int, default=40)
    scit_p.add_argument("--model", type=str, default=settings.anthropic_model)

    exp_p = sub.add_parser("export-excel", help="Generate multi-sheet .xlsx analytics report")
    exp_p.add_argument("--out", type=Path, default=None)
    exp_p.add_argument("--platform", type=str, default="all", help="all, youtube, instagram, or facebook")
    exp_p.add_argument("--india-only", action="store_true", help="Export standalone India-only workbook")

    args = parser.parse_args()
    init_db(settings.duckdb_path)

    if args.command == "init":
        print(f"Database initialized at {settings.duckdb_path}")

    elif args.command == "load-official-meta":
        res = seed_official_meta_reports(settings.duckdb_path)
        print(f"Official Meta reports seeded: {res}")

    elif args.command == "load-google-trends":
        res = ingest_google_trends_dir(trends_dir=args.dir, db_path=settings.duckdb_path)
        print(f"Google Trends import complete: {res}")

    elif args.command == "demo":
        res = seed_demo_data(settings.duckdb_path, leave_comments_pending=args.pending_comments)
        print(f"Demo data seeded: {res}")

    elif args.command == "collect-youtube":
        countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()] or None
        res = collect_youtube_trending(
            api_key=settings.youtube_api_key,
            db_path=settings.duckdb_path,
            country_codes=countries,
            max_videos_per_country=args.max_videos,
            max_comments_per_video=args.max_comments,
        )
        print(f"YouTube collection complete: {res}")

    elif args.command == "collect-youtube-history":
        yrs = [int(y.strip()) for y in args.years.split(",") if y.strip()]
        countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
        res = collect_youtube_history(
            api_key=settings.youtube_api_key,
            db_path=settings.duckdb_path,
            years=yrs,
            country_codes=countries,
            max_videos_per_year=args.max_videos,
        )
        print(f"YouTube historical collection complete: {res}")

    elif args.command == "collect-scitech-topics":
        countries = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
        res = collect_scitech_topics(
            api_key=settings.youtube_api_key,
            db_path=settings.duckdb_path,
            country_codes=countries,
            max_videos_per_topic=args.max_videos,
            published_after=args.published_after,
        )
        print(f"Science & Tech topics collection complete: {res}")

    elif args.command == "collect-facebook":
        res = collect_facebook_pages(
            access_token=settings.meta_access_token,
            db_path=settings.duckdb_path,
            max_posts_per_page=args.max_posts,
            max_comments_per_post=args.max_comments,
        )
        print(f"Facebook collection complete: {res}")

    elif args.command == "collect-apify":
        if args.platform in {"facebook", "all"}:
            fb_res = collect_apify_facebook(
                api_token=settings.apify_api_token,
                db_path=settings.duckdb_path,
                max_posts_per_page=args.max_posts,
                max_comments_per_post=args.max_comments,
                fetch_comments_actor=not args.no_fb_comments,
            )
            print(f"Apify Facebook collection complete: {fb_res}")
        if args.platform in {"instagram", "all"}:
            ig_res = collect_apify_instagram(
                api_token=settings.apify_api_token,
                db_path=settings.duckdb_path,
                max_posts_per_account=args.max_posts,
                max_comments_per_post=args.max_comments,
            )
            print(f"Apify Instagram collection complete: {ig_res}")

    elif args.command == "import-social":
        res = import_social_csv(
            csv_path=args.csv,
            platform=args.platform,
            db_path=settings.duckdb_path,
            comments_csv_path=args.comments_csv,
        )
        print(f"Social CSV import complete: {res}")

    elif args.command == "import-dataset":
        res = import_social_dataset(
            file_path=args.file,
            platform=args.platform,
            db_path=settings.duckdb_path,
            default_country_code=args.default_country,
            default_category=args.default_category,
        )
        print(f"Bulk dataset import complete: {res}")

    elif args.command == "analyze-comments":
        res = analyze_pending_comments(
            db_path=settings.duckdb_path,
            anthropic_api_key=settings.anthropic_api_key,
            model=args.model,
            batch_size=args.batch_size,
            max_comments=args.max_comments,
            platform=None if args.platform == "all" else args.platform,
        )
        print(f"Comment analysis complete: {res}")

    elif args.command == "classify-content":
        res = classify_content_age_groups(
            db_path=settings.duckdb_path,
            anthropic_api_key=settings.anthropic_api_key,
            model=args.model,
            batch_size=args.batch_size,
            max_items=args.max_items,
            only_unclassified=not args.reclassify_all,
        )
        print(f"Content age classification complete: {res}")

    elif args.command == "classify-scitech-topics":
        res = classify_scitech_topics(
            db_path=settings.duckdb_path,
            anthropic_api_key=settings.anthropic_api_key,
            model=args.model,
            batch_size=args.batch_size,
            max_items=args.max_items,
        )
        print(f"Science & Tech topic classification complete: {res}")

    elif args.command == "export-excel":
        plat = None if args.platform == "all" else args.platform
        if args.india_only:
            target_out = args.out or (BASE_DIR / "data" / "exports" / "india_content_report.xlsx")
            out_path = export_india_excel_report(db_path=settings.duckdb_path, output_path=target_out, platform=plat)
        else:
            target_out = args.out or (BASE_DIR / "data" / "exports" / "global_content_report.xlsx")
            out_path = export_excel_report(db_path=settings.duckdb_path, output_path=target_out, platform=plat)
        print(f"Excel report written to {out_path}")


if __name__ == "__main__":
    main()
