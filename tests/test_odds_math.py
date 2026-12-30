import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from odds_math import (edge, hold, implied, no_vig_even, no_vig_power, price_for_edge,
                       to_american, to_decimal, worst_price)


def test_conversions():
    assert to_decimal(150) == pytest.approx(2.5)
    assert to_decimal(-200) == pytest.approx(1.5)
    assert implied(-110) == pytest.approx(0.5238, abs=1e-4)  # the 52.4% break-even
    for price in (-560, -110, -101, 100, 105, 420):
        assert to_american(to_decimal(price)) == price
    with pytest.raises(ValueError):
        to_decimal(50)


@pytest.mark.parametrize("method", [no_vig_even, no_vig_power])
def test_no_vig(method):
    assert method([-110, -110]) == pytest.approx([0.5, 0.5])
    fair = method([-560, 420])
    assert sum(fair) == pytest.approx(1)
    assert fair[0] < implied(-560) and fair[1] < implied(420)
    assert method([-150, 150]) == pytest.approx([0.6, 0.4])  # no vig in, nothing removed


def test_power_takes_more_from_the_longshot():
    assert no_vig_power([-560, 420])[1] < no_vig_even([-560, 420])[1]


def test_edge():
    assert hold([-110, -110]) == pytest.approx(0.0476, abs=1e-4)
    assert edge(0.5, 0.5, 100) == pytest.approx(0)
    assert edge(0.5, 0.5, -110) == pytest.approx(-0.04545, abs=1e-4)
    # a push gives the stake back: 48% win, 10% push, 42% lose at -110
    assert edge(0.48, 0.42, -110) == pytest.approx(0.48 * 100 / 110 - 0.42)


def test_fair_and_worst_price():
    assert price_for_edge(0.5, 0.5) == 100
    assert price_for_edge(0.6, 0.4) == -150
    for win, lose in [(0.55, 0.45), (0.48, 0.42), (0.2, 0.8), (0.81, 0.19), (0.5, 0.5)]:
        worst = worst_price(win, lose, 0.01)
        assert edge(win, lose, worst) >= 0.01 - 1e-9
        step_worse = worst - 1 if worst != 100 else -101
        assert edge(win, lose, step_worse) < 0.01
