"""Step 4: Season Predictor.

Run:  python src/predict.py          (after updating data/manual/season-2627.csv)

How it works, in plain terms
----------------------------
1. Team ratings. Every team gets an attack rating and a defence rating, fitted to
   all recent Premier League results. A team's expected goals in a match =
   league average x home advantage (if at home) x its attack x the opponent's
   weak defence. Recent matches count more than old ones (a match from about four
   months ago counts half as much as one played today).
2. Promoted teams have little or no Premier League history, so their ratings start
   from what promoted teams have typically looked like, and move away from that as
   their results come in.
3. Simulation. Every remaining fixture is played out 10,000 times with random
   (Poisson) scorelines from those expected goals. Each simulated season also gets a
   little random variation in team strength, because ratings are estimates, not facts.
   Counting the outcomes gives each team's chances of the title, top 4 and relegation.
4. Backtest. The same method is run from the same point (as many games in as now) of every past
   season since 2015/16 and compared with what really happened.

Outputs in data/processed/predictions/:
  current_odds.csv     one row per team: points now, expected points, title/top-4/relegation %
  team_ratings.csv     attack and defence ratings
  odds_history.csv     title/top-4/relegation % each time the model is re-run (one row per team per run)
  remaining_fixtures.csv  win/draw/loss chances for every match still to play
  backtest.csv         how the method did in past seasons
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from config import PROCESSED, RAW, TEAMS

MANUAL = RAW.parent / "manual"
OUT = PROCESSED / "predictions"
CURRENT_SEASON = "2026/27"
CURRENT_FILE = MANUAL / "season-2627.csv"

HALF_LIFE_DAYS = 120       # a match this old counts half as much as a match today
RIDGE = 6.0                # how strongly ratings are pulled towards their starting point
STRENGTH_NOISE = 0.08      # per-simulation uncertainty in each team's ratings
N_SIMS = 10_000
SEED = 7
USE_VALUE_PRIOR = True     # pull non-promoted clubs towards a rating based on last season's squad value
DEFAULT_PROMOTED = (-0.25, -0.25)   # (attack, defence) before any history is available

DISPLAY = {k: v[1] for k, v in TEAMS.items()}
DISPLAY.update({"Coventry": "Coventry City"})


# ---------------------------------------------------------------- data
def load_history() -> pd.DataFrame:
    m = pd.read_csv(PROCESSED / "matches.csv", parse_dates=["date"])
    return m[["season", "date", "home_team", "away_team", "home_goals", "away_goals"]]


def load_current() -> pd.DataFrame:
    d = pd.read_csv(CURRENT_FILE, encoding="utf-8-sig")
    d = d.dropna(subset=["FTHG", "FTAG"])
    out = pd.DataFrame({
        "season": CURRENT_SEASON,
        "date": pd.to_datetime(d.Date, dayfirst=True),
        "home_team": d.HomeTeam.map(DISPLAY).fillna(d.HomeTeam),
        "away_team": d.AwayTeam.map(DISPLAY).fillna(d.AwayTeam),
        "home_goals": d.FTHG.astype(int), "away_goals": d.FTAG.astype(int),
    })
    for c in ["HxG", "AxG", "AvgH", "AvgD", "AvgA"]:
        if c in d:
            out[c] = d[c].values
    return out


# ---------------------------------------------------------------- model
def fit(matches: pd.DataFrame, as_of: pd.Timestamp, teams: list[str],
        prior: dict[str, tuple[float, float]]) -> dict:
    """Weighted Poisson model with ridge pull towards each team's prior."""
    m = matches[matches.date < as_of]
    m = m[m.home_team.isin(teams) | m.away_team.isin(teams)]
    # Teams that appear in the history but not in this season still need parameters
    all_teams = sorted(set(teams) | set(m.home_team) | set(m.away_team))
    idx = {t: i for i, t in enumerate(all_teams)}
    n = len(all_teams)
    h = m.home_team.map(idx).values
    a = m.away_team.map(idx).values
    hg = m.home_goals.values.astype(float)
    ag = m.away_goals.values.astype(float)
    age = (as_of - m.date).dt.days.values
    w = 0.5 ** (age / HALF_LIFE_DAYS)
    pa = np.array([prior.get(t, (0.0, 0.0))[0] for t in all_teams])
    pd_ = np.array([prior.get(t, (0.0, 0.0))[1] for t in all_teams])

    def nll(x):
        mu, home = x[0], x[1]
        att, dfn = x[2:2 + n], x[2 + n:]
        lh = mu + home + att[h] - dfn[a]
        la = mu + att[a] - dfn[h]
        eh, ea = np.exp(lh), np.exp(la)
        ll = w * (hg * lh - eh) + w * (ag * la - ea)
        pen = RIDGE * (((att - pa) ** 2).sum() + ((dfn - pd_) ** 2).sum())
        # gradient
        rh, ra = w * (hg - eh), w * (ag - ea)
        g = np.zeros_like(x)
        g[0] = -(rh.sum() + ra.sum())
        g[1] = -rh.sum()
        gatt = -(np.bincount(h, rh, n) + np.bincount(a, ra, n)) + 2 * RIDGE * (att - pa)
        gdef = (np.bincount(a, rh, n) + np.bincount(h, ra, n)) + 2 * RIDGE * (dfn - pd_)
        g[2:2 + n], g[2 + n:] = gatt, gdef
        return -ll.sum() + pen, g

    x0 = np.r_[np.log(1.35), 0.2, pa, pd_]
    res = minimize(nll, x0, jac=True, method="L-BFGS-B")
    x = res.x
    return {"mu": x[0], "home": x[1],
            "att": dict(zip(all_teams, x[2:2 + n])), "def": dict(zip(all_teams, x[2 + n:]))}


