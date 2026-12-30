"""The game model: predicts the margin and total of each game from information known before kickoff.

Ingredients
- Team strength: points added per play (EPA), passing and rushing, offense and defense, adjusted
  for opponents, with recent games counting more.
- Quarterback: how this week's starter compares with whoever produced the team's recent numbers.
- Injuries: share of recent snaps lost to players listed Out or Doubtful.
- Rest, home field, wind, cold and roof.
"""
from dataclasses import dataclass

import numpy as np
import polars as pl

from nfl_data import load

MOVED = {"OAK": "LV", "SD": "LAC", "STL": "LA"}


@dataclass(frozen=True)
class Settings:
    half_life: float = 16.0      # weeks until a team's game counts half as much
    offseason_weeks: float = 8.0  # how much an offseason ages old games
    team_shrink: float = 150.0   # plays' worth of "assume average" for each team rating
    qb_half_life: float = 40.0
    qb_shrink: float = 200.0     # dropbacks' worth of "assume a backup"
    qb_backup_gap: float = 0.12  # an unknown QB is assumed this much worse per dropback than average
    ridge: float = 30.0          # restraint on the final regression


MARGIN_FEATURES = ["home", "pass", "rush", "success", "qb", "inj_off", "inj_def", "rest"]
TOTAL_FEATURES = ["base", "pass", "rush", "success", "qb", "inj_off", "inj_def", "wind", "cold", "indoors"]


def tables():
    """Load everything, with old team names mapped to current ones."""
    fix = lambda *cols: [pl.col(c).replace(MOVED) for c in cols]
    games = load("schedules").with_columns(fix("home_team", "away_team")).join(
        load("weather").select("game_id", "note_temp", "note_wind"), on="game_id", how="left")
    indoors = pl.col("roof").is_in(["dome", "closed"])
    games = games.with_columns(
        indoors=indoors.fill_null(False),
        wind_used=pl.when(indoors).then(0.0).otherwise(pl.coalesce("wind", "note_wind")).cast(pl.Float64),
        temp_used=pl.when(indoors).then(70.0).otherwise(pl.coalesce("temp", "note_temp")).cast(pl.Float64),
    )
    return {
        "games": games,
        "team_games": load("team_games").join(games.select("game_id", "home_team", "location"), on="game_id"),
        "qb_games": load("qb_games"),
        "injuries": load("injuries").with_columns(fix("team")).filter(
            pl.col("report_status").is_in(["Out", "Doubtful"]) & (pl.col("position") != "QB")),
        "snaps": load("snaps").with_columns(fix("team")).filter(pl.col("gsis_id").is_not_null()),
    }


def clock(season, week, s):
    return (np.asarray(season, float) - 2012) * (22 + s.offseason_weeks) + np.asarray(week, float)


