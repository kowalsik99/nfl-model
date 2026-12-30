"""The basic odds arithmetic. Everything here is covered by the tests folder."""
import math


def to_decimal(american):
    """American odds to decimal odds (total returned per 1 unit bet)."""
    if abs(american) < 100:
        raise ValueError(f"{american} is not a valid American price")
    return 1 + (american / 100 if american > 0 else 100 / -american)


def to_american(decimal):
    if decimal <= 1:
        raise ValueError("decimal odds must be above 1")
    return round((decimal - 1) * 100) if decimal >= 2 else round(-100 / (decimal - 1))


def implied(american):
    """Win chance the price needs to break even, vig included."""
    return 1 / to_decimal(american)


def hold(prices):
    """The book's built-in cut (0.045 = 4.5%)."""
    return sum(implied(p) for p in prices) - 1


def no_vig_even(prices):
    """Remove the vig by scaling every side equally."""
    raw = [implied(p) for p in prices]
    return [r / sum(raw) for r in raw]


def no_vig_power(prices):
    """Remove the vig by taking more off longshots, where books charge more."""
    raw = [implied(p) for p in prices]
    low, high = 0.5, 3.0
    for _ in range(60):
        k = (low + high) / 2
        if sum(r ** k for r in raw) > 1:
            low = k
        else:
            high = k
    fair = [r ** k for r in raw]
    return [f / sum(fair) for f in fair]


def edge(win, lose, american):
    """Expected profit per 1 unit bet. A push returns the stake, so it counts as zero."""
    return win * (to_decimal(american) - 1) - lose


def price_for_edge(win, lose, wanted=0.0):
    """The American price that gives exactly this edge. wanted=0 is the fair price."""
    return to_american(1 + (lose + wanted) / win)


def worst_price(win, lose, min_edge):
    """The worst whole-number price that still leaves at least min_edge. Rounds in my favor."""
    decimal = 1 + (lose + min_edge) / win
    exact = (decimal - 1) * 100 if decimal >= 2 else -100 / (decimal - 1)
    return math.ceil(exact - 1e-9)
