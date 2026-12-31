"""The weekly report: List A (most likely to hit) and List B (best value).

Run:  python run_week.py                 (uses saved prices, spends nothing)
      python run_week.py --pull          (pulls game lines first: 3 credits)
      python run_week.py --pull --props  (also pulls props: 5 credits a game)
      python run_week.py --alternates    (also pulls alternate spreads and totals: 2 credits a game)
      python run_week.py --only Ravens   (one game: any part of a team name)
Then: python track.py log                (logs the picks; see track.py)
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import nflreadpy as nfl
import polars as pl

import alternates
import pull_odds
import pull_props
from compare_prices import MIN_EDGE as GAME_EDGE, OLD_AFTER_HOURS, compare, eastern, is_flagged, model_inputs, money, parse
from compare_props import compare_game, latest_games, model_views, plain
from key_numbers import chances
from nfl_data import current_season, load, refresh_if_old
from odds_math import worst_price
from saving import read
from stakes import rest_flags

FOLDER = Path(__file__).parent / "reports"
DRAFT = Path(__file__).parent / "data" / "draft_picks.json"
# List A rules (see RULES.md): the books, my stats model and the player's season must all point the same way
LIST_A_MIN_CHANCE = 0.55
LIST_A_HEAVIEST = -250
LIST_A_MAX_COST = 0.05  # skip a bet that is overpriced by more than this
MIN_GAMES = 8           # a season record from fewer games means little


def tidy_game_bet(b):
    """Give game bets the same shape as prop bets."""
    beaten = sum(e > 0 for e in b["edge_by_book"].values())
    pinnacle = b["edge_by_book"].get("pinnacle")
    return b | {
        "player": None, "flag": is_flagged(b), "books": sorted(b["edge_by_book"]), "model_win": None,
        "trusted": b["sharp_books"] >= 2 and pinnacle is not None,
        "note": f"better than {beaten} of {len(b['edge_by_book'])} sharp books' fair price"
                + (f", {pinnacle:+.1%} against Pinnacle alone" if pinnacle is not None else ""),
    }


def model_chance(b, models):
    """The game model's own win chance for a spread, total or moneyline, before any blending with the books."""
    m = models.get((b["home"], b["away"]))
    if m is None:
        return None
    kind = "total" if b["kind"] == "totals" else "spread"
    above, push, below = chances(m[kind], b["line"], kind)
    return (above, below)[b["side"]] / (1 - push)


def season_record(b, played):
    """(times this bet would have hit, games) this season, counting games where he played but had no stats."""
    values = played.get(plain(b["player"]), {}).get(b["kind"], [])
    return sum((v > b["line"]) == (b["side"] == 0) for v in values), len(values)


def season_stats():
    """{player: {stat: [every game this season]}}"""
    columns = {"pass_yds": "passing_yards", "rush_yds": "rushing_yards", "rec_yds": "receiving_yards", "receptions": "receptions", "td": "td"}
    games = load("player_games").filter(pl.col("season") == current_season()).with_columns(td=pl.col("rushing_tds") + pl.col("receiving_tds"))
    found = {}
    for g in games.sort("week").iter_rows(named=True):
        mine = found.setdefault(plain(g["name"]), {k: [] for k in ("weeks", *columns)})
        mine["weeks"].append(g["week"])
        mine["team"] = g["team"]
        for k, c in columns.items():
            mine[k].append(g[c])
    return found


def team_results():
    """{full team name: [(won, covered, went over, margin, total)] for each game this season}. None means a push or tie."""
    games = load("schedules").filter((pl.col("season") == current_season()) & (pl.col("game_type") == "REG") & pl.col("result").is_not_null())
    names = dict(nfl.load_teams().select("team_abbr", "team_name").iter_rows())
    sign, found = lambda gap: None if gap == 0 else gap > 0, {}
    for g in games.iter_rows(named=True):
        over = sign(g["total"] - g["total_line"])
        for team, side in ((g["home_team"], 1), (g["away_team"], -1)):
            found.setdefault(names[team], []).append((sign(side * g["result"]), sign(side * (g["result"] - g["spread_line"])), over, side * g["result"], g["total"]))
    return found


