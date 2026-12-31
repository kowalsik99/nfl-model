"""Pull player prop prices, one game at a time, and save them.

Run:  python pull_props.py                 (shows the cost only, spends nothing)
      python pull_props.py --go            (pulls every upcoming game this week)
      python pull_props.py --go BAL        (only games whose team name contains this text; repeat for more)
      python pull_props.py --closing       (latest prices for logged prop picks starting within 3 hours; 1 credit per kind of bet per game)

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


def pull(games, left, wanted=None, folder=FOLDER, books=BOOKS, markets=MARKETS):
    """wanted: {game id: [markets]} to pull less than everything."""
    now = datetime.now(timezone.utc).replace(microsecond=0)
    path, usual = new_file(folder, now), markets
    saved = {"pulled_at": now.isoformat(), "credits_left": left, "credits_used": 0, "games": []}
    for g in games:
        markets = (wanted or {}).get(g["id"], usual)
        if left - len(markets) < (0 if wanted else KEEP_CREDITS):
            print("Stopped early to protect the remaining credits.")
            break
        reply = requests.get(f"{URL}/{g['id']}/odds", timeout=60, params={
            "bookmakers": ",".join(books), "markets": ",".join(markets), "oddsFormat": "american"})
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


def closing():
    """Prices for logged prop picks that kick off soon, so we can see if we beat the closing line."""
    from compare_props import MARKETS as KINDS
    from track import load_log

    market = {kind: name for name, kind in KINDS.items()} | {"td": "player_anytime_td"}
    now, wanted = datetime.now(timezone.utc), {}
    for p in load_log():
        if p["player"] and not p["result"] and now < datetime.fromisoformat(p["kickoff"]) < now + timedelta(hours=3):
            wanted.setdefault(p["event"], set()).add(market[p["kind"]])
    if not wanted:
        return print("No logged prop picks start in the next 3 hours. Nothing spent.")
    games, left = upcoming()
    print(f"Closing prices cost at most {sum(map(len, wanted.values()))} credits. Credits left: {left}")
    pull([g for g in games if g["id"] in wanted], left, {k: sorted(v) for k, v in wanted.items()})


if __name__ == "__main__":
    if "--closing" in sys.argv:
        closing()
        raise SystemExit
    args = [a for a in sys.argv[1:] if a != "--go"]
    games, left = upcoming(args)
    print(f"{len(games)} games x {len(MARKETS)} markets = at most {len(games) * len(MARKETS)} credits. Credits left: {left}")
    if "--go" in sys.argv:
        pull(games, left)
