"""Section 6: money, audience, occupancy and forecast in depth. Every figure is queried live."""
from datetime import timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from admin.shared import BLUE, GOLD, RANGES, bars, chart, csv_button, grouped, heading, heat, paise, percent, rupees
from models import forecast
from services import analytics, catalogue

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _lines(money, first, last):
    """Tickets a day for the films you compare: at most three, so that every line stays readable."""
    ranking = money.groupby("movie_name")["ticket_count"].sum().sort_values(ascending=False)
    chosen = st.multiselect("Compare films", list(ranking.index), default=list(ranking.index[:3]), max_selections=3)
    days, figure = pd.date_range(first, last).date, go.Figure()
    for film, colour in zip(sorted(chosen), (GOLD, BLUE, "#d0573a")):
        sums = money[money["movie_name"] == film].groupby("date")["ticket_count"].sum().reindex(days, fill_value=0)
        figure.add_scatter(x=list(days), y=sums.values, name=film, mode="lines", line=dict(color=colour, width=2.5, shape="spline", smoothing=.4),
                           hovertemplate="%{y} tickets")
    figure.update_layout(hovermode="x unified")
    figure.update_xaxes(type="date", tickformat="%d %b", hoverformat="%a %d %b")
    figure.update_yaxes(rangemode="tozero")
    chart(figure, 330, legend=True, key="compare")


def _money(money, first, last, theatre_ids, since):
    left, right = st.columns(2, gap="medium")
    with left.container(key="ct-panel-a1"):
        heading("Films against each other", "Tickets sold per day.")
        _lines(money, first, last)
    with right.container(key="ct-panel-a2"):
        heading("Collection by theatre")
        halls = money.groupby("theatre")["collection"].sum().sort_values(ascending=False)
        bars([n.replace("CineTrack ", "") for n in halls.index], halls.values, "%{y}: ₹%{x:,.0f}", horizontal=True, text=[rupees(round(v)) for v in halls.values])
    left, middle, right = st.columns(3, gap="medium")
    with left.container(key="ct-panel-a3"):
        heading("Seat categories", "Tickets sold. Point at a bar for the money.")
        seats = analytics.category_performance(theatre_ids, since)
        bars(seats["category"], seats["tickets"], "%{y}: %{x} tickets, %{customdata}", horizontal=True,
             text=[grouped(t) for t in seats["tickets"]], detail=[rupees(round(v)) for v in seats["ticket_value"]])
    with middle.container(key="ct-panel-a4"):
        heading("Food and drinks", "Items sold. Point at a bar for the money.")
        food = analytics.food_sales(theatre_ids, since)
        if food:
            bars([f["name"] for f in food], [f["sold"] for f in food], "%{y}: %{x} sold, %{customdata}", horizontal=True,
                 text=[grouped(f["sold"]) for f in food], detail=[paise(f["money"]) for f in food])
        else:
            st.info("No food sold yet.")
    with right.container(key="ct-panel-a5"):
        heading("How people pay", "Successful online payments.")
        methods = analytics.payment_methods(theatre_ids, since)
        if methods:
            names = {"upi": "UPI", "card": "Card", "netbanking": "Net banking", "wallet": "Wallet"}
            bars([names.get(m["method"], m["method"].title()) for m in methods], [m["payments"] for m in methods], "%{y}: %{x} payments", horizontal=True,
                 text=[grouped(m["payments"]) for m in methods])
        else:
            st.info("No online payments yet.")


def _people(money):
    visits = money.groupby("customer_key").agg(Customer=("customer_name", "last"), Bookings=("booking_id", "count"), Tickets=("ticket_count", "sum"),
                                               Spent=("collection", "sum"), Last=("date", "max"), Film=("movie_name", lambda s: s.value_counts().index[0]))
    again = 100 * (visits["Bookings"] > 1).mean() if len(visits) else 0
    left, right = st.columns([1.5, 1], gap="medium")
    with left.container(key="ct-panel-b1"):
        heading("Your best customers", f"{grouped(len(visits))} customers in this period. {again:.0f}% of them booked more than once.")
        table = visits.sort_values("Spent", ascending=False).head(200).rename(columns={"Last": "Last booking", "Film": "Books most"})
        st.dataframe(table, hide_index=True, height=392, column_config={
            "Spent": st.column_config.ProgressColumn("Spent", format="₹%d", min_value=0, max_value=float(max(1, table["Spent"].max())))})
        csv_button(table, "customers")
    with right.container(key="ct-panel-b2"):
        heading("Group size", "Tickets in one booking.")
        sizes = money["ticket_count"].clip(upper=8).value_counts().sort_index()
        bars(["8 or more" if n == 8 else str(n) for n in sizes.index], sizes.values, "%{x} tickets: %{y} bookings", height=190)
        heading("Hour of booking")
        hours = money.groupby("hour").size().reindex(range(24), fill_value=0)
        bars([f"{h:02d}" for h in hours.index], hours.values, "%{x}:00: %{y} bookings", height=190)


