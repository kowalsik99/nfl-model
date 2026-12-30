"""The pick log: record picks before kickoff, grade them afterward, and compare with the closing line.

Run:  python track.py log              (logs every pick from the last run_week.py)
      python track.py log --skip 2,3   (leaves some out)
      python track.py grade            (fills in results and closing prices)
      python track.py                  (shows the record so far)
"""
import csv
import json
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import nflreadpy as nfl
import numpy as np
import polars as pl

from compare_props import MARKETS, compare_game, plain
from key_numbers import center_from_price, chances
from nfl_data import load, refresh
from odds_math import edge, no_vig_power, to_decimal
from player_model import PlayerModel, game_table, history_rows
from pull_props import FOLDER
from run_week import DRAFT
from saving import read

LOG = Path(__file__).parent / "data" / "picks.csv"
MAX_PRICE_AGE_HOURS = 3
FIELDS = ["logged_at", "list", "event", "kickoff", "game", "home", "away", "kind", "bet", "player", "side", "line", "price",
          "fair_price", "win", "edge", "worst_price", "model_win", "price_time", "result", "units", "closing_edge", "closing_source"]


def load_log(path=LOG):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def save_log(picks, path=LOG):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(picks)


def log(draft, skip=(), now=None, path=LOG):
    """Add picks. Refuses started games, old prices and repeats. Never changes an existing pick."""
    now = now or datetime.now(timezone.utc)
    picks, messages = load_log(path), []
    have = {(p["event"], p["bet"]) for p in picks}
    for d in draft["picks"]:
        if d["number"] in skip:
            messages.append(f"Skipped: {d['bet']}")
        elif datetime.fromisoformat(d["kickoff"]) <= now:
            messages.append(f"NOT logged, game already started: {d['bet']}")
        elif (now - datetime.fromisoformat(d["price_time"])).total_seconds() > MAX_PRICE_AGE_HOURS * 3600:
            messages.append(f"NOT logged, price is more than {MAX_PRICE_AGE_HOURS} hours old: {d['bet']}")
        elif (d["event"], d["bet"]) in have:
            messages.append(f"Already logged: {d['bet']}")
        else:
            picks.append({f: "" for f in FIELDS} | {k: v for k, v in d.items() if k in FIELDS and v is not None}
                         | {"logged_at": now.replace(microsecond=0).isoformat()})
            messages.append(f"Logged: {d['bet']} at {d['price']:+d}")
    save_log(picks, path)
    return messages


def units(price, result):
    return {"win": to_decimal(price) - 1, "loss": -1.0, "push": 0.0, "void": 0.0}[result]


def grade_game(p, g):
    """(result, closing edge) for a spread, total or moneyline, from the finished schedule row."""
    side, line, price = int(p["side"]), float(p["line"]), int(p["price"])
    number = g["total"] if p["kind"] == "totals" else g["result"]
    gap = (number - line) * (1 if side == 0 else -1)
    result = "push" if gap == 0 else "win" if gap > 0 else "loss"
    kind = "total" if p["kind"] == "totals" else "spread"
    close_line, first, second = {"totals": (g["total_line"], g["over_odds"], g["under_odds"]),
                                 "spreads": (g["spread_line"], g["home_spread_odds"], g["away_spread_odds"]),
                                 "h2h": (0.0, g["home_moneyline"], g["away_moneyline"])}[p["kind"]]
    if None in (close_line, first, second):
        return result, None
    above, _, below = chances(center_from_price(close_line, no_vig_power([first, second])[0], kind), line, kind)
    win, lose = (above, below) if side == 0 else (below, above)
    return result, edge(win, lose, price)


def grade_prop(p, stats):
    """Result for a player prop. No stats and no snaps means he did not play, so the bet is void."""
    row = stats.get(plain(p["player"]))
    if row is None:
        return "void"
    number = row[p["kind"]]
    return "win" if (number > float(p["line"])) == (int(p["side"]) == 0) else "loss"


def player_results(game_id, season):
    """{player: numbers} for everyone who played in a finished game."""
    s = nfl.load_player_stats([season]).filter(pl.col("game_id") == game_id)
    found = {plain(r["player_display_name"]): {
        "pass_yds": r["passing_yards"], "rush_yds": r["rushing_yards"], "rec_yds": r["receiving_yards"], "receptions": r["receptions"],
        "td": sum(r[c] or 0 for c in ("rushing_tds", "receiving_tds", "special_teams_tds", "fumble_recovery_tds"))}
        for r in s.iter_rows(named=True)}
    if not found:
        return None  # stats not posted yet
    nothing = {"pass_yds": 0, "rush_yds": 0, "rec_yds": 0, "receptions": 0, "td": 0}
    for name in load("player_games").filter(pl.col("game_id") == game_id)["name"]:
        found.setdefault(plain(name), nothing)
    return found


@lru_cache(maxsize=1)
def spread_tables():
    return PlayerModel(history_rows(load("player_games"), game_table())).spread


