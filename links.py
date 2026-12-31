"""How bets in the same game help or hurt each other, learned from past games.

Run:  python links.py    (tests on 2022 onward using only 2016-2021, then relearns on everything and saves)

A link of 1.07 means two bets hit together 7% more often than if they had nothing to do with each other.
"""
import json
from collections import defaultdict
from functools import lru_cache
from itertools import combinations
from math import prod
from pathlib import Path

import numpy as np
import polars as pl

from nfl_data import load
from player_model import SMALLEST, STATS, PlayerModel, chance_over, game_table, history_rows

FILE = Path(__file__).parent / "data" / "links.json"
FIRST = 2016
MIN_GAMES = 500  # fewer games than this and the pair counts as not measured
SIZE = {"receptions": (2, 4), "rec_yds": (25, 55)}  # below the first is a small role, from the second up a top receiver


def label(kind, line):
    if kind not in SIZE:
        return kind
    small, top = SIZE[kind]
    return f"{kind} {'top' if line >= top else 'small' if line < small else 'middle'}"


def past_legs():
    """{game: (season, [(label, team, chance, hit)])}. Props are unders (touchdowns: scored). Game bets are the
    total staying under by a 6-point cushion, each team covering with 5 extra points, and each team winning."""
    rows = history_rows(load("player_games"), game_table())
    games = {}
    known = pl.all_horizontal(pl.col(c).is_not_null() for c in ("result", "spread_line", "total_line"))
    for g in load("schedules").filter((pl.col("season") >= FIRST) & known).iter_rows(named=True):
        legs = [("under", None, None, g["total"] < g["total_line"] + 6)]
        for team, sign in ((g["home_team"], 1), (g["away_team"], -1)):
            legs += [("cover", team, None, sign * (g["result"] - g["spread_line"]) > -5), ("win", team, None, sign * g["result"] > 0)]
        games[g["game_id"]] = (g["season"], legs)
    for season in range(FIRST, int(rows["season"].max()) + 1):
        model = PlayerModel(rows.filter(pl.col("season") < season))
        now = rows.filter((pl.col("season") == season) & pl.col("touchdowns").is_not_null() & (pl.col("games_seen") > 1.5))
        for stat in STATS:
            f = model.eligible(now, stat)
            for game, team, player, guess, actual in zip(f["game_id"], f["team"], f["gsis_id"], model.project(f, stat), f[stat]):
                if guess < SMALLEST[stat] or game not in games:
                    continue
                line = np.floor(guess) + 0.5
                chance = 1 - chance_over(guess, line, model.spread[stat])
                if 0.5 <= chance <= 0.8:
                    games[game][1].append((label(stat, line), team, chance, actual < line, player))
        for game, team, player, chance, scored in zip(now["game_id"], now["team"], now["gsis_id"], model.td_chance(now), now["touchdowns"]):
            if chance >= 0.10 and game in games:
                games[game][1].append(("td", team, float(chance), scored > 0, player))
    return games


def pair_key(a, b, team_a, team_b):
    where = "game" if None in (team_a, team_b) else "same" if team_a == team_b else "other"
    return "|".join([*sorted((a, b)), where])


def learn(games, seasons):
    """{pair: {link, error, games}}"""
    seen, count = defaultdict(lambda: np.zeros(4)), defaultdict(int)
    for season, legs in games.values():
        if season not in seasons:
            continue
        here = set()
        for a, b in combinations(legs, 2):
            if len(a) == len(b) == 5 and a[4] == b[4]:
                continue  # the same player twice
            key = pair_key(a[0], b[0], a[1], b[1])
            first, second = (a, b) if a[0] <= b[0] else (b, a)
            seen[key] += (1, first[3], second[3], first[3] and second[3])
            here.add(key)
        for key in here:
            count[key] += 1
    out = {}
    for key, (n, a, b, both) in seen.items():
        if count[key] >= MIN_GAMES and both:
            link = n * both / (a * b)
            # counts each game once, because pairs from one game are not separate evidence
            error = link * np.sqrt(max(n / both - n / a - n / b + 1, 0) / count[key])
            out[key] = {"link": round(link, 4), "error": round(1.96 * error, 4), "games": count[key]}
    return out