def expected_goals(model, home, away):
    lh = np.exp(model["mu"] + model["home"] + model["att"][home] - model["def"][away])
    la = np.exp(model["mu"] + model["att"][away] - model["def"][home])
    return lh, la


def outcome_probs(lh, la, max_goals=10):
    """Home win / draw / away win chances from two Poisson expected-goal numbers."""
    from scipy.stats import poisson
    g = np.arange(max_goals + 1)
    ph, pa = poisson.pmf(g, lh), poisson.pmf(g, la)
    grid = np.outer(ph, pa)
    return np.tril(grid, -1).sum(), np.trace(grid), np.triu(grid, 1).sum()


def simulate(model, teams, played: pd.DataFrame, n_sims=N_SIMS, seed=SEED):
    """Play out every remaining fixture n_sims times. Returns final points, GD and GF arrays."""
    rng = np.random.default_rng(seed)
    t_idx = {t: i for i, t in enumerate(teams)}
    k = len(teams)
    done = set(zip(played.home_team, played.away_team))
    rem = [(hh, aa) for hh in teams for aa in teams if hh != aa and (hh, aa) not in done]

    pts = np.zeros((n_sims, k)); gd = np.zeros((n_sims, k)); gf = np.zeros((n_sims, k))
    for _, r in played.iterrows():
        i, j = t_idx[r.home_team], t_idx[r.away_team]
        hp, ap = (3, 0) if r.home_goals > r.away_goals else (1, 1) if r.home_goals == r.away_goals else (0, 3)
        pts[:, i] += hp; pts[:, j] += ap
        gd[:, i] += r.home_goals - r.away_goals; gd[:, j] += r.away_goals - r.home_goals
        gf[:, i] += r.home_goals; gf[:, j] += r.away_goals

    if rem:
        att = np.array([model["att"][t] for t in teams])
        dfn = np.array([model["def"][t] for t in teams])
        att_s = att + rng.normal(0, STRENGTH_NOISE, (n_sims, k))
        def_s = dfn + rng.normal(0, STRENGTH_NOISE, (n_sims, k))
        hi = np.array([t_idx[x] for x, _ in rem]); ai = np.array([t_idx[y] for _, y in rem])
        lh = np.exp(model["mu"] + model["home"] + att_s[:, hi] - def_s[:, ai])
        la = np.exp(model["mu"] + att_s[:, ai] - def_s[:, hi])
        hg = rng.poisson(lh); ag = rng.poisson(la)
        hp = np.where(hg > ag, 3, np.where(hg == ag, 1, 0)); ap = np.where(ag > hg, 3, np.where(hg == ag, 1, 0))
        for col in range(len(rem)):
            i, j = hi[col], ai[col]
            pts[:, i] += hp[:, col]; pts[:, j] += ap[:, col]
            gd[:, i] += hg[:, col] - ag[:, col]; gd[:, j] += ag[:, col] - hg[:, col]
            gf[:, i] += hg[:, col]; gf[:, j] += ag[:, col]
    return pts, gd, gf, rem