class History:
    """Past games as plain arrays, plus the ratings for any week using only earlier weeks."""

    def __init__(self, data, settings=Settings()):
        self.s, self.data = settings, data
        t = data["team_games"]
        self.teams = sorted(t["posteam"].unique())
        self.index = {name: i for i, name in enumerate(self.teams)}
        self.when = clock(t["season"], t["week"], settings)
        self.order = t["season"].to_numpy() * 100 + t["week"].to_numpy()
        self.off = np.array([self.index[x] for x in t["posteam"]])
        self.dfn = np.array([self.index[x] for x in t["defteam"]])
        self.at_home = ((t["posteam"] == t["home_team"]) & (t["location"] == "Home")).to_numpy().astype(float) - 0.5
        self.n = {"pass": t["pass_n"].to_numpy().astype(float), "rush": t["rush_n"].to_numpy().astype(float),
                  "success": t["plays"].to_numpy().astype(float)}
        total = {"pass": t["pass_epa"], "rush": t["rush_epa"], "success": t["success"]}
        self.rate = {k: total[k].to_numpy() / np.maximum(self.n[k], 1) for k in total}

        q = data["qb_games"]
        self.q_when = clock(q["season"], q["week"], settings)
        self.q_order = q["season"].to_numpy() * 100 + q["week"].to_numpy()
        self.q_id, self.q_team = q["passer_id"].to_numpy(), np.array([self.index[x] for x in q["team"]])
        self.q_n, self.q_epa = q["dropbacks"].to_numpy().astype(float), q["epa"].to_numpy()

        g = data["games"].filter(pl.col("result").is_not_null())
        self.g_order = g["season"].to_numpy() * 100 + g["week"].to_numpy()
        self.g_total, self.g_when = g["total"].to_numpy().astype(float), clock(g["season"], g["week"], settings)

    def team_ratings(self, season, week):
        """Opponent-adjusted offense and defense for every team, from games before this week."""
        now, use = clock(season, week, self.s), self.order < season * 100 + week
        use &= self.when > now - 80
        decay = 0.5 ** ((now - self.when[use]) / self.s.half_life)
        k, rows = len(self.teams), use.sum()
        x = np.zeros((rows, 2 * k + 2))
        x[np.arange(rows), self.off[use]] = 1
        x[np.arange(rows), k + self.dfn[use]] = 1
        x[:, 2 * k], x[:, 2 * k + 1] = self.at_home[use], 1
        out = {}
        for part in ("pass", "rush", "success"):
            w = decay * self.n[part][use]
            penalty = np.diag([self.s.team_shrink] * (2 * k) + [1e-6, 1e-6])
            coef = np.linalg.solve((x * w[:, None]).T @ x + penalty, (x * w[:, None]).T @ self.rate[part][use])
            out[part] = (coef[:k], coef[k:2 * k])
        return out

    def qb_ratings(self, season, week):
        """Each QB's value per dropback, and the QB quality already baked into each team's rating."""
        now, use = clock(season, week, self.s), self.q_order < season * 100 + week
        age = now - self.q_when[use]
        ids, team, n, epa = self.q_id[use], self.q_team[use], self.q_n[use], self.q_epa[use]
        w = 0.5 ** (age / self.s.qb_half_life)
        league = (w * epa).sum() / (w * n).sum()
        backup = league - self.s.qb_backup_gap
        names, spot = np.unique(ids, return_inverse=True)
        top = np.bincount(spot, w * epa) + self.s.qb_shrink * backup
        value = top / (np.bincount(spot, w * n) + self.s.qb_shrink)
        recent = 0.5 ** (age / self.s.half_life) * n
        baked = np.bincount(team, recent * value[spot], len(self.teams)) / np.maximum(np.bincount(team, recent, len(self.teams)), 1e-9)
        return dict(zip(names, value)), backup, baked

    def injury_load(self, season, week):
        """Snap share (over the team's last 6 games) of players now listed Out or Doubtful."""
        now = season * 100 + week
        out = self.data["injuries"].filter((pl.col("season") == season) & (pl.col("week") == week))
        snaps = self.data["snaps"].filter(
            (pl.col("season") * 100 + pl.col("week") < now) & (pl.col("season") >= season - 1))
        last = (snaps.select("team", "season", "week").unique().sort("season", "week", descending=True)
                .group_by("team", maintain_order=True).head(6))
        lost = (snaps.join(last, on=["team", "season", "week"])
                .join(out.select("team", "gsis_id").unique(), on=["team", "gsis_id"])
                .group_by("team").agg(pl.col("offense_pct").sum() / 6, pl.col("defense_pct").sum() / 6))
        return {r[0]: (r[1], r[2]) for r in lost.iter_rows()}

    def features(self, games):
        """One row of model inputs per game. All games must be from the same week."""
        season, week = games["season"][0], games["week"][0]
        rate, (qb, backup, baked), hurt = self.team_ratings(season, week), self.qb_ratings(season, week), self.injury_load(season, week)
        past = self.g_order < season * 100 + week
        base = np.average(self.g_total[past], weights=0.5 ** ((clock(season, week, self.s) - self.g_when[past]) / 30))
        rows = []
        for g in games.iter_rows(named=True):
            h, a = self.index[g["home_team"]], self.index[g["away_team"]]
            row = {"game_id": g["game_id"], "season": season, "week": week, "base": base,
                   "home": 0.0 if g["location"] == "Neutral" else 1.0}
            for part, (off, dfn) in rate.items():
                home_side, away_side = off[h] + dfn[a], off[a] + dfn[h]
                row[f"{part}_diff"], row[f"{part}_sum"] = home_side - away_side, home_side + away_side
            qh, qa = qb.get(g["home_qb_id"], backup) - baked[h], qb.get(g["away_qb_id"], backup) - baked[a]
            (oh, dh), (oa, da) = hurt.get(g["home_team"], (0.0, 0.0)), hurt.get(g["away_team"], (0.0, 0.0))
            row |= {"qb_diff": qh - qa, "qb_sum": qh + qa, "inj_off_diff": oh - oa, "inj_off_sum": oh + oa,
                    "inj_def_diff": dh - da, "inj_def_sum": dh + da,
                    "rest_diff": float(np.clip(g["home_rest"] - g["away_rest"], -7, 7)),
                    "wind": min(g["wind_used"], 30.0) if g["wind_used"] is not None else 7.0,
                    "cold": max(0.0, 40 - g["temp_used"]) if g["temp_used"] is not None else 0.0,
                    "indoors": float(g["indoors"])}
            rows.append(row)
        return pl.DataFrame(rows, infer_schema_length=None)

    def all_features(self, first=2013):
        games = self.data["games"].filter((pl.col("season") >= first) & pl.col("result").is_not_null())
        weeks = games.select("season", "week").unique().sort("season", "week").rows()
        parts = [self.features(games.filter((pl.col("season") == s) & (pl.col("week") == w))) for s, w in weeks]
        return pl.concat(parts).join(games.drop("season", "week"), on="game_id", how="left", suffix="_game")


def design(frame, kind):
    names = MARGIN_FEATURES if kind == "spread" else TOTAL_FEATURES
    end = "_diff" if kind == "spread" else "_sum"
    return np.column_stack([frame[n if n in frame.columns else n + end].to_numpy().astype(float) for n in names])


def fit(frame, kind, ridge):
    """Ridge regression on scaled inputs. Returns a coefficient per input, in points."""
    x, y = design(frame, kind), frame["result" if kind == "spread" else "total"].to_numpy().astype(float)
    if kind == "total":  # predict the difference from recent league scoring
        y, x = y - x[:, 0], np.column_stack([np.ones(len(x)), x[:, 1:]])
    size = np.sqrt((x ** 2).mean(axis=0)) if kind == "spread" else np.r_[1.0, x[:, 1:].std(axis=0)]
    size = np.where(size > 0, size, 1)
    middle = np.zeros(x.shape[1]) if kind == "spread" else np.r_[0.0, x[:, 1:].mean(axis=0)]
    z = (x - middle) / size
    penalty = np.diag([0.0 if i == 0 else ridge for i in range(x.shape[1])])
    coef = np.linalg.solve(z.T @ z + penalty, z.T @ y)
    return {"kind": kind, "coef": coef, "middle": middle, "size": size}


def predict(model, frame):
    x = design(frame, model["kind"])
    base = 0.0
    if model["kind"] == "total":
        base, x = x[:, 0], np.column_stack([np.ones(len(x)), x[:, 1:]])
    return base + ((x - model["middle"]) / model["size"]) @ model["coef"]
