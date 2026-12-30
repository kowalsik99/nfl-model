"""Test the player projections on past seasons. Rules are in RULES.md.

Run:  python backtest_props.py dev     (2017-2021)
      python backtest_props.py final   (2022 onward)

Past prop prices are not free, so this tests how good the projections are, NOT whether bets win money.
"""
import sys

import numpy as np
import polars as pl

from nfl_data import load
from player_model import SMALLEST, STATS, PlayerModel, chance_over, game_table, history_rows

LINES = (0.6, 0.8, 1.0, 1.25)  # check the chances at lines from well below to well above the projection


def run(seasons):
    rows = history_rows(load("player_games").filter(pl.col("season") <= seasons[-1]), game_table())
    results, touchdowns = {s: [] for s in STATS}, []
    for season in seasons:
        model = PlayerModel(rows.filter(pl.col("season") < season))
        now = rows.filter(pl.col("season") == season)
        for stat in STATS:
            f = model.eligible(now, stat).filter(pl.col("games_seen") > 1.5)
            guess = model.project(f, stat)
            keep = guess >= SMALLEST[stat]
            guess, actual, last5 = guess[keep], f[stat].to_numpy().astype(float)[keep], f[f"last5_{stat}"].to_numpy()[keep]
            for g, a, l in zip(guess, actual, last5):
                chances = [(chance_over(g, np.floor(g * m) + 0.5, model.spread[stat]), a > np.floor(g * m) + 0.5) for m in LINES]
                results[stat].append((a, g, l, chances))
        base = rows.filter(pl.col("season") < season).group_by("position").agg((pl.col("touchdowns") > 0).mean().alias("p"))
        plain = now.join(base, on="position", how="left", maintain_order="left")["p"].to_numpy()
        touchdowns.append(np.column_stack([model.td_chance(now), (now["touchdowns"].to_numpy() > 0), plain]))

    print(f"Seasons {seasons[0]}-{seasons[-1]}\n\nAVERAGE MISS (lower is better)")
    for stat, r in results.items():
        a, g, l = (np.array([x[i] for x in r]) for i in range(3))
        gain = np.abs(a - l) - np.abs(a - g)
        print(f"  {stat}: model {np.abs(a - g).mean():.2f}, last-5 average {np.abs(a - l).mean():.2f}, "
              f"better by {gain.mean():.2f} (margin of error {1.96 * gain.std() / np.sqrt(len(gain)):.2f}, {len(r)} games)")
    print("\nARE THE CHANCES HONEST? (said -> happened, at lines from low to high)")
    for stat, r in results.items():
        print(f"  {stat}: " + ", ".join(f"{np.mean([x[3][i][0] for x in r]):.1%} -> {np.mean([x[3][i][1] for x in r]):.1%}" for i in range(len(LINES))))
    t = np.concatenate(touchdowns)
    print("\nANYTIME TOUCHDOWN (said -> happened)")
    for low, high in ((0, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.4), (0.4, 0.5), (0.5, 1)):
        part = t[(t[:, 0] >= low) & (t[:, 0] < high)]
        print(f"  {part[:, 0].mean():.1%} -> {part[:, 1].mean():.1%} ({len(part)} player games)")
    score = lambda p: -np.mean(t[:, 1] * np.log(p) + (1 - t[:, 1]) * np.log(1 - p))
    print(f"  error score: model {score(t[:, 0]):.4f}, position average only {score(t[:, 2]):.4f} (lower is better)")


if __name__ == "__main__":
    last = int(load("player_games")["season"].max())
    run(list(range(2017, 2022)) if sys.argv[1:] != ["final"] else list(range(2022, last + 1)))
