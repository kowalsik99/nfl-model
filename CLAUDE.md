<!-- Note for Claude: read PROGRESS.md first. It says which steps below are already done. The odds key is NOT in an ODDS_API_KEY variable: it is a network secret added automatically to requests to api.the-odds-api.com, so send requests without a key. Everything under this line is the owner's instructions, saved word for word. -->

Build me a personal NFL betting model in Python that I can rerun every week. I'm on my phone in a Claude Code cloud session and I'm not a programmer. Do the work yourself where you can. When you need me, give me one step at a time in plain English and wait for me to finish. I know the risks of betting, so skip the warnings, but be blunt about whether the model works.

STEP 0: SETUP (do this first)
1. Save these full instructions as CLAUDE.md in this repository, plus a PROGRESS.md that tracks what's done and what's next. Commit and push to main, and confirm it worked.
2. Propose an update to this cloud environment so it can reach api.the-odds-api.com and api.weather.gov. Keep network access Limited with package managers allowed. I'll accept the card.
3. Walk me through getting a free key at the-odds-api.com.
4. Walk me through adding it to the environment settings as ODDS_API_KEY. I should never paste the key in chat. Never print it or commit it.
5. Tell me when to start a new session so the key loads. There I'll say "Read CLAUDE.md and PROGRESS.md and continue."
6. Test everything: NFL stats load, the odds key works, weather works, and pushing to GitHub works. Show me a simple pass/fail list and fix failures before moving on.

SAVING WORK
Files here can disappear between sessions. After every step and every odds pull, commit and push to main, including saved prices and the pick log. Update PROGRESS.md each time.

GOAL
Find bets where FanDuel's price is better for me than it should be. Don't try to out-predict the market on every game. "No good bets this week" is a valid answer.

BUDGET: $0
Use only free data. Ask before anything that costs money.

DATA
- nflreadpy (not nfl_data_py, which is deprecated) for stats, injuries, schedules, and past market spreads, totals and moneylines.
- The Odds API free plan for live odds from FanDuel and other books: 500 credits a month. Cost = markets x regions. Player props are pulled one game at a time.
- Save every odds response, show credits left after each pull, and estimate the cost before any props pull. Aim for one game-lines pull a day and one props pull a week.
- Confirm injuries, starting QBs and weather are current. If something isn't, tell me instead of guessing.
- Timestamp every price. Never show an old price as current.
- Do not log into or scrape my FanDuel account. If a market is missing, I'll send a screenshot.

BUILD IN THIS ORDER. Stop after each step, show me it working, and wait for my OK.
1. Price comparison: remove the vig from each book, build a fair price weighted toward the sharpest books available (check whether Pinnacle is in the EU region), and flag where FanDuel is off. When books have different spreads or totals, account for key numbers like 3 and 7.
2. Game model: spreads, totals and moneylines using opponent-adjusted EPA, QB changes, injuries, rest and weather. Blend it with the market price and let past results decide how much weight the model gets.
3. Player props: passing, rushing and receiving yards, receptions and anytime TD. Project usage first, then production. Save prop prices every week, since past ones aren't free.

TESTING
- Train on past seasons and test on later ones. Use only information available before kickoff.
- Benchmark: from 2018 through Week 16 of 2026, the market spread missed the final margin by about 9.8 points on average, and a simple EPA model missed by 10.1. If you beat the market by a lot, assume a bug or leaked data and check for it first.
- Set the betting rules before looking at the final test seasons.
- Report win rate, ROI, number of bets and margin of error. Break-even at -110 is 52.4%. Use real past prices where available, and say when you're assuming -110. If the edge could be luck, say so.

WEEKLY REPORT
When I say "run this week," update the data, pull odds, and give me the picks in chat in a format that's easy to read on a phone. Save a copy in the repository.
- List A: most likely to hit
- List B: best value
For each bet show: FanDuel price, fair price, win probability, edge, the worst price I should still take, a one-line reason, what could make it wrong, and when the price was pulled. Flag teams that may rest starters. Don't pad the lists.

TRACKING
Log every pick before kickoff. Afterward, record the result and whether we beat the closing line. Count every pick as 1 unit. Paper-track first, and tell me when there's enough data to trust it. I'll check the final price in the app and place all bets myself.

CODE
Keep it simple, test the odds math, and write a short README.

Start with Step 0 now. After setup passes, give me a short plan and any questions, then build step 1.
