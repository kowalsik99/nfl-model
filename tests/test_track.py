import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from run_week import game_history, make_lists, season_record, tidy_game_bet, why_not
from track import grade, grade_game, grade_prop, load_log, log, summary, units

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


def pick(number, bet, **more):
    return {"number": number, "list": "B", "event": "e1", "kickoff": (NOW + timedelta(hours=6)).isoformat(),
            "price_time": NOW.isoformat(), "game": "Cincinnati Bengals at Indianapolis Colts", "home": "Indianapolis Colts",
            "away": "Cincinnati Bengals", "kind": "h2h", "bet": bet, "player": None, "side": 0, "line": 0.0, "price": 150,
            "fair_price": 140, "win": 0.42, "edge": 0.04, "worst_price": 145, "model_win": None} | more


def test_log_rules(tmp_path):
    path = tmp_path / "picks.csv"
    draft = {"picks": [pick(1, "good"), pick(2, "started", kickoff=(NOW - timedelta(minutes=1)).isoformat()),
                       pick(3, "old price", price_time=(NOW - timedelta(hours=4)).isoformat()), pick(4, "skip me")]}
    log(draft, skip={4}, now=NOW, path=path)
    assert [p["bet"] for p in load_log(path)] == ["good"]
    draft["picks"][0]["price"] = 999  # logging again must not change the first price
    log(draft, skip={4}, now=NOW, path=path)
    assert [(p["bet"], p["price"]) for p in load_log(path)] == [("good", "150")]


def test_grade_game_results_and_closing_edge():
    g = {"result": 3, "total": 47, "spread_line": 4.5, "home_spread_odds": -110, "away_spread_odds": -110,
         "total_line": 45.5, "over_odds": -110, "under_odds": -110, "home_moneyline": -200, "away_moneyline": 180}
    bet = lambda kind, side, line, price=-110: grade_game({"kind": kind, "side": str(side), "line": str(line), "price": str(price)}, g)
    assert bet("spreads", 0, 2.5)[0] == "win"      # home -2.5, won by 3
    assert bet("spreads", 0, 3.0)[0] == "push"
    assert bet("spreads", 1, 2.5)[0] == "loss"     # away +2.5
    assert bet("totals", 0, 46.5)[0] == "win" and bet("totals", 1, 46.5)[0] == "loss"
    assert bet("h2h", 0, 0, -150)[0] == "win" and bet("h2h", 1, 0, 200)[0] == "loss"
    assert bet("spreads", 0, 2.5)[1] > 0.05        # line closed at -4.5, so -2.5 beat the close
    assert bet("spreads", 1, 2.5)[1] < -0.05
    assert bet("spreads", 0, 4.5)[1] == pytest.approx(-0.045, abs=0.002)  # same line and price as the close costs the vig


def test_grade_prop():
    stats = {"jamarr chase": {"rec_yds": 80, "td": 1}}
    bet = lambda player, kind, side, line: grade_prop({"player": player, "kind": kind, "side": str(side), "line": str(line)}, stats)
    assert bet("Ja'Marr Chase", "rec_yds", 0, 79.5) == "win" and bet("Ja'Marr Chase", "rec_yds", 1, 79.5) == "loss"
    assert bet("Ja'Marr Chase", "td", 0, 0.5) == "win"
    assert bet("Did Not Play", "td", 0, 0.5) == "void"
    assert units(420, "win") == pytest.approx(4.2) and units(-110, "loss") == -1 and units(-110, "void") == 0


