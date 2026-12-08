"""Importer for Google Trends CSV exports (Instagram & Facebook: time_series, by_region, related)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.config import BASE_DIR
from src.db import get_connection, init_db


def _infer_platform(csv_path: Path, default_platform: str = "instagram") -> str:
    parts_lower = [p.lower() for p in csv_path.parts]
    fname_lower = csv_path.name.lower()
    if "facebook" in parts_lower or "fb" in parts_lower or "facebook" in fname_lower or fname_lower.startswith("fb_"):
        return "facebook"
    if "youtube" in parts_lower or "yt" in parts_lower or "youtube" in fname_lower or fname_lower.startswith("yt_"):
        return "youtube"
    if "instagram" in parts_lower or "ig" in parts_lower or "instagram" in fname_lower or fname_lower.startswith("ig_"):
        return "instagram"
    return default_platform


def _infer_scope_and_timeframe(fname: str) -> tuple[str, str]:
    scope = "Worldwide" if "worldwide" in fname.lower() else "India"
    if "2021" in fname:
        timeframe = "5 Years (2021-2026)"
    elif "2025" in fname:
        timeframe = "1 Year (2025-2026)"
    else:
        timeframe = "Custom"
    return scope, timeframe


def _to_float(val: object) -> float:
    if val is None or pd.isna(val):
        return 0.0
    s = str(val).strip()
    if s in {"", "<1"}:
        return 0.5 if s == "<1" else 0.0
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return 0.0


def ingest_google_trends_dir(
    trends_dir: Path | None = None,
    db_path: Path | None = None,
    default_platform: str = "instagram",
) -> dict[str, int]:
    """Load all Google Trends CSV files under `data/google_trends_results` (recursively) into DuckDB."""
    target_dir = trends_dir or (BASE_DIR / "data" / "google_trends_results")
    if db_path is None:
        raise ValueError("db_path is required")

    init_db(db_path)
    if not target_dir.exists():
        return {"files_processed": 0, "timeseries_rows": 0, "region_rows": 0, "related_rows": 0}

    csv_files = sorted(target_dir.rglob("*.csv"))
    ts_rows = 0
    reg_rows = 0
    rel_rows = 0

    with get_connection(db_path) as con:
        for csv_path in csv_files:
            fname = csv_path.name
            platform = _infer_platform(csv_path, default_platform=default_platform)
            scope, timeframe = _infer_scope_and_timeframe(fname)
            df = pd.read_csv(csv_path, encoding="utf-8-sig")

            if fname.startswith("time_series_") and "Time" in df.columns:
                cat_cols = [c for c in df.columns if c != "Time"]
                for row in df.to_dict(orient="records"):
                    dt_val = pd.to_datetime(row["Time"], errors="coerce")
                    if pd.isna(dt_val):
                        continue
                    dt_date = dt_val.date()
                    yr = int(dt_date.year)
                    for cat in cat_cols:
                        score = _to_float(row.get(cat))
                        con.execute(
                            """
                            INSERT INTO google_trends_timeseries (
                                platform, scope, timeframe, dt, year, category, interest_score, source_file
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT (platform, scope, timeframe, dt, category) DO UPDATE SET
                                interest_score = EXCLUDED.interest_score,
                                source_file = EXCLUDED.source_file
                            """,
                            [platform, scope, timeframe, dt_date, yr, cat.strip(), score, fname],
                        )
                        ts_rows += 1

            elif fname.startswith("by_region_") and "Region" in df.columns:
                cat_cols = [c for c in df.columns if c != "Region"]
                for row in df.to_dict(orient="records"):
                    reg = str(row["Region"]).strip()
                    if not reg:
                        continue
                    for cat in cat_cols:
                        share = _to_float(row.get(cat))
                        con.execute(
                            """
                            INSERT INTO google_trends_regions (
                                platform, scope, timeframe, region, category, share_pct, source_file
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT (platform, scope, timeframe, region, category) DO UPDATE SET
                                share_pct = EXCLUDED.share_pct,
                                source_file = EXCLUDED.source_file
                            """,
                            [platform, scope, timeframe, reg, cat.strip(), share, fname],
                        )
                        reg_rows += 1

            elif fname.startswith("searched_with_"):
                search_kind = "rising" if "rising-searches" in fname else "top"
                item_type = "topics" if "_topics_" in fname else "queries"
                term_col = "topic" if "topic" in df.columns else "query"
                if term_col not in df.columns:
                    continue
                for row in df.to_dict(orient="records"):
                    term = str(row.get(term_col, "")).strip()
                    if not term:
                        continue
                    interest = _to_float(row.get("search interest"))
                    inc = str(row.get("increase percent", "")).strip()
                    con.execute(
                        """
                        INSERT INTO google_trends_related (
                            platform, scope, timeframe, search_kind, item_type, term,
                            search_interest, increase_label, source_file
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT (platform, scope, timeframe, search_kind, item_type, term) DO UPDATE SET
                            search_interest = EXCLUDED.search_interest,
                            increase_label = EXCLUDED.increase_label,
                            source_file = EXCLUDED.source_file
                        """,
                        [platform, scope, timeframe, search_kind, item_type, term, interest, inc, fname],
                    )
                    rel_rows += 1

    return {
        "files_processed": len(csv_files),
        "timeseries_rows": ts_rows,
        "region_rows": reg_rows,
        "related_rows": rel_rows,
    }
