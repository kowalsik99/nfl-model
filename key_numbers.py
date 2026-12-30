"""How often NFL games land on each exact margin and total.

A bell curve alone says -2.5 and -3.5 are nearly the same bet. They are not: far more games
end on exactly 3 than the curve expects. So we take a bell curve centred on the market's
number and multiply each result by a "key number" factor learned from past games.

Run:  python key_numbers.py    (relearns the factors and shows the test on newer seasons)
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

FILE = Path(__file__).parent / "data" / "key_numbers.json"
MARGINS = np.arange(-70, 71)   # home score minus away score
TOTALS = np.arange(0, 121)
FIRST_SEASON = 2015            # extra points moved back in 2015, which changed the common margins
PRIOR = {"spread": 8.0, "total": 25.0}  # pulls thin data toward "no effect"


def bell(results, center, width):
    z = np.exp(-0.5 * ((results - center) / width) ** 2)
    return z / z.sum()


def learn(centers, outcomes, kind):
    """Learn the curve width and the factor for each result."""
    grid = MARGINS if kind == "spread" else TOTALS
    group = np.abs(grid) if kind == "spread" else grid  # a 3-point win counts the same for either team
    width = float(np.sqrt(np.mean((outcomes - centers) ** 2)))
    seen = np.bincount((np.abs(outcomes) if kind == "spread" else outcomes).astype(int), minlength=group.max() + 1)
    factor = np.ones(group.max() + 1)
    for _ in range(30):
        curves = np.exp(-0.5 * ((grid[None, :] - centers[:, None]) / width) ** 2) * factor[group]
        curves /= curves.sum(axis=1, keepdims=True)
        expected = np.bincount(group, weights=curves.sum(axis=0), minlength=len(factor))
        without_factor = expected / factor  # what the bell curve alone would expect
        factor = (seen + PRIOR[kind]) / (without_factor + PRIOR[kind])
    return {"width": width, "factor": [round(float(f), 4) for f in factor]}


def distribution(center, kind, table):
    grid = MARGINS if kind == "spread" else TOTALS
    group = np.abs(grid) if kind == "spread" else grid
    p = bell(grid, center, table["width"]) * np.array(table["factor"])[group]
    return p / p.sum()


@lru_cache(maxsize=1)
def tables():
    return json.loads(FILE.read_text())


def chances(center, line, kind, table=None):
    """Chance the result lands above, exactly on, and below a line."""
    grid = MARGINS if kind == "spread" else TOTALS
    p = distribution(center, kind, table or tables()[kind])
    return float(p[grid > line].sum()), float(p[grid == line].sum()), float(p[grid < line].sum())


def center_from_price(line, fair_over, kind, table=None):
    """Find the centre that makes 'above this line' (ignoring pushes) match a no-vig chance."""
    low, high = line - 40.0, line + 40.0
    for _ in range(45):
        mid = (low + high) / 2
        above, _push, below = chances(mid, line, kind, table)
        if above / (above + below) < fair_over:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def past_games():
    import nflreadpy as nfl
    import polars as pl

    games = nfl.load_schedules(True).filter(
        (pl.col("season") >= FIRST_SEASON) & pl.col("result").is_not_null()
        & pl.col("spread_line").is_not_null() & pl.col("total_line").is_not_null()
    )
    return {c: games[c].to_numpy().astype(float) for c in ["season", "result", "spread_line", "total", "total_line"]}


def test_on_newer_seasons(games, split=2022):
    """Learn on seasons before `split`, then score on later ones. Higher score = better."""
    old, new = games["season"] < split, games["season"] >= split
    print(f"Learned on {FIRST_SEASON}-{split - 1} ({old.sum()} games), tested on {split}+ ({new.sum()} games)")
    for kind, line, outcome in [("spread", "spread_line", "result"), ("total", "total_line", "total")]:
        table = learn(games[line][old], games[outcome][old], kind)
        plain = {"width": table["width"], "factor": [1.0] * len(table["factor"])}
        offset = 70 if kind == "spread" else 0
        gains = []
        for c, r in zip(games[line][new], games[outcome][new]):
            i = int(r) + offset
            gains.append(np.log(distribution(c, kind, table)[i]) - np.log(distribution(c, kind, plain)[i]))
        gains = np.array(gains)
        print(f"  {kind}: improvement over a plain curve {gains.mean():+.4f} per game "
              f"(margin of error {1.96 * gains.std() / np.sqrt(len(gains)):.4f})")
        if kind == "spread":
            for number in (3, 7, 10):
                close = new & (np.abs(np.abs(games[line]) - number) <= 0.5)
                want = games[line][close]
                hit = np.mean(games[outcome][close] == np.sign(want) * number)
                say = np.mean([distribution(c, kind, table)[int(np.sign(c) * number) + 70] for c in want])
                flat = np.mean([distribution(c, kind, plain)[int(np.sign(c) * number) + 70] for c in want])
                print(f"    favorite of about {number}: wins by exactly {number} in {hit:.1%} of {close.sum()} games; "
                      f"table says {say:.1%}, plain curve says {flat:.1%}")


if __name__ == "__main__":
    games = past_games()
    test_on_newer_seasons(games)
    result = {
        "learned_from": f"{FIRST_SEASON} to {int(games['season'].max())}, {len(games['season'])} games",
        "spread": learn(games["spread_line"], games["result"], "spread"),
        "total": learn(games["total_line"], games["total"], "total"),
    }
    FILE.write_text(json.dumps(result, indent=1))
    f = result["spread"]["factor"]
    print("Saved.", result["learned_from"])
    print("Margin factors (1.0 = as a plain curve expects):", {m: round(f[m], 2) for m in range(0, 18)})
    t = result["total"]["factor"]
    print("Biggest total factors:", {i: round(t[i], 2) for i in sorted(range(len(t)), key=lambda i: -t[i])[:8]})
