"""Replay past weeks exactly as they would have run live, to check the live version matches the test.

Run:  python replay_props.py       (this season, weeks 5 on; about 15 seconds)

The list of players is built only from what was known beforehand, not from who actually played.
"""
import multiprocessing
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import polars as pl

from nfl_data import current_season, load
from player_model import SMALLEST, STATS, PlayerModel, chance_over, expected_players, game_table, history_rows


def replay(job):
    season, week = job
    players, games = load("player_games").filter(pl.col("season") >= 2019), game_table()
    before = players.filter(pl.col("season") * 100 + pl.col("week") < season * 100 + week)
    out = set(load("injuries").filter((pl.col("season") == season) & (pl.col("week") == week)
                                      & pl.col("report_status").is_in(["Out", "Doubtful"]))["gsis_id"])
    rows = history_rows(pl.concat([before, expected_players(players, games, season, week, out)]), games)
    model = PlayerModel(rows)
    now = rows.filter(pl.col("touchdowns").is_null())
    real = players.filter((pl.col("season") == season) & (pl.col("week") == week)).select("gsis_id", **{f"actual_{c}": c for c in STATS.values()})
    found = []
    for stat, column in STATS.items():
        f = model.eligible(now, stat)
        f = f.with_columns(guess=pl.Series(model.project(f, stat))).filter(pl.col("guess") >= SMALLEST[stat]).join(real, on="gsis_id")
        for g, a, last5 in f.select("guess", f"actual_{column}", f"last5_{stat}").iter_rows():
            line = np.floor(g) + 0.5
            found.append((stat, g, a, last5 if last5 is not None else g, chance_over(g, line, model.spread[stat]), a > line))
    size = now.group_by("team").agg(pl.len(), pl.col("tgt_share", "car_share").sum())
    return found, (size["len"].mean(), size["tgt_share"].mean(), size["car_share"].mean())


if __name__ == "__main__":
    season = current_season()
    weeks = [w for w in sorted(load("player_games").filter(pl.col("season") == season)["week"].unique()) if w >= 5]
    # fresh workers: copying a running process can freeze polars
    with ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn")) as pool:
        done = list(pool.map(replay, [(season, w) for w in weeks]))
    sizes = np.mean([d[1] for d in done], axis=0)
    print(f"Season {season}, weeks {weeks[0]}-{weeks[-1]}. Players per team {sizes[0]:.1f} (12.3 really played), "
          f"target share adds to {sizes[1]:.2f}, carry share to {sizes[2]:.2f} (should be near 1)")
    rows = [r for d in done for r in d[0]]
    for stat in STATS:
        g, a, l, said, hit = (np.array([r[i] for r in rows if r[0] == stat], float) for i in range(1, 6))
        print(f"  {stat}: projected {g.mean():.1f}, actual {a.mean():.1f}, average miss {np.abs(g - a).mean():.2f} "
              f"(last-5 average {np.abs(l - a).mean():.2f}), over chance {said.mean():.1%} -> {hit.mean():.1%} ({len(g)} games)")
