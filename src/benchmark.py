"""Step 5: tougher tests for the Season Predictor.

Run:  python src/benchmark.py

1. Model vs the bookmakers (2015/16 to 2025/26). Before every round of every past
   season, the model is refitted using only results up to that point, then predicts
   that round's matches. Its win/draw/loss chances are compared with the average
   bookmaker odds (from football-data.co.uk, saved in data/manual/football-data/).
   The bookmakers are a very tough benchmark: their odds are set just before each
   match, with team news the model doesn't have.

2. Does xG help? (2026/27 only: older files don't include xG.) Same round-by-round
   test on this season, with match results replaced by a mix of goals and xG.

Writes data/processed/predictions/benchmark.csv
"""
import numpy as np
import pandas as pd

import predict as P
from config import PROCESSED, RAW

FD = RAW.parent / "manual" / "football-data"
OUT = PROCESSED / "predictions"
NAMES = dict(P.DISPLAY)


def load_odds() -> pd.DataFrame:
    frames = []
    for f in sorted(FD.glob("E0-*.csv")):
        d = pd.read_csv(f, encoding="latin-1").dropna(subset=["HomeTeam"])
        h, dr, a = (("AvgH", "AvgD", "AvgA") if "AvgH" in d else ("BbAvH", "BbAvD", "BbAvA"))
        p = 1 / d[[h, dr, a]].astype(float)
        p = p.div(p.sum(axis=1), axis=0)            # remove the bookmakers' margin
        frames.append(pd.DataFrame({
            "date": pd.to_datetime(d.Date, dayfirst=True, format="mixed"),
            "home_team": d.HomeTeam.map(NAMES).fillna(d.HomeTeam),
            "away_team": d.AwayTeam.map(NAMES).fillna(d.AwayTeam),
            "mkt_h": p.iloc[:, 0].values, "mkt_d": p.iloc[:, 1].values, "mkt_a": p.iloc[:, 2].values}))
    return pd.concat(frames, ignore_index=True)


def outcome(r) -> int:
    return 0 if r.home_goals > r.away_goals else 1 if r.home_goals == r.away_goals else 2


def round_by_round(allm, season, teams, prior, first_round=4):
    """Refit before every round of `season` and predict that round."""
    this = allm[allm.season == season].sort_values("date")
    tv = pd.concat([this[["date", "home_team"]].rename(columns={"home_team": "t"}),
                    this[["date", "away_team"]].rename(columns={"away_team": "t"})]).sort_values("date")
    tv["n"] = tv.groupby("t").cumcount() + 1
    rows = []
    max_round = int(tv.groupby("t").n.max().min())
    for k in range(first_round, max_round + 1):
        start = tv[tv.n == k - 1].date.max() + pd.Timedelta(days=1)     # after round k-1 is complete
        end = tv[tv.n == k].date.max() + pd.Timedelta(days=1)
        model = P.fit(allm, start, teams, prior)
        for _, r in this[(this.date >= start) & (this.date < end)].iterrows():
            ph, pdw, pa = P.outcome_probs(*P.expected_goals(model, r.home_team, r.away_team))
            rows.append({"season": season, "round": k, "date": r.date, "home_team": r.home_team,
                         "away_team": r.away_team, "outcome": outcome(r),
                         "mod_h": ph, "mod_d": pdw, "mod_a": pa})
    return pd.DataFrame(rows)


def logloss(df, prefix):
    p = df[[f"{prefix}_h", f"{prefix}_d", f"{prefix}_a"]].to_numpy()
    return float(-np.log(p[np.arange(len(df)), df.outcome.to_numpy()]).mean())


