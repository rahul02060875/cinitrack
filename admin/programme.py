"""Section 2: schedule shows, watch a show fill up, manage films, review price suggestions."""
from datetime import time, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config
from admin.shared import INK, attempt, chart, clock, heading, tidy
from database import query
from services import analytics, catalogue, layout, payments, tmdb
from services.errors import AppError


def _price_inputs(prefix, defaults):
    columns = st.columns(4)
    return {c: int(columns[i].number_input(f"{c} (₹)", min_value=1, max_value=10000, value=defaults[c], step=10,
                                           key=f"{prefix}-{c}")) * 100 for i, c in enumerate(config.SEAT_CATEGORIES)}


def _schedule(actor, theatre_ids):
    films = query("SELECT movie_id, title, language, runtime FROM movies WHERE is_active=1 ORDER BY title")
    screens = [(t["name"], s) for t in catalogue.managed_theatres(actor) for s in catalogue.screens_of(t["theatre_id"])]
    with st.expander("Schedule a film", icon=":material/add:", expanded=not catalogue.admin_shows(theatre_ids)):
        if not films or not screens:
            st.info("Add a film and a screen first.")
        else:
            with st.form("add_show", border=False):
                a, b = st.columns(2)
                film = a.selectbox("Film", films, format_func=lambda f: f"{f['title']} ({f['runtime']} min)")
                hall = b.selectbox("Screen", screens, format_func=lambda s: f"{s[0]}, {s[1]['name']} ({s[1]['capacity']} seats)")
                today = catalogue.today()
                a, b, c, d = st.columns([1.5, 1.5, 1, 1])
                days = a.date_input("First and last day", value=(today + timedelta(days=1), today + timedelta(days=3)), min_value=today,
                                    max_value=today + timedelta(days=60))
                starts = b.multiselect("Start times", [f"{h:02d}:{m:02d}" for h in range(6, 24) for m in (0, 15, 30, 45)], default=["18:00"],
                                       accept_new_options=False)
                language = c.selectbox("Language", config.LANGUAGES)
                fmt = d.selectbox("Format", config.SCREEN_FORMATS)
                prices = _price_inputs("new", {"Silver": 150, "Gold": 210, "Premium": 320, "Accessible": 150})
                if st.form_submit_button("Schedule shows", type="primary"):
                    span = [d.date().isoformat() for d in pd.date_range(days[0], days[-1])] if days else []
                    attempt(lambda: catalogue.add_run(actor, film["movie_id"], hall[1]["screen_id"], span, starts, language, fmt, prices),
                            lambda r: f"{r[0]} show{'' if r[0] == 1 else 's'} scheduled and on sale." + (f" Left out, because the screen is busy or the time has passed: {', '.join(r[1])}." if r[1] else ""))

    shows = catalogue.admin_shows(theatre_ids)
    if not shows:
        st.info("No upcoming shows.")
        return
    art, table = analytics.film_stills({s["title"] for s in shows}), pd.DataFrame(shows)
    table["picture"] = [art[t]["backdrop"] if t in art else None for t in table["title"]]
    table["show_date"], table["status"] = pd.to_datetime(table["show_date"]), table["status"].map(tidy)
    table["show_time"] = table["show_time"].map(clock)
    table["full"] = 100 * table["sold"] / table["capacity"].clip(lower=1)
    st.dataframe(table[["picture", "title", "show_date", "show_time", "theatre", "screen", "language", "format", "full", "sold", "status"]],
                 hide_index=True, height=420, row_height=52, column_config={
                     "picture": st.column_config.ImageColumn("", width=90), "title": "Film", "show_date": st.column_config.DateColumn("Date", format="ddd D MMM"),
                     "show_time": "Time", "theatre": "Theatre", "screen": "Screen", "language": "Language", "format": "Format",
                     "full": st.column_config.ProgressColumn("Seats sold", min_value=0, max_value=100, format="%.0f%%"), "sold": "Tickets", "status": "Status"})
    active = [s for s in shows if s["status"] == "scheduled"]
    if not active:
        return
    st.subheader("Change a show")
    show = st.selectbox("Show", active, label_visibility="collapsed", format_func=lambda s:
                        f"{pd.Timestamp(s['show_date']):%a %d %b}, {clock(s['show_time'])}  {s['title']}, {s['theatre']}, {s['screen']} ({s['sold']} sold)")
    current = {p["category"]: p["price"] // 100 for p in
               query("SELECT category, price FROM show_prices WHERE show_id=?", (show["show_id"],))}
    prices = _price_inputs(f"edit-{show['show_id']}", current)
    a, b, _ = st.columns([1, 1, 3])
    if a.button("Save prices", type="primary", width="stretch"):
        attempt(lambda: catalogue.set_prices(actor, show["show_id"], prices), "Prices saved. Existing bookings are unchanged.")
    with b.popover("Cancel show", width="stretch"):
        st.write(f"This cancels the show and refunds {show['sold']} sold seat(s) in full. It cannot be undone.")
        if st.button("Cancel the show and refund", type="primary"):
            attempt(lambda: payments.cancel_show(actor, show["show_id"]), "Show cancelled. {} booking(s) refunded.")