def game_history(b, teams):
    """How this kind of bet has done for the team, or for both teams' games, this season."""
    if b.get("alternate") and b["kind"] == "spreads":  # against this line itself, not the line on the day
        margins = [r[3] for r in teams.get((b["home"], b["away"])[b["side"]], [])]
        return f"Would have hit in {sum(m > (b['line'], -b['line'])[b['side']] for m in margins)} of {len(margins)} this season"
    if b.get("alternate"):
        parts = [f"{sum((r[4] > b['line']) == (b['side'] == 0) for r in teams.get(t, []))} of {len(teams.get(t, []))} {t.split()[-1]} games" for t in (b["away"], b["home"])]
        return f"Would have hit in {' and '.join(parts)}"
    if b["kind"] == "totals":
        want, parts = b["side"] == 0, []
        for team in (b["away"], b["home"]):
            overs = [r[2] for r in teams.get(team, []) if r[2] is not None]
            parts.append(f"{sum(o == want for o in overs)} of {len(overs)} {team.split()[-1]} games")
        return f"{('Over', 'Under')[b['side']]} hit in {' and '.join(parts)}"
    column, word = (0, "Won") if b["kind"] == "h2h" else (1, "Covered in")
    results = [r[column] for r in teams.get((b["home"], b["away"])[b["side"]], []) if r[column] is not None]
    return f"{word} {sum(results)} of {len(results)} this season"


def short_of(chance):
    """54.8% would round up to the 55% limit it missed, so show the decimal then."""
    return f"{chance:.1%}" if f"{chance:.0%}" == f"{LIST_A_MIN_CHANCE:.0%}" else f"{chance:.0%}"


def why_not(b):
    """The first List A rule a game bet fails, in plain words, or None if it passes them all."""
    if b["win"] < LIST_A_MIN_CHANCE:
        return f"the books only give it {short_of(b['win'])}"
    if b["model_win"] is None or b["model_win"] < LIST_A_MIN_CHANCE:
        return "no model number" if b["model_win"] is None else f"my model only gives it {short_of(b['model_win'])}"
    if b["price"] < LIST_A_HEAVIEST:
        return f"heavier than your {LIST_A_HEAVIEST} limit"
    if b["edge"] < -LIST_A_MAX_COST:
        return f"more than {LIST_A_MAX_COST:.0%} overpriced"
    return None if b["trusted"] else "too few sharp books to compare"


def hit_chance(b):
    """What bets are ranked by. Props: the average of the books and my stats model. Spreads, totals and
    moneylines: the books alone, because the game model has not beaten them in testing."""
    return (b["win"] + b["model_win"]) / 2 if b["player"] else b["win"]


def likely(b):
    """List A: everything has to agree. A game bet has no player record, so it needs the books and the model."""
    hits, games = b.get("record") or (0, 0)
    return (b["trusted"] and b["win"] >= LIST_A_MIN_CHANCE and (b["model_win"] or 0) >= LIST_A_MIN_CHANCE
            and (b["player"] is None or (games >= MIN_GAMES and hits / games >= LIST_A_MIN_CHANCE))
            and b["edge"] >= -LIST_A_MAX_COST and (b["price"] > 0 or b["price"] >= LIST_A_HEAVIEST))


def one_per_opinion(bets, score=lambda b: b["edge"]):
    """Keep the best bet per player, and one side bet per game."""
    best = {}
    for b in sorted(bets, key=lambda b: -score(b)):
        topic = b["player"] or ("total" if b["kind"] == "totals" else "side")
        best.setdefault((b["game"], topic), b)
    return list(best.values())