def _occupancy(shows):
    if shows.empty:
        st.info("No shows in this period.")
        return
    left, right = st.columns([1, 1.25], gap="medium")
    with left.container(key="ct-panel-c1"):
        heading("Fullness by weekday and start time")
        frame = shows.assign(hour=shows["show_time"].str[:2].astype(int), weekday=pd.to_datetime(shows["show_date"]).dt.dayofweek)
        grid = frame.pivot_table(index="weekday", columns="hour", values=["sold", "capacity"], aggfunc="sum")
        share = (100 * grid["sold"] / grid["capacity"]).reindex(range(7))
        heat(share.values, DAYS, [f"{h % 12 or 12} {'am' if h < 12 else 'pm'}" for h in share.columns], "%{y}, %{x}: %{z:.1f}% full", "% full", 420, key="fullness")
    with right.container(key="ct-panel-c2"):
        heading("Every show", "Fullest first.")
        table = shows.sort_values("occupancy", ascending=False)[["show_date", "show_time", "movie", "theatre", "screen", "sold", "capacity", "occupancy"]]
        view = table.assign(when=pd.to_datetime(table["show_date"] + " " + table["show_time"]), hall=table["theatre"].str.replace("CineTrack ", "") + ", " + table["screen"])
        st.dataframe(view[["when", "movie", "hall", "occupancy", "sold"]], hide_index=True, height=392, column_config={
            "when": st.column_config.DatetimeColumn("Show", format="ddd D MMM, h:mm a"), "movie": "Film", "hall": "Screen", "sold": "Tickets",
            "occupancy": st.column_config.ProgressColumn("Full", min_value=0, max_value=100, format="%.0f%%")})
        csv_button(table, "occupancy")


def _forecast(theatre_ids):
    heading("Demand forecast", "Tickets expected for each upcoming show, learned from your finished shows.")
    result = forecast.forecast(theatre_ids)
    if not result["ready"]:
        st.info(result["message"])
        return
    st.write(f"Trained on {result['trained_on']} completed shows. On the most recent fifth it was off by "
             f"{result['error']:.1f} tickets per show; always guessing the average is off by {result['baseline']:.1f}.")
    if result["error"] >= result["baseline"]:
        st.warning("The model does no better than the average yet, so do not rely on it.")
    st.dataframe(result["shows"][["show_date", "show_time", "movie", "theatre", "sold", "predicted", "capacity"]], hide_index=True)


def render(actor, theatre_ids):
    if not theatre_ids:
        st.info("Register a theatre first.")
        return
    label = st.segmented_control("Period", list(RANGES), default="Last 30 days", key="deep_range", label_visibility="collapsed") or "Last 30 days"
    days, today = RANGES[label], catalogue.today()
    since = int(pd.Timestamp(today - timedelta(days=days - 1), tz=str(config.TIMEZONE)).timestamp()) if days else 0
    numbers = analytics.summary(theatre_ids, since)
    row = st.columns(5)
    row[0].metric("Online tickets", grouped(numbers["tickets"]))
    row[1].metric("Online bookings", grouped(numbers["bookings"]))
    row[2].metric("Net revenue", rupees(round(numbers["revenue"])))
    row[3].metric("Cancellation rate", percent(numbers["cancellation_rate"]))
    row[4].metric("Payment success", percent(numbers["payment_success_rate"]))
    st.caption("Online bookings in this period. Tickets exclude cancellations; revenue is verified payments minus refunds, with food, fees and tax."
               + (" Includes simulated or test payments." if numbers["simulated_revenue"] or numbers["test_revenue"] else ""))
    sales, shows = analytics.sales(theatre_ids), analytics.occupancy(theatre_ids)
    active = sales[sales["is_cancelled"] == 0]
    first = today - timedelta(days=days - 1) if days else min([d for d in active["date"] if d.year > 2000], default=today)
    first = min(first, today - timedelta(days=6))
    money = active[active["date"] >= first] if days else active
    if money.empty:
        st.info("Charts appear after the first confirmed booking.")
        return
    earned, people, full, ahead = st.tabs(["Money", "Audience", "Occupancy", "Forecast"])
    with earned:
        _money(money, first, today, theatre_ids, since)
    with people:
        _people(money)
    with full:
        _occupancy(shows[shows["show_date"] >= first.isoformat()])
    with ahead.container(key="ct-panel-d1"):
        _forecast(theatre_ids)
