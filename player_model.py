"""The player model: usage first (how many chances), then production (what he does with them).

1. Team volume: how many passes and runs the team should have, from both teams' habits and the game's
   spread and total.
2. Share: the player's part of those chances, weighted to recent games and rescaled to who is
   actually available, so an injured teammate's chances get passed around.
3. Production: yards per chance, pulled toward average for his position, adjusted for the opponent.
4. A regression corrects the result against past seasons, and past players with a similar
   projection show how widely real results spread around it.
"""
from collections import defaultdict

import numpy as np
import polars as pl

from game_model import MOVED
from nfl_data import load

USAGE_HALF = 0.5 ** (1 / 4)   # a game counts half as much 4 games later
SKILL_HALF = 0.5 ** (1 / 25)  # yards per chance is noisy, so remember it longer
TEAM_HALF = 0.5 ** (1 / 8)
STATS = {"pass_yds": "passing_yards", "rush_yds": "rushing_yards", "rec_yds": "receiving_yards", "receptions": "receptions"}
SMALLEST = {"pass_yds": 100.0, "rush_yds": 8.0, "rec_yds": 10.0, "receptions": 1.2}  # below this, no prop is offered

# starting assumptions for unknown players: share of targets, share of carries, near-goal share
START = {"QB": (0.0, 0.10, 0.08), "RB": (0.05, 0.22, 0.15), "WR": (0.10, 0.01, 0.08), "TE": (0.07, 0.0, 0.06)}
# average production: catch rate, yards per target, yards per carry
AVERAGE = {"QB": (0.6, 5.0, 4.6), "RB": (0.76, 5.8, 4.2), "WR": (0.62, 8.0, 6.0), "TE": (0.68, 7.4, 3.0)}


def game_table(schedules=None):
    """One row per team per game: opponent, market expectations, wind."""
    g = (load("schedules") if schedules is None else schedules).with_columns(
        pl.col("home_team").replace(MOVED), pl.col("away_team").replace(MOVED))
    if "note_wind" not in g.columns:
        g = g.join(load("weather").select("game_id", "note_wind"), on="game_id", how="left")
    wind = pl.when(pl.col("roof").is_in(["dome", "closed"])).then(0.0).otherwise(pl.coalesce("wind", "note_wind", pl.lit(6.0))).cast(pl.Float64)
    sides = []
    for me, them, sign in (("home", "away", 1), ("away", "home", -1)):
        sides.append(g.select("game_id", "season", "week", team=f"{me}_team", opponent=f"{them}_team",
                              starter=f"{me}_qb_id", favored_by=sign * pl.col("spread_line"), total_line="total_line", wind=wind))
    return pl.concat(sides).with_columns(implied=(pl.col("total_line") + pl.col("favored_by")) / 2)


