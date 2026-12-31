import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from make_page import build
from test_parlays import leg

NOTES = {"headline": "Test <week>", "news": ["a & b"]}


def full(bet, **more):
    return leg(bet, **more) | {"line": 4.5, "side": 1, "season": [[1, 3], [2, 6]], "record": [1, 2], "fair_price": -140, "worst_price": -155,
                               "why": "w", "risk": "r", "price_time": "2026-12-20T11:00:00+00:00"}


def test_page_with_and_without_picks():
    text = build([full("<b>x</b> under 4.5 receptions"), full("y", game="g2")], NOTES, [], [])
    assert "<b>x</b>" not in text and "Test &lt;week&gt;" in text and "a &amp; b" in text
    assert "1 of 2" in text and "Two-leg" in text and "under 4.5 catches" in text
    empty = build([], NOTES, [], [])
    assert empty.count("None this week") == 3 and "id=\"age\"" not in empty
