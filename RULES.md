# Game model rules

Written 2026-12-30, before looking at any result from 2022 or later.

## Seasons
- 2012: warms up the ratings
- 2013-2021: used to build and tune the model
- 2022 through week 16 of 2026: the final test, looked at only after this file was saved

## The model (locked)
- Settings are the defaults in `game_model.py`, chosen on 2016-2021.
- Every season is predicted by a model that learned only from earlier seasons.

## Blending with the market
- Final number = market number + weight x (model number - market number).
- The weight comes from how much the model's past disagreements came true, using all earlier predicted seasons (2015 on). It is kept between 0% and 100%. Spread and moneyline share one weight; totals have their own.

## Betting rule
- Bet when the blended chance gives an edge of 2% or more at the real closing price.
- 1 unit per bet: spreads, totals and moneylines.

## How it will be judged
- "It helps predict" only if the blend's average miss beats the market's by more than the margin of error.
- "It makes money" only if ROI is above zero by more than the margin of error.
- Otherwise the honest answer is: no proof the model adds anything.
- If it beats the market by a lot, look for a bug first.

## Known weak spots, decided in advance
- Prices are the closing prices in the free nflverse file, not FanDuel's. Their vig is lower than FanDuel's, so results here are kinder than real life.
- Past weather is what actually happened, not the forecast. Live runs only have the forecast.
- Past games use the quarterback who actually started. Live runs use the expected starter.
- Players on injured reserve do not appear on the weekly injury report, so some absences are missed.
- Changes made after the final test must be labelled as such. After that, only new games are a clean test.

# Result of the final test (run once, 2026-12-30)

1,379 games, 2022 through week 16 of 2026. Full output: `reports/backtest_final_2026-12-30.txt`

| | Market | Model alone | Blend |
|---|---|---|---|
| Average miss, spread | 9.48 | 9.86 | 9.49 |
| Average miss, total | 10.23 | 10.42 | 10.22 |

- Betting the model alone: 2,747 bets, ROI -7.6%, margin of error 3.7%. That is a real loss, not bad luck, and no better than betting everything (-4.5%).
- Betting the blend: only 5 bets in five seasons, 4 won. Far too few to mean anything.
- **Verdict: no proof the model adds anything on spreads or moneylines.** On totals there is a faint hint (deserved weight 25%, margin of error 25%), which could easily be luck.
- Weights going into week 17 of 2026: spreads and moneylines 0%, totals 14%.
- 2018 through week 16 of 2026: model misses the margin by 10.07, market by 9.77.

The 2022+ seasons are now used up as a clean test. Any later change can only be judged on new games.

# Player prop rules

Written 2026-12-30, before looking at any player projection result from 2022 or later, and before comparing any prop price with a fair price.

## Testing the projections
- Built on 2013-2021. Final test: 2022 through week 16 of 2026, each season predicted only from earlier ones.
- "Useful" means a smaller average miss than the player's last-5-game average, by more than the margin of error, with chances within about 2 points of what happened.
- **Past prop prices are not free, so no backtest can show whether prop bets win money.** Only saved prices from now on can.

## Fair price for a prop
- Yards and receptions: remove the vig from every book except FanDuel, turn each line and price into the projection it implies, and average. Weights: Pinnacle 3, Novig 2, ProphetX 2, BetOnline 1, DraftKings 1, all others 0.5. These are a judgment call.
- Touchdowns: ordinary books only post "yes", so their vig cannot be measured. Use only exchanges that post both sides.
- Ignore any two-sided price with a cut above 8%, and any line far from FanDuel's.

## Flagging a prop bet
- Edge of 3% or more (more than game lines, because prop prices are less certain).
- Yards and receptions: at least 3 other books usable, including at least one of Pinnacle, Novig, ProphetX or BetOnline.
- Touchdowns: FanDuel's price must also be at least as good as every other ordinary book's.
- An edge of 10% or more gets a warning, because it usually means news or a stale line.
- The player model gets 0% weight in the price until saved prices prove it deserves more. Each flag says whether the model agrees, and that gets tracked.

## Changes made after seeing the first prop prices (2026-12-30, before any results)
Both make the touchdown rule stricter:
- An exchange counts only if the gap between its yes and no prices is 15% or less of the chance itself. The fair chance is the middle of that gap.
- No touchdown bets below a 10% chance.

# Result of the player projection test (run once, 2026-12-30)

2022 through week 16 of 2026. Full output: `reports/backtest_props_final_2026-12-30.txt`

| Average miss | Model | Last-5 average |
|---|---|---|
| Passing yards | 57.89 | 68.38 |
| Rushing yards | 19.76 | 20.99 |
| Receiving yards | 19.92 | 21.14 |
| Receptions | 1.54 | 1.62 |

- The model beat the last-5 average in all four by more than the margin of error.
- The chances were mostly within 2 points of what happened. Exceptions: touchdown chances between 20% and 40% ran about 3 points too low, and catches at low lines ran 2.5 points too low.
- **This shows the projections are sensible. It does not show they beat a sportsbook.** Beating a last-5 average is a low bar, and there are no free past prop prices to test against.

# Weekly picks and tracking rules

Written 2026-12-30, before the first pick was logged.

## The two lists
- **List B, best value:** every bet that passes the flagging rules above, best edge first.
- **List A, most likely to hit:** changed 2026-12-31, see the end of this file.
- One bet per player and one side bet (spread or moneyline) per game, whichever ranks higher on that list, so one opinion is not counted twice.
- An empty list is a valid answer.

