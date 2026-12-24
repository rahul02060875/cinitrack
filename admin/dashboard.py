"""Section 1: the owner's dashboard. Every figure is queried when the page is drawn, and a booking made on the
customer site appears here within a few seconds."""
from datetime import timedelta
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from admin.shared import (INK, RAMP, RANGES, ago, attempt, chart, clock, csv_button, daily, grouped, heading, heat, paise, percent, rupees,
                          short, spark, still)
from database import now
from services import analytics, booking, catalogue, layout, sample

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# --- live -------------------------------------------------------------------
def watch(theatre_ids, redraw):
    """Notice new bookings. Runs every few seconds inside a fragment; the page is only redrawn when something changed."""
    state, beat = st.session_state, analytics.pulse(theatre_ids)
    before, state.beat = state.get("beat"), beat
    if before is None or beat == before or state.get("beat_scope") != tuple(theatre_ids):
        state.beat_scope = tuple(theatre_ids)
        return
    newest = analytics.latest_sales(theatre_ids, 1)
    if newest and beat[1] != before[1]:
        r = newest[0]
        state.admin_toast = f"New booking: {r['customer_name']}, {r['movie_name']}, {r['ticket_count']} ticket{'' if r['ticket_count'] == 1 else 's'}"
    if redraw:
        st.rerun(scope="app")
    if state.get("admin_toast"):
        st.toast(state.pop("admin_toast"), icon=":material/confirmation_number:")


@st.fragment(run_every="3s")
def _live(theatre_ids):
    choosing, moment = analytics.choosing_now(theatre_ids), pd.Timestamp.now(str(config.TIMEZONE))
    busy = (f"{choosing['people']} customer{'' if choosing['people'] == 1 else 's'} choosing {choosing['seats']} "
            f"seat{'' if choosing['seats'] == 1 else 's'} right now") if choosing["seats"] else "Nobody is choosing seats at this moment"
    rows = []
    for r in analytics.latest_sales(theatre_ids, 7):
        when = pd.Timestamp(r["show_date"]).strftime("%a %d %b") + (f", {clock(r['show_time'])}" if r["show_time"] else "")
        seats = r["seat_labels"] or f"{r['ticket_count']} ticket{'' if r['ticket_count'] == 1 else 's'}"
        state = {"cancelled": "Cancelled", "cancellation_requested": "Wants to cancel"}.get(r["status"], "Online" if r["source"] == "online" else "Counter")
        fresh = now() - r["sold_at"] < 90
        rows.append(f'<li class="{"ct-fresh" if fresh else ""}">{still({"title": r["movie_name"], **r}, "ct-thumb")}<div><strong>{escape(r["customer_name"])}</strong>'
                    f'<span>{escape(r["movie_name"])}, {escape(seats)}</span><small>{when}, {escape(r["theatre"].replace("CineTrack ", ""))}</small></div>'
                    f'<div class="ct-right"><b>{paise(r["collection"])}</b><small class="ct-{r["source"]}">{state}</small><small>{ago(now() - r["sold_at"]) if r["sold_at"] else ""}</small></div></li>')
    st.html(f'<div class="ct-live"><h2><i></i>Live bookings</h2><p>{busy}. Updated {moment:%I:%M:%S %p}.</p>'
            f'<ul>{"".join(rows) or "<li class=ct-empty>No bookings yet. The first one appears here by itself.</li>"}</ul></div>')
    watch(theatre_ids, redraw=True)             # after the list is drawn: the new booking shows first, then the totals follow


# --- pieces -----------------------------------------------------------------
def _delta(value, before, days):
    if not days or not before:
        return ""
    change = 100 * (value - before) / before
    if abs(change) < .5:
        return f"<em>Same as the {days} days before</em>"
    return f'<em class="{"ct-up" if change >= 0 else "ct-down"}">{"▲" if change >= 0 else "▼"} {abs(change):.0f}% on the {days} days before</em>'


def _marquee(money, before, days, label, active, art):
    total, online = money["collection"].sum(), money.loc[money["source"] == "online", "collection"].sum()
    tickets = money.groupby("movie_name")["ticket_count"].sum().sort_values(ascending=False)
    best = ""
    if len(tickets):
        film = art.get(tickets.index[0], {"title": tickets.index[0]})
        local = f'<span>{escape(film["title_local"])}</span>' if film.get("title_local") else ""
        best = (f'{still(film)}<div class="ct-best"><p>Most booked, {label.lower()}</p>{local}<h2>{escape(tickets.index[0])}</h2>'
                f'<p>{grouped(tickets.iloc[0])} of {grouped(tickets.sum())} tickets</p></div>')
    share = 100 * online / total if total else 0
    st.html(f'''<section class="ct-marquee">{best}<div class="ct-take"><p>Box-office collection, {label.lower()}</p><strong>{rupees(round(total))}</strong>
        {_delta(total, before["collection"].sum(), days)}<div class="ct-split" role="img" aria-label="Online {share:.0f} percent"><i style="width:{share:.1f}%"></i></div>
        <p class="ct-key"><span class="ct-online">Online {rupees(round(online))}</span><span class="ct-counter">Counter {rupees(round(total - online))}</span></p></div></section>''')


