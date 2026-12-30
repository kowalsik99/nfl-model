# Progress

_Last updated: 2026-12-30 (UTC)_

## Where we are
**Step 0 (setup) is in progress.**

- [x] 0.1 Instructions saved as CLAUDE.md, progress file created, pushed to main
- [x] 0.2 Environment allows api.the-odds-api.com and api.weather.gov (approved and tested)
- [x] 0.3 Owner has a free key from the-odds-api.com (owner confirmed 2026-12-30)
- [ ] 0.4 Owner adds it to the environment settings as ODDS_API_KEY (instructions given; `python check_setup.py` shows whether it worked)
- [ ] 0.5 Owner starts a new session so the key loads
- [ ] 0.6 `python check_setup.py` passes on all four checks
- [ ] Short plan and questions to the owner, then build step 1

Check results on 2026-12-30: NFL stats PASS, weather PASS, GitHub push PASS, odds key waiting on 0.3-0.5.

**Repository privacy:** owner decided on 2026-12-30 to make it private. Claude's session is blocked from changing this, so the owner has to do it in GitHub settings. Still public at last check. Confirm it is private before saving any prices or picks.

**Sharing:** owner wants to share the results with a couple of people. The odds key must never be shared.

## Next steps after setup
- [ ] Step 1: price comparison
- [ ] Step 2: game model
- [ ] Step 3: player props
- [ ] Weekly report and tracking

## Start of every session
1. `pip install -r requirements.txt`
2. `python check_setup.py` (uses 0 odds credits)

## Facts checked so far
- nflreadpy loads schedules, player stats, play-by-play, injuries and depth charts. Data ran through week 16 of 2026 on 2026-12-30.
- Market spread average miss, 2018 through week 16 of 2026: 9.77 points over 2,467 games. Matches the benchmark in CLAUDE.md.
- The schedule file has past spreads, totals, moneylines and the actual spread and total prices for the 2015-2026 seasons checked, apart from one 2017 game with missing prices.
- The injury file has no "last updated" time, so how fresh it is must be checked another way before trusting it.
- The Odds API key goes in the web address, so error messages can contain it. Never print the raw error or address.
