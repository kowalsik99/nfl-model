import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from compare_props import compare_game, exchange_chance, plain
from nfl_data import load
from player_model import LEVELS, chance_over, game_table, history_rows, projection_from_price

TABLE = {"center": np.array([10.0, 100.0]), "ratio": np.array([np.linspace(0, 2.2, len(LEVELS))] * 2)}
TABLES = {s: TABLE for s in ("pass_yds", "rush_yds", "rec_yds", "receptions")}


def book(key, over=None, td=None, updated="2026-12-30T00:59:00Z"):
    markets = []
    if over:
        line, a, b = over
        markets.append({"key": "player_reception_yds", "last_update": updated, "outcomes": [
            {"name": "Over", "description": "A.J. Smith Jr.", "price": a, "point": line},
            {"name": "Under", "description": "A.J. Smith Jr.", "price": b, "point": line}]})
    if td:
        yes, no = td
        markets.append({"key": "player_anytime_td", "last_update": updated, "outcomes": [
            {"name": n, "description": "AJ Smith", "price": p} for n, p in (("Yes", yes), ("No", no)) if p]})
    return {"key": key, "markets": markets}


def flags(*books):
    game = {"pulled_at": "2026-12-30T01:00:00+00:00", "commence_time": "2027-01-03T18:00:00Z",
            "home_team": "Home", "away_team": "Away", "bookmakers": list(books)}
    return {b["bet"].split(" ", 3)[-1]: b for b in compare_game(game, TABLES, {}) if b["flag"]}


def test_names_match_across_books():
    assert plain("A.J. Smith Jr.") == plain("AJ Smith")
    assert plain("Amon-Ra St. Brown") == plain("Amon Ra St Brown")


def test_projection_and_price_agree():
    for line, fair in ((50.5, 0.5), (50.5, 0.4), (20.5, 0.6)):
        assert chance_over(projection_from_price(line, fair, TABLE), line, TABLE) == pytest.approx(fair, abs=1e-6)


def test_yardage_flags():
    same = dict(over=(50.5, -114, -114))
    others = [book(k, **same) for k in ("pinnacle", "draftkings", "betmgm")]
    assert flags(book("fanduel", **same), *others) == {}
    low = flags(book("fanduel", over=(44.5, -114, -114)), *others)
    assert list(low) == ["over 44.5 receiving yards"]
    high = flags(book("fanduel", over=(56.5, -114, -114)), *others)
    assert list(high) == ["under 56.5 receiving yards"]
    assert flags(book("fanduel", over=(44.5, -114, -114)), *others[:2]) == {}          # needs three books
    soft = [book(k, **same) for k in ("draftkings", "betmgm", "bovada")]
    assert flags(book("fanduel", over=(44.5, -114, -114)), *soft) == {}                # needs a sharp one
    assert flags(book("fanduel", over=(44.5, -114, -114), updated="2026-12-29T01:00:00Z"), *others) == {}  # stale


def test_touchdown_flags():
    exchange = book("novig", td=(200, -205))
    assert len(flags(book("fanduel", td=(240, None)), exchange, book("draftkings", td=(210, None)))) == 1
    assert flags(book("fanduel", td=(240, None)), exchange, book("draftkings", td=(260, None))) == {}   # not the best price
    assert flags(book("fanduel", td=(240, None)), book("novig", td=(200, -900)), book("draftkings", td=(210, None))) == {}
    assert flags(book("fanduel", td=(1900, None)), book("novig", td=(1500, -1567)), book("draftkings", td=(1500, None))) == {}
    assert exchange_chance([200, -900]) is None and exchange_chance([200, None]) is None


def test_player_inputs_never_use_the_future():
    """Blanking a week's stats and deleting later weeks must not change that week's inputs."""
    players = load("player_games").filter(pl.col("season").is_between(2018, 2021))
    games, stats = game_table(), ["offense_pct", "attempts", "passing_yards", "carries", "rushing_yards", "targets", "receptions",
                                  "receiving_yards", "rushing_tds", "receiving_tds", "near_carry", "near_target"]
    now = (pl.col("season") == 2021) & (pl.col("week") == 10)
    before = pl.col("season") * 100 + pl.col("week") < 202110
    blank = players.filter(now).with_columns(pl.lit(None, dtype=players[c].dtype).alias(c) for c in stats)
    results = {"targets", "carries", "attempts", "touchdowns", "pass_yds", "rush_yds", "rec_yds", "receptions"}
    full = history_rows(players, games).filter(now).sort("gsis_id")
    limited = history_rows(pl.concat([players.filter(before), blank]), games).filter(now).sort("gsis_id")
    keep = [c for c in full.columns if c not in results]
    from polars.testing import assert_frame_equal
    assert full.height > 250
    assert_frame_equal(full.select(keep), limited.select(keep))
