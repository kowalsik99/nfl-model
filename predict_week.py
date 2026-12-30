"""Predict this week's games with the game model, and list anything that is not confirmed.

Run:  python predict_week.py            (uses 0 odds credits)
      python predict_week.py --refresh  (download the newest NFL data first)
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import nflreadpy as nfl
import polars as pl
import requests

from backtest import FIRST_FIT, KINDS, blend_weight, predictions
from game_model import History, Settings, fit, predict, tables
from nfl_data import current_season, load, refresh, refresh_if_old

EASTERN = ZoneInfo("America/New_York")
RETRACTABLE = {"ARI", "ATL", "DAL", "HOU", "IND"}
# Outdoor home fields, for the US weather service
FIELDS = {
    "BAL": (39.278, -76.623), "BUF": (42.774, -78.787), "CAR": (35.226, -80.853), "CHI": (41.862, -87.617),
    "CIN": (39.095, -84.516), "CLE": (41.506, -81.700), "DEN": (39.744, -105.020), "GB": (44.501, -88.062),
    "JAX": (30.324, -81.637), "KC": (39.049, -94.484), "MIA": (25.958, -80.239), "NE": (42.091, -71.264),
    "NYG": (40.813, -74.074), "NYJ": (40.813, -74.074), "PHI": (39.901, -75.168), "PIT": (40.447, -80.016),
    "SEA": (47.595, -122.332), "SF": (37.403, -121.970), "TB": (27.976, -82.503), "TEN": (36.166, -86.771),
    "WAS": (38.908, -76.864),
}


def forecast(spot, kickoff):
    """Temperature and wind at kickoff from the US weather service, or None."""
    headers = {"User-Agent": "personal-weather-script"}
    try:
        point = requests.get(f"https://api.weather.gov/points/{spot[0]},{spot[1]}", headers=headers, timeout=20)
        hours = requests.get(point.json()["properties"]["forecastHourly"], headers=headers, timeout=20).json()["properties"]
        for p in hours["periods"]:
            if datetime.fromisoformat(p["startTime"]) <= kickoff < datetime.fromisoformat(p["endTime"]):
                wind = max(int(x) for x in p["windSpeed"].split() if x.isdigit())
                return {"temp": float(p["temperature"]), "wind": float(wind), "sky": p["shortForecast"],
                        "updated": hours["updateTime"][:16]}
    except (requests.RequestException, KeyError, ValueError):
        pass
    return None


def this_week(games):
    ahead = games.filter((pl.col("season") == current_season()) & pl.col("result").is_null())
    week = ahead["week"].min()
    return ahead.filter(pl.col("week") == week)


def add_conditions(week):
    """Fill in weather. Returns the games plus a note for each one."""
    kick = [datetime.fromisoformat(f"{d}T{t}").replace(tzinfo=EASTERN) for d, t in zip(week["gameday"], week["gametime"])]
    notes, wind, temp, inside, jobs = {}, [], [], [], []
    for g in week.iter_rows(named=True):
        roofed = g["roof"] in ("dome", "closed") or (g["roof"] is None and g["home_team"] in RETRACTABLE)
        jobs.append(None if roofed or g["location"] == "Neutral" else FIELDS.get(g["home_team"]))
        inside.append(roofed)
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda j: forecast(*j) if j[0] else None, zip(jobs, kick)))
    for g, r, roofed in zip(week.iter_rows(named=True), results, inside):
        if roofed:
            notes[g["game_id"]] = "roof assumed closed" if g["roof"] is None else "dome"
        elif r:
            notes[g["game_id"]] = f"{r['temp']:.0f}F, wind {r['wind']:.0f} mph, {r['sky'].lower()}"
        else:
            notes[g["game_id"]] = "NO FORECAST"
        wind.append(0.0 if roofed else r["wind"] if r else None)
        temp.append(70.0 if roofed else r["temp"] if r else None)
    return week.with_columns(indoors=pl.Series(inside), wind_used=pl.Series(wind, dtype=pl.Float64),
                             temp_used=pl.Series(temp, dtype=pl.Float64)), notes


def check_people(week):
    """Compare the listed starting QBs with the newest depth charts and the injury report."""
    season, number = week["season"][0], week["week"][0]
    problems = []
    report = load("injuries").filter((pl.col("season") == season) & (pl.col("week") == number))
    playing = set(week["home_team"]) | set(week["away_team"])
    missing = sorted(playing - set(report["team"]))
    if missing:
        problems.append((None, f"Injury report for week {number} is not in the data yet for {len(missing)} of {len(playing)} teams."))
    status = {r[0]: r[1] for r in report.select("gsis_id", "report_status").iter_rows() if r[1]}
    charts = nfl.load_depth_charts([season])
    newest = charts.group_by("team").agg(pl.col("dt").max())
    first = charts.join(newest, on=["team", "dt"]).filter((pl.col("pos_abb") == "QB") & (pl.col("pos_rank") == 1))
    top = {r[0]: (r[1], r[2]) for r in first.select("team", "gsis_id", "player_name").iter_rows()}
    for g in week.iter_rows(named=True):
        for side in ("home", "away"):
            team, qb, name = g[f"{side}_team"], g[f"{side}_qb_id"], g[f"{side}_qb_name"]
            if qb is None:
                problems.append((team, f"{team}: no starting QB listed."))
            elif team in top and top[team][0] != qb:
                problems.append((team, f"{team}: schedule lists {name}, depth chart lists {top[team][1]}. Not confirmed."))
            if qb in status:
                problems.append((team, f"{team}: {name} is {status[qb]}."))
    return problems, str(charts["dt"].max())[:10]


def predict_this_week():
    data = tables()
    history = History(data)
    frame = history.all_features(FIRST_FIT).filter(pl.col("spread_line").is_not_null() & pl.col("total_line").is_not_null())
    past = predictions(frame, int(frame["season"].max()))
    raw = {k: blend_weight(past, k) for k in KINDS}
    weights = {k: min(1.0, max(0.0, w)) for k, (w, _) in raw.items()}
    week, notes = add_conditions(this_week(data["games"]))
    problems, chart_date = check_people(week)
    inputs = history.features(week)
    week = week.join(inputs.select("game_id"), on="game_id")
    result = week.select("game_id", "week", "home_team", "away_team", "home_qb_name", "away_qb_name").with_columns(
        **{f"model_{k}": pl.Series(predict(fit(frame, k, Settings().ridge), inputs)) for k in KINDS},
        conditions=pl.Series([notes[i] for i in week["game_id"]]))
    names = dict(nfl.load_teams().select("team_abbr", "team_name").iter_rows())
    result = result.with_columns(home=pl.col("home_team").replace(names), away=pl.col("away_team").replace(names))
    return {"games": result, "weights": weights, "raw_weights": raw, "problems": problems, "chart_date": chart_date}


if __name__ == "__main__":
    refresh() if "--refresh" in sys.argv else refresh_if_old()
    out = predict_this_week()
    for k, (w, err) in out["raw_weights"].items():
        print(f"Model weight for {k}: {out['weights'][k]:.0%} (measured {w:+.0%}, margin of error {1.96 * err:.0%})")
    for g in out["games"].iter_rows(named=True):
        lead = g["home_team"] if g["model_spread"] > 0 else g["away_team"]
        print(f"{g['away_team']} ({g['away_qb_name']}) at {g['home_team']} ({g['home_qb_name']}): model {lead} by "
              f"{abs(g['model_spread']):.1f}, total {g['model_total']:.1f}. {g['conditions']}")
    print(f"\nNOT CONFIRMED (depth charts dated {out['chart_date']})")
    for _, text in out["problems"] or [(None, "nothing flagged")]:
        print("- " + text)
