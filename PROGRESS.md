# Progress

_Last updated: 2026-12-31 (UTC)_

## Where we are
**Everything is built. The owner approved steps 1, 2 and 3 on 2026-12-30. First pick logged 2026-12-31. Next: the rest of week 17 (planned for Saturday, January 2, 2027).**

- [x] 0.1 Instructions saved as CLAUDE.md, progress file created, pushed to main
- [x] 0.2 Environment allows api.the-odds-api.com and api.weather.gov
- [x] 0.3 Owner has a free key from the-odds-api.com
- [x] 0.4 Key saved in the Default environment. Changed from the original plan: it is a network secret (sent as the x-api-key header), not an ODDS_API_KEY variable, because the owner could not find the settings menu on the phone. Claude's code never sees the key.
- [x] 0.5 New session not needed: the key worked right away
- [x] 0.6 `python check_setup.py` on 2026-12-30: NFL stats PASS, odds key PASS (500 credits left, 0 used), weather PASS, GitHub push PASS
- [x] Repository stays public: owner said on 2026-12-31 that is fine. Push prices and picks to main without asking again.

## 2026-12-31: ran tonight's game only (Ravens at Bengals)
- Pulled 12:30 PM ET, 8 credits, 471 left. Naming books made game lines cost 3 credits, as hoped.
- 101 FanDuel bets checked. List B: Joe Burrow anytime touchdown +490, edge +3.1%. List A, after the rule change: Flowers under 6.5 catches, Sample under 1.5, Meyers over 0.5, Andrews under 3.5. Later the same day alternates added Ravens +15.5 and Under 57.5. All seven logged as paper picks.
- Added `run_week.py --only Ravens` to report on one game.
- **The Burrow edge is weak.** Pinnacle posted both yes and no on touchdowns this time, and the rules ignore it. Our usual vig removal on Pinnacle says the bet is bad (-12%). Ask the owner whether to add Pinnacle to the touchdown rule for future picks. Do not change the logged pick.
- To do: closing price (`python pull_props.py --closing`, about 1 credit, only works after 5:15 PM ET and before 8:15 PM ET), then `python track.py grade` once stats post.
- The model has Derrick Henry at 78 rushing yards and the books imply 47. He had 26, 40 and 24 in his last three games, so the model looks slow to react. It has 0% weight.

## 2026-12-31 (earlier): "run this week" was asked in a regular Claude chat, not a Code session
- No prices pulled, 0 credits used, no picks made or logged. That chat cannot reach api.the-odds-api.com or api.weather.gov, and the odds key only exists in the Code environment. NFL stats and GitHub push worked.
- **Run it from the Code tab with this repository.** Tonight's game only (Ravens at Bengals, 8:15 PM ET): `python pull_props.py --go Ravens`, then `python run_week.py --pull` (8 credits). `run_week.py --props` pulls every game. All other games: Saturday, first kickoff 4:30 PM ET.
- Starting QBs checked in the news on 2026-12-31:
  - PIT Drew Allar, ARI Carson Beck, PHI Tanner McKee, NYG Jameis Winston, NO Spencer Rattler: named or confirmed by the team.
  - NE Tommy DeVito expected, but limited Wednesday (chest). NYJ Geno Smith (knee) or Cade Klubnik: not settled. Check both again.
- **Problem:** the schedule file still had the wrong QB for PIT (Howard), ARI (Slovis), PHI (Milton) and NYG (McCarthy, broken thumb), and the model uses that file. `predict_week.py` flagged the first three but NOT the Giants. Until the file updates, the model's totals for those four games are wrong (totals carry 14% weight, spreads 0%). Check this before trusting any total in those games.
- Panthers are flagged as a team that may rest starters. The news says the coach is not planning to.