def _figures(money, before, days, shows, span):
    def by_day(values):
        return values.reindex(span, fill_value=0)
    started = shows[(shows["starts_at"] < now()) & shows["day"].isin(set(span))]
    filled = 100 * started["sold"].sum() / started["capacity"].sum() if started["capacity"].sum() else None
    daily_fill = started.groupby("day")[["sold", "capacity"]].sum()
    tickets, people, orders = money["ticket_count"].sum(), money["customer_key"].nunique(), len(money)
    cells = [
        ("Tickets", grouped(tickets), _delta(tickets, before["ticket_count"].sum(), days), spark(by_day(money.groupby("date")["ticket_count"].sum()))),
        ("Customers", grouped(people), _delta(people, before["customer_key"].nunique(), days), spark(by_day(money.groupby("date")["customer_key"].nunique()))),
        ("Seats filled", percent(filled) if filled is not None else "No shows yet", f"<em>{len(started)} finished or running shows</em>" if len(started) else "",
         spark(by_day(100 * daily_fill["sold"] / daily_fill["capacity"]))),
        ("Average booking", rupees(round(money["collection"].mean())) if orders else "₹0", f"<em>{tickets / orders:.1f} tickets each</em>" if orders else "",
         spark(by_day(money.groupby("date")["collection"].mean())))]
    st.html('<div class="ct-figures">' + "".join(f"<div><p>{a}</p><strong>{b}</strong>{d}{c}</div>" for a, b, c, d in cells) + "</div>")


def _films(scope, since, art, label):
    heading("Box-office collection by movie", f"Ticket money after discounts, {label.lower()}. Food, fees, tax and cancelled bookings are left out.")
    rows = analytics.box_office(scope, since)
    if not rows:
        st.info("No ticket sales in this period. Collections appear with the first booking.")
        return
    top = rows[0]["collection"] or 1
    st.html('<ol class="ct-films">' + "".join(
        f'<li>{still(art.get(r["movie_name"], {"title": r["movie_name"]}), "ct-thumb")}<div class="ct-name"><strong>{escape(r["movie_name"])}</strong>'
        f'<span>{grouped(r["customers"])} customer{"" if r["customers"] == 1 else "s"}, {grouped(r["tickets"])} ticket{"" if r["tickets"] == 1 else "s"}</span></div>'
        f'<div class="ct-bar" title="Online {paise(r["online"])}, counter {paise(r["counter"])}"><i style="width:{100 * r["online"] / top:.1f}%"></i><i style="width:{100 * r["counter"] / top:.1f}%"></i></div>'
        f'<b>{rupees(round(r["collection"] / 100))}</b></li>' for r in rows) + '</ol><p class="ct-key"><span class="ct-online">Online</span><span class="ct-counter">Counter</span></p>')
    csv_button([{"Movie": r["movie_name"], "Customers": r["customers"], "Tickets": r["tickets"], "Online": r["online"] / 100,
                 "Counter": r["counter"] / 100, "Collection": r["collection"] / 100} for r in rows], "box-office")