def history_rows(players, games):
    """Walk forward through time. Each row's inputs use only games from earlier weeks.

    Players with a null offense_pct are upcoming games: they get inputs but teach nothing.
    """
    p = players.with_columns(pl.col("team").replace(MOVED)).join(
        games.drop("season", "week"), on=["game_id", "team"]).filter(pl.col("implied").is_not_null()).sort("season", "week", "game_id")
    use = defaultdict(lambda: np.zeros(6))    # games, snaps, target share, carry share, near share, attempts
    skill = defaultdict(lambda: np.zeros(7))  # targets, catches, rec yds, carries, rush yds, attempts, pass yds
    offense, defense = defaultdict(lambda: np.zeros(4)), defaultdict(lambda: np.zeros(7))
    recent = defaultdict(list)
    league = np.array([0.0, 0, 0, 0, 0, 0, 0])
    out = []
    for _, week in p.group_by(["season", "week"], maintain_order=True):
        rows = week.to_dicts()
        lg = league if league[0] > 0 else np.array([1, 34.0, 27, 34, 243, 114, 22.0])
        per_game = lg / lg[0]
        ypt, ypc, catch = lg[4] / lg[1], lg[5] / lg[2], lg[6] / lg[1]
        for r in rows:
            u, s, pos = use[r["gsis_id"]], skill[r["gsis_id"]], r["position"]
            t0, c0, n0 = START[pos]
            cr0, ypt0, ypc0 = AVERAGE[pos]
            n = u[0] + 1.0
            o, d = offense[r["team"]], defense[r["opponent"]]
            last = recent[r["gsis_id"]][-5:]
            row = {k: r[k] for k in ("game_id", "season", "week", "team", "opponent", "gsis_id", "name", "position",
                                     "favored_by", "total_line", "implied", "wind")}
            row |= {
                "starter": r["starter"] == r["gsis_id"], "games_seen": u[0],
                "snap": (u[1] + 0.3) / n, "tgt_share": (u[2] + t0) / n, "car_share": (u[3] + c0) / n, "near_share": (u[4] + n0) / n,
                "own_att": (u[5] + 30) / n if pos == "QB" else 0.0,
                "catch": (s[1] + 50 * cr0) / (s[0] + 50), "ypt": (s[2] + 80 * ypt0) / (s[0] + 80),
                "ypc": (s[4] + 100 * ypc0) / (s[3] + 100), "ypa": (s[6] + 200 * 7.0) / (s[5] + 200),
                "off_tgt": (o[1] + 3 * per_game[1]) / (o[0] + 3), "off_car": (o[2] + 3 * per_game[2]) / (o[0] + 3),
                "off_att": (o[3] + 3 * per_game[3]) / (o[0] + 3),
                "def_tgt": (d[1] + 3 * per_game[1]) / (d[0] + 3), "def_car": (d[2] + 3 * per_game[2]) / (d[0] + 3),
                "def_att": (d[3] + 3 * per_game[3]) / (d[0] + 3),
                "def_ypt": (d[4] + 150 * ypt) / (d[1] + 150) / ypt, "def_ypc": (d[5] + 150 * ypc) / (d[2] + 150) / ypc,
                "def_catch": (d[6] + 150 * catch) / (d[1] + 150) / catch,
            }
            for i, (stat, col) in enumerate(STATS.items()):
                row[f"last5_{stat}"] = float(np.mean([x[i] for x in last])) if last else np.nan
                row[stat] = r[col]
            row["touchdowns"] = None if r["offense_pct"] is None else r["rushing_tds"] + r["receiving_tds"]
            row["targets"], row["carries"], row["attempts"] = r["targets"], r["carries"], r["attempts"]
            out.append(row)
        # learn from the week only after every row of the week has its inputs
        teams = defaultdict(lambda: np.zeros(8))
        for r in rows:
            if r["offense_pct"] is not None:
                teams[(r["team"], r["opponent"])] += [r["targets"], r["carries"], r["attempts"], r["receiving_yards"],
                                                      r["rushing_yards"], r["receptions"], r["near_carry"] + r["near_target"], 0]
        for (team, opponent), t in teams.items():
            offense[team] = offense[team] * TEAM_HALF + [1, t[0], t[1], t[2]]
            defense[opponent] = defense[opponent] * TEAM_HALF + [1, t[0], t[1], t[2], t[3], t[4], t[5]]
            league = league * 0.998 + [1, t[0], t[1], t[2], t[3], t[4], t[5]]
        for r in rows:
            if r["offense_pct"] is None:
                continue
            t, i = teams[(r["team"], r["opponent"])], r["gsis_id"]
            use[i] = use[i] * USAGE_HALF + [1, r["offense_pct"], r["targets"] / max(t[0], 1), r["carries"] / max(t[1], 1),
                                            (r["near_carry"] + r["near_target"]) / t[6] if t[6] else 0.0, r["attempts"]]
            skill[i] = skill[i] * SKILL_HALF + [r["targets"], r["receptions"], r["receiving_yards"], r["carries"],
                                                r["rushing_yards"], r["attempts"], r["passing_yards"]]
            recent[i].append([r[c] for c in STATS.values()])
    f = pl.DataFrame(out, infer_schema_length=None)
    # rescale shares to the players who are available
    return f.with_columns((pl.col(c) / pl.col(c).sum().over("game_id", "team").clip(0.3)).alias(f"{c}_norm")
                          for c in ("tgt_share", "car_share", "near_share"))


def least_squares(x, y, w, ridge=1e-6):
    return np.linalg.solve((x * w[:, None]).T @ x + ridge * np.eye(x.shape[1]), (x * w[:, None]).T @ y)


def columns(f, *names):
    return np.column_stack([np.ones(f.height)] + [f[n].to_numpy().astype(float) for n in names])


VOLUME = {"tgt": "targets", "car": "carries", "att": "attempts"}