def positions(pts, gd, gf):
    """Final league position (1 = champion) in each simulated season."""
    key = pts * 1e6 + (gd + 500) * 1e3 + gf + np.random.default_rng(0).random(pts.shape) * 1e-3
    order = np.argsort(-key, axis=1)
    pos = np.empty_like(order)
    rows = np.arange(pts.shape[0])[:, None]
    pos[rows, order] = np.arange(1, pts.shape[1] + 1)
    return pos


def summarise(teams, pts, gd, gf, played):
    pos = positions(pts, gd, gf)
    now = pd.DataFrame({"team": teams})
    cur_pts = {t: 0 for t in teams}; cur_gp = {t: 0 for t in teams}
    for _, r in played.iterrows():
        cur_gp[r.home_team] += 1; cur_gp[r.away_team] += 1
        cur_pts[r.home_team] += 3 if r.home_goals > r.away_goals else 1 if r.home_goals == r.away_goals else 0
        cur_pts[r.away_team] += 3 if r.away_goals > r.home_goals else 1 if r.home_goals == r.away_goals else 0
    now["played"] = now.team.map(cur_gp)
    now["points_now"] = now.team.map(cur_pts)
    now["expected_points"] = pts.mean(axis=0)
    now["points_low"] = np.percentile(pts, 10, axis=0)
    now["points_high"] = np.percentile(pts, 90, axis=0)
    now["expected_position"] = pos.mean(axis=0)
    now["title_pct"] = 100 * (pos == 1).mean(axis=0)
    now["top4_pct"] = 100 * (pos <= 4).mean(axis=0)
    now["top6_pct"] = 100 * (pos <= 6).mean(axis=0)
    now["relegation_pct"] = 100 * (pos >= 18).mean(axis=0)
    return now.sort_values("expected_points", ascending=False).reset_index(drop=True), pos


# ---------------------------------------------------------------- priors for promoted teams
def promoted_prior(history: pd.DataFrame, before_season: str) -> tuple[float, float]:
    """Average end-of-season rating of promoted teams in seasons before `before_season`."""
    seasons = sorted(s for s in history.season.unique() if s < before_season)
    vals = []
    for i, s in enumerate(seasons[1:], start=1):
        prev_teams = set(history[history.season == seasons[i - 1]].home_team)
        this = history[history.season == s]
        teams = sorted(set(this.home_team))
        promoted = [t for t in teams if t not in prev_teams]
        end = this.date.max() + pd.Timedelta(days=1)
        model = fit(this, end, teams, {})
        vals += [(model["att"][t], model["def"][t]) for t in promoted]
    return tuple(np.mean(vals, axis=0)) if vals else DEFAULT_PROMOTED


_END_RATINGS: dict = {}


