"""Pull player prop prices, one game at a time, and save them.

Run:  python pull_props.py                 (shows the cost only, spends nothing)
      python pull_props.py --go            (pulls every upcoming game this week)
      python pull_props.py --go BAL        (only games whose team name contains this text; repeat for more)

Naming up to 10 books costs the same as one region, so each game costs at most 5 credits.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from saving import new_file, write

FOLDER = Path(__file__).parent / "data" / "odds" / "props"
URL = "https://api.the-odds-api.com/v4/sports/americanfootball_nfl/events"
MARKETS = ["player_pass_yds", "player_rush_yds", "player_reception_yds", "player_receptions", "player_anytime_td"]
BOOKS = ["fanduel", "draftkings", "betmgm", "betrivers", "bovada", "betonlineag", "pinnacle", "novig", "prophetx", "fanatics"]
KEEP_CREDITS = 60  # never spend below this, so daily game lines can continue


def upcoming(filters=()):
    """This week's games that have not started. The game list is free."""
    reply = requests.get(URL, timeout=30)
    reply.raise_for_status()
    now = datetime.now(timezone.utc)
    games = [g for g in reply.json()
             if now < datetime.fromisoformat(g["commence_time"].replace("Z", "+00:00")) < now + timedelta(days=7)]
    if filters:
        games = [g for g in games if any(f.lower() in (g["home_team"] + g["away_team"]).lower() for f in filters)]
    return games, int(float(reply.headers.get("x-requests-remaining", 0)))


def pull(games, left):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    path = new_file(FOLDER, now)
    saved = {"pulled_at": now.isoformat(), "credits_left": left, "credits_used": 0, "games": []}
    for g in games:
        if left - len(MARKETS) < KEEP_CREDITS:
            print(f"Stopped early to keep {KEEP_CREDITS} credits.")
            break
        reply = requests.get(f"{URL}/{g['id']}/odds", timeout=60, params={
            "bookmakers": ",".join(BOOKS), "markets": ",".join(MARKETS), "oddsFormat": "american"})
        if reply.status_code != 200:
            code = reply.json().get("error_code", "") if "json" in reply.headers.get("content-type", "") else ""
            print(f"  {g['away_team']} at {g['home_team']}: failed with code {reply.status_code} {code}")
            continue
        used = int(float(reply.headers.get("x-requests-last", 0)))
        left = int(float(reply.headers.get("x-requests-remaining", left)))
        game = reply.json() | {"pulled_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
        saved["games"].append(game)
        saved["credits_used"] += used
        saved["credits_left"] = left
        write(path, saved)  # save after every game so nothing paid for is lost
        print(f"  {g['away_team']} at {g['home_team']}: {len(game['bookmakers'])} books, {used} credits")
    print(f"Saved to {path.name}. Credits used: {saved['credits_used']}. Credits left: {left}")
    return path


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--go"]
    games, left = upcoming(args)
    print(f"{len(games)} games x {len(MARKETS)} markets = at most {len(games) * len(MARKETS)} credits. Credits left: {left}")
    if "--go" in sys.argv:
        pull(games, left)
