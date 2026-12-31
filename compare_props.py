"""Compare FanDuel's player props with a fair price from the other books. Rules are in RULES.md.

Run:  python compare_props.py      (uses the saved pulls for games that have not started, costs nothing)
"""
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import nflreadpy as nfl
import polars as pl

from compare_prices import MAX_HOLD, OLD_AFTER_HOURS, eastern, money, parse
from nfl_data import current_season, load, refresh_if_old
from odds_math import edge, hold, implied, no_vig_power, price_for_edge, to_decimal, worst_price
from player_model import MOVED, STATS, PlayerModel, chance_over, expected_players, game_table, history_rows, projection_from_price
from pull_props import FOLDER
from saving import read

# ---- Rules, set 2026-12-30 before comparing any prices (see RULES.md) ----
MIN_EDGE = 0.03
WORST_PRICE_EDGE = 0.015
TOO_GOOD = 0.10
MAX_BOOK_AGE_MIN = 15
MIN_HOLD = -0.02
MIN_BOOKS = 3
WEIGHTS = {"pinnacle": 3.0, "novig": 2.0, "prophetx": 2.0, "betonlineag": 1.0, "draftkings": 1.0}
OTHER_WEIGHT = 0.5
SHARP = {"pinnacle", "novig", "prophetx", "betonlineag"}
EXCHANGES = {"novig", "prophetx"}
# Tightened on 2026-12-30 after seeing the first prices (before any results):
TD_MAX_GAP = 0.15     # skip an exchange if its yes/no gap is over 15% of the chance itself
TD_MIN_CHANCE = 0.10  # below this, tiny errors look like big edges

MARKETS = {"player_pass_yds": "pass_yds", "player_rush_yds": "rush_yds",
           "player_reception_yds": "rec_yds", "player_receptions": "receptions"}
WORDS = {"pass_yds": "passing yards", "rush_yds": "rushing yards", "rec_yds": "receiving yards", "receptions": "receptions"}


def plain(name):
    """Names without accents, dots or Jr./III, so every source matches."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(w for w in re.sub(r"[^a-z ]", "", text.replace("-", " ")).split() if w not in {"jr", "sr", "ii", "iii", "iv", "v"})


def quotes(game, market, pulled):
    """{book: {player: {line: (over price, under price)}}} keeping the best price on each side."""
    found = {}
    for book in game["bookmakers"]:
        m = next((m for m in book["markets"] if m["key"] == market), None)
        if m is None or (pulled - parse(m["last_update"])).total_seconds() > MAX_BOOK_AGE_MIN * 60:
            continue
        players = found.setdefault(book["key"], {})
        for o in m["outcomes"]:
            side = 0 if o["name"] in ("Over", "Yes") else 1
            pair = players.setdefault(plain(o["description"]), {}).setdefault(o.get("point"), [None, None])
            if pair[side] is None or to_decimal(o["price"]) > to_decimal(pair[side]):
                pair[side] = o["price"]
    return found


def usable(pair):
    return pair[0] is not None and pair[1] is not None and MIN_HOLD <= hold(pair) <= MAX_HOLD


def best_line(lines, target):
    """The book's usable line closest to FanDuel's, or None if it is too far away to compare."""
    good = [line for line, pair in lines.items() if line is not None and line % 1 == 0.5 and usable(pair)]
    if not good:
        return None
    line = min(good, key=lambda x: abs(x - target))
    return line if abs(line - target) <= max(1.0, 0.15 * target) else None


def exchange_chance(pair):
    """The middle of an exchange's yes/no prices, or None if the gap is too wide to mean anything."""
    if None in pair:
        return None
    low, high = sorted((1 - implied(pair[1]), implied(pair[0])))
    middle = (low + high) / 2
    return middle if (high - low) <= TD_MAX_GAP * middle else None


def describe(name, player, side, line, game, kind, price, win, lose, books, model_win, note, updated):
    return {"bet": name, "player": player, "side": side, "line": line, "event": game.get("id"),
            "home": game["home_team"], "away": game["away_team"], "game": f"{game['away_team']} at {game['home_team']}", "kickoff": parse(game["commence_time"]),
            "kind": kind, "price": price, "win": win, "fair_price": price_for_edge(win, lose), "edge": edge(win, lose, price),
            "worst_price": worst_price(win, lose, WORST_PRICE_EDGE), "books": books, "model_win": model_win, "note": note,
            "price_time": updated}


