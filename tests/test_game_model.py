import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from backtest import blend_weight, profit
from game_model import MARGIN_FEATURES, TOTAL_FEATURES, History, design, tables


@pytest.fixture(scope="module")
def data():
    return tables()


@pytest.mark.parametrize("season,week", [(2019, 1), (2021, 10), (2024, 19)])
def test_no_future_information(data, season, week):
    """Deleting this week's results and everything later must not change this week's inputs."""
    games = data["games"].filter((pl.col("season") == season) & (pl.col("week") == week))
    before = (pl.col("season") * 100 + pl.col("week")) < season * 100 + week
    cut = {name: data[name].filter(before) for name in ("games", "team_games", "qb_games", "snaps")}
    cut["injuries"] = data["injuries"].filter((pl.col("season") * 100 + pl.col("week")) <= season * 100 + week)
    hidden = games.with_columns(result=pl.lit(None), total=pl.lit(None), home_score=pl.lit(None), away_score=pl.lit(None))
    full, limited = History(data).features(games), History(cut).features(hidden)
    for kind in ("spread", "total"):
        np.testing.assert_allclose(design(full, kind), design(limited, kind), atol=1e-9)


def test_inputs_do_not_use_market_or_result():
    assert not {"spread_line", "total_line", "result", "total", "home_score"} & set(MARGIN_FEATURES + TOTAL_FEATURES)


def test_blend_weight_finds_the_right_answer():
    rng = np.random.default_rng(1)
    line, gap = rng.normal(0, 6, 20000), rng.normal(0, 3, 20000)
    frame = pl.DataFrame({"spread_line": line, "model_spread": line + gap,
                          "result": line + 0.3 * gap + rng.normal(0, 12, 20000)})
    weight, error = blend_weight(frame, "spread")
    assert abs(weight - 0.3) < 3 * error


def test_profit():
    assert profit(-110, 1) == pytest.approx(0.909, abs=1e-3)
    assert profit(150, 1) == 1.5 and profit(-110, -1) == -1 and profit(-110, 0) == 0