def _timeline(scope):
    today = catalogue.today()
    names = {("Today" if i == 0 else "Tomorrow" if i == 1 else f"{today + timedelta(days=i):%a %d}"): today + timedelta(days=i) for i in range(7)}
    heading("On your screens", "Each block is a show. The filled part is the share of seats sold.")
    day = names[st.segmented_control("Day", list(names), default="Today", key="timeline_day", label_visibility="collapsed") or "Today"]
    shows = analytics.timeline(scope, day)
    if not shows:
        st.info("Nothing is scheduled on this day. Add shows under Movies and Shows.")
        return
    first, last = min(s["starts_at"] for s in shows) // 3600 * 3600 - 1800, max(s["ends_at"] for s in shows) + 900
    place = lambda t: 100 * (t - first) / (last - first)
    ticks = "".join(f'<span style="left:{place(t):.2f}%">{pd.Timestamp(t, unit="s", tz="UTC").tz_convert(str(config.TIMEZONE)):%I %p}</span>'.replace(">0", ">")
                    for t in range(first + 1800, last, 7200))
    lanes = {}
    for s in shows:
        lanes.setdefault((s["theatre"], s["screen"]), []).append(s)
    body = ""
    for (theatre, screen), items in lanes.items():
        blocks = ""
        for s in items:
            full = 100 * s["sold"] / s["capacity"] if s["capacity"] else 0
            tip = f'{s["title"]}, {clock(s["show_time"])}: {s["sold"]} of {s["capacity"]} seats sold'
            blocks += (f'<div class="{"ct-over" if s["ends_at"] < now() else ""}" style="left:{place(s["starts_at"]):.2f}%;width:{place(s["ends_at"]) - place(s["starts_at"]):.2f}%" title="{escape(tip)}">'
                       f'<i style="width:{full:.0f}%"></i><strong>{escape(s["title"])}</strong><span>{clock(s["show_time"])}</span><span>{s["sold"]}/{s["capacity"]}</span></div>')
        body += f'<li><p><strong>{escape(theatre.replace("CineTrack ", ""))}</strong><span>{escape(screen)}</span></p><div class="ct-lane">{blocks}</div></li>'
    line = f'<b class="ct-now" style="left:{place(now()):.2f}%"></b>' if first < now() < last else ""
    st.html(f'<div class="ct-time" tabindex="0" role="group" aria-label="Shows by screen"><div class="ct-ticks"><p></p><div>{ticks}{line}</div></div><ul>{body}</ul></div>')


def _hours(money):
    heading("When people book", "Bookings by weekday and hour, Indian time.")
    if money.empty:
        st.info("This fills up as bookings come in.")
        return
    grid = money.pivot_table(index="weekday", columns="hour", values="booking_id", aggfunc="count").reindex(index=range(7), columns=range(24), fill_value=0).fillna(0)
    used = [h for h in range(24) if grid[h].sum() or 9 <= h <= 22]
    grid = grid[range(min(used), max(used) + 1)]
    heat(grid.values, DAYS, [f"{h % 12 or 12} {'am' if h < 12 else 'pm'}" for h in grid.columns], "%{y}, %{x}: %{z:.0f} bookings", "Bookings", 330, key="hours")


