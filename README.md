# nfl-model

A personal NFL betting model. It looks for bets where FanDuel's price is better than it should be.

- `CLAUDE.md`: the full instructions
- `PROGRESS.md`: what is done and what is next
- `check_setup.py`: pass/fail check of the data sources

Setup: `pip install -r requirements.txt`, then `python check_setup.py`. The odds key is saved as a network secret for api.the-odds-api.com (header `x-api-key`) in the Claude cloud environment, so it is never in this code.
