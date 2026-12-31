# nfl-model

A personal NFL betting model. It looks for bets where FanDuel's price is better than it should be.

## Setup
`pip install -r requirements.txt`, then `python check_setup.py`.
The odds key is saved as a network secret for api.the-odds-api.com (header `x-api-key`) in the Claude cloud environment, so it is never in this code.

## Every week
1. `python run_week.py --pull --props`: pull prices and make List A and List B (3 credits plus 5 a game). Add `--alternates` for alternate spreads and totals (2 more a game) and `--only Ravens` for one game
2. `python track.py log`: log the picks before kickoff
3. `python parlays.py log`: build and log the hot parlays
4. `python make_page.py`: build the web page
5. `python track.py grade`: afterward, fill in results and closing prices and show the record

## The parts
1. `python pull_odds.py`: pull and save live lines (3 credits)
2. `python compare_prices.py`: compare FanDuel with the sharp books and the game model (free)
3. `python pull_props.py`: show the cost of a prop pull. Add `--go` to spend the credits (5 a game)
4. `python compare_props.py`: compare FanDuel's props with the other books (free)

`python predict_week.py` shows the model's numbers for this week. `python backtest.py final` reruns the test on past seasons. `python backtest_props.py final` does the same for player projections, and `python replay_props.py` checks that the live version matches.

`python links.py` relearns how bets in the same game help or hurt each other, for parlays.

`python backtest_alternates.py` checks the chances on alternate spreads and totals.

`python backtest_history.py` checks whether a player's season record adds anything to the model.

`python key_numbers.py` relearns the key-number table. `python -m pytest` runs the tests.

## Files
- `CLAUDE.md`: the full instructions
- `PROGRESS.md`: what is done and what is next
- `RULES.md`: the betting rules set before testing, and the test results
- `odds_math.py`: odds arithmetic
- `data/odds`: every saved odds pull
- `data/picks.csv`: the pick log
- `reports`: saved reports
