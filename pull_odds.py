"""Pull live NFL game lines and save them.

Run:  python pull_odds.py           (costs 6 credits)
      python pull_odds.py --force   (pull again even if there was a pull in the last 12 hours)

The key is added by the cloud environment's network secret, so it never appears here.
"""
import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

FOLDER = Path(__file__).parent / "data" / "odds" / "game_lines"
MARKETS = ["h2h", "spreads", "totals"]  # moneyline, spread, total
REGIONS = ["us", "eu"]                  # FanDuel is in us, Pinnacle is in eu
MIN_HOURS_BETWEEN_PULLS = 12


def saved_pulls():
    return sorted(FOLDER.glob("*.json.gz"))


def load_pull(path):
    with gzip.open(path, "rt") as f:
        return json.load(f)


def age_hours(pulled_at):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(pulled_at)).total_seconds() / 3600


def pull():
    cost = len(MARKETS) * len(REGIONS)
    print(f"This pull costs {cost} credits.")
    reply = requests.get(
        "https://api.the-odds-api.com/v4/sports/americanfootball_nfl/odds/",
        params={"regions": ",".join(REGIONS), "markets": ",".join(MARKETS), "oddsFormat": "american"},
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
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{now:%Y-%m-%dT%H%MZ}.json.gz"
    with gzip.open(path, "wt") as f:
        json.dump(saved, f)
    print(f"Saved {len(saved['games'])} games to {path.name}")
    print(f"Credits used: {saved['credits_used_by_this_pull']}. Credits left: {saved['credits_left']}")
    return path


if __name__ == "__main__":
    pulls = saved_pulls()
    if pulls and "--force" not in sys.argv:
        hours = age_hours(load_pull(pulls[-1])["pulled_at"])
        if hours < MIN_HOURS_BETWEEN_PULLS:
            raise SystemExit(f"Last pull was {hours:.1f} hours ago. Use --force to spend 6 more credits.")
    pull()