class PlayerModel:
    def __init__(self, past):
        """Learn everything from finished games."""
        past = past.filter(pl.col("touchdowns").is_not_null())
        team = past.group_by("game_id", "team").agg(
            *[pl.col(f"{side}_{v}").first() for side in ("off", "def") for v in VOLUME],
            pl.col("favored_by", "total_line", "wind").first(), pl.col("targets", "carries", "attempts").sum())
        self.volume = {v: least_squares(columns(team, f"off_{v}", f"def_{v}", "favored_by", "total_line", "wind"),
                                        team[actual].to_numpy().astype(float), np.ones(team.height)) for v, actual in VOLUME.items()}
        self.fits, self.spread = {}, {}
        for stat in STATS:
            f = self.eligible(past, stat)
            x, base = self.inputs(f, stat)
            y = f[stat].to_numpy().astype(float)
            self.fits[stat] = least_squares(x, y, 1 / (base + SMALLEST[stat]), 1e-3)
            guess = x @ self.fits[stat]
            keep = guess >= SMALLEST[stat]
            self.spread[stat] = ratio_table(guess[keep], y[keep])
        self.td = logistic(self.td_inputs(past), (past["touchdowns"].to_numpy() > 0).astype(float))

    @staticmethod
    def eligible(f, stat):
        if stat == "pass_yds":
            return f.filter((pl.col("position") == "QB") & pl.col("starter"))
        if stat == "rush_yds":
            return f.filter((pl.col("position") == "RB") | ((pl.col("position") == "QB") & pl.col("starter")))
        return f.filter(pl.col("position") != "QB")

    def team_volume(self, f, v):
        return columns(f, f"off_{v}", f"def_{v}", "favored_by", "total_line", "wind") @ self.volume[v]

    def inputs(self, f, stat):
        g = lambda c: f[c].to_numpy().astype(float)
        if stat == "pass_yds":
            a = b = self.team_volume(f, "att") * g("ypa") * g("def_ypt")
        elif stat == "rush_yds":
            each = self.team_volume(f, "car") * g("ypc") * g("def_ypc")
            a, b = each * g("car_share"), each * g("car_share_norm")
        else:
            each = self.team_volume(f, "tgt") * (g("ypt") * g("def_ypt") if stat == "rec_yds" else g("catch") * g("def_catch"))
            a, b = each * g("tgt_share"), each * g("tgt_share_norm")
        last = np.where(np.isnan(g(f"last5_{stat}")), a, g(f"last5_{stat}"))
        positions = [(f["position"] == p).to_numpy().astype(float) for p in ("QB", "RB", "TE")]
        x = np.column_stack([np.ones(len(a)), a, b, last, g("snap"), g("implied"), *positions])
        return x, np.maximum(a, 0)

    def project(self, f, stat):
        x, _ = self.inputs(f, stat)
        return x @ self.fits[stat]

    def td_inputs(self, f):
        g = lambda c: f[c].to_numpy().astype(float)
        car, tgt = self.team_volume(f, "car") * g("car_share_norm"), self.team_volume(f, "tgt") * g("tgt_share_norm")
        return np.column_stack([np.ones(f.height), np.log(car + 0.5), np.log(tgt + 0.5), np.log(g("near_share_norm") + 0.03),
                                np.log(g("implied").clip(8)), g("snap"),
                                *[(f["position"] == p).to_numpy().astype(float) for p in ("QB", "RB", "TE")]])

    def td_chance(self, f):
        return 1 / (1 + np.exp(-self.td_inputs(f) @ self.td))


def logistic(x, y):
    b = np.zeros(x.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-x @ b))
        b += np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + 1e-3 * np.eye(len(b)), x.T @ (y - p) - 1e-3 * b)
    return b


LEVELS = np.linspace(0.0025, 0.9975, 200)


def ratio_table(guess, actual, bins=10):
    """How real results spread around the projection, for small through large projections."""
    order = np.array_split(np.argsort(guess), bins)
    return {"center": np.array([guess[i].mean() for i in order]),
            "ratio": np.array([np.quantile((actual[i] + np.linspace(-0.5, 0.5, len(i))[np.random.default_rng(0).permutation(len(i))]) / guess[i], LEVELS) for i in order])}


def chance_over(projection, line, table):
    """Chance a result beats the line, given the projection."""
    c = table["center"]
    spot = float(np.interp(np.log(projection), np.log(c), np.arange(len(c))))
    low, part = int(spot), spot - int(spot)
    high = min(low + 1, len(c) - 1)
    values = projection * ((1 - part) * table["ratio"][low] + part * table["ratio"][high])
    return float(1 - np.interp(line, values, LEVELS))


def projection_from_price(line, fair_over, table):
    """The projection that would make this no-vig chance correct."""
    low, high = max(line * 0.2, 0.2), line * 5 + 5
    for _ in range(40):
        mid = (low + high) / 2
        low, high = (mid, high) if chance_over(mid, line, table) < fair_over else (low, mid)
    return (low + high) / 2


BLANK = ["offense_pct", "attempts", "passing_yards", "carries", "rushing_yards", "targets", "receptions", "receiving_yards",
         "rushing_tds", "receiving_tds", "near_carry", "near_target"]


def expected_players(players, games, season, week, out=(), extra=None):
    """Who should play this week, known beforehand: anyone who played in his team's latest game or is
    in `extra` (a table of players the books list), minus those ruled out, with one quarterback per team."""
    before = players.with_columns(pl.col("team").replace(MOVED)).filter(
        pl.col("season") * 100 + pl.col("week") < season * 100 + week)
    last = before.group_by("team").agg(pl.struct("season", "week").max().alias("last"))
    people = (before.with_columns(pl.struct("season", "week").alias("last")).join(last, on=["team", "last"])
              .select("team", "gsis_id", "name", "position"))
    if extra is not None and extra.height:  # the books' list also settles which team a player is on now
        people = pl.concat([extra.select(people.columns), people.join(extra, on="gsis_id", how="anti")])
    now = games.filter((pl.col("season") == season) & (pl.col("week") == week)).select("game_id", "season", "week", "team", "starter")
    people = people.join(now, on="team").filter(~pl.col("gsis_id").is_in(list(out)))
    people = people.filter((pl.col("position") != "QB") | (pl.col("gsis_id") == pl.col("starter"))).unique("gsis_id")
    return people.with_columns(pl.lit(None, dtype=players[c].dtype).alias(c) for c in BLANK).select(
        pl.col(c).cast(players[c].dtype) for c in players.columns)
