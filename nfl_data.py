"""Download free NFL data and boil it down to one row per team per game.

Run:  python nfl_data.py     (about a minute; the small tables are kept in cache/)
"""
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import nflreadpy as nfl
import polars as pl

CACHE = Path(__file__).parent / "cache"
FIRST = 2012  # first season with snap counts

PLAY_COLUMNS = ["game_id", "season", "week", "posteam", "defteam", "epa", "qb_epa", "success", "pass", "rush",
                "qb_dropback", "qb_kneel", "qb_spike", "passer_id", "passer", "weather"]
MAX_EPA = 4.5  # one fluke play should not define a team


def season_tables(season):
    plays = nfl.load_pbp([season]).select(PLAY_COLUMNS)
    weather = (plays.group_by("game_id").agg(pl.col("weather").drop_nulls().first())
               .with_columns(note_temp=pl.col("weather").str.extract(r"Temp:\s*(-?\d+)").cast(pl.Float64),
                             note_wind=pl.col("weather").str.extract(r"Wind:[^\d]*(\d+)").cast(pl.Float64)))
    real = plays.filter((pl.col("pass") + pl.col("rush") > 0) & pl.col("epa").is_not_null()
                        & (pl.col("qb_kneel") == 0) & (pl.col("qb_spike") == 0) & pl.col("posteam").is_not_null()
                        ).with_columns(pl.col("epa").clip(-MAX_EPA, MAX_EPA), pl.col("qb_epa").clip(-MAX_EPA, MAX_EPA))
    by_team = real.group_by("game_id", "season", "week", "posteam", "defteam").agg(
        plays=pl.len(),
        pass_n=pl.col("pass").sum(), pass_epa=pl.col("epa").filter(pl.col("pass") == 1).sum(),
        rush_n=pl.col("rush").sum(), rush_epa=pl.col("epa").filter(pl.col("rush") == 1).sum(),
        success=pl.col("success").sum(),
    )
    by_qb = real.filter((pl.col("qb_dropback") == 1) & pl.col("passer_id").is_not_null()).group_by(
        "game_id", "season", "week", pl.col("posteam").alias("team"), "passer_id").agg(
        name=pl.col("passer").first(), dropbacks=pl.len(), epa=pl.col("qb_epa").sum())
    return by_team, by_qb, weather


def current_season():
    return nfl.get_current_season()


def refresh():
    """Download everything again and save the small tables."""
    seasons = list(range(FIRST, current_season() + 1))
    CACHE.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        parts = list(pool.map(season_tables, seasons))
    for i, name in enumerate(["team_games", "qb_games", "weather"]):
        pl.concat([p[i] for p in parts], how="diagonal_relaxed").write_parquet(CACHE / f"{name}.parquet")

    nfl.load_schedules(True).filter(pl.col("season") >= FIRST).write_parquet(CACHE / "schedules.parquet")
    nfl.load_injuries(seasons).select(
        "season", "week", "team", "gsis_id", "full_name", "position", "report_status", "practice_status",
        "report_primary_injury").write_parquet(CACHE / "injuries.parquet")
    ids = nfl.load_players().select("gsis_id", "pfr_id").drop_nulls().unique("pfr_id")
    nfl.load_snap_counts(seasons).join(ids, left_on="pfr_player_id", right_on="pfr_id", how="left").select(
        "game_id", "season", "week", "team", "player", "gsis_id", "position", "offense_pct", "defense_pct"
    ).write_parquet(CACHE / "snaps.parquet")


def refresh_if_old(hours=6):
    newest = CACHE / "snaps.parquet"  # the last file refresh() writes
    if not newest.exists() or time.time() - newest.stat().st_mtime > hours * 3600:
        print("Downloading the newest NFL data...")
        refresh()


def load(name):
    path = CACHE / f"{name}.parquet"
    if not path.exists():
        refresh()
    return pl.read_parquet(path)


if __name__ == "__main__":
    refresh()
    for name in ["team_games", "qb_games", "weather", "schedules", "injuries", "snaps"]:
        table = load(name)
        print(f"{name}: {table.height} rows, through season {table['season'].max() if 'season' in table.columns else '-'}")
