# Progress

_Last updated: 2026-12-30 (UTC)_

## Where we are
**Step 2 (game model) is built and shown to the owner. WAIT for their OK before starting step 3.** The owner approved step 1 on 2026-12-30.

- [x] 0.1 Instructions saved as CLAUDE.md, progress file created, pushed to main
- [x] 0.2 Environment allows api.the-odds-api.com and api.weather.gov
- [x] 0.3 Owner has a free key from the-odds-api.com
- [x] 0.4 Key saved in the Default environment. Changed from the original plan: it is a network secret (sent as the x-api-key header), not an ODDS_API_KEY variable, because the owner could not find the settings menu on the phone. Claude's code never sees the key.
- [x] 0.5 New session not needed: the key worked right away
- [x] 0.6 `python check_setup.py` on 2026-12-30: NFL stats PASS, odds key PASS (500 credits left, 0 used), weather PASS, GitHub push PASS
- [ ] Repository made private: owner said on 2026-12-30 they will do it later. Remind them before logging any picks.

## Owner's choices
- List A: no favorites heavier than -250.

## Step 1: what was built
- `pull_odds.py` saves every pull in `data/odds/game_lines` (6 credits). It refuses a second pull within 12 hours unless given `--force`.
- `key_numbers.py` learns how often games land on each margin and total. Learned on 2015-2021 and tested on 2022+, it beat a plain bell curve for spreads and totals. The saved table uses 2015-2026.
- `compare_prices.py` builds the fair price and flags bets. The rules sit at the top of the file and were set before seeing results.
- First run (pulled 2026-12-30 01:28 UTC): 96 FanDuel bets, average edge -4.7%, 1 flagged: Colts moneyline +215 against a fair price of +207. This was a demonstration, not a logged pick.
- NOT proven: free past prices by book do not exist, so the sharp-book weights cannot be backtested. The real test is whether flagged bets beat the closing line over time.
- Vig removal: the two methods tied on 5,519 past games. The choice matters most for underdogs. The Colts edge against Pinnacle is 2.2% with the method used and 4.8% with the other.

## Step 2: what was built
- `nfl_data.py` downloads and condenses data into `cache/` (not saved to GitHub, takes about 20 seconds to rebuild).
- `game_model.py` is the model, `backtest.py` the test, `RULES.md` the locked rules and results.
- `predict_week.py` predicts this week with live weather, and lists starting QBs and injury reports that are not confirmed.
- `compare_prices.py` now nudges the fair price by the model's earned weight (spreads 0%, totals 14% on 2026-12-30). A bet must still beat Pinnacle's price alone.
- Verdict: the model alone loses (ROI -7.6%, margin of error 3.7%, 2022 on). Do not retune it on 2022+ seasons. Step 1 is where any edge will come from.
- On 2026-12-30 the week 17 injury report was not in the data yet, and the starting QBs of NO, NE, PIT, ARI and PHI were not confirmed.
- The nflverse schedule file lacks weather for many 2022+ games, so gaps are filled from the play-by-play notes.

## Credit budget (500 a month)
- Game lines: 3 markets x 2 regions (us + eu) = 6 credits a pull. Every day for 30 days = 180.
- Props: 5 markets x 1 region = 5 credits a game. 16 games = 80 a week, about 340 a month.
- Together about 520, slightly over. Plan: skip game-line pulls on one or two quiet days a week, or skip props for some games.

**Repository privacy:** owner decided on 2026-12-30 to make it private. Claude's session is blocked from changing this, so the owner has to do it in GitHub settings. Still public at last check. Confirm it is private before saving any prices or picks.

**Sharing:** owner wants to share the results with a couple of people. The odds key must never be shared.

## Next steps after setup
- [x] Step 1: price comparison (owner approved 2026-12-30)
- [x] Step 2: game model built and tested 2026-12-30 (owner's OK still needed)
- [ ] Step 3: player props
- [ ] Weekly report and tracking

## Start of every session
1. `pip install -r requirements.txt`
2. `python check_setup.py` (uses 0 odds credits)

## Facts checked so far
- Pinnacle is in the Odds API's EU region, with Betfair and Matchbook (exchanges). LowVig and BetOnline are in the US region.
- The odds site's terms, read only as a web search summary, bar reselling or redistributing the data as a data product. Another reason to make the repository private.
- nflreadpy loads schedules, player stats, play-by-play, injuries and depth charts. Data ran through week 16 of 2026 on 2026-12-30.
- Market spread average miss, 2018 through week 16 of 2026: 9.77 points over 2,467 games. Matches the benchmark in CLAUDE.md.
- The schedule file has past spreads, totals, moneylines and the actual spread and total prices for the 2015-2026 seasons checked, apart from one 2017 game with missing prices.
- The injury file has no "last updated" time, so how fresh it is must be checked another way before trusting it.