def closing_prop_edge(p):
    """Our price against the fair price in the last pull before kickoff, if that pull is later than ours."""
    kickoff, taken, latest = (datetime.fromisoformat(p["kickoff"]), datetime.fromisoformat(p["price_time"]), None)
    for path in sorted(FOLDER.glob("*.json.gz")):
        pull = read(path)
        for g in pull["games"]:
            when = datetime.fromisoformat(g.get("pulled_at", pull["pulled_at"]))
            if g["id"] == p["event"] and taken.timestamp() + 1800 < when.timestamp() < kickoff.timestamp():
                latest = g | {"pulled_at": when.isoformat()}
    if latest is None:
        return None
    spread = spread_tables()
    # price the bet at our own line by asking what the later prices say about it
    offer = {"key": "fanduel", "markets": []}
    market = "player_anytime_td" if p["kind"] == "td" else {v: k for k, v in MARKETS.items()}[p["kind"]]
    price, point = int(p["price"]), None if p["kind"] == "td" else float(p["line"])
    names = ("Yes",) if p["kind"] == "td" else ("Over", "Under")
    offer["markets"].append({"key": market, "last_update": latest["pulled_at"], "outcomes": [
        {"name": n, "description": p["player"], "price": price} | ({} if point is None else {"point": point}) for n in names]})
    latest = latest | {"bookmakers": [b for b in latest["bookmakers"] if b["key"] != "fanduel"] + [offer]}
    same = [b for b in compare_game(latest, spread, {}) if plain(b["player"]) == plain(p["player"]) and b["side"] == int(p["side"]) and b["kind"] == p["kind"]]
    return same[0]["edge"] if same else None


def grade(path=LOG):
    picks = load_log(path)
    if not any(p["result"] == "" for p in picks):
        return picks
    games = load("schedules").filter(pl.col("result").is_not_null())
    current = set(games.filter(pl.col("season") == games["season"].max())["home_team"])
    names = {r[1]: r[0] for r in nfl.load_teams().select("team_abbr", "team_name").iter_rows() if r[0] in current}
    for p in picks:
        if p["result"]:
            continue
        day = datetime.fromisoformat(p["kickoff"])
        g = next((g for g in games.iter_rows(named=True) if g["home_team"] == names.get(p["home"]) and g["away_team"] == names.get(p["away"])
                  and abs((datetime.fromisoformat(g["gameday"] + "T18:00:00+00:00") - day).days) <= 3), None)
        if g is None:
            continue
        if p["player"]:
            stats = player_results(g["game_id"], g["season"])
            if stats is None:
                continue
            result, closing, source = grade_prop(p, stats), closing_prop_edge(p), "later saved prices"
        else:
            (result, closing), source = grade_game(p, g), "nflverse closing price"
        p |= {"result": result, "units": f"{units(int(p['price']), result):.3f}",
              "closing_edge": "" if closing is None else f"{closing:.4f}", "closing_source": source if closing is not None else "unknown"}
    save_log(picks, path)
    return picks


def average(values):
    v = np.array(values, float)
    return v.mean(), 1.96 * v.std(ddof=1) / np.sqrt(len(v)) if len(v) > 1 else float("nan")


def summary(picks):
    done = [p for p in picks if p["result"] in ("win", "loss", "push")]
    lines = ["# Record so far", "", f"{len(picks)} picks logged, {len(done)} graded, {sum(p['result'] == 'void' for p in picks)} void, "
             f"{sum(p['result'] == '' for p in picks)} waiting.", ""]
    groups = [("All", done), ("List A", [p for p in done if "A" in p["list"]]), ("List B", [p for p in done if "B" in p["list"]]),
              ("Game lines", [p for p in done if not p["player"]]), ("Props", [p for p in done if p["player"]])]
    for name, group in groups:
        if not group:
            continue
        won, lost, push = (sum(p["result"] == r for p in group) for r in ("win", "loss", "push"))
        roi, error = average([p["units"] for p in group])
        text = f"- {name}: {won}-{lost}-{push}, {sum(float(p['units']) for p in group):+.1f} units, ROI {roi:+.1%} (margin of error {error:.0%})"
        known = [float(p["closing_edge"]) for p in group if p["closing_edge"] != ""]
        if known:
            clv, clv_error = average(known)
            text += f". Beat the close {np.mean(np.array(known) > 0):.0%} of the time, average edge at the close {clv:+.1%} (margin of error {clv_error:.1%}, {len(known)} picks)"
        lines.append(text)
    known = [float(p["closing_edge"]) for p in done if p["closing_edge"] != ""]
    lines.append("")
    if len(known) < 100:
        lines.append(f"Too early to trust: {len(known)} of the 100 picks with a closing price needed for a first real sign.")
    else:
        clv, error = average(known)
        lines.append("First real sign of an edge: our prices beat the close by more than the margin of error." if clv > error
                     else "No proof of an edge: our prices do not beat the close by more than the margin of error.")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "show"
    if action == "log":
        skip = {int(x) for x in sys.argv[sys.argv.index("--skip") + 1].split(",")} if "--skip" in sys.argv else set()
        print("\n".join(log(json.loads(DRAFT.read_text()), skip)) or "Nothing to log.")
    elif action == "grade":
        refresh()
        print(summary(grade()))
    else:
        print(summary(load_log()))