## Owner's choices
- List A: no favorites heavier than -250.
- 2026-12-31: wants bets picked by their chance of hitting, from history, weather, stats and so on, not mainly by price. List A was rebuilt for this (see RULES.md). Lead with List A in the report. List B stays as the value list.
- 2026-12-31: asked for a private, shareable web page with "Hot" single bets and "Hot" parlays. Built with `make_page.py` and published as a claude.ai artifact titled "Hot NFL bets". Only the owner can share it, from its Share menu. Its link is left out of this public repository: find it with list_artifacts.
- 2026-12-31: wants spreads, totals and moneylines covered, not only props, and an organized page. The page now has tabs (Bets, Parlays, Game lines, News, Record), and Game lines shows every one checked with the reason it passed or failed.
- 2026-12-31: asked for more thought on parlays. `links.py` now measures how legs in the same game affect each other, and the picker uses it. Relearn it once a season (about 20 seconds).
- 2026-12-31: approved alternate spreads and totals. Built in `alternates.py` (2 credits a game). First pull: Ravens at Bengals, 1:55 PM ET, 469 credits left.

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

## Step 3: what was built
- `pull_props.py` shows the cost first and spends only with `--go`. 5 credits a game. It keeps 60 credits in reserve.
- `player_model.py` projects usage, then production. `backtest_props.py` tests it.
- `compare_props.py` compares FanDuel with the other books. The player model has 0% weight in the price; it only says whether it agrees.
- Test, 2022 on: beats a last-5-game average in all four stats, chances mostly within 2 points. This does NOT show it beats the books: past prop prices are not free.
- `replay_props.py` replays past weeks exactly as they would run live. It exists because the first live version listed too many players per team and projected about 19% too low. After the fix, weeks 5-16 of 2026: receiving yards projected 31.2, actual 31.2. Rushing barely beats a last-5 average live (21.04 against 21.33).
- In the first two games the books were still about 15% higher than the model on receiving yards. Watch this as more games are pulled.
- Saved so far for week 17: Ravens-Bengals and Texans-Packers. The other 14 games are not pulled yet.
- On 2026-12-30 an early version overwrote the first Ravens-Bengals pull (5 credits lost). Fixed in `saving.py`, with a test.

## Credit budget (500 a month)
- Naming 10 books costs the same as one region, so game lines cost 3 credits a pull. Confirmed 2026-12-31.
- Game lines daily: about 90 a month. Props weekly: 5 credits a game, about 340 a month. Together about 430. Alternates add 2 a game, about 140 a month, which is over 500 in a full month. It fits for the rest of this season (469 left on 2026-12-31, and about 320 needed through the Super Bowl for one pull of everything a week). For next season, pull alternates for fewer games.
- Unknown: which day the 500 credits reset.

**Repository privacy:** settled 2026-12-31. The owner is fine with the repository being public, including prices and picks.

**Sharing:** owner wants to share the results with a couple of people. The odds key must never be shared.

## Next steps after setup
- [x] Step 1: price comparison (owner approved 2026-12-30)
- [x] Step 2: game model built and tested 2026-12-30 (owner approved 2026-12-30)
- [x] Step 3: player props built and tested (owner approved 2026-12-30)
- [x] Weekly report, pick log, grading and closing-line tracking built 2026-12-30.
- [ ] Pull the other week 17 props after the final injury reports (14 games, about 70 credits, already approved as part of the 80)

## When the owner says "run this week"
1. `pip install -r requirements.txt`, then `python check_setup.py`
2. `python track.py grade` to grade last week's picks
3. Tell the owner the expected cost, then `python run_week.py --pull --props --alternates` (3 credits plus 7 a game). Leave out `--props` or `--alternates` if already pulled that day.
4. Search the news for every pick: injuries, starting QB, players being rested. Also settle any QB listed as not confirmed. Tell the owner what could not be confirmed.
5. Give the picks in chat, phone friendly, with every field CLAUDE.md asks for
6. `python track.py log` (use `--skip 2,3` to leave out picks the news ruled out, and tell the owner), then `python parlays.py log`
7. Rewrite `page/notes.json` by hand (headline, news, risks), run `python make_page.py`, and republish page/index.html to the same "Hot NFL bets" artifact. Also republish after grading, so the record updates.
8. Commit and push to main, update this file
- Before a game with a logged prop: `python pull_props.py --closing` saves closing prices (about 1 credit a pick). It only works if a session is running then. A scheduled task could do it, but offer that to the owner first.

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