SEATS = {"Sold": "#c1452f", "Being chosen": "#e0b93c", "Checked in": "#3f8fd0", "Free": "#2f9d6a", "Closed": "#4c5f5b"}


@st.fragment(run_every="5s")
def _board(actor, show):
    """The seats of one show as they are at this moment, with who sits where."""
    seats = analytics.door_list(actor, show["show_id"])
    groups = {k: [] for k in SEATS}
    for s in seats:
        kind = "Closed" if not s["is_active"] else "Checked in" if s["checked_in_at"] else "Sold" if s["reference"] else "Being chosen" if s["held"] else "Free"
        groups[kind].append(s)
    per_row, rows = max(s["number"] for s in seats), max(s["row_index"] for s in seats) + 1
    figure = go.Figure()
    for kind, colour in SEATS.items():
        if groups[kind]:
            figure.add_scatter(
                x=[layout.seat_position(s["row_index"], s["number"], per_row)[0] for s in groups[kind]], y=[-s["row_index"] for s in groups[kind]],
                mode="markers+text", name=f"{kind} {len(groups[kind])}", text=[s["number"] for s in groups[kind]], textfont=dict(color="#fff" if kind != "Being chosen" else "#1b1204", size=11),
                hovertext=[f"{s['label']}, {s['category']}<br>" + (f"{s['customer']}, {s['reference']}" if s["reference"] else kind) for s in groups[kind]],
                hoverinfo="text", marker=dict(symbol="square", size=max(15, min(27, 340 // per_row)), color=colour))
    figure.add_shape(type="line", x0=-4, x1=4, y0=1.1, y1=1.1, line=dict(color=INK, width=4))
    figure.add_annotation(x=0, y=1.8, text="Screen", showarrow=False, font=dict(color=INK, size=13))
    figure.update_xaxes(visible=False)
    figure.update_yaxes(tickvals=[-r for r in range(rows)], ticktext=[chr(65 + r) for r in range(rows)], showgrid=False, range=[-rows + .2, 2.4])
    chart(figure, 110 + 34 * rows, legend=True, key="board")


def _boards(actor, theatre_ids):
    shows = [s for s in catalogue.admin_shows(theatre_ids) if s["status"] == "scheduled"]
    if not shows:
        st.info("No upcoming shows.")
        return
    a, b = st.columns([1, 2.4])
    days = sorted({s["show_date"] for s in shows})
    day = a.selectbox("Day", days, format_func=lambda d: f"{pd.Timestamp(d):%A %d %B}")
    show = b.selectbox("Show", [s for s in shows if s["show_date"] == day], format_func=lambda s:
                       f"{clock(s['show_time'])}  {s['title']}, {s['theatre']}, {s['screen']} ({s['sold']} of {s['capacity']} sold)")
    left, right = st.columns([1.75, 1], gap="medium")
    with left.container(key="ct-panel-board"):
        heading(f"{show['title']}, {clock(show['show_time'])}", "Changes by itself while customers book. Point at a sold seat to see the name and booking reference.")
        _board(actor, show)
    guests = {}
    for s in analytics.door_list(actor, show["show_id"]):
        if s["reference"]:
            guests.setdefault(s["reference"], {"Reference": s["reference"], "Customer": s["customer"], "Seats": [], "Entered": "Yes" if s["checked_in_at"] else ""})["Seats"].append(s["label"])
    with right.container(key="ct-panel-guests"):
        heading("Guest list", f"{len(guests)} booking{'' if len(guests) == 1 else 's'}, for the staff at the door.")
        if guests:
            st.dataframe(pd.DataFrame([{"Customer": g["Customer"], "Seats": ", ".join(g["Seats"]), "Entered": g["Entered"], "Reference": g["Reference"]} for g in guests.values()]),
                         hide_index=True, height=min(430, 38 + 35 * len(guests)))


def _films(actor):
    films = query("SELECT * FROM movies ORDER BY title")
    choice = st.selectbox("Film", [None, *films],
                          format_func=lambda f: "Add a new film" if f is None else f["title"])
    film = choice or {"title": "", "overview": "", "genres": "", "title_local": "", "language": "English", "runtime": 120,
                      "runtime_confirmed": 1, "release_date": None,
                      "cast_names": "", "poster": "", "backdrop": "", "trailer_key": "", "is_featured": 0, "is_active": 1}
    with st.form(f"film-{film.get('movie_id')}"):
        a, b, c, d = st.columns([2, 2, 1, 1])
        values = {"title": a.text_input("Title", film["title"], max_chars=200)}
        values["title_local"] = b.text_input("Title in its own script", film["title_local"], max_chars=200)
        values["language"] = c.selectbox("Language", config.LANGUAGES, config.LANGUAGES.index(film["language"]))
        values["runtime"] = int(d.number_input("Runtime (minutes)", 1, 600, film["runtime"]))
        values["overview"] = st.text_area("Description", film["overview"], max_chars=2000)
        a, b, c = st.columns([2, 2, 1])
        values["genres"] = a.text_input("Genres, separated by commas", film["genres"])
        values["cast_names"] = b.text_input("Cast, separated by commas", film["cast_names"])
        released = c.date_input("Release date", pd.Timestamp(film["release_date"]).date() if film["release_date"] else None)
        values["release_date"] = released.isoformat() if released else None
        a, b, c = st.columns([2, 2, 1])
        values["poster"] = a.text_input("Poster URL (https)", film["poster"])
        values["backdrop"] = b.text_input("Backdrop URL (https)", film["backdrop"])
        values["trailer_key"] = c.text_input("YouTube video id", film["trailer_key"])
        a, b, c = st.columns(3)
        values["is_featured"] = int(a.checkbox("Feature on the home page", bool(film["is_featured"])))
        values["is_active"] = int(b.checkbox("Visible to customers", bool(film["is_active"])))
        values["runtime_confirmed"] = int(c.checkbox("Runtime is confirmed", bool(film["runtime_confirmed"])))
        if st.form_submit_button("Save film", type="primary"):
            attempt(lambda: catalogue.save_movie(actor, values, film.get("movie_id")), "Film saved.")


def _tmdb(actor):
    if not tmdb.enabled():
        st.info("Add TMDB_ACCESS_TOKEN to .env and restart to search and import real films. "
                "See docs/API_CONFIGURATION.md.")
        return
    text = st.text_input("Search TMDB")
    if not text:
        return
    try:
        results = tmdb.search(text)[:8]
    except AppError as error:
        st.error(str(error))
        return
    for film in results:
        a, b, c = st.columns([1, 6, 1.4], vertical_alignment="center")
        if film["poster"]:
            a.image(film["poster"], width=70)
        b.markdown(f"**{film['title']}**  \n{film['language']}, {film['release_date'] or 'no date'}")
        if c.button("Import", key=f"tmdb-{film['tmdb_id']}"):
            attempt(lambda: tmdb.import_movie(actor, film["tmdb_id"]), "Film imported. Schedule a show to put it on sale.")
    st.caption("This product uses the TMDB API but is not endorsed or certified by TMDB. It supplies film details, not showtimes.")


def _pricing(actor, theatre_ids):
    st.write("Suggestions follow seats sold, days left and weekends. Nothing changes until you approve it.")
    if st.button("Check for suggestions"):
        attempt(lambda: analytics.generate_price_suggestions(actor), "{} new suggestion(s).")
    pending = analytics.pending_suggestions(theatre_ids)
    if not pending:
        st.info("No suggestions are waiting.")
    for item in pending:
        a, b, c = st.columns([6, 1, 1], vertical_alignment="center")
        a.markdown(f"**{item['percent']:+d}%** for {item['title']}, {item['show_date']} {item['show_time']}, "
                   f"{item['theatre']}  \n{item['reason']}")
        if b.button("Approve", key=f"yes-{item['suggestion_id']}", type="primary"):
            attempt(lambda: analytics.decide_suggestion(actor, item["suggestion_id"], True), "New prices published.")
        if c.button("Reject", key=f"no-{item['suggestion_id']}"):
            attempt(lambda: analytics.decide_suggestion(actor, item["suggestion_id"], False), "Suggestion rejected.")


def render(actor, theatre_ids):
    # Films are shared by every theatre, so only a Super Admin edits them.
    names = ["Shows", "Seats of a show", "Price suggestions"] + (["Films", "Import from TMDB"] if actor["role"] == "super_admin" else [])
    tabs = st.tabs(names)
    with tabs[0]:
        _schedule(actor, theatre_ids)
    with tabs[1]:
        _boards(actor, theatre_ids)
    with tabs[2]:
        _pricing(actor, theatre_ids)
    if len(tabs) > 3:
        with tabs[3]:
            _films(actor)
        with tabs[4]:
            _tmdb(actor)
