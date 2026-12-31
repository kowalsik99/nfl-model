import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import parlays
from links import flip, pair_link
from parlays import best, combine, counted, load_parlays, log, make, result

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def no_links(monkeypatch):
    """Most tests treat legs as unrelated, so they do not depend on the learned table."""
    monkeypatch.setattr(parlays, "combined_link", lambda legs: 1.0)


def leg(bet, game="g1", win=0.60, price=-150, kind="A", **more):
    return {"bet": bet, "player": bet, "game": game, "win": win, "model_win": win, "price": price, "list": kind, "kind": "receptions",
            "edge": 0.0, "kickoff": (NOW + timedelta(hours=6)).isoformat(), "result": ""} | more


def test_combined_chance_and_price():
    p = combine("x", [leg("a", win=0.5, price=100), leg("b", win=0.5, price=100)])
    assert p["chance"] == 0.25 and p["price"] == 300 and p["fair_price"] == 300 and p["edge"] == pytest.approx(0)
    assert p["same_game"] and not combine("x", [leg("a"), leg("b", game="g2")])["same_game"]


def test_picks_the_best_value_and_prefers_different_games():
    a, b, c = leg("a", win=0.66), leg("b", win=0.64), leg("c", game="g2", win=0.60)
    assert [x["bet"] for x in best("x", [a, b, leg("d")], 2)["legs"]] == ["a", "b"]
    assert [x["bet"] for x in best("x", [a, b], 2)["legs"]] == ["a", "b"]
    assert [x["bet"] for x in best("x", [a, b, c], 2)["legs"]] == ["a", "c"]
    assert best("x", [leg("a", price=-200), leg("b", price=-200)], 2) is None  # far too overpriced
    assert best("x", [a], 2) is None and make([]) == []


def test_never_two_bets_on_the_same_player():
    long = leg("a over", player="a", kind="B", win=0.2, price=450) | {"list": "B"}
    found = make([leg("a", win=0.66), leg("b"), leg("c"), long])
    shot = next(p for p in found if p["name"] == "Long shot")
    assert {x["bet"] for x in shot["legs"]} == {"a over", "b", "c"}


def test_links_move_the_chance_and_unmeasured_pairs_are_refused(monkeypatch):
    monkeypatch.setattr(parlays, "combined_link", lambda legs: 1.10)
    assert combine("x", [leg("a", win=0.5), leg("b", win=0.5)])["chance"] == pytest.approx(0.275)
    monkeypatch.setattr(parlays, "combined_link", lambda legs: None)
    assert best("x", [leg("a"), leg("b")], 2) is None


def test_turning_a_bet_around():
    """Two coin flips that always land together: under goes with under, and never with over."""
    table = {"receptions top|under|game": {"link": 2.0, "error": 0.0, "games": 999}}
    catch, total = lambda turned: ("receptions top", "Bears", 0.5, turned), lambda turned: ("under", None, 0.5, turned)
    assert pair_link(catch(False), total(False), table) == 2 and pair_link(catch(True), total(True), table) == 2
    assert pair_link(catch(True), total(False), table) == 0 and pair_link(catch(False), total(True), table) == 0
    assert flip(1.0, 0.6) == pytest.approx(1) and pair_link(("td", "Bears", 0.5, False), total(False), table) is None


def test_long_shot_goes_for_the_best_price():
    long = leg("z", win=0.2, price=450, list="B")
    cheap = [leg("c", win=0.60, price=-145), leg("d", win=0.60, price=-145)]
    found = make([leg("a", win=0.66, price=-215), leg("b", win=0.65, price=-210), *cheap, long])
    assert {x["bet"] for x in next(p for p in found if p["name"] == "Long shot")["legs"]} == {"z", "c", "d"}


def test_log_and_result(tmp_path):
    path, legs = tmp_path / "parlays.csv", [leg("a"), leg("b")]
    made = [combine("Two-leg", legs)]
    log(made, legs[:1], now=NOW, path=path)
    assert load_parlays(path) == []  # a leg that is not logged blocks the parlay
    log(made, legs, now=NOW, path=path)
    log(made, legs, now=NOW, path=path)
    log([combine("late", [leg("c", kickoff=NOW.isoformat()), leg("d")])], [leg("c"), leg("d")], now=NOW, path=path)
    saved = load_parlays(path)
    assert len(saved) == 1
    check = lambda x, y: result(saved[0], [legs[0] | {"result": x}, legs[1] | {"result": y}])
    assert [check("win", "win"), check("win", ""), check("loss", ""), check("win", "void"), check("void", "void")] == \
        ["hit", "waiting", "miss", "hit", "void"]


def test_only_the_last_version_before_kickoff_counts(tmp_path):
    path, legs = tmp_path / "parlays.csv", [leg("a"), leg("b"), leg("c"), leg("z", game="g2")]
    first, second = combine("Two-leg", legs[:2]), combine("Two-leg", legs[1:3])
    for made in (first, second, first):  # changed, then changed back
        log([made], legs, now=NOW, path=path)
    saved = load_parlays(path)
    assert len(saved) == 3 and counted(saved) == saved[2:]
    after = saved + [saved[0] | {"logged_at": (NOW + timedelta(days=1)).isoformat(), "legs": "late"}]
    assert counted(after)[0] == saved[2]  # one logged after kickoff cannot replace it
    other = saved[2] | {"games": "g2", "legs": "other game"}
    assert len(counted([saved[2], other])) == 2