def market_test(history) -> pd.DataFrame:
    odds = load_odds()
    out = []
    for s in sorted(history.season.unique())[1:]:
        teams = sorted(set(history[history.season == s].home_team))
        prior, _ = P.priors_for(history, s, teams)
        r = round_by_round(history, s, teams, prior, first_round=4)
        r = r.merge(odds, on=["date", "home_team", "away_team"], how="inner")
        base = np.array([0.455, 0.24, 0.305])
        r["base_h"], r["base_d"], r["base_a"] = base
        out.append({"season": s, "matches": len(r), "logloss_model": logloss(r, "mod"),
                    "logloss_bookmakers": logloss(r, "mkt"), "logloss_naive": logloss(r, "base"),
                    "accuracy_model": float((r[["mod_h", "mod_d", "mod_a"]].to_numpy().argmax(1) == r.outcome).mean()),
                    "accuracy_bookmakers": float((r[["mkt_h", "mkt_d", "mkt_a"]].to_numpy().argmax(1) == r.outcome).mean())})
        print(f"  {s}: model {out[-1]['logloss_model']:.3f} | bookmakers {out[-1]['logloss_bookmakers']:.3f} "
              f"| naive {out[-1]['logloss_naive']:.3f}  ({len(r)} matches)")
    return pd.DataFrame(out)


def xg_test(history, current) -> pd.DataFrame:
    teams = sorted(set(current.home_team) | set(current.away_team))
    rows = []
    for w in [0.0, 0.5, 1.0]:
        cur = current.copy()
        cur["home_goals"] = (1 - w) * cur.home_goals + w * cur.HxG
        cur["away_goals"] = (1 - w) * cur.away_goals + w * cur.AxG
        allm = pd.concat([history, cur[history.columns]], ignore_index=True)
        prior, _ = P.priors_for(allm, P.CURRENT_SEASON, teams)
        r = round_by_round(allm, P.CURRENT_SEASON, teams, prior, first_round=4)
        # score against real results, not xG
        real = current[["date", "home_team", "away_team", "home_goals", "away_goals"]].copy()
        real["outcome"] = real.apply(outcome, axis=1)
        r = r.drop(columns="outcome").merge(real[["date", "home_team", "away_team", "outcome"]],
                                            on=["date", "home_team", "away_team"])
        mk = current[["date", "home_team", "away_team", "AvgH", "AvgD", "AvgA"]].copy()
        p = 1 / mk[["AvgH", "AvgD", "AvgA"]]
        p = p.div(p.sum(axis=1), axis=0)
        mk["mkt_h"], mk["mkt_d"], mk["mkt_a"] = p.AvgH, p.AvgD, p.AvgA
        r = r.merge(mk.drop(columns=["AvgH", "AvgD", "AvgA"]), on=["date", "home_team", "away_team"])
        if w == 0.0:
            keep = r.merge(real[["date", "home_team", "away_team", "home_goals", "away_goals"]],
                           on=["date", "home_team", "away_team"])
            p = keep[["mod_h", "mod_d", "mod_a"]].to_numpy(); q = keep[["mkt_h", "mkt_d", "mkt_a"]].to_numpy()
            idx = np.arange(len(keep)); o = keep.outcome.to_numpy()
            keep["model_chance_of_result"] = p[idx, o]
            keep["bookmaker_chance_of_result"] = q[idx, o]
            keep.round({c: 4 for c in keep.select_dtypes("number").columns}).to_csv(
                OUT / "benchmark_matches_current.csv", index=False)
        rows.append({"xg_weight": w, "matches": len(r), "logloss_model": logloss(r, "mod"),
                     "logloss_bookmakers": logloss(r, "mkt")})
        print(f"  xG weight {w:.1f}: model {rows[-1]['logloss_model']:.3f} "
              f"(bookmakers {rows[-1]['logloss_bookmakers']:.3f}, {len(r)} matches)")
    return pd.DataFrame(rows)


if __name__ == "__main__":
    history = P.load_history()
    current = P.load_current()
    print("Model vs bookmakers, round by round (log loss: lower is better):")
    m = market_test(history)
    print(m.mean(numeric_only=True).round(3).to_string())
    print("Does xG help? (2026/27, rounds 4 onwards)")
    x = xg_test(history, current)
    OUT.mkdir(parents=True, exist_ok=True)
    m.round(4).to_csv(OUT / "benchmark_bookmakers.csv", index=False)
    x.round(4).to_csv(OUT / "benchmark_xg.csv", index=False)