def end_of_season_ratings(history: pd.DataFrame, season: str) -> pd.DataFrame:
    """Attack/defence ratings fitted on one complete season (cached)."""
    if season not in _END_RATINGS:
        this = history[history.season == season]
        teams = sorted(set(this.home_team))
        model = fit(this, this.date.max() + pd.Timedelta(days=1), teams, {})
        _END_RATINGS[season] = pd.DataFrame({"team": teams, "att": [model["att"][t] for t in teams],
                                             "def": [model["def"][t] for t in teams]})
    return _END_RATINGS[season]


def squad_values() -> pd.DataFrame:
    s = pd.read_csv(PROCESSED / "team_seasons.csv")
    return s[["season", "team", "squad_value_vs_avg"]].dropna()


def value_coefficients(history: pd.DataFrame, before_season: str) -> tuple[float, float]:
    """How much a club's rating tends to follow its squad value from the season before.
    Fitted only on seasons before `before_season` (no peeking at the future)."""
    vals = squad_values()
    seasons = sorted(s for s in history.season.unique() if s < before_season)
    rows = []
    for prev, s in zip(seasons, seasons[1:]):
        r = end_of_season_ratings(history, s).merge(
            vals[vals.season == prev][["team", "squad_value_vs_avg"]], on="team")
        rows.append(r)
    if not rows:
        return 0.0, 0.0
    d = pd.concat(rows)
    x = np.log(d.squad_value_vs_avg)
    # slope through the origin: an average-value squad (log 1 = 0) gets a 0 prior
    return float((x * d.att).sum() / (x * x).sum()), float((x * d["def"]).sum() / (x * x).sum())


def priors_for(history, season, teams):
    """Starting ratings each club is pulled towards before its results come in.
    Promoted clubs: what promoted teams have typically looked like.
    Other clubs (if USE_VALUE_PRIOR): based on last season's squad value vs the league average."""
    seasons = sorted(history.season.unique())
    prev = [s for s in seasons if s < season]
    prev_teams = set(history[history.season == prev[-1]].home_team) if prev else set()
    pp = promoted_prior(history, season)
    prior = {t: (pp if t not in prev_teams else (0.0, 0.0)) for t in teams}
    if USE_VALUE_PRIOR and prev:
        ca, cd = value_coefficients(history, season)
        v = squad_values()
        v = v[v.season == prev[-1]].set_index("team").squad_value_vs_avg
        for t in teams:
            if t in prev_teams and t in v.index:
                prior[t] = (ca * np.log(v[t]), cd * np.log(v[t]))
    return prior, pp


