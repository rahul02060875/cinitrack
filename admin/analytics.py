"""Section 6: interactive analytics. Every figure is queried live."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from admin.shared import RAMP, VIOLET, bars, chart, csv_button, percent, rupees
from models import forecast
from services import analytics


def _heatmap(shows):
    """Average occupancy by weekday and start hour, across shows on sale."""
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    shows = shows.assign(day=pd.to_datetime(shows["show_date"]).dt.day_of_week, hour=shows["show_time"].str[:2] + ":00")
    grid = shows.pivot_table(index="day", columns="hour", values=["sold", "capacity"], aggfunc="sum")
    share = (100 * grid["sold"] / grid["capacity"]).reindex(range(7))
    figure = go.Figure(go.Heatmap(
        z=share.values, x=list(share.columns), y=days, colorscale=RAMP, zmin=0, xgap=2, ygap=2,
        hovertemplate="%{y} %{x}: %{z:.1f}% full<extra></extra>", hoverongaps=False,
        colorbar=dict(title="% full", thickness=12, outlinewidth=0)))
    figure.update_yaxes(autorange="reversed", showgrid=False)
    figure.update_xaxes(showgrid=False, type="category")
    chart(figure, 320)


def _revenue(orders):
    unit = st.segmented_control("Group by", ["Day", "Month"], default="Day", key="rev_unit") or "Day"
    sums = orders.groupby("date" if unit == "Day" else "month")["revenue"].sum()
    if unit == "Day" and len(sums) > 1:
        sums = sums.reindex(pd.date_range(min(sums.index), max(sums.index)).date, fill_value=0)
        figure = go.Figure(go.Scatter(x=list(sums.index), y=sums.values, mode="lines+markers", line=dict(color=VIOLET, width=2),
                                      marker=dict(size=8), hovertemplate="%{x|%d %b}: ₹%{y:,.0f}<extra></extra>"))
        figure.update_layout(hovermode="x")
        figure.update_yaxes(tickprefix="₹", rangemode="tozero")
        chart(figure)
    else:
        bars([str(i) for i in sums.index], sums.values, "%{y}: ₹%{x:,.0f}", horizontal=True, text=[rupees(round(v)) for v in sums.values])


def render(actor, theatre_ids):
    orders, shows = analytics.orders(theatre_ids), analytics.occupancy(theatre_ids)
    numbers = analytics.summary(theatre_ids)
    row = st.columns(5)
    row[0].metric("Tickets sold", f"{numbers['tickets']:,}")
    row[1].metric("Bookings", f"{numbers['bookings']:,}")
    row[2].metric("Net revenue", rupees(round(numbers["revenue"])))
    row[3].metric("Cancellation rate", percent(numbers["cancellation_rate"]))
    row[4].metric("Payment success", percent(numbers["payment_success_rate"]))
    st.caption("Online bookings only. Tickets exclude cancellations; revenue is verified payments minus refunds."
               + (" Includes simulated or test payments." if numbers["simulated_revenue"] or numbers["test_revenue"] else ""))
    if orders.empty:
        st.info("Charts appear after the first confirmed booking.")
        return
    active = orders[orders["status"] != "cancelled"]

    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Movie popularity")
        ranking = active.groupby("movie")["tickets"].sum().sort_values(ascending=False)
        bars(ranking.index, ranking.values, "%{y}: %{x} tickets", horizontal=True, text=[f"{v:,}" for v in ranking.values])
    with right:
        st.subheader("Revenue by theatre")
        by_hall = orders.groupby("theatre")["revenue"].sum().sort_values(ascending=False)
        bars([n.replace("CineTrack Sample: ", "") for n in by_hall.index], by_hall.values, "%{y}: ₹%{x:,.0f}", horizontal=True,
             text=[rupees(round(v)) for v in by_hall.values])

    st.subheader("Revenue over time")
    _revenue(orders)

    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Peak booking hours")
        hours = active.groupby("hour").size().reindex(range(24), fill_value=0)
        bars([f"{h:02d}" for h in hours.index], hours.values, "%{x}:00: %{y} bookings", height=300)
    with right:
        st.subheader("Seat categories")
        seats = analytics.category_performance(theatre_ids)
        bars(seats["category"], seats["tickets"], "%{y}: %{x} tickets", horizontal=True,
             text=[f"{t:,} ({rupees(round(v))})" for t, v in zip(seats["tickets"], seats["ticket_value"])])

    st.subheader("Occupancy by weekday and start time")
    _heatmap(shows)
    st.subheader("Occupancy by show")
    table = shows.sort_values("occupancy", ascending=False)[["show_date", "show_time", "movie", "theatre", "screen", "sold", "capacity", "occupancy"]]
    st.dataframe(table, hide_index=True, height=300, column_config={
        "show_date": "Date", "show_time": "Time", "movie": "Film", "theatre": "Theatre", "screen": "Screen", "sold": "Sold",
        "capacity": "Seats", "occupancy": st.column_config.ProgressColumn("Occupancy", min_value=0, max_value=100, format="%.0f%%")})
    csv_button(table, "occupancy")

    st.subheader("Demand forecast")
    result = forecast.forecast(theatre_ids)
    if not result["ready"]:
        st.info(result["message"])
        return
    st.write(f"Trained on {result['trained_on']} completed shows. On the most recent fifth it was off by "
             f"{result['error']:.1f} tickets per show; always guessing the average is off by {result['baseline']:.1f}.")
    if result["error"] >= result["baseline"]:
        st.warning("The model does no better than the average yet, so do not rely on it.")
    st.dataframe(result["shows"][["show_date", "show_time", "movie", "theatre", "sold", "predicted", "capacity"]], hide_index=True)
