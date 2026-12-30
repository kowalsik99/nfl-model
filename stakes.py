"""Which teams have little to play for, so may rest starters or try younger players.

Plays out the rest of the regular season 5,000 times. Ties in the standings are broken by
conference wins and then by chance, which is simpler than the NFL's real rules, so treat this as a flag to check.
"""
import nflreadpy as nfl
import numpy as np
import polars as pl

from nfl_data import current_season, load
from odds_math import implied

SIMS = 5000


def season_chances(games, teams, sims=SIMS):
    """games: regular season. teams: {abbr: (conference, division)}. Returns rows for this week's teams."""
    names = sorted(teams)
    spot = {t: i for i, t in enumerate(names)}
    rng = np.random.default_rng(7)
    wins, inside = np.zeros((sims, len(names))), np.zeros((sims, len(names)))
    this_week = games.filter(pl.col("result").is_null())["week"].min()
    won_now = {}
    for g in games.iter_rows(named=True):
        h, a = spot[g["home_team"]], spot[g["away_team"]]
        if g["result"] is not None:
            home = np.full(sims, 0.5 + 0.5 * np.sign(g["result"]))
        else:
            chance = 0.5
            if g["home_moneyline"] and g["away_moneyline"]:
                x, y = implied(g["home_moneyline"]), implied(g["away_moneyline"])
                chance = x / (x + y)
            home = (rng.random(sims) < chance).astype(float)
            if g["week"] == this_week:
                won_now[g["home_team"]], won_now[g["away_team"]] = home == 1, home == 0
        wins[:, h] += home
        wins[:, a] += 1 - home
        if teams[g["home_team"]][0] == teams[g["away_team"]][0]:
            inside[:, h] += home
            inside[:, a] += 1 - home
    score = wins + inside * 0.01 + rng.random(wins.shape) * 0.001
    seed = np.full(wins.shape, 99)
    for conference in sorted({c for c, _ in teams.values()}):
        group = np.array([spot[t] for t in names if teams[t][0] == conference])
        divisions = sorted({teams[names[i]][1] for i in group})
        top = np.zeros((sims, len(names)), bool)
        for d in divisions:
            members = np.array([i for i in group if teams[names[i]][1] == d])
            top[np.arange(sims), members[score[:, members].argmax(axis=1)]] = True
        ranked = np.argsort(-(score[:, group] + 100 * top[:, group]), axis=1)
        for place in range(7):
            seed[np.arange(sims), group[ranked[:, place]]] = place + 1
    out = []
    for team, won in won_now.items():
        mine = seed[:, spot[team]]
        swing = lambda test: abs(test[won].mean() - test[~won].mean()) if 0 < won.sum() < sims else 0.0
        out.append({"team": team, "playoffs": (mine <= 7).mean(), "top_seed": (mine == 1).mean(),
                    "top_swing": swing(mine == 1), "home_swing": swing(mine <= 4), "playoff_swing": swing(mine <= 7)})
    return this_week, out


def rest_flags():
    """{team: reason} for the coming week. Only meaningful late in the season."""
    games = load("schedules").filter((pl.col("season") == current_season()) & (pl.col("game_type") == "REG"))
    if not games["result"].is_null().any():
        return {}
    info = nfl.load_teams().filter(pl.col("team_abbr").is_in(games["home_team"].unique().to_list()))
    teams = {r[0]: (r[1], r[2]) for r in info.select("team_abbr", "team_conf", "team_division").iter_rows()}
    week, rows = season_chances(games, teams)
    if week < 15:
        return {}
    flags = {}
    for r in rows:
        if r["playoffs"] < 0.005:
            flags[r["team"]] = "looks out of the playoffs, may play younger players"
        elif r["playoffs"] > 0.995 and r["top_swing"] < 0.02 and r["home_swing"] < 0.02:
            flags[r["team"]] = "playoff spot looks settled either way, may rest starters"
    return flags


if __name__ == "__main__":
    for team, reason in sorted(rest_flags().items()):
        print(f"{team}: {reason}")
