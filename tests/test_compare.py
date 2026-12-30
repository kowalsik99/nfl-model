import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from compare_prices import compare, is_flagged
from key_numbers import center_from_price, chances

NOW = "2026-12-30T01:00:00+00:00"


def book(key, spread=None, total=None, ml=None, updated="2026-12-30T00:59:00Z"):
    markets = []
    if spread:
        point, home, away = spread
        markets.append({"key": "spreads", "last_update": updated, "outcomes": [
            {"name": "Home", "price": home, "point": point}, {"name": "Away", "price": away, "point": -point}]})
    if total:
        point, over, under = total
        markets.append({"key": "totals", "last_update": updated, "outcomes": [
            {"name": "Over", "price": over, "point": point}, {"name": "Under", "price": under, "point": point}]})
    if ml:
        markets.append({"key": "h2h", "last_update": updated, "outcomes": [
            {"name": "Home", "price": ml[0]}, {"name": "Away", "price": ml[1]}]})
    return {"key": key, "markets": markets}


def run(*books, kickoff="2027-01-03T18:00:00Z"):
    game = {"commence_time": kickoff, "home_team": "Home", "away_team": "Away", "bookmakers": list(books)}
    return {b["bet"]: b for b in compare({"pulled_at": NOW, "games": [game]})}


def test_key_number_math():
    for kind, line in [("spread", 3.0), ("spread", -7.5), ("total", 44.0)]:
        assert sum(chances(line, line, kind)) == pytest.approx(1)
        for fair in (0.4, 0.5, 0.58):
            above, _, below = chances(center_from_price(line, fair, kind), line, kind)
            assert above / (above + below) == pytest.approx(fair, abs=1e-6)
    # crossing 3 must be worth much more than crossing 5
    across_3 = chances(3, 2.5, "spread")[0] - chances(3, 3.5, "spread")[0]
    across_5 = chances(3, 4.5, "spread")[0] - chances(3, 5.5, "spread")[0]
    assert across_3 > 2 * across_5
    # home and away are mirror images
    assert chances(4, 3, "spread")[0] == pytest.approx(chances(-4, -3, "spread")[2])


def test_same_price_everywhere_is_never_flagged():
    same = dict(spread=(-3, -110, -110), total=(44.5, -110, -110), ml=(-160, 140))
    bets = run(book("fanduel", **same), book("pinnacle", **same), book("matchbook", **same))
    assert len(bets) == 6
    assert all(b["edge"] < 0 for b in bets.values())
    assert bets["Home -3"]["edge"] == pytest.approx(bets["Away +3"]["edge"], abs=1e-6)


def test_better_spread_is_flagged_on_the_right_side():
    sharp = dict(spread=(-3.5, -105, -105))
    bets = run(book("fanduel", spread=(-2.5, -110, -110)), book("pinnacle", **sharp), book("matchbook", **sharp))
    assert is_flagged(bets["Home -2.5"]) and not is_flagged(bets["Away +2.5"])
    # same idea when the away team is the favorite
    sharp = dict(spread=(3.5, -105, -105))
    bets = run(book("fanduel", spread=(2.5, -110, -110)), book("pinnacle", **sharp), book("matchbook", **sharp))
    assert is_flagged(bets["Away -2.5"]) and not is_flagged(bets["Home +2.5"])


def test_better_total_and_moneyline_are_flagged_on_the_right_side():
    sharp = dict(total=(47.5, -105, -105), ml=(-150, 145))
    bets = run(book("fanduel", total=(44.5, -110, -110), ml=(-190, 170)), book("pinnacle", **sharp), book("matchbook", **sharp))
    assert is_flagged(bets["Over 44.5"]) and not is_flagged(bets["Under 44.5"])
    assert is_flagged(bets["Away moneyline"]) and not is_flagged(bets["Home moneyline"])


def test_safety_rules():
    fd = book("fanduel", spread=(-2.5, -110, -110))
    sharp = book("pinnacle", spread=(-3.5, -105, -105))
    assert not is_flagged(run(fd, sharp)["Home -2.5"])                       # one sharp book is not enough
    assert not is_flagged(run(fd, book("matchbook", spread=(-3.5, -105, -105)),
                              book("lowvig", spread=(-3.5, -105, -105)))["Home -2.5"])  # Pinnacle must agree
    old = book("fanduel", spread=(-2.5, -110, -110), updated="2026-12-29T20:00:00Z")
    assert run(old, sharp) == {}                                              # stale FanDuel price is dropped
    assert run(fd, sharp, kickoff="2026-12-30T00:30:00Z") == {}               # game already started


def test_old_prices_are_labelled():
    from datetime import datetime, timedelta, timezone
    from compare_prices import report

    for hours, expected in [(0.1, False), (5, True)]:
        pulled = datetime.now(timezone.utc) - timedelta(hours=hours)
        same = dict(spread=(-3, -110, -110), updated=pulled.isoformat())
        game = {"commence_time": (pulled + timedelta(days=2)).isoformat(), "home_team": "Home", "away_team": "Away",
                "bookmakers": [book("fanduel", **same), book("pinnacle", **same)]}
        pull = {"pulled_at": pulled.isoformat(), "credits_left": "1", "games": [game]}
        text = report(pull, compare(pull))
        assert ("OLD PRICES" in text) == expected
        assert "No good bets right now" in text


def test_model_only_moves_the_price_by_its_weight():
    same = dict(spread=(-3, -110, -110), total=(44.5, -110, -110), ml=(-160, 140))
    game = {"commence_time": "2027-01-03T18:00:00Z", "home_team": "Home", "away_team": "Away",
            "bookmakers": [book("fanduel", **same), book("pinnacle", **same), book("matchbook", **same)]}
    pull = {"pulled_at": NOW, "games": [game]}

    def wins(spread_weight, total_weight):
        model = {"spread": 14.0, "total": 60.0, "weight_spread": spread_weight, "weight_total": total_weight}
        return {b["bet"]: b for b in compare(pull, {("Home", "Away"): model})}

    plain = {b["bet"]: b for b in compare(pull)}
    zero, some = wins(0.0, 0.0), wins(0.1, 0.1)
    for bet in plain:
        assert zero[bet]["win"] == pytest.approx(plain[bet]["win"], abs=1e-9)
    for bet in ("Home -3", "Over 44.5", "Home moneyline"):
        assert some[bet]["win"] > plain[bet]["win"] + 0.01
    # the model loves these, but FanDuel does not beat Pinnacle, so nothing is flagged
    assert not any(is_flagged(b) for b in wins(1.0, 1.0).values())
