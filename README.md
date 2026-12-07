# Premier League Pulse ⚽📊

**What actually drives success in the Premier League — money, youth, stability or the manager? And who wins this season?**

An end-to-end analytics project covering every Premier League season from **2014/15 to 2025/26** (240 team-seasons, 4,560 matches). It combines match results with squad, transfer and manager data to answer business-style questions and power three interactive dashboards.

[![Open the live dashboard](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://pl-tracker-srinath-8keccaagskcutxicsgvjqu.streamlit.app)

**👉 Live dashboard: [pl-tracker-srinath-8keccaagskcutxicsgvjqu.streamlit.app](https://pl-tracker-srinath-8keccaagskcutxicsgvjqu.streamlit.app)**

> ✅ **Status:** all three dashboards live: League Overview, Team Comparison and Season Predictor (2026/27).

---

## The questions

1. **Does money buy points?** How strongly does squad value and transfer spend predict where a team finishes, and who gets the most out of their budget?
2. **Does youth matter?** Do younger squads (appearance-weighted age) perform differently from older ones?
3. **Do managers make a difference?** Is the "new manager bounce" real, or is it just bad luck evening out?
4. **How do teams compare across eras?** Is this year's champion better than Liverpool 2019/20? (Spending is compared *relative to its season* so different eras are comparable.)
5. **Who will win this season?** Title, top-4 and relegation odds from 10,000 simulated seasons.

## Dashboards (Streamlit, free)

| Dashboard | What it shows |
|---|---|
| **Team Comparison** | Any team + season vs any other team + season: 25+ measures side by side with the gap on each; game-by-game points race; a percentile profile against all 240 team-seasons; the 3 most similar teams in history and how they finished; a plain-English summary |
| **League Overview** | Season filter; spending vs points; age vs points; growth trends by club; efficiency ranking; manager changes; competitive balance; promoted teams; the COVID "no fans" season |
| **Season Predictor** | Title / top-4 / relegation odds, updated each gameweek; which factors matter most (SHAP) |

## Season Predictor: how it works

1. **Team ratings:** every club gets an attack and a defence rating, fitted to recent Premier League results with recent matches counting most (a four-month-old match counts half as much as one played this week).
2. **Starting point from squad value:** before results build up, ratings lean towards what last season's squad value (vs the league average) suggests. Promoted clubs start from what promoted teams have typically looked like. The link between squad value and ratings is learned only from earlier seasons.
3. **Simulation:** every remaining match is played out 10,000 times with random Poisson scorelines, with a little extra randomness in team strength because ratings are estimates.
4. **Backtest:** the same method, run from the same point of every season since 2015/16 (as many games in as the current season), using only the information available then:

| | 8 games in | 13 games in | Simple baseline |
|---|---|---|---|
| Final points, average error per team | **6.9** | **6.3** | 11.5 / 7.9 (keep the current pace) |
| Final position, average error | **2.2 places** | **2.1 places** | – |
| Title-odds error (Brier score) | **0.54** | **0.37** | 0.95 (every club equal) |
| Relegation-odds error (Brier score) | **1.24** | **1.36** | 2.55 (every club equal) |
| Relegated teams in its predicted bottom 3 | **2.1 of 3** | **1.9 of 3** | – |

Adding squad value improved the backtest: points error 7.13 → 6.93 (8 games in) and 6.38 → 6.24 (13 games in), with better match predictions (log loss 0.981 → 0.977).

### Model vs the bookmakers (`src/benchmark.py`)
Refitted before every round of every season since 2015/16 and compared with average bookmaker odds (football-data.co.uk) on ~3,800 matches:

| | Log loss (lower is better) | Right result picked |
|---|---|---|
| Simple guess (base rates) | 1.066 | – |
| **This model** | **0.973** | **53.7%** |
| Bookmakers | 0.959 | 54.9% |

The model closes about 88% of the gap between a simple guess and the bookmakers, without team news or injuries. xG is only available from 2026/27; on this season's first 100 matches, mixing xG into the ratings changed log loss by under 0.003 (not enough evidence), so the model uses goals only for now.

### Automatic updates
A GitHub Actions workflow (`.github/workflows/update-predictions.yml`) runs every day at 06:30 UTC: it downloads the latest results from football-data.co.uk and, if there are new matches, re-runs `src/predict.py` and commits the new predictions. Streamlit Cloud then updates the live app by itself. To update immediately: **Actions → Update predictions → Run workflow**.

To run it by hand instead:
```bash
curl -L -o data/manual/season-2627.csv https://www.football-data.co.uk/mmz4281/2627/E0.csv
python src/predict.py
```
The "how the odds have changed" chart is rebuilt round by round on every run.

## Headline findings

- **Squad value explains a lot:** correlation of 0.77 between points and squad value relative to the season average (2014/15–2024/25).
- **Age barely matters on its own:** correlation of −0.10 between points and appearance-weighted age.
- **Stability matters:** teams that keep their players do better (correlation 0.44 between points and the share of appearances by returning players).
- **Home advantage vanished without fans:** in 2020/21, home teams averaged *fewer* points per game than away teams (−0.07 PPG gap vs +0.45 in 2014/15).
- **Promoted teams:** only 16 of 33 survived their first season.
- **The "new manager bounce" is mostly luck:** teams whose manager left mid-season improved by 0.45 points per game over the next 10 games, but clubs on equally bad runs that *kept* their manager improved by 0.39 anyway. About 87% of the bounce is a bad run evening out (regression to the mean).

## Project structure

```
premier-league-pulse/
├── app.py                 # Streamlit entry point (streamlit run app.py)
├── views/                 # dashboard pages
│   ├── home.py
│   ├── league_overview.py
│   ├── team_comparison.py
│   └── season_predictor.py
├── src/
│   ├── config.py          # seasons, sources, team name mapping
│   ├── fetch_data.py      # Step 1: download raw data
│   ├── build_dataset.py   # Step 2: build the clean tables
│   ├── managers.py        # managerial changes worked out from match records
│   ├── analysis.py        # Step 3: manager-bounce comparison
│   ├── predict.py         # Step 4: Season Predictor (ratings, simulation, backtest)
│   └── ui.py              # shared dashboard helpers (colours, charts)
├── data/
│   ├── raw/               # downloaded files (not in git: ~300 MB)
│   ├── manual/            # Wikipedia manager details (how each manager left)
│   └── processed/         # clean tables used by the dashboards
├── DATA_DICTIONARY.md
└── requirements.txt
```

## How to run

```bash
pip install -r requirements.txt
python src/fetch_data.py      # downloads ~300 MB, a few minutes
python src/build_dataset.py   # builds data/processed/
python src/analysis.py        # manager-bounce comparison
python src/predict.py         # Season Predictor + backtest
python src/benchmark.py       # model vs bookmakers, xG test
streamlit run app.py          # opens the dashboard in your browser
```

The processed data is already in the repo, so to just view the dashboard you only need the first and last lines.

## Data sources

| Data | Source | Coverage |
|---|---|---|
| Match results, shots | [football-data.co.uk](https://www.football-data.co.uk/) via [datasets/football-datasets](https://github.com/datasets/football-datasets) | 2014/15–2025/26, complete |
| Squads, ages, market values, transfers | [Transfermarkt](https://www.transfermarkt.com/) via [salimt/football-datasets](https://github.com/salimt/football-datasets) | 2014/15–2024/25 complete; 2025/26 early season only |
| Managers and managerial changes | Transfermarkt match records ([dcaribou/transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets)): the manager in charge of each team in every match | All seasons, every match |
| 2026/27 results so far (Season Predictor) | [football-data.co.uk](https://www.football-data.co.uk/), saved in `data/manual/season-2627.csv` | Updated by re-downloading |
| How each manager left (sacked, resigned…) | Wikipedia season pages, saved in `data/manual/` | All seasons |

### How the data was checked
- **Results:** all 4,560 match scores and dates agree exactly between football-data.co.uk and Transfermarkt's match records.
- **Managers:** managerial changes are worked out from the match records (whoever was in charge of each game), not typed in by hand. 94 of 95 departure dates on Wikipedia fall between the outgoing manager's last game and the next game; the end-of-season manager agrees with Transfermarkt for 98 of 99 team-seasons with a change (the one exception is a naming difference).
- **What counts as a managerial departure:** a manager who led the team (started the season or lasted 5+ games) and did not return that season. A coach standing in for one game while the manager was ill, and caretakers who covered 1–4 games, are not counted as separate changes.

## Method notes and limitations

- **Spending power = squad market value** (Transfermarkt, at 1 September of each season), plus transfer spend. Reliable free wage data does not exist for all clubs and seasons, so wages are not used. All money is in **euros (€)**.
- **Cross-era comparisons** use relative measures (`squad_value_vs_avg`, `spend_rank`) because transfer prices have inflated sharply since 2014.
- **Age** is weighted by league appearances, so a teenager who never plays does not make a squad look younger. (Transfermarkt minutes data is incomplete, so appearances are used instead.)
- **2025/26 squad metrics** (age, value, stability) come from a data snapshot taken a few weeks into that season. Results for 2025/26 are complete.
- **Shots and shots on target** stand in for expected goals (xG), as free xG data could not be included reliably.
- **Points deductions** (Everton −8 and Nottingham Forest −4 in 2023/24) are applied to the final table.