# ---------------------------------------------------------------- backtest
def backtest(history: pd.DataFrame, games_in: int = 8, n_sims: int = 4000) -> pd.DataFrame:
    rows = []
    seasons = sorted(history.season.unique())[1:]
    for s in seasons:
        this = history[history.season == s].sort_values("date")
        teams = sorted(set(this.home_team))
        # date when every team had played `games_in` games
        tv = pd.concat([this[["date", "home_team"]].rename(columns={"home_team": "t"}),
                        this[["date", "away_team"]].rename(columns={"away_team": "t"})]).sort_values("date")
        tv["n"] = tv.groupby("t").cumcount() + 1
        cutoff = tv[tv.n == games_in].date.max() + pd.Timedelta(days=1)
        played = this[this.date < cutoff]
        prior, _ = priors_for(history, s, teams)
        model = fit(history, cutoff, teams, prior)
        pts, gd, gf, rem = simulate(model, teams, played, n_sims=n_sims)
        summ, pos = summarise(teams, pts, gd, gf, played)

        final = (pd.concat([this.assign(t=this.home_team, p=np.select(
                    [this.home_goals > this.away_goals, this.home_goals == this.away_goals], [3, 1], 0)),
                            this.assign(t=this.away_team, p=np.select(
                    [this.away_goals > this.home_goals, this.home_goals == this.away_goals], [3, 1], 0))])
                 .groupby("t").p.sum())
        actual_pos = pd.read_csv(PROCESSED / "team_seasons.csv").query("season == @s").set_index("team").position
        summ["actual_points"] = summ.team.map(final)
        summ["actual_position"] = summ.team.map(actual_pos)
        gp = summ.played
        pace = summ.points_now / gp * 38
        champ = actual_pos.idxmin()

        # Match-level check on the remaining fixtures
        later = this[this.date >= cutoff]
        ll_model, ll_base = [], []
        base = np.array([(played.home_goals > played.away_goals).mean() * 0 + 0.46, 0.25, 0.29])
        for _, r in later.iterrows():
            ph, pdw, pa_ = outcome_probs(*expected_goals(model, r.home_team, r.away_team))
            o = 0 if r.home_goals > r.away_goals else 1 if r.home_goals == r.away_goals else 2
            ll_model.append(-np.log([ph, pdw, pa_][o])); ll_base.append(-np.log(base[o]))

        def brier(col, event):
            p = summ[col] / 100
            return float(((p - event.astype(float)) ** 2).sum())

        rows.append({
            "season": s, "games_in": games_in, "cutoff": cutoff.date(),
            "mae_points_model": (summ.expected_points - summ.actual_points).abs().mean(),
            "mae_points_pace": (pace - summ.actual_points).abs().mean(),
            "mae_position_model": (summ.expected_position - summ.actual_position).abs().mean(),
            "champion": champ,
            "champion_title_pct": float(summ.set_index("team").title_pct[champ]),
            "favourite": summ.sort_values("title_pct").team.iloc[-1],
            "favourite_title_pct": summ.title_pct.max(),
            "relegated_actual": ", ".join(sorted(actual_pos[actual_pos >= 18].index)),
            "relegated_in_model_bottom3": int(len(set(summ.sort_values("expected_points").team.head(3))
                                                  & set(actual_pos[actual_pos >= 18].index))),
            "brier_title_model": brier("title_pct", summ.actual_position == 1),
            "brier_title_naive": float(((1 / 20 - (summ.actual_position == 1)) ** 2).sum()),
            "brier_releg_model": brier("relegation_pct", summ.actual_position >= 18),
            "brier_releg_naive": float(((3 / 20 - (summ.actual_position >= 18)) ** 2).sum()),
            "logloss_matches_model": float(np.mean(ll_model)),
            "logloss_matches_naive": float(np.mean(ll_base)),
        })
        print(f"  backtest {s}: points off by {rows[-1]['mae_points_model']:.1f} on average "
              f"(pace method {rows[-1]['mae_points_pace']:.1f}); champion {champ} given "
              f"{rows[-1]['champion_title_pct']:.0f}%")
    return pd.DataFrame(rows).round(3)


def odds_history(allm, current, teams, prior, n_sims=3000) -> pd.DataFrame:
    """Predictions as they would have looked after each round of this season."""
    tv = pd.concat([current[["date", "home_team"]].rename(columns={"home_team": "t"}),
                    current[["date", "away_team"]].rename(columns={"away_team": "t"})]).sort_values("date")
    tv["n"] = tv.groupby("t").cumcount() + 1
    snaps = []
    for k in range(1, int(tv.groupby("t").n.max().min()) + 1):
        cutoff = tv[tv.n == k].date.max() + pd.Timedelta(days=1)
        played = current[current.date < cutoff]
        model = fit(allm, cutoff, teams, prior)
        pts, gd, gf, _ = simulate(model, teams, played, n_sims=n_sims)
        summ, _ = summarise(teams, pts, gd, gf, played)
        summ.insert(0, "round", k)
        summ.insert(1, "as_of", played.date.max().date())
        summ.insert(2, "matches_played", len(played))
        snaps.append(summ[["round", "as_of", "matches_played", "team", "expected_points",
                           "title_pct", "top4_pct", "top6_pct", "relegation_pct"]])
    return pd.concat(snaps, ignore_index=True).round(2)


