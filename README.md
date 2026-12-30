# nfl-model

A personal NFL betting model. It looks for bets where FanDuel's price is better than it should be.

## Setup
`pip install -r requirements.txt`, then `python check_setup.py`.
The odds key is saved as a network secret for api.the-odds-api.com (header `x-api-key`) in the Claude cloud environment, so it is never in this code.

## Use
1. `python pull_odds.py`: pull and save live lines (6 credits)
2. `python compare_prices.py`: compare FanDuel with the sharp books (free)

`python key_numbers.py` relearns the key-number table. `python -m pytest` runs the tests.

## Files
- `CLAUDE.md`: the full instructions
- `PROGRESS.md`: what is done and what is next
- `odds_math.py`: odds arithmetic
- `data/odds`: every saved odds pull
- `reports`: saved reports