def test_grade_a_real_finished_game(tmp_path):
    """Bengals at Colts, week 16 of 2026, checked against the saved schedule and stats."""
    import polars as pl
    from nfl_data import load
    path = tmp_path / "picks.csv"
    g = load("schedules").filter(pl.col("game_id") == "2026_16_CIN_IND").to_dicts()[0]
    kick = datetime.fromisoformat(f"{g['gameday']}T18:00:00+00:00")
    more = dict(kickoff=kick.isoformat(), price_time=(kick - timedelta(hours=1)).isoformat())
    draft = {"picks": [pick(1, "Colts moneyline", **more), pick(2, "Bengals moneyline", side=1, **more),
                       pick(3, "Ja'Marr Chase anytime touchdown", kind="td", player="Ja'Marr Chase", line=0.5, **more)]}
    log(draft, now=kick - timedelta(minutes=30), path=path)
    done = {p["bet"]: p for p in grade(path)}
    assert done["Colts moneyline"]["result"] == ("win" if g["result"] > 0 else "loss")
    assert done["Bengals moneyline"]["result"] == ("win" if g["result"] < 0 else "loss")
    assert done["Ja'Marr Chase anytime touchdown"]["result"] == "win"
    assert done["Colts moneyline"]["closing_edge"] != "" and done["Ja'Marr Chase anytime touchdown"]["closing_source"] == "unknown"
    assert "3 graded" in summary(list(done.values()))


def test_lists_follow_the_rules():
    base = {"game": "g", "kind": "receptions", "trusted": True, "flag": False, "win": 0.60, "model_win": 0.60, "edge": -0.02,
            "price": -160, "record": (10, 14)}
    bets = [base | {"player": "a", "bet": "all agree"},
            base | {"player": "b", "bet": "likelier", "win": 0.66},
            base | {"player": "c", "bet": "too heavy", "win": 0.80, "edge": 0.03, "price": -380, "flag": True},
            base | {"player": "d", "bet": "overpriced", "edge": -0.08},
            base | {"player": "e", "bet": "model disagrees", "model_win": 0.50},
            base | {"player": "f", "bet": "no projection", "model_win": None},
            base | {"player": "g", "bet": "season disagrees", "record": (6, 14)},
            base | {"player": "h", "bet": "too few games", "record": (4, 4)},
            base | {"player": "i", "bet": "not trusted", "trusted": False},
            base | {"player": None, "record": None, "kind": "h2h", "bet": "value side", "win": 0.42, "edge": 0.05, "price": 150, "flag": True},
            base | {"player": None, "record": None, "kind": "h2h", "game": "g2", "bet": "likely side", "win": 0.62}]
    a, b = make_lists(bets)
    assert [x["bet"] for x in a] == ["likelier", "likely side", "all agree"]
    assert [x["bet"] for x in b] == ["value side", "too heavy"]


def test_season_record():
    played = {"drew sample": {"receptions": [3, 0, 1, 2]}}  # the 0 is a game he played without a catch
    bet = {"player": "Drew Sample", "kind": "receptions", "line": 1.5, "side": 1}
    assert season_record(bet, played) == (2, 4) and season_record(bet | {"side": 0}, played) == (2, 4)
    assert season_record(bet | {"player": "Nobody"}, played) == (0, 0)


def test_moneylines_can_make_list_a():
    """A fair-priced favorite must not need to beat Pinnacle, which is a List B rule."""
    b = tidy_game_bet({"game": "g", "kind": "h2h", "side": 0, "bet": "x", "win": 0.62, "push": 0.0, "edge": -0.02, "price": -170,
                       "sharp_books": 4, "edge_by_book": {"pinnacle": -0.02, "matchbook": -0.02}}) | {"model_win": 0.60}
    assert make_lists([b])[0] == [b] and make_lists([b])[1] == [] and why_not(b) is None
    assert "books" in why_not(b | {"win": 0.5}) and "model" in why_not(b | {"model_win": 0.5})
    assert "-250" in why_not(b | {"price": -300}) and "overpriced" in why_not(b | {"edge": -0.07})


def test_game_history():
    teams = {"Home Bears": [(True, False, True), (False, None, True)], "Away Cats": [(True, True, False)]}
    say = lambda kind, side: game_history({"kind": kind, "side": side, "home": "Home Bears", "away": "Away Cats"}, teams)
    assert say("h2h", 0) == "Won 1 of 2 this season" and say("spreads", 0) == "Covered in 0 of 1 this season"
    assert say("spreads", 1) == "Covered in 1 of 1 this season"
    assert say("totals", 1) == "Under hit in 1 of 1 Cats games and 0 of 2 Bears games"
