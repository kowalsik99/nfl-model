"""Pull live NFL game lines and save them.

Run:  python pull_odds.py           (costs 3 credits)
      python pull_odds.py --force   (pull again even if there was a pull in the last 12 hours)

The key is added by the cloud environment's network secret, so it never appears here.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

from saving import new_file, read, write

FOLDER = Path(__file__).parent / "data" / "odds" / "game_lines"
MARKETS = ["h2h", "spreads", "totals"]  # moneyline, spread, total
# Naming up to 10 books costs the same as one region. Pinnacle, Betfair and Matchbook are from the EU region.
BOOKS = ["fanduel", "pinnacle", "betfair_ex_eu", "matchbook", "betonlineag", "lowvig", "draftkings", "betmgm", "novig", "prophetx"]
MIN_HOURS_BETWEEN_PULLS = 12


def saved_pulls():
    return sorted(FOLDER.glob("*.json.gz"))


def load_pull(path):
    return read(path)


def age_hours(pulled_at):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(pulled_at)).total_seconds() / 3600


def pull():
    cost = len(MARKETS)
    print(f"This pull costs {cost} credits.")
    reply = requests.get(
        "https://api.the-odds-api.com/v4/sports/americanfootball_nfl/odds/",
        params={"bookmakers": ",".join(BOOKS), "markets": ",".join(MARKETS), "oddsFormat": "american"},
        timeout=60,
    )
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if reply.status_code != 200:
        raise SystemExit(f"Odds pull failed with code {reply.status_code}. Nothing saved.")
    saved = {
        "pulled_at": now.isoformat(),
        "credits_used_by_this_pull": reply.headers.get("x-requests-last"),
        "credits_left": reply.headers.get("x-requests-remaining"),
        "games": reply.json(),
    }
    path = new_file(FOLDER, now)
    write(path, saved)
    print(f"Saved {len(saved['games'])} games to {path.name}")
    print(f"Credits used: {saved['credits_used_by_this_pull']}. Credits left: {saved['credits_left']}")
    return path


if __name__ == "__main__":
    pulls = saved_pulls()
    if pulls and "--force" not in sys.argv:
        hours = age_hours(load_pull(pulls[-1])["pulled_at"])
        if hours < MIN_HOURS_BETWEEN_PULLS:
            raise SystemExit(f"Last pull was {hours:.1f} hours ago. Use --force to spend 3 more credits.")
    pull()