## Logging
- Every pick is 1 unit, logged before kickoff at the price shown. A started game or a price more than 3 hours old cannot be logged.
- A logged pick is never edited or removed. Only its result and closing price are filled in.

## Beating the closing line
- Spreads, totals and moneylines: compared with the closing prices in the free nflverse file, vig removed.
- Props: compared with the last prices saved before kickoff, if there is a later pull than the one used for the pick. Otherwise marked unknown.
- A pick beat the close if our price is better than the fair closing price.

## When to trust it
- **First real sign:** at least 100 picks with a known closing price, and the average edge at the close above zero by more than the margin of error.
- **Proof of profit:** ROI above zero by more than the margin of error. For a 3% edge that takes roughly 4,000 bets, so the closing line is the practical test.
- Until the first sign is met, this is paper tracking.

# List A rule, changed 2026-12-31

The owner wants bets chosen by their chance of hitting, using history, weather, stats and so on, not mainly by price. No List A pick had been logged under the old rule. The new rule was written after seeing that night's prices but before any result.

A bet makes List A only if all of these hold:
- The other books' prices say 55% or more.
- My own stats model says 55% or more. It uses recent usage, the opponent, the expected score, wind, and teammates who are out.
- The player's season backs it: the bet would have hit in at least 55% of his games, over 8 or more games. Spreads, totals and moneylines have no player record, so they need only the first two.
- The price is no heavier than -250 (owner's choice) and no more than 5% worse than fair.
- Game lines need at least two sharp books including Pinnacle to compare with. They do not have to beat Pinnacle's price: that is a List B rule. (Fixed later on 2026-12-31. The first version applied it here by mistake, which shut out every moneyline. No pick was affected. In that day's prices, 6 moneylines from other week 17 games would have qualified.)
- Main spreads and totals are set near a coin flip, so they can almost never reach 55%. In practice List A will be moneylines and props. Alternate spreads and totals can, see below.

Props are ranked by the average of the books' chance and the model's chance. Spreads, totals and moneylines are ranked by the books' chance alone, because the game model did not beat the market in testing.

What the test showed (`backtest_history.py`, about 60,000 past bets at made-up lines, 2022 through week 16 of 2026):
- Bets the model put at 55-75% were said to hit 64.4% and hit 63.9%.
- When the season record agreed (55% or more), results matched the model. When it did not, they hit 2 to 3 points less than the model said.
- **This does not show List A makes money.** The lines were made up, because past prop prices are not free. These bets are usually priced slightly worse than fair, so the honest expectation is many wins and a small loss over time until results show otherwise.

# Hot parlay rules, written 2026-12-31 before any result

- Legs come only from that week's logged picks, never two on the same player.
- Two-leg and three-leg: from the top eight of List A, the combination with the best chance for its price, counting how the legs affect each other. Long shot: the best-value List B bet plus two List A bets, chosen the same way.
- Legs from different games come first when there are any.
- Average cost allowed: 2.5% a leg, so 5% for two legs and 7.5% for three.
- The chance uses the books' numbers times the links described below. (An earlier version treated legs as unrelated. On about 57,000 same-game pairs of catch bets (2022 through week 16 of 2026) that was right to within about a point. The same held for a catch under with an alternate game under (11,592 pairs, both hit 40.6%, 39.0% if unrelated) and for an underdog with an under (1,379 games, 40.9% against 41.6%). That check was too rough: see the links.)
- FanDuel's own same-game parlay price is not in the odds feed. The price shown is the single prices multiplied, so parlays are tracked as hit or miss only, never as profit.
- Parlays multiply FanDuel's cut. They are here because the owner asked for them, not because they are better bets.
- Changed the same day: the first version ranked game lines with the model included and built the long shot from the likeliest legs. Parlays logged under that version stay in the log.

# Alternate spreads and totals, written 2026-12-31 before any result

- The books' chance comes only from other books posting both sides of the exact same line, vig removed. It needs at least 3 of them, including at least one of Pinnacle, Novig, ProphetX or BetOnline. Weights are the prop weights.
- They follow the List A rules above (books 55%, model 55%, no heavier than -250, no more than 5% overpriced), and at most one side bet and one total per game.
- List B needs an edge of 3% or more, like props.
- A team's season record at that line is shown but not used. In the test it made no reliable difference.

What the test showed (`backtest_alternates.py`, 1,379 games, 2022 through week 16 of 2026): lines said to hit 65.0% hit 66.7% for spreads and 65.9% for totals, margin of error 1.8%. So the chances are honest. **That does not show the bets make money:** FanDuel charges more for alternates, usually 4% to 6% on this first pull, and past alternate prices are not free.

# How parlay legs affect each other, written 2026-12-31 before any result

- `links.py` measures how often two kinds of bet in the same game hit together, compared with chance, on 2016 through week 16 of 2026. A link that could be luck counts as no link. A pair seen in fewer than 500 games is not allowed in a same-game parlay.
- Tested by learning on 2016-2021 and predicting 2022 onward. Legs that help each other: said 19.4% as unrelated, 21.4% with links, really hit 20.8%. Legs that hurt each other: 13.0%, 11.6%, 12.1%. Margins of error about 1%.
- Examples: a top receiver's catch under with a game under 1.06, a top receiver's yards under with a game under 1.10, any touchdown with a game under 0.84, a running back's yards under with his own team covering 0.93.
- FanDuel's same-game price already allows for links, so a link above 1 is not free money. It only gives a better fair price to compare the app with.
- The record counts the last version of each parlay logged before kickoff. Earlier versions stay in `data/parlays.csv`.
