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
                "qb_dropback", "qb_kneel", "qb_spike", "passer_id", "passer", "weather", "yardline_100",
                "rusher_player_id", "receiver_player_id", "two_point_attempt"]
MAX_EPA = 4.5  # one fluke play should not define a team


def season_plays(season):
    return nfl.load_pbp([season]).select(PLAY_COLUMNS)


def summarize(plays):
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
    # chances close to the goal line, which drive touchdowns
    near = plays.filter((pl.col("yardline_100") <= 10) & (pl.col("two_point_attempt") != 1) & (pl.col("qb_kneel") == 0))
    by_player = pl.concat([
        near.filter(pl.col("rusher_player_id").is_not_null()).select("game_id", pl.col("rusher_player_id").alias("gsis_id"), near_carry=1, near_target=0),
        near.filter(pl.col("receiver_player_id").is_not_null()).select("game_id", pl.col("receiver_player_id").alias("gsis_id"), near_carry=0, near_target=1),
    ]).group_by("game_id", "gsis_id").agg(pl.col("near_carry").sum(), pl.col("near_target").sum())
    return by_team, by_qb, weather, by_player


STATS = ["attempts", "passing_yards", "carries", "rushing_yards", "targets", "receptions", "receiving_yards",
         "rushing_tds", "receiving_tds"]


def player_games(seasons, near):
    """One row per QB, RB, WR or TE per game played, including games with no stats."""
    ids = nfl.load_players().select("gsis_id", "pfr_id").drop_nulls().unique("pfr_id")
    snaps = (nfl.load_snap_counts(seasons).filter(pl.col("offense_snaps") > 0)
             .filter(pl.col("position").is_in(["QB", "RB", "FB", "HB", "WR", "TE"]))
             .join(ids, left_on="pfr_player_id", right_on="pfr_id")
             .select("game_id", "season", "week", "team", "gsis_id", pl.col("player").alias("name"), "position", "offense_pct")
             .unique(["game_id", "gsis_id"]))
    stats = nfl.load_player_stats(seasons).select("game_id", pl.col("player_id").alias("gsis_id"), *STATS)
    return (snaps.join(stats, on=["game_id", "gsis_id"], how="left").join(near, on=["game_id", "gsis_id"], how="left")
            .with_columns(pl.col(STATS + ["near_carry", "near_target"]).fill_null(0),
                          position=pl.col("position").replace({"FB": "RB", "HB": "RB"}))
            .sort("season", "week", "game_id", "gsis_id"))


def current_season():
    return nfl.get_current_season()


def refresh():
    """Update the small tables. Finished seasons do not change, so they are only downloaded once."""
    CACHE.mkdir(exist_ok=True)
    now = current_season()

    def update(name, download):
        """Keep saved rows from earlier seasons and download the rest."""
        path = CACHE / f"{name}.parquet"
        old = pl.read_parquet(path) if path.exists() else None
        have = set(old["season"].unique()) if old is not None else set()
        needed = [y for y in range(FIRST, now + 1) if y >= now or y not in have]
        new = download(needed)
        if old is not None:
            new = pl.concat([old.filter(~pl.col("season").is_in(needed)), new], how="diagonal_relaxed")
        new.write_parquet(path)

    def plays(seasons):
        with ThreadPoolExecutor(3) as pool:
            return [t.with_columns(season=pl.lit(y, pl.Int32)) for y, t in zip(seasons, pool.map(season_plays, seasons))]

    update("plays", lambda seasons: pl.concat(plays(seasons), how="diagonal_relaxed"))
    everything = pl.read_parquet(CACHE / "plays.parquet")
    names = ["team_games", "qb_games", "weather", "near"]
    for name, table in zip(names, summarize(everything)):
        table.write_parquet(CACHE / f"{name}.parquet")
    update("player_games", lambda seasons: player_games(seasons, pl.read_parquet(CACHE / "near.parquet")))
    update("injuries", lambda seasons: nfl.load_injuries(seasons).select(
        pl.col("season").cast(pl.Int32), "week", "team", "gsis_id", "full_name", "position", "report_status", "practice_status",
        "report_primary_injury"))
    ids = nfl.load_players().select("gsis_id", "pfr_id").drop_nulls().unique("pfr_id")
    update("snaps", lambda seasons: nfl.load_snap_counts(seasons).join(
        ids, left_on="pfr_player_id", right_on="pfr_id", how="left").select(
        "game_id", "season", "week", "team", "player", "gsis_id", "position", "offense_pct", "defense_pct"))
    nfl.load_schedules(True).filter(pl.col("season") >= FIRST).write_parquet(CACHE / "schedules.parquet")


def refresh_if_old(hours=6):
    newest = CACHE / "schedules.parquet"  # the last file refresh() writes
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
    for name in ["team_games", "qb_games", "weather", "schedules", "injuries", "snaps", "player_games"]:
        table = load(name)
        print(f"{name}: {table.height} rows, through season {table['season'].max() if 'season' in table.columns else '-'}")
