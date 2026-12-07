"""Season Predictor: title, top-4 and relegation odds for the current season."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui import DATA, GRID, INK, LINE, MUTED, SERIES, SURFACE, footer, insight, style

P = DATA / "predictions"
odds = pd.read_csv(P / "current_odds.csv")
ratings = pd.read_csv(P / "team_ratings.csv")
fixtures = pd.read_csv(P / "remaining_fixtures.csv")
dist = pd.read_csv(P / "position_probabilities.csv").set_index("team")
backtest = pd.read_csv(P / "backtest.csv")
history = pd.read_csv(P / "odds_history.csv")
bench = pd.read_csv(P / "benchmark_bookmakers.csv") if (P / "benchmark_bookmakers.csv").exists() else None
bench_xg = pd.read_csv(P / "benchmark_xg.csv") if (P / "benchmark_xg.csv").exists() else None

as_of = pd.to_datetime(odds.as_of.iloc[0])
played = int(odds.matches_played.iloc[0])

st.title("Season Predictor")
st.caption(f"2026/27, after {played} of 380 matches (results up to {as_of:%-d %B %Y}). "
           "Every remaining match is simulated 10,000 times. Updates automatically every day.")

fav = odds.sort_values("title_pct").iloc[-1]
second = odds.sort_values("title_pct").iloc[-2]
risk = odds.sort_values("relegation_pct").iloc[-1]
c1, c2, c3 = st.columns(3)
c1.metric("Title favourite", f"{fav.team}", f"{fav.title_pct:.0f}% chance", delta_color="off", delta_arrow="off")
c2.metric("Closest challenger", f"{second.team}", f"{second.title_pct:.0f}% chance", delta_color="off",
          delta_arrow="off")
c3.metric("Most at risk of relegation", f"{risk.team}", f"{risk.relegation_pct:.0f}% chance",
          delta_color="off", delta_arrow="off")

tab_odds, tab_finish, tab_matches, tab_strength, tab_trust = st.tabs(
    ["🏆 Odds", "📊 Final table", "📅 Match odds", "⚔️ Team strength", "✅ Can you trust it?"])

# ------------------------------------------------------------------ odds table
with tab_odds:
    st.subheader("Title, top 4 and relegation chances",
                 help="Share of the 10,000 simulated seasons in which each club finishes 1st, "
                      "in the top 4, or in the bottom 3.")
    t = odds.copy()
    t["Predicted points"] = t.apply(
        lambda r: f"{r.expected_points:.0f}  ({r.points_low:.0f}–{r.points_high:.0f})", axis=1)
    st.dataframe(
        t[["team", "played", "points_now", "Predicted points", "title_pct", "top4_pct", "relegation_pct"]],
        hide_index=True, width="stretch", height=740,
        column_config={
            "team": "Club", "played": "Played", "points_now": "Points now",
            "Predicted points": st.column_config.TextColumn(
                help="Average final points across the simulations; in brackets, the range "
                     "that covers 8 in 10 simulated seasons."),
            "title_pct": st.column_config.ProgressColumn("Title", format="%.1f%%", min_value=0, max_value=100),
            "top4_pct": st.column_config.ProgressColumn("Top 4", format="%.1f%%", min_value=0, max_value=100),
            "relegation_pct": st.column_config.ProgressColumn("Relegation", format="%.1f%%",
                                                              min_value=0, max_value=100),
        })
    top2 = odds.nlargest(2, "title_pct")
    likely_down = odds[odds.relegation_pct >= 33].sort_values("relegation_pct", ascending=False)
    txt = (f"**{top2.iloc[0].team}** ({top2.iloc[0].title_pct:.0f}%) and **{top2.iloc[1].team}** "
           f"({top2.iloc[1].title_pct:.0f}%) are the clear title contenders. ")
    if len(likely_down):
        txt += ("At the bottom, " + ", ".join(f"**{r.team}** ({r.relegation_pct:.0f}%)"
                                             for _, r in likely_down.iterrows())
                + " have at least a one-in-three chance of going down.")
    insight(txt)

# ------------------------------------------------------------------ final table
with tab_finish:
    st.subheader("Predicted final points",
                 help="The dot is the average across all simulations; the bar covers 8 in 10 simulated "
                      "seasons; the hollow marker is the points the club has right now.")
    d = odds.sort_values("expected_points")
    fig = go.Figure()
    for _, r in d.iterrows():
        fig.add_shape(type="line", x0=r.points_low, x1=r.points_high, y0=r.team, y1=r.team,
                      line=dict(color="#22324a", width=8), layer="below")
    fig.add_trace(go.Scatter(x=d.points_now, y=d.team, mode="markers", name="Points now",
                             marker=dict(size=10, symbol="circle-open", color=MUTED, line=dict(width=2)),
                             hovertemplate="<b>%{y}</b><br>Points now: %{x}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=d.expected_points, y=d.team, mode="markers", name="Predicted final points",
        marker=dict(size=12, color=SERIES[0], line=dict(width=1.5, color="#000")),
        customdata=d[["points_low", "points_high"]],
        hovertemplate="<b>%{y}</b><br>Predicted: %{x:.0f} points<br>Likely range: "
                      "%{customdata[0]:.0f}–%{customdata[1]:.0f}<extra></extra>"))
    fig.update_xaxes(title="Points", showgrid=True, gridcolor=GRID)
    fig.update_yaxes(showgrid=False)
    st.plotly_chart(style(fig, 680), width="stretch")

    st.subheader("Where will each club finish?",
                 help="Chance of finishing in each position. Darker blue = more likely.")
    order = odds.sort_values("expected_position").team
    z = dist.loc[order].values
    fig = go.Figure(go.Heatmap(
        z=z, x=list(range(1, 21)), y=list(order),
        colorscale=[[0, SURFACE], [0.02, "#0d366b"], [0.25, "#1c5cab"], [0.6, "#3987e5"], [1, "#9ec5f4"]],
        zmin=0, zmax=max(60, float(z.max())), xgap=2, ygap=2, showscale=False,
        hovertemplate="<b>%{y}</b><br>Finish %{x}: %{z:.1f}%<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(title="Final position", side="top", showgrid=False, ticks="", dtick=1)
    for x0 in (4.5, 17.5):
        fig.add_vline(x=x0, line=dict(color=MUTED, width=1, dash="dot"))
    st.plotly_chart(style(fig, 640, legend=False), width="stretch")
    st.caption("Dotted lines mark the top-4 and relegation cut-offs.")

# ------------------------------------------------------------------ match odds
with tab_matches:
    st.subheader("Chances for every remaining match",
                 help="Win/draw/loss chances from each team's attack and defence ratings, "
                      "including home advantage.")
    club = st.selectbox("Club", sorted(odds.team), index=sorted(odds.team).index(fav.team))
    f = fixtures[(fixtures.home_team == club) | (fixtures.away_team == club)].copy()
    f["Opponent"] = np.where(f.home_team == club, f.away_team, f.home_team)
    f["Venue"] = np.where(f.home_team == club, "Home", "Away")
    f["Win"] = np.where(f.home_team == club, f.home_win_pct, f.away_win_pct)
    f["Draw"] = f.draw_pct
    f["Lose"] = np.where(f.home_team == club, f.away_win_pct, f.home_win_pct)
    f["Expected score"] = np.where(
        f.home_team == club,
        f.home_xg.map("{:.1f}".format) + " – " + f.away_xg.map("{:.1f}".format),
        f.away_xg.map("{:.1f}".format) + " – " + f.home_xg.map("{:.1f}".format))
    f = f.sort_values("Win")
    st.dataframe(f[["Opponent", "Venue", "Win", "Draw", "Lose", "Expected score"]], hide_index=True,
                 width="stretch", height=min(38 * (len(f) + 1), 1100),
                 column_config={
                     "Win": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                     "Draw": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                     "Lose": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                     "Expected score": st.column_config.TextColumn(
                         help=f"Expected goals for {club} – opponent."),
                 })
    hardest = f.iloc[0]
    easiest = f.iloc[-1]
    insight(f"{club}'s hardest remaining game: **{hardest.Opponent} ({hardest.Venue.lower()})**, "
            f"{hardest.Win:.0f}% chance of winning. Easiest: **{easiest.Opponent} "
            f"({easiest.Venue.lower()})**, {easiest.Win:.0f}%. Fixtures are listed hardest first; "
            "dates aren't in the data yet.")

# ------------------------------------------------------------------ team strength
with tab_strength:
    st.subheader("Attack vs defence",
                 help="Goals each club would score and concede per game against an average Premier "
                      "League team on a neutral pitch. Recent matches count most.")
    r = ratings.merge(odds[["team", "expected_position"]], on="team")
    fig = go.Figure()
    for promoted, name, colour, sym in [(False, "Clubs from last season", SERIES[0], "circle"),
                                        (True, "Promoted this season", SERIES[1], "square")]:
        g = r[r.promoted == promoted]
        fig.add_trace(go.Scatter(
            x=g.goals_scored_per_game, y=g.goals_conceded_per_game, mode="markers+text", name=name,
            text=g.team, textposition="top center", textfont=dict(size=11, color=MUTED),
            marker=dict(size=12, color=colour, symbol=sym, line=dict(width=1.5, color="#000")),
            hovertemplate="<b>%{text}</b><br>Scores %{x:.2f} per game<br>Concedes %{y:.2f} per game"
                          "<extra></extra>"))
    fig.update_xaxes(title="Goals scored per game (further right = better attack)", showgrid=True,
                     gridcolor=GRID)
    fig.update_yaxes(title="Goals conceded per game (higher up = better defence)", autorange="reversed")
    st.plotly_chart(style(fig, 620), width="stretch")
    best_att = r.loc[r.goals_scored_per_game.idxmax()]
    best_def = r.loc[r.goals_conceded_per_game.idxmin()]
    insight(f"Best attack: **{best_att.team}** ({best_att.goals_scored_per_game:.2f} goals per game). "
            f"Best defence: **{best_def.team}** ({best_def.goals_conceded_per_game:.2f} conceded per game). "
            "Ratings start from each squad's value (promoted clubs from a typical promoted team) and move as "
            "their results come in.")

# ------------------------------------------------------------------ trust
with tab_trust:
    st.subheader("How did this method do in past seasons?",
                 help=f"The exact same method was run from {int(backtest.games_in.iloc[0])} games into "
                      "every season since 2015/16 (the same point as this season now), "
                      "using only the results available at that point, then compared with how the "
                      "season really ended.")
    m = backtest.mean(numeric_only=True)
    k1, k2, k3 = st.columns(3)
    k1.metric("Final points, average error", f"{m.mae_points_model:.1f} pts",
              f"vs {m.mae_points_pace:.1f} for 'keep the current pace'", delta_color="off",
              delta_arrow="off")
    k2.metric("Final position, average error", f"{m.mae_position_model:.1f} places")
    k3.metric("Relegated teams it had in its bottom 3", f"{m.relegated_in_model_bottom3:.1f} of 3",
              help="Average per season.")
    insight(f"The model's title odds were about **{(1 - m.brier_title_model / m.brier_title_naive):.0%} "
            f"more accurate** than giving every club an equal chance, and its relegation odds about "
            f"**{(1 - m.brier_releg_model / m.brier_releg_naive):.0%} more accurate** (Brier score). "
            f"It isn't magic: Leicester's 2015/16 title got "
            f"{backtest.set_index('season').loc['2015/16', 'champion_title_pct']:.0f}% at this stage. "
            "Big surprises still happen.")
    show = backtest[["season", "champion", "champion_title_pct", "favourite", "favourite_title_pct",
                     "relegated_actual", "relegated_in_model_bottom3", "mae_points_model"]]
    st.dataframe(show.sort_values("season", ascending=False), hide_index=True, width="stretch",
                 height=36 * (len(show) + 1) + 4,
                 column_config={
                     "season": "Season", "champion": "Actual champion",
                     "champion_title_pct": st.column_config.NumberColumn("Their title odds", format="%.0f%%"),
                     "favourite": "Model's favourite",
                     "favourite_title_pct": st.column_config.NumberColumn("Favourite's odds", format="%.0f%%"),
                     "relegated_actual": "Actually relegated",
                     "relegated_in_model_bottom3": st.column_config.NumberColumn("Called correctly", format="%d of 3"),
                     "mae_points_model": st.column_config.NumberColumn("Points error", format="%.1f"),
                 })

    if bench is not None:
        st.subheader("Model vs the bookmakers",
                     help="Before every round of every season since 2015/16, the model was refitted on "
                          "results up to that point and predicted the round. Its win/draw/loss chances are "
                          "compared with the average bookmaker odds (margin removed). Log loss measures how "
                          "surprised a forecast is by what actually happened: lower is better.")
        b = bench.mean(numeric_only=True)
        gap = (b.logloss_naive - b.logloss_model) / (b.logloss_naive - b.logloss_bookmakers)
        k1, k2, k3 = st.columns(3)
        k1.metric("Our model", f"{b.logloss_model:.3f}", f"picks the right result {b.accuracy_model:.0%} of the time",
                  delta_color="off", delta_arrow="off")
        k2.metric("Bookmakers", f"{b.logloss_bookmakers:.3f}",
                  f"right {b.accuracy_bookmakers:.0%} of the time", delta_color="off", delta_arrow="off")
        k3.metric("Simple guess", f"{b.logloss_naive:.3f}", "same chances for every match",
                  delta_color="off", delta_arrow="off")
        txt = (f"Over {int(bench.matches.sum()):,} matches the model closes about **{gap:.0%} of the gap** "
               "between a simple guess and the bookmakers, whose odds are set just before kick-off with "
               "team news the model never sees.")
        if bench_xg is not None:
            base = bench_xg.set_index("xg_weight")
            txt += (f" This season so far ({int(base.matches.iloc[0])} matches) the model scores "
                    f"{base.loc[0.0, 'logloss_model']:.3f} against the bookmakers' "
                    f"{base.loc[0.0, 'logloss_bookmakers']:.3f}. Mixing in xG changed the score by less than "
                    f"{abs(base.logloss_model.max() - base.logloss_model.min()) + 0.001:.3f}, too little to be "
                    "sure it helps, so the model uses goals only for now.")
        insight(txt)

    snaps = history.matches_played.nunique()
    st.subheader("How the odds have changed")
    if snaps < 2:
        st.caption("This is the first prediction of the season. Each time the results file is updated "
                   "and the model re-run, a new point is added here.")
    else:
        top = odds.nlargest(4, "title_pct").team
        fig = go.Figure()
        for i, t in enumerate(top):
            h = history[history.team == t]
            fig.add_trace(go.Scatter(x=h.matches_played, y=h.title_pct, name=t, mode="lines+markers",
                                     line=dict(color=SERIES[i], width=2), marker=dict(size=8)))
        fig.update_xaxes(title="Matches played")
        fig.update_yaxes(title="Title chance (%)", rangemode="tozero")
        st.plotly_chart(style(fig, 380), width="stretch")

with st.expander("How it works"):
    st.markdown("""
1. **Team ratings.** Every club gets an attack rating and a defence rating, fitted to recent Premier
   League results. Recent matches count more: a match from about four months ago counts half as much as
   one played this week.
2. **Starting point.** Before the results speak, each club's ratings lean towards what its squad is
   worth: last season's squad value compared with the league average (a richer squad starts stronger).
   Promoted clubs start from what promoted teams have typically looked like. As results come in, they
   matter more and the starting point matters less. Adding squad value made the backtest more accurate.
3. **Simulation.** Every remaining match is played out 10,000 times with realistic random scorelines
   from those ratings. Each simulated season also varies team strength a little, because ratings are
   estimates. Counting the outcomes gives each club's chances.
4. **Checked against history.** The same method, run from the same point of every past season since
   2015/16, is compared with what actually happened (see *Can you trust it?*).
5. **Always up to date.** Every day a GitHub robot downloads the latest results, re-runs the model and
   updates this page.
""")

footer()