def compare_game(game, spread_tables, model_view):
    """model_view: {(player, stat): projection} and {(player, 'td'): chance}."""
    pulled, bets = parse(game["pulled_at"]), []
    names = {plain(o["description"]): o["description"] for b in game["bookmakers"] for m in b["markets"] for o in m["outcomes"]}
    times = {m["key"]: parse(m["last_update"]) for b in game["bookmakers"] if b["key"] == "fanduel" for m in b["markets"]}
    for market, stat in MARKETS.items():
        found = quotes(game, market, pulled)
        table = spread_tables[stat]
        for player, lines in found.pop("fanduel", {}).items():
            for line, prices in lines.items():
                if line is None or line % 1 != 0.5 or None in prices:
                    continue
                views = {}
                for book, players in found.items():
                    near = best_line(players.get(player, {}), line)
                    if near is not None:
                        views[book] = projection_from_price(near, no_vig_power(players[player][near])[0], table)
                if not views:
                    continue
                weights = {b: WEIGHTS.get(b, OTHER_WEIGHT) for b in views}
                fair = sum(weights[b] * v for b, v in views.items()) / sum(weights.values())
                over = chance_over(fair, line, table)
                guess = model_view.get((player, stat))
                model_over = chance_over(guess, line, table) if guess and guess > 0 else None
                for side, win in ((0, over), (1, 1 - over)):
                    model_win = None if model_over is None else (model_over, 1 - model_over)[side]
                    note = f"other books imply {fair:.1f}" + (f", my model projects {guess:.1f}" if guess else "")
                    bet = describe(f"{names[player]} {('over', 'under')[side]} {line:g} {WORDS[stat]}", names[player], side, line, game, stat,
                                   prices[side], win, 1 - win, sorted(views), model_win, note, times[market])
                    bet["trusted"] = len(views) >= MIN_BOOKS and bool(SHARP & set(views))
                    bet["flag"] = bet["edge"] >= MIN_EDGE and bet["trusted"]
                    bets.append(bet)

    found = quotes(game, "player_anytime_td", pulled)
    for player, lines in found.pop("fanduel", {}).items():
        price = lines.get(None, [None])[0]
        if price is None:
            continue
        views = {b: exchange_chance(found[b].get(player, {}).get(None, [None, None])) for b in EXCHANGES & set(found)}
        views = {b: v for b, v in views.items() if v is not None}
        if not views:
            continue
        others = [found[b][player][None][0] for b in found if b not in EXCHANGES and found[b].get(player, {}).get(None, [None])[0]]
        win = sum(views.values()) / len(views)
        bet = describe(f"{names[player]} anytime touchdown", names[player], 0, 0.5, game, "td", price, win, 1 - win, sorted(views),
                       model_view.get((player, "td")), f"best other sportsbook price {money(max(others, key=to_decimal))}" if others else "no other sportsbook price",
                       times["player_anytime_td"])
        if len(views) == 1:
            bet["note"] += ". Only one exchange posts both sides, so this is less certain"
        bet["trusted"] = win >= TD_MIN_CHANCE and bool(others) and all(to_decimal(price) >= to_decimal(o) for o in others)
        bet["flag"] = bet["edge"] >= MIN_EDGE and bet["trusted"]
        bets.append(bet)
    return bets


def model_views(pulls):
    """Project every available player in the pulled games."""
    season = current_season()
    schedule = load("schedules")
    ahead = schedule.filter((pl.col("season") == season) & pl.col("result").is_null())
    week = ahead["week"].min()
    ahead = ahead.filter(pl.col("week") == week)
    roster = nfl.load_rosters([season]).filter(pl.col("position").is_in(["QB", "RB", "FB", "WR", "TE"]) & pl.col("gsis_id").is_not_null())
    out = set(load("injuries").filter((pl.col("season") == season) & (pl.col("week") == week)
                                      & pl.col("report_status").is_in(["Out", "Doubtful"]))["gsis_id"])
    listed = {plain(o["description"]) for g in pulls for b in g["bookmakers"] for m in b["markets"]
              if m["key"] in MARKETS for o in m["outcomes"]}
    passers = {plain(o["description"]) for g in pulls for b in g["bookmakers"] for m in b["markets"] if m["key"] == "player_pass_yds" for o in m["outcomes"]}
    old, notes, extra = load("player_games"), [], []
    gone = set(roster.filter(pl.col("status") != "ACT")["gsis_id"])
    for r in roster.iter_rows(named=True):
        name, team = plain(r["full_name"]), MOVED.get(r["team"], r["team"])
        g = ahead.filter((pl.col("home_team") == team) | (pl.col("away_team") == team))
        if name not in listed or r["status"] != "ACT" or not g.height:
            continue
        extra.append({"team": team, "gsis_id": r["gsis_id"], "name": r["full_name"],
                      "position": {"FB": "RB"}.get(r["position"], r["position"])})
        if name in passers:  # books only post passing yards for the expected starter
            side = "home" if g["home_team"][0] == team else "away"
            if g[f"{side}_qb_id"][0] != r["gsis_id"]:
                notes.append(f"{team}: the schedule lists {g[f'{side}_qb_name'][0]}, but books post {r['full_name']} as the passer. Using {r['full_name']}.")
                schedule = schedule.with_columns(pl.when(pl.col("game_id") == g["game_id"][0]).then(pl.lit(r["gsis_id"]))
                                                 .otherwise(pl.col(f"{side}_qb_id")).alias(f"{side}_qb_id"))
    table = game_table(schedule)
    live = expected_players(old, table, season, week, out | gone, pl.DataFrame(extra) if extra else None)
    everything = history_rows(pl.concat([old, live]), table)
    model = PlayerModel(everything)
    now = everything.filter(pl.col("touchdowns").is_null())
    view = {}
    for stat in STATS:
        f = model.eligible(now, stat)
        view |= {(plain(n), stat): float(v) for n, v in zip(f["name"], model.project(f, stat))}
    view |= {(plain(n), "td"): float(v) for n, v in zip(now["name"], model.td_chance(now))}
    if not load("injuries").filter((pl.col("season") == season) & (pl.col("week") == week)).height:
        notes.append(f"The week {week} injury report is not in the data yet, so nobody was removed for injury.")
    return model, view, notes