# ---------------------------------------------------------------- run
def run(do_backtest: bool = True):
    OUT.mkdir(parents=True, exist_ok=True)
    history = load_history()
    current = load_current()
    teams = sorted(set(current.home_team) | set(current.away_team))
    allm = pd.concat([history, current[history.columns]], ignore_index=True)
    as_of = current.date.max() + pd.Timedelta(days=1)

    prior, pp = priors_for(allm, CURRENT_SEASON, teams)
    model = fit(allm, as_of, teams, prior)
    pts, gd, gf, rem = simulate(model, teams, current)
    summ, pos = summarise(teams, pts, gd, gf, current)
    summ.insert(0, "as_of", current.date.max().date())
    summ.insert(1, "matches_played", len(current))
    summ.round(2).to_csv(OUT / "current_odds.csv", index=False)

    # position probability matrix (for the "where will they finish" chart)
    dist = pd.DataFrame({t: np.bincount(pos[:, i] - 1, minlength=20) / pos.shape[0]
                         for i, t in enumerate(teams)}).T
    dist.columns = [str(c + 1) for c in dist.columns]
    dist.index.name = "team"
    (dist * 100).round(2).to_csv(OUT / "position_probabilities.csv")

    ratings = pd.DataFrame({
        "team": teams,
        "attack": [model["att"][t] for t in teams],
        "defence": [model["def"][t] for t in teams],
        "promoted": [prior[t] == pp for t in teams],
    })
    # Express ratings as goals per game vs an average team on a neutral pitch
    ratings["goals_scored_per_game"] = np.exp(model["mu"] + model["home"] / 2 + ratings.attack)
    ratings["goals_conceded_per_game"] = np.exp(model["mu"] + model["home"] / 2 - ratings.defence)
    ratings.round(3).to_csv(OUT / "team_ratings.csv", index=False)

    fx = []
    for hh, aa in rem:
        lh, la = expected_goals(model, hh, aa)
        ph, pdw, pa_ = outcome_probs(lh, la)
        fx.append({"home_team": hh, "away_team": aa, "home_xg": lh, "away_xg": la,
                   "home_win_pct": 100 * ph, "draw_pct": 100 * pdw, "away_win_pct": 100 * pa_})
    pd.DataFrame(fx).round(2).to_csv(OUT / "remaining_fixtures.csv", index=False)

    # Odds history: replay the season round by round with today's model, so the
    # "how the odds have changed" chart is always consistent
    hist = odds_history(allm, current, teams, prior)
    # the latest round uses the full 10,000-simulation numbers shown on the rest of the page
    last = hist["round"].max()
    latest = hist[hist["round"] == last][["round", "as_of", "matches_played", "team"]].merge(
        summ[["team", "expected_points", "title_pct", "top4_pct", "top6_pct", "relegation_pct"]], on="team")
    hist = pd.concat([hist[hist["round"] < last], latest], ignore_index=True).round(2)
    hist.to_csv(OUT / "odds_history.csv", index=False)

    # How well did our pre-match chances match the bookmakers on games already played?
    if {"AvgH", "AvgD", "AvgA"} <= set(current.columns):
        print(f"  (bookmaker odds available for {current.AvgH.notna().sum()} played matches)")

    print(f"Season Predictor: {len(current)} matches played (to {current.date.max().date()}), "
          f"{len(rem)} remaining, {N_SIMS:,} simulations.")
    print(summ[["team", "points_now", "expected_points", "title_pct", "top4_pct", "relegation_pct"]]
          .round(1).to_string(index=False))
    print(f"Promoted-team starting rating: attack {pp[0]:+.2f}, defence {pp[1]:+.2f}")

    if do_backtest:
        games_in = int(summ.played.min())
        print(f"Backtest (same method, {games_in} games into each past season):")
        bt = backtest(history, games_in=games_in)
        bt.to_csv(OUT / "backtest.csv", index=False)


if __name__ == "__main__":
    import sys
    run(do_backtest="--no-backtest" not in sys.argv)