def make_lists(bets):
    list_b = one_per_opinion([b for b in bets if b["flag"]])
    list_a = one_per_opinion([b for b in bets if likely(b)], hit_chance)
    return sorted(list_a, key=lambda b: -hit_chance(b)), sorted(list_b, key=lambda b: -b["edge"])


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
    model = "no projection" if b["model_win"] is None else f"{b['model_win']:.0%}"
    record = [f"- This season: would have hit in {b['record'][0]} of {b['record'][1]} games"] if b.get("record") and b["record"][1] else []
    record += [f"- History: {b['history'][0].lower() + b['history'][1:]}"] if b.get("history") else []
    return [f"**{number}. {b['bet']} ({money(b['price'])})**", f"{b['game']}, {eastern(b['kickoff'])}",
            f"- Win chance: {b['win']:.0%} from the books, {model} from my stats model", *record,
            f"- Fair price: {money(b['fair_price'])}", f"- Edge: {b['edge']:+.1%}",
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
    bets = [tidy_game_bet(b) | {"model_win": model_chance(b, models)} for b in compare(pull, models)]
    bets += [b | {"model_win": model_chance(b, models)} for b in alternates.all_alternates()]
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

    played, teams = season_stats(), team_results()
    for b in bets:
        if b["player"]:
            b["record"] = season_record(b, played)
            mine = played.get(plain(b["player"]), {})
            b["team"] = full.get(mine.get("team"))
            b["season"] = list(zip(mine.get("weeks", []), mine.get(b["kind"], [])))
        else:
            b["history"] = game_history(b, teams)
    for b in bets:
        if likely(b) and not b["flag"]:  # List A accepts a small cost, so its limit is looser than List B's
            b["worst_price"] = max(LIST_A_HEAVIEST, worst_price(b["win"], 1 - b["win"] - b.get("push", 0), -LIST_A_MAX_COST))
    list_a, list_b = make_lists(bets)
    listed = len({b["game"] for b in bets if b["player"]})
    text = ["# This week's picks", "", f"{len(bets)} FanDuel bets checked, props from {listed} games.", "",
            "## List A: most likely to hit", ""]
    draft = []
    for name, picks, empty in (("A", list_a, "None. Nothing had the books, my model and the season all agreeing."),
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
                          "why": b["note"].split(". Only one")[0], "risk": risks(b, warnings), "record": b.get("record"),
                          "season": b.get("season"), "alternate": b.get("alternate", False), "history": b.get("history"), "team": b.get("team"), **{k: b[k] for k in keep}})
        if not picks:
            text += [empty, ""]
    resting = [t for t, r in flags.items() if "rest starters" in r]
    text += ["## Check before betting", ""]
    text += [f"- May rest starters: {', '.join(resting)}"] if resting else []
    text += [f"- {n}" for n in general] + [f"- Credits left: {credits_left(pull)}"]
    chosen = {(d["event"], d["bet"]) for d in draft}
    # every main line, and the alternates likely enough and light enough to be worth showing
    lines = [{k: b[k] for k in ("event", "game", "kind", "side", "bet", "price", "win", "model_win", "edge", "history")}
             | {"kickoff": b["kickoff"].isoformat(), "pass": why_not(b), "value": b["flag"], "alternate": b.get("alternate", False),
                "listed": (b["event"], b["bet"]) in chosen}
             for b in bets if not b["player"] and (not b.get("alternate") or (b["win"] >= LIST_A_MIN_CHANCE and (b["price"] > 0 or b["price"] >= LIST_A_HEAVIEST)))]
    checked = sum(b["player"] is None for b in bets)
    text += ["", "## Spreads, totals and moneylines", "", f"All {checked} checked, alternates included. " + (
        "None made a list." if not any(d["player"] is None for d in draft) else "The ones that made a list are above.")]
    if only:
        text += [f"- {x['bet']} ({money(x['price'])}): books {x['win']:.0%}, my model {x['model_win']:.0%}. {x['history']}. "
                 + (f"Pass, {x['pass']}." if x["pass"] else "On List A." if x["listed"] else "Good enough, but a likelier line in this game was picked.") for x in lines]
    DRAFT.write_text(json.dumps({"made_at": now.isoformat(), "picks": draft, "lines": lines, "lines_checked": checked}, indent=1))
    return "\n".join(text) + "\n"


if __name__ == "__main__":
    if "--pull" in sys.argv:
        pull_odds.pull()
    if "--alternates" in sys.argv:
        alternates.pull()
    if "--props" in sys.argv:
        games, left = pull_props.upcoming()
        print(f"Props: {len(games)} games, at most {len(games) * len(pull_props.MARKETS)} credits. Credits left: {left}")
        pull_props.pull(games, left)
    report = build(only=sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None)
    (FOLDER / f"week_{datetime.now(timezone.utc):%Y-%m-%dT%H%MZ}.md").write_text(report)
    print(report)