def flip(link, chance):
    """The link when the first bet is turned around (over instead of under). `chance` is the unturned bet's."""
    return (1 - chance * link) / (1 - chance)


def pair_link(a, b, table):
    """a, b: (label, team, chance of the measured direction, turned around?). None if never measured."""
    found = table.get(pair_key(a[0], b[0], a[1], b[1]))
    if found is None:
        return None
    link = found["link"] if abs(found["link"] - 1) > found["error"] else 1.0  # ignore what could be luck
    for bet in (a, b):
        if bet[3]:
            link = flip(link, bet[2])
    return link


@lru_cache(maxsize=1)
def saved():
    return json.loads(FILE.read_text())


def as_leg(p):
    """A pick from run_week.py in the form pair_link needs."""
    if p["player"]:
        turned = p["side"] == (1 if p["kind"] == "td" else 0)
        return label(p["kind"], p["line"]), p["team"], 1 - p["win"] if turned else p["win"], turned
    if p["kind"] == "totals":
        return "under", None, 1 - p["win"] if p["side"] == 0 else p["win"], p["side"] == 0
    return "win" if p["kind"] == "h2h" else "cover", (p["home"], p["away"])[p["side"]], p["win"], False


def combined_link(picks, table=None):
    """How much the legs help (above 1) or hurt (below 1) each other. None if any same-game pair is not measured."""
    links = [pair_link(as_leg(a), as_leg(b), table or saved()) for a, b in combinations(picks, 2) if a["game"] == b["game"]]
    return None if None in links else prod(links)


def test(games, table, seasons):
    """Random same-game parlays from seasons the table never saw."""
    rng, rows = np.random.default_rng(1), []
    rate = {name: np.mean([leg[3] for s, legs in games.values() if s not in seasons for leg in legs if leg[0] == name]) for name in ("under", "cover", "win")}
    for season, legs in games.values():
        if season not in seasons:
            continue
        for size in (2, 3):
            for _ in range(20):
                mine = [legs[i] for i in rng.choice(len(legs), size, replace=False)]
                sides = sum(m[0] in ("cover", "win") for m in mine)
                players = [m[4] for m in mine if len(m) == 5]
                if sides > 1 or len(set(players)) < len(players):
                    continue
                links = [pair_link((a[0], a[1], None, False), (b[0], b[1], None, False), table) for a, b in combinations(mine, 2)]
                if None in links:
                    continue
                plain = prod(rate[m[0]] if m[2] is None else m[2] for m in mine)
                rows.append((size, prod(links), plain, plain * prod(links), all(m[3] for m in mine)))
    x = np.array(rows, float)
    for name, part in (("legs that help each other (link 1.03+)", x[x[:, 1] >= 1.03]), ("legs that barely matter", x[(x[:, 1] > 0.97) & (x[:, 1] < 1.03)]),
                       ("legs that hurt each other (link 0.97 or less)", x[x[:, 1] <= 0.97])):
        error = 1.96 * np.sqrt(part[:, 4].var() / len(part))
        print(f"  {name}: treated as unrelated {part[:, 2].mean():.1%}, with links {part[:, 3].mean():.1%}, really hit {part[:, 4].mean():.1%} (margin of error {error:.1%}, {len(part)} parlays)")


if __name__ == "__main__":
    games = past_legs()
    last = max(s for s, _ in games.values())
    print("Learned on 2016-2021, tested on 2022 onward")
    test(games, learn(games, range(FIRST, 2022)), range(2022, last + 1))
    table = learn(games, range(FIRST, last + 1))
    FILE.write_text(json.dumps(table, indent=0, sort_keys=True))
    real = {k: v for k, v in table.items() if abs(v["link"] - 1) > v["error"]}
    print(f"Saved {len(table)} pairs, {len(real)} of them more than luck")
    for k in sorted(real, key=lambda k: real[k]["link"]):
        if "under" in k or "cover" in k or "td" in k:
            print(f"  {k}: {real[k]['link']:.3f} (+/- {real[k]['error']:.3f}, {real[k]['games']} games)")
