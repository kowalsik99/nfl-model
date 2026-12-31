"""Alternate spreads and totals: FanDuel's other lines, compared with the same lines at other books.

Run:  python alternates.py               (shows the cost only, spends nothing)
      python alternates.py --go          (pulls every upcoming game this week: 2 credits a game)
      python alternates.py --go Ravens   (only games whose team name contains this text)
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pull_props
from compare_prices import KINDS_SHORT, line_name, parse
from compare_props import MAX_BOOK_AGE_MIN, MIN_BOOKS, MIN_EDGE, OTHER_WEIGHT, SHARP, WEIGHTS, WORST_PRICE_EDGE, latest_games, usable
from odds_math import edge, no_vig_power, price_for_edge, worst_price

FOLDER = Path(__file__).parent / "data" / "odds" / "alternates"
MARKETS = {"alternate_spreads": "spreads", "alternate_totals": "totals"}
BOOKS = ["fanduel", "pinnacle", "novig", "prophetx", "betonlineag", "lowvig", "draftkings", "betmgm", "betrivers", "bovada"]


def pull(filters=(), go=True):
    games, left = pull_props.upcoming(filters)
    print(f"Alternates: {len(games)} games x {len(MARKETS)} markets = at most {len(games) * len(MARKETS)} credits. Credits left: {left}")
    if go:
        pull_props.pull(games, left, folder=FOLDER, books=BOOKS, markets=list(MARKETS))


def ladder(game, market, kind):
    """{line: {book: [first side price, second side price]}}. `line` is what the home margin or the total must beat."""
    pulled, found = parse(game["pulled_at"]), {}
    names = ("Over", "Under") if kind == "totals" else (game["home_team"], game["away_team"])
    for book in game["bookmakers"]:
        for m in book["markets"]:
            if m["key"] != market or (pulled - parse(m["last_update"])).total_seconds() > MAX_BOOK_AGE_MIN * 60:
                continue
            for o in m["outcomes"]:
                line = o["point"] if kind == "totals" or o["name"] == names[1] else -o["point"]
                found.setdefault(line, {}).setdefault(book["key"], [None, None])[names.index(o["name"])] = o["price"]
    return found


def compare_alternates(game):
    """Every half-point FanDuel alternate, priced from other books posting both sides of that exact line."""
    bets = []
    times = {m["key"]: parse(m["last_update"]) for b in game["bookmakers"] if b["key"] == "fanduel" for m in b["markets"]}
    for market, kind in MARKETS.items():
        for line, books in sorted(ladder(game, market, kind).items()):
            offer = books.pop("fanduel", None)
            fair = {b: no_vig_power(pair)[0] for b, pair in books.items() if usable(pair)}
            if offer is None or None in offer or line % 1 != 0.5 or not fair:
                continue
            weight = {b: WEIGHTS.get(b, OTHER_WEIGHT) for b in fair}
            first = sum(weight[b] * v for b, v in fair.items()) / sum(weight.values())
            for side, win in ((0, first), (1, 1 - first)):
                price, trusted = offer[side], len(fair) >= MIN_BOOKS and bool(SHARP & set(fair))
                bets.append({"bet": line_name(kind, side, line, game), "alternate": True, "player": None, "kind": kind, "side": side, "line": line,
                             "event": game["id"], "home": game["home_team"], "away": game["away_team"],
                             "game": f"{game['away_team']} at {game['home_team']}", "kickoff": parse(game["commence_time"]),
                             "price": price, "win": win, "push": 0.0, "fair_price": price_for_edge(win, 1 - win), "edge": edge(win, 1 - win, price),
                             "worst_price": worst_price(win, 1 - win, WORST_PRICE_EDGE), "books": sorted(fair), "trusted": trusted,
                             "flag": trusted and edge(win, 1 - win, price) >= MIN_EDGE, "price_time": times[market],
                             "note": f"{len(fair)} other books post this exact {KINDS_SHORT[kind]}"})
    return bets


def all_alternates():
    return [b for g in latest_games(FOLDER) for b in compare_alternates(g)]


if __name__ == "__main__":
    pull([a for a in sys.argv[1:] if a != "--go"], "--go" in sys.argv)
