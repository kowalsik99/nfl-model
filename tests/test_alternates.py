import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from alternates import compare_alternates, ladder
from odds_math import no_vig_power
from run_week import game_history

NOW = "2026-12-20T12:00:00Z"


def book(key, spreads, totals=()):
    out = lambda rows: [{"name": n, "point": p, "price": c} for n, p, c in rows]
    return {"key": key, "markets": [{"key": "alternate_spreads", "last_update": NOW, "outcomes": out(spreads)},
                                    {"key": "alternate_totals", "last_update": NOW, "outcomes": out(totals)}]}


def game(*books):
    return {"id": "e", "home_team": "Home Bears", "away_team": "Away Cats", "commence_time": "2026-12-20T18:00:00Z", "pulled_at": NOW, "bookmakers": list(books)}


PAIR = [("Home Bears", -6.5, 150), ("Away Cats", 6.5, -170)]


def test_lines_are_matched_exactly_and_named_for_the_right_team():
    g = game(book("fanduel", PAIR + [("Home Bears", -9.5, 200), ("Away Cats", 9.5, -260)]), book("pinnacle", PAIR), book("novig", PAIR), book("bovada", PAIR))
    assert ladder(g, "alternate_spreads", "spreads")[6.5]["pinnacle"] == [150, -170]
    bets = compare_alternates(g)
    assert [(b["bet"], b["price"], b["side"], b["line"]) for b in bets] == [("Home Bears -6.5", 150, 0, 6.5), ("Away Cats +6.5", -170, 1, 6.5)]
    assert bets[0]["win"] == pytest.approx(no_vig_power([150, -170])[0]) and bets[0]["win"] + bets[1]["win"] == pytest.approx(1)
    assert all(b["trusted"] and b["edge"] < 0 for b in bets)


def test_needs_enough_books_and_a_sharp_one():
    assert not any(b["trusted"] for b in compare_alternates(game(book("fanduel", PAIR), book("pinnacle", PAIR))))
    soft = [book(k, PAIR) for k in ("betmgm", "bovada", "betrivers")]
    assert not any(b["trusted"] for b in compare_alternates(game(book("fanduel", PAIR), *soft)))


def test_history_uses_the_alternate_line_itself():
    teams = {"Home Bears": [(True, None, None, 7, 40), (True, None, None, 3, 60)], "Away Cats": [(False, None, None, -9, 50)]}
    say = lambda kind, side, line: game_history({"alternate": True, "kind": kind, "side": side, "line": line, "home": "Home Bears", "away": "Away Cats"}, teams)
    assert say("spreads", 0, 6.5) == "Would have hit in 1 of 2 this season"   # Bears -6.5: won by 7 and 3
    assert say("spreads", 1, 9.5) == "Would have hit in 1 of 1 this season"   # Cats +9.5: lost by 9
    assert say("spreads", 1, 8.5) == "Would have hit in 0 of 1 this season"
    assert say("totals", 1, 50.5) == "Would have hit in 1 of 1 Cats games and 1 of 2 Bears games"
