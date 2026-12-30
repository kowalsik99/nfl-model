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