def _seats(halls, days):
    screens = [(t["name"].replace("CineTrack ", ""), s) for t in halls for s in catalogue.screens_of(t["theatre_id"])]
    heading("The seats that sell", "How often each seat was sold in this period.")
    if not screens:
        st.info("Add a screen first.")
        return
    name, screen = st.selectbox("Screen", screens, format_func=lambda s: f"{s[0]}, {s[1]['name']}", label_visibility="collapsed", key="seat_screen")
    seats = analytics.seat_popularity(screen["screen_id"], now() - days * 86400 if days else 0)
    seats = [s for s in seats if s["is_active"]]
    if not any(s["sold"] for s in seats):
        st.info("No seats sold on this screen in this period.")
        return
    xs = [layout.seat_position(s["row_index"], s["number"], screen["seats_per_row"])[0] for s in seats]
    figure = go.Figure(go.Scatter(
        x=xs, y=[-s["row_index"] for s in seats], mode="markers", text=[f"{s['label']}, {s['category']}: sold {s['sold']} times" for s in seats],
        hovertemplate="%{text}<extra></extra>", marker=dict(symbol="square", size=max(12, min(24, 300 // screen["seats_per_row"])), color=[s["sold"] for s in seats], colorscale=RAMP,
                                                            cmin=0, colorbar=dict(title=dict(text="Times sold", side="right"), thickness=10, outlinewidth=0, nticks=4))))
    width = max(abs(x) for x in xs)
    figure.add_shape(type="line", x0=-width * .8, x1=width * .8, y0=1.1, y1=1.1, line=dict(color=INK, width=4))
    figure.add_annotation(x=0, y=1.75, text="Screen", showarrow=False, font=dict(color=INK, size=13))
    figure.update_xaxes(visible=False)
    figure.update_yaxes(tickvals=[-r for r in range(screen["row_count"])], ticktext=[chr(65 + r) for r in range(screen["row_count"])], showgrid=False, range=[-screen["row_count"] + .2, 2.3])
    chart(figure, max(270, 50 + 26 * screen["row_count"]), key="seat-map")


def _samples(actor, scope, halls, real):
    """Offer, or take away, the sample sales. Only for sample theatres."""
    ids = [t["theatre_id"] for t in halls if t["is_sample"] and t["theatre_id"] in scope]
    loaded = sample.count(ids)
    if not ids or (not loaded and real > 60):
        return
    with st.container(key="ct-samples"):
        text, button = st.columns([5, 1.5], vertical_alignment="center")
        if loaded:
            text.markdown(f"**Sample sales are included.** {grouped(loaded)} bookings marked “(sample)” fill the graphs and take real seats in the customer site. "
                          f"{grouped(real)} real booking{'' if real == 1 else 's'} here.")
            if button.button("Remove sample sales", width="stretch"):
                attempt(lambda: sample.remove(actor, ids), lambda n: f"{grouped(n)} sample bookings removed. Only real bookings are left.")
        else:
            text.markdown(f"**{'Only ' + str(real) + (' booking' if real == 1 else ' bookings') if real else 'No bookings'} so far.** Load three weeks of sample sales to fill the graphs. Customers see "
                          "their seats as booked. They are marked as samples, and one click takes them out again.")
            if button.button("Load sample sales", type="primary", width="stretch"):
                with st.spinner("Making sample sales"):
                    attempt(lambda: sample.load(actor, ids), lambda n: f"{grouped(n)} sample bookings loaded.")


def _go(section):
    st.session_state.admin_section = section


def render(actor, theatre_ids):
    halls = catalogue.managed_theatres(actor)
    a, b, _ = st.columns([2.2, 2.6, 2], vertical_alignment="center")
    chosen = a.selectbox("Theatre", [None, *halls], label_visibility="collapsed", key="dash_theatre", format_func=lambda t: f"All {len(halls)} theatres" if t is None else
                         f"{t['name']} ({t['city']})") if len(halls) > 1 else None
    label = b.segmented_control("Period", list(RANGES), default="Last 7 days", key="dash_range", label_visibility="collapsed") or "Last 7 days"
    days, scope = RANGES[label], [chosen["theatre_id"]] if chosen else theatre_ids
    here = [chosen] if chosen else halls

    sales, shows, today = analytics.sales(scope), analytics.occupancy(scope), catalogue.today()
    shows["day"] = pd.to_datetime(shows["show_date"]).dt.date
    _samples(actor, scope, here, int((sales["is_demo"] == 0).sum()))
    waiting = [r for r in booking.theatre_bookings(scope, 400) if r["status"] == "cancellation_requested"]
    if waiting:
        with st.container(key="ct-waiting"):
            text, button = st.columns([5, 1.5], vertical_alignment="center")
            text.markdown(f"**{len(waiting)} cancellation request{'' if len(waiting) == 1 else 's'} waiting.** {waiting[0]['customer_name']}, {waiting[0]['title']}, seats {waiting[0]['seat_labels']}.")
            button.button("Review", on_click=_go, args=("Bookings",), width="stretch", type="primary")

    active = sales[(sales["is_cancelled"] == 0)]
    first = today - timedelta(days=days - 1) if days else min([d for d in active["date"] if d.year > 2000], default=today - timedelta(days=6))
    first = min(first, today - timedelta(days=6))
    span = list(pd.date_range(first, today).date)
    money = active[active["date"] >= first] if days else active
    before = active[(active["date"] < first) & (active["date"] >= first - timedelta(days=days))] if days else active.iloc[:0]
    art = analytics.film_stills(active["movie_name"].unique())

    _marquee(money, before, days, label, active, art)
    _figures(money, before, days, shows, span)
    # The mandatory figures, from every row of the bookings table.
    records = None if actor["role"] == "super_admin" and not chosen else scope
    top = analytics.most_booked_movie(records)
    st.html(f'<p class="ct-record">On record: <b>Total tickets sold {grouped(analytics.total_tickets_sold(records))}</b>'
            f'<b>Most booked movie {escape(top["movie_name"]) if top else "none yet"}</b><span>These two count every row of the bookings table, including bookings cancelled later.</span></p>')

    left, right = st.columns([2.1, 1], gap="medium")
    with left.container(key="ct-panel-days"):
        title, pick = st.columns([2, 1.2], vertical_alignment="center")
        with title:
            heading("Collection by day", f"{label}, by the day the tickets were sold.")
        films = sorted(money["movie_name"].unique())
        film = pick.selectbox("Film", ["All films", *films], label_visibility="collapsed", key="dash_film")
        daily(money if film == "All films" else money[money["movie_name"] == film], first, today, 418, key="daily")
    with right.container(key="ct-panel-live"):
        _live(scope)

    with st.container(key="ct-panel-films"):
        since = int(pd.Timestamp(first, tz=str(config.TIMEZONE)).timestamp()) if days else 0
        _films(scope, since, art, label)
    with st.container(key="ct-panel-time"):
        _timeline(scope)
    left, right = st.columns(2, gap="medium")
    with left.container(key="ct-panel-hours"):
        _hours(money)
    with right.container(key="ct-panel-seats"):
        _seats(here, days)

    paid = analytics.summary(scope)
    if paid["simulated_revenue"] or paid["test_revenue"]:
        st.caption(f"Online bookings here were paid with the simulator or Razorpay Test Mode ({short(paid['simulated_revenue'] + paid['test_revenue'])}). No real money was received for them.")
