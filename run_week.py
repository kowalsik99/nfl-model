"""The weekly report: List A (most likely to hit) and List B (best value).

Run:  python run_week.py                 (uses saved prices, spends nothing)
      python run_week.py --pull          (pulls game lines first: 3 credits)
      python run_week.py --pull --props  (also pulls props: 5 credits a game)
      python run_week.py --only Ravens   (one game: any part of a team name)
Then: python track.py log                (logs the picks; see track.py)
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import nflreadpy as nfl

import pull_odds
import pull_props
from compare_prices import MIN_EDGE as GAME_EDGE, OLD_AFTER_HOURS, compare, eastern, is_flagged, model_inputs, money, parse
from compare_props import compare_game, latest_games, model_views
from nfl_data import refresh_if_old
from saving import read
from stakes import rest_flags

FOLDER = Path(__file__).parent / "reports"
DRAFT = Path(__file__).parent / "data" / "draft_picks.json"
LIST_A_MIN_CHANCE = 0.55
LIST_A_HEAVIEST = -250


def tidy_game_bet(b):
    """Give game bets the same shape as prop bets."""
    beaten = sum(e > 0 for e in b["edge_by_book"].values())
    pinnacle = b["edge_by_book"].get("pinnacle")
    return b | {
        "player": None, "flag": is_flagged(b), "books": sorted(b["edge_by_book"]), "model_win": None,
        "trusted": b["sharp_books"] >= 2 and (pinnacle or -1) > 0,
        "note": f"better than {beaten} of {len(b['edge_by_book'])} sharp books' fair price"
                + (f", {pinnacle:+.1%} against Pinnacle alone" if pinnacle is not None else ""),
    }


def one_per_opinion(bets):
    """Keep the best-edge bet per player, and one side bet per game."""
    best = {}
    for b in sorted(bets, key=lambda b: -b["edge"]):
        topic = b["player"] or ("total" if b["kind"] == "totals" else "side")
        best.setdefault((b["game"], topic), b)
    return list(best.values())


def make_lists(bets):
    list_b = one_per_opinion([b for b in bets if b["flag"]])
    list_a = one_per_opinion([b for b in bets if b["trusted"] and b["edge"] >= 0 and b["win"] >= LIST_A_MIN_CHANCE
                              and (b["price"] > 0 or b["price"] >= LIST_A_HEAVIEST)])
    return sorted(list_a, key=lambda b: -b["win"]), sorted(list_b, key=lambda b: -b["edge"])


def risks(b, warnings):
    """What could make the bet wrong, most specific first."""
    found = [w for w in warnings.get(b["game"], []) if not w.startswith("Forecast")]
    if b["edge"] >= (0.10 if b["player"] else 0.06):
        found.append("the edge looks too good, so check for news or a stale line")
    if "Only one exchange" in b["note"]:
        found.append("the fair price rests on one exchange")
    if b["player"]:
        found.append("a smaller role or an injury")
        if b["model_win"] is not None and b["model_win"] < b["win"] - 0.03:
            found.append(f"my model is lower ({b['model_win']:.0%})")
    else:
        found.append("late lineup news")
    return "; ".join(found)


def block(b, number, warnings, now):
    age = (now - b["price_time"]).total_seconds() / 3600
    return [f"**{number}. {b['bet']} ({money(b['price'])})**", f"{b['game']}, {eastern(b['kickoff'])}",
            f"- Fair price: {money(b['fair_price'])}", f"- Win chance: {b['win']:.0%}", f"- Edge: {b['edge']:+.1%}",
            f"- Worst price to take: {money(b['worst_price'])}", f"- Why: {b['note'].split('. Only one')[0]}",
            f"- Could be wrong: {risks(b, warnings)}",
            f"- Price pulled: {eastern(b['price_time'])}" + (f" **(OLD: {age:.0f} hours ago)**" if age > OLD_AFTER_HOURS else ""), ""]


def credits_left(game_pull):
    """From whichever saved pull is newest."""
    pulls = [game_pull] + [read(p) for p in sorted(pull_props.FOLDER.glob("*.json.gz"))[-1:]]
    return max(pulls, key=lambda p: parse(p["pulled_at"]))["credits_left"]


def build(now=None, only=None):
    now = now or datetime.now(timezone.utc)
    refresh_if_old()
    pull = pull_odds.load_pull(pull_odds.saved_pulls()[-1])
    models, warnings = model_inputs()
    general = warnings.pop(None, [])
    bets = [tidy_game_bet(b) for b in compare(pull, models)]
    games = latest_games()
    if games:
        model, view, notes = model_views(games)
        bets += [b for g in games for b in compare_game(g, model.spread, view)]
        general += [n for n in notes if "injury report" not in n]
    bets = [b for b in bets if b["kickoff"] > now and (only or "").lower() in b["game"].lower()]

    full = dict(nfl.load_teams().select("team_abbr", "team_name").iter_rows())
    flags = rest_flags()
    for (home, away) in models:
        for team, reason in flags.items():
            if full.get(team) in (home, away):
                warnings.setdefault(f"{away} at {home}", []).append(f"{team} {reason}")

    list_a, list_b = make_lists(bets)
    listed = len({b["game"] for b in bets if b["player"]})
    text = ["# This week's picks", "", f"{len(bets)} FanDuel bets checked, props from {listed} games.", "",
            "## List A: most likely to hit", ""]
    draft = []
    for name, picks, empty in (("A", list_a, "None. Nothing at 55% or better is fairly priced."),
                               ("B", list_b, "None. No good bets this week.")):
        if name == "B":
            text += ["## List B: best value", ""]
        for b in picks:
            same = next((d for d in draft if d["bet"] == b["bet"] and d["game"] == b["game"]), None)
            if same:
                same["list"] += name
                text += [f"**{same['number']}. {b['bet']} ({money(b['price'])})**: also on List A, edge {b['edge']:+.1%}", ""]
                continue
            number = len(draft) + 1
            text += block(b, number, warnings, now)
            keep = ("event", "game", "home", "away", "kind", "bet", "player", "side", "line", "price", "fair_price", "win", "edge", "worst_price", "model_win")
            draft.append({"number": number, "list": name, "kickoff": b["kickoff"].isoformat(), "price_time": b["price_time"].isoformat(),
                          **{k: b[k] for k in keep}})
        if not picks:
            text += [empty, ""]
    resting = [t for t, r in flags.items() if "rest starters" in r]
    text += ["## Check before betting", ""]
    text += [f"- May rest starters: {', '.join(resting)}"] if resting else []
    text += [f"- {n}" for n in general] + [f"- Credits left: {credits_left(pull)}"]
    DRAFT.write_text(json.dumps({"made_at": now.isoformat(), "picks": draft}, indent=1))
    return "\n".join(text) + "\n"


if __name__ == "__main__":
    if "--pull" in sys.argv:
        pull_odds.pull()
    if "--props" in sys.argv:
        games, left = pull_props.upcoming()
        print(f"Props: {len(games)} games, at most {len(games) * len(pull_props.MARKETS)} credits. Credits left: {left}")
        pull_props.pull(games, left)
    report = build(only=sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None)
    (FOLDER / f"week_{datetime.now(timezone.utc):%Y-%m-%dT%H%MZ}.md").write_text(report)
    print(report)