def latest_games(folder=FOLDER):
    """The newest saved prices for each game that has not kicked off."""
    newest, now = {}, datetime.now(timezone.utc)
    for path in sorted(folder.glob("*.json.gz")):
        pull = read(path)
        for g in pull["games"]:
            g.setdefault("pulled_at", pull["pulled_at"])
            if parse(g["commence_time"]) > now:
                newest[g["id"]] = g
    return list(newest.values())


def report(games, bets, notes, now=None):
    now = now or datetime.now(timezone.utc)
    out = ["# FanDuel prop check", ""]
    for g in games:
        hours = (now - parse(g["pulled_at"])).total_seconds() / 3600
        out.append(f"- {g['away_team']} at {g['home_team']}: prices pulled {eastern(parse(g['pulled_at']))}"
                   + (f" **OLD PRICES, {hours:.0f} hours ago. Not current.**" if hours > OLD_AFTER_HOURS else ""))
    flagged = sorted((b for b in bets if b["flag"]), key=lambda b: -b["edge"])
    average = sum(b["edge"] for b in bets) / max(len(bets), 1)
    out += ["", f"Checked {len(bets)} FanDuel prop bets. Average edge {average:+.1%}. Flagged at {MIN_EDGE:.0%} or more: {len(flagged)}.", ""]
    if not flagged:
        out += ["## No good prop bets right now", ""]
    for b in flagged:
        agrees = "no projection" if b["model_win"] is None else (
            f"{'agrees' if edge(b['model_win'], 1 - b['model_win'], b['price']) > 0 else 'DISAGREES'} ({b['model_win']:.0%} chance)")
        out += [f"## {b['bet']} ({money(b['price'])})", f"{b['game']}, {eastern(b['kickoff'])}", "",
                f"- Fair price: {money(b['fair_price'])}", f"- Win chance: {b['win']:.1%}", f"- Edge: {b['edge']:+.1%}",
                f"- Worst price to take: {money(b['worst_price'])}", f"- Why: {b['note']}", f"- My model: {agrees}",
                f"- Compared with: {', '.join(b['books'])}", f"- FanDuel price as of {eastern(b['price_time'])}"]
        if b["edge"] >= TOO_GOOD:
            out.append("- WARNING: this looks too good. Check for news or a stale line first.")
        out.append("")
    out += ["## Closest misses (not bets)", ""]
    out += [f"- {b['bet']} ({money(b['price'])}), fair {money(b['fair_price'])}, edge {b['edge']:+.1%}"
            for b in sorted((b for b in bets if not b["flag"]), key=lambda b: -b["edge"])[:5]]
    if notes:
        out += ["", "## Not confirmed", ""] + [f"- {n}" for n in notes]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    refresh_if_old()
    games = latest_games()
    if not games:
        raise SystemExit("No saved prop prices for upcoming games. Run: python pull_props.py --go")
    model, view, notes = model_views(games)
    bets = [b for g in games for b in compare_game(g, model.spread, view)]
    text = report(games, bets, notes)
    (Path(__file__).parent / "reports" / f"props_{datetime.now(timezone.utc):%Y-%m-%dT%H%MZ}.md").write_text(text)
    print(text)
