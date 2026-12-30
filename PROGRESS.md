# Progress

_Last updated: 2026-12-30 (UTC)_

## Where we are
**Step 0 (setup): all four checks pass. Waiting on the owner to make the repository private, then build step 1.**

- [x] 0.1 Instructions saved as CLAUDE.md, progress file created, pushed to main
- [x] 0.2 Environment allows api.the-odds-api.com and api.weather.gov
- [x] 0.3 Owner has a free key from the-odds-api.com
- [x] 0.4 Key saved in the Default environment. Changed from the original plan: it is a network secret (sent as the x-api-key header), not an ODDS_API_KEY variable, because the owner could not find the settings menu on the phone. Claude's code never sees the key.
- [x] 0.5 New session not needed: the key worked right away
- [x] 0.6 `python check_setup.py` on 2026-12-30: NFL stats PASS, odds key PASS (500 credits left, 0 used), weather PASS, GitHub push PASS
- [ ] Repository made private by the owner
- [ ] Build step 1

## Credit budget (500 a month)
- Game lines: 3 markets x 2 regions (us + eu) = 6 credits a pull. Every day for 30 days = 180.
- Props: 5 markets x 1 region = 5 credits a game. 16 games = 80 a week, about 340 a month.
- Together about 520, slightly over. Plan: skip game-line pulls on one or two quiet days a week, or skip props for some games.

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
