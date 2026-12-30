"""Test the game model on past seasons. The rules are in RULES.md.

Run:  python backtest.py dev      (2017-2021, used while building)
      python backtest.py final    (2022 onward, only looked at after the rules were set)

For every season, the model, the key-number table and the blend weight are learned only from
earlier seasons. Prices are the actual closing prices in the free nflverse schedule file.
"""
import json
import sys
from pathlib import Path

import numpy as np
import polars as pl

from game_model import MARGIN_FEATURES, TOTAL_FEATURES, History, Settings, fit, predict, tables
from key_numbers import center_from_price, chances, learn
from odds_math import edge, no_vig_power

MIN_EDGE = 0.02           # same rule as compare_prices.py
FIRST_FIT = 2013          # 2012 is only used to warm up the ratings
FIRST_PREDICTED = 2015
KINDS = {"spread": ("spread_line", "result"), "total": ("total_line", "total")}


def predictions(frame, last_season):
    """Predict every season from 2015 using only earlier seasons."""
    parts = []
    for season in range(FIRST_PREDICTED, last_season + 1):
        before, now = frame.filter(pl.col("season") < season), frame.filter(pl.col("season") == season)
        parts.append(now.with_columns(**{
            f"model_{k}": pl.Series(predict(fit(before, k, Settings().ridge), now)) for k in KINDS}))
    return pl.concat(parts)


def blend_weight(past, kind):
    """How much of the model's disagreement with the market came true (0 = ignore the model)."""
    line, actual = KINDS[kind]
    gap = (past[f"model_{kind}"] - past[line]).to_numpy()
    miss = (past[actual] - past[line]).to_numpy()
    weight = (gap * miss).sum() / (gap ** 2).sum()
    error = np.sqrt(((miss - weight * gap) ** 2).mean() / (gap ** 2).sum())
    return float(weight), float(error)


def key_table(frame, season, kind):
    line, actual = KINDS[kind]
    past = frame.filter((pl.col("season") < season) & (pl.col("season") >= min(2015, season - 4)))
    return learn(past[line].to_numpy().astype(float), past[actual].to_numpy().astype(float), kind)


def profit(price, result):
    return {1: (price / 100 if price > 0 else 100 / -price), 0: 0.0, -1: -1.0}[result]


def season_bets(frame, season):
    """Every possible bet of a season with the blended chance, the model-only chance and the profit."""
    past = frame.filter(pl.col("season") < season)
    weight = {k: min(1.0, max(0.0, blend_weight(past, k)[0])) for k in KINDS}
    table = {k: key_table(frame, season, k) for k in KINDS}
    bets = []
    for g in frame.filter(pl.col("season") == season).iter_rows(named=True):
        offers = [("spread", "spread", g["spread_line"], g["home_spread_odds"], g["away_spread_odds"]),
                  ("total", "total", g["total_line"], g["over_odds"], g["under_odds"]),
                  ("moneyline", "spread", 0.0, g["home_moneyline"], g["away_moneyline"])]
        for market, kind, line, first, second in offers:
            if first is None or second is None:
                continue
            center = center_from_price(line, no_vig_power([first, second])[0], kind, table[kind])
            gap = g[f"model_{kind}"] - g[KINDS[kind][0]]
            result = int(np.sign(g[KINDS[kind][1]] - line))
            for label, w in (("blend", weight[kind]), ("model only", 1.0)):
                above, _, below = chances(center + w * gap, line, kind, table[kind])
                for side, win, lose, price in ((1, above, below, first), (-1, below, above, second)):
                    bets.append({"season": season, "week": g["week"], "market": market, "method": label,
                                 "price": price, "win": win, "edge": edge(win, lose, price),
                                 "result": side * result, "profit": profit(price, side * result)})
    return bets, weight


def summary(bets):
    n = bets.height
    if n == 0:
        return "no bets"
    decided = bets.filter(pl.col("result") != 0)
    roi, error = bets["profit"].mean(), 1.96 * bets["profit"].std() / np.sqrt(n) if n > 1 else float("nan")
    needed = (decided.select(pl.when(pl.col("price") > 0).then(100 / (pl.col("price") + 100))
                             .otherwise(-pl.col("price") / (100 - pl.col("price")))).to_series().mean())
    return (f"{n} bets, won {(decided['result'] == 1).mean():.1%} (needed {needed:.1%}), "
            f"ROI {roi:+.1%}, margin of error {error:.1%}, units {bets['profit'].sum():+.1f}")


def run(frame, seasons):
    test = frame.filter(pl.col("season").is_in(seasons))
    print(f"Seasons {seasons[0]}-{seasons[-1]}, {test.height} games\n")
    print("AVERAGE MISS IN POINTS (lower is better)")
    for kind, (line, actual) in KINDS.items():
        blended = []
        for s in seasons:
            now = test.filter(pl.col("season") == s)
            w = min(1.0, max(0.0, blend_weight(frame.filter(pl.col("season") < s), kind)[0]))
            blended.append((now[line] + w * (now[f"model_{kind}"] - now[line])).to_numpy())
        y, m = test[actual].to_numpy(), test[line].to_numpy()
        gain = np.abs(y - m) - np.abs(y - np.concatenate(blended))
        print(f"  {kind}: market {np.abs(y - m).mean():.2f}, model alone {np.abs(y - test[f'model_{kind}'].to_numpy()).mean():.2f}, "
              f"blend {np.abs(y - np.concatenate(blended)).mean():.2f} "
              f"(blend better by {gain.mean():+.3f}, margin of error {1.96 * gain.std() / np.sqrt(len(gain)):.3f})")
        w, err = blend_weight(test, kind)
        print(f"     weight the model deserved in these seasons: {w:.0%}, margin of error {1.96 * err:.0%}")
    every = [season_bets(frame, s) for s in seasons]
    bets = pl.DataFrame([b for part, _ in every for b in part])
    print("\nWEIGHT GIVEN TO THE MODEL, learned from earlier seasons")
    for s, (_, w) in zip(seasons, every):
        print(f"  {s}: spread {w['spread']:.0%}, total {w['total']:.0%}")
    print("\nCHECK: betting every side of everything (should lose about the vig)")
    print("  " + summary(bets.filter(pl.col("method") == "blend")))
    for method in ("blend", "model only"):
        chosen = bets.filter((pl.col("method") == method) & (pl.col("edge") >= MIN_EDGE))
        print(f"\nBETS WITH A {MIN_EDGE:.0%}+ EDGE, {method.upper()}")
        print("  all: " + summary(chosen))
        for market in ("spread", "total", "moneyline"):
            print(f"  {market}: " + summary(chosen.filter(pl.col("market") == market)))
    return bets


def build_frame(last_season):
    data = tables()
    data["games"] = data["games"].filter(pl.col("season") <= last_season)
    frame = History(data).all_features(FIRST_FIT).filter(
        pl.col("spread_line").is_not_null() & pl.col("total_line").is_not_null())
    return predictions(frame, last_season)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if which == "dev":
        run(build_frame(2021), list(range(2017, 2022)))  # later seasons are never loaded
    else:
        frame = build_frame(2100)
        run(frame, list(range(2022, int(frame["season"].max()) + 1)))
