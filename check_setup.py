"""Simple pass/fail check of everything the model depends on.

Run:  python check_setup.py
Uses 0 Odds API credits. The API key is never visible to this code.
"""
import subprocess
import sys

import requests

results = []


def check(name, func):
    try:
        results.append((True, name, func()))
    except Exception as err:
        # Only show the error type for web errors: the full text can contain the key.
        detail = type(err).__name__ if isinstance(err, requests.RequestException) else str(err)[:200]
        results.append((False, name, detail))


def nfl_stats():
    import nflreadpy as nfl

    season = nfl.get_current_season()
    games = nfl.load_schedules([season])
    played = games.filter(games["result"].is_not_null())
    stats = nfl.load_player_stats([season])
    injuries = nfl.load_injuries([season])
    charts = nfl.load_depth_charts([season])
    return (
        f"season {season}: games through week {played['week'].max()}, "
        f"player stats through week {stats['week'].max()}, "
        f"injury reports through week {injuries['week'].max()}, "
        f"depth charts dated {str(charts['dt'].max())[:10]}"
    )


def odds_key():
    # The key is saved as a "network secret" in the cloud environment settings.
    # It is added to requests to the odds site automatically, so this code never sees it.
    # The sports list is free: it costs 0 credits.
    reply = requests.get("https://api.the-odds-api.com/v4/sports/", timeout=30)
    if reply.status_code != 200:
        code = reply.json().get("error_code", "") if "json" in reply.headers.get("content-type", "") else ""
        raise RuntimeError(f"the odds site answered with code {reply.status_code} {code}")
    active = any(sport["key"] == "americanfootball_nfl" for sport in reply.json())
    left = reply.headers.get("x-requests-remaining", "unknown")
    used = reply.headers.get("x-requests-used", "unknown")
    return f"key accepted, NFL listed: {active}, credits left: {left} (used: {used})"


def weather():
    headers = {"User-Agent": "personal-weather-script"}
    # Test spot: Green Bay
    point = requests.get("https://api.weather.gov/points/44.5013,-88.0622", headers=headers, timeout=30)
    point.raise_for_status()
    hourly = requests.get(point.json()["properties"]["forecastHourly"], headers=headers, timeout=30)
    hourly.raise_for_status()
    data = hourly.json()["properties"]
    now = data["periods"][0]
    return (
        f"Green Bay {now['temperature']}F, wind {now['windSpeed']}, "
        f"forecast updated {data['updateTime'][:16]} UTC"
    )


def github_push():
    def git(*args):
        done = subprocess.run(["git", *args], capture_output=True, text=True, timeout=60)
        if done.returncode != 0:
            raise RuntimeError(done.stderr.strip()[-200:])
        return done.stdout.strip()

    git("push", "--dry-run", "origin", "HEAD:main")
    git("fetch", "origin", "main")
    ahead = git("rev-list", "--count", "origin/main..HEAD")
    unsaved = len(git("status", "--porcelain").splitlines())
    return f"push access works; {ahead} commits not yet on main, {unsaved} unsaved files"


if __name__ == "__main__":
    check("NFL stats", nfl_stats)
    check("Odds key", odds_key)
    check("Weather", weather)
    check("GitHub push", github_push)
    for ok, name, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
    sys.exit(0 if all(ok for ok, _, _ in results) else 1)
