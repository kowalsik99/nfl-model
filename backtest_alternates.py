"""Are the chances honest when a spread or total is moved away from the standard line?

Run:  python backtest_alternates.py   (2022 onward; the key-number table learns only from earlier seasons)

Past alternate prices are not free, so this tests the chances, NOT whether these bets make money.
"""
from collections import defaultdict

import numpy as np
import polars as pl

from backtest import FIRST_FIT, KINDS, key_table, predictions
from game_model import History, tables
from key_numbers import MARGINS, TOTALS, center_from_price, distribution
from odds_math import no_vig_power

LEVELS = (0.60, 0.65, 0.70)  # look at the alternate line closest to each of these chances
MIN_GAMES = 8


def above(center, kind, table):
    """Chance of beating every half-point line at once."""
    grid = MARGINS if kind == "spread" else TOTALS
    return grid[:-1] + 0.5, 1 - np.cumsum(distribution(center, kind, table))[:-1]


def cases():
    frame = History(tables()).all_features(FIRST_FIT).filter(pl.col("spread_line").is_not_null() & pl.col("total_line").is_not_null())
    games = predictions(frame, int(frame["season"].max())).filter(pl.col("season") >= 2022).sort("season", "week")
    table = {(s, k): key_table(frame, s, k) for s in games["season"].unique() for k in KINDS}
    past, out = defaultdict(list), []
    for _, week in games.group_by(["season", "week"], maintain_order=True):
        for g in week.iter_rows(named=True):
            home, away = past[(g["season"], g["home_team"])], past[(g["season"], g["away_team"])]
            for kind, (line, actual) in KINDS.items():
                odds = ("home_spread_odds", "away_spread_odds") if kind == "spread" else ("over_odds", "under_odds")
                if None in (g[odds[0]], g[odds[1]]):
                    continue
                t = table[(g["season"], kind)]
                lines, books = above(center_from_price(g[line], no_vig_power([g[odds[0]], g[odds[1]]])[0], kind, t), kind, t)
                _, model = above(g[f"model_{kind}"], kind, t)
                for side in (0, 1):
                    b, m = (books, model) if side == 0 else (1 - books, 1 - model)
                    for level in LEVELS:
                        i = int(np.abs(b - level).argmin())
                        if kind == "total":
                            seen = [(total > lines[i]) == (side == 0) for _, total in home + away]
                        elif side == 0:
                            seen = [margin > lines[i] for margin, _ in home]
                        else:
                            seen = [margin > -lines[i] for margin, _ in away]
                        out.append((kind == "total", b[i], m[i], np.mean(seen) if len(seen) >= MIN_GAMES else np.nan,
                                    (g[actual] > lines[i]) == (side == 0)))
        for g in week.iter_rows(named=True):
            past[(g["season"], g["home_team"])].append((g["result"], g["total"]))
            past[(g["season"], g["away_team"])].append((-g["result"], g["total"]))
    return np.array(out, float)


def show(name, x):
    error = 1.96 * np.sqrt(x[:, 4].var() / len(x) * len(LEVELS))  # the three lines per game are nearly the same bet
    print(f"  {name}: said {x[:, 1].mean():.1%}, hit {x[:, 4].mean():.1%} (margin of error {error:.1%}, {len(x)} bets)")


if __name__ == "__main__":
    data = cases()
    for total, name in ((0, "SPREADS"), (1, "TOTALS")):
        x = data[data[:, 0] == total]
        print(name)
        show("all", x)
        for level in LEVELS:
            show(f"about {level:.0%}", x[np.abs(x[:, 1] - level) < 0.025])
        show("model 55% or more", x[x[:, 2] >= 0.55])
        show("model under 55%", x[x[:, 2] < 0.55])
        x = x[~np.isnan(x[:, 3])]
        show("season record 55% or more", x[x[:, 3] >= 0.55])
        show("season record under 55%", x[x[:, 3] < 0.55])
        show("model and season both agree", x[(x[:, 3] >= 0.55) & (x[:, 2] >= 0.55)])
