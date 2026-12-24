"""Section 2: schedule shows, manage films, review price suggestions."""
from datetime import time

import pandas as pd
import streamlit as st

import config
from admin.shared import attempt
from database import query
from services import analytics, catalogue, payments, tmdb
from services.errors import AppError


def _price_inputs(prefix, defaults):
    columns = st.columns(4)
    return {c: int(columns[i].number_input(f"{c} (₹)", min_value=1, max_value=10000, value=defaults[c], step=10,
                                           key=f"{prefix}-{c}")) * 100 for i, c in enumerate(config.SEAT_CATEGORIES)}


def _schedule(actor, theatre_ids):
    films = query("SELECT movie_id, title, language, runtime FROM movies WHERE is_active=1 ORDER BY title")
    screens = [(t["name"], s) for t in catalogue.managed_theatres(actor) for s in catalogue.screens_of(t["theatre_id"])]
    with st.expander("Schedule a show", icon=":material/add:"):
        if not films or not screens:
            st.info("Add a film and a screen first.")
        else:
            with st.form("add_show", border=False):
                a, b = st.columns(2)
                film = a.selectbox("Film", films, format_func=lambda f: f"{f['title']} ({f['runtime']} min)")
                hall = b.selectbox("Screen", screens, format_func=lambda s: f"{s[0]}, {s[1]['name']} ({s[1]['capacity']} seats)")
                a, b, c, d = st.columns(4)
                day = a.date_input("Date", min_value=catalogue.today())
                start = b.time_input("Start", value=time(18, 0), step=300)
                language = c.selectbox("Language", config.LANGUAGES)
                fmt = d.selectbox("Format", config.SCREEN_FORMATS)
                prices = _price_inputs("new", {"Silver": 150, "Gold": 210, "Premium": 320, "Accessible": 150})
                if st.form_submit_button("Schedule show", type="primary"):
                    attempt(lambda: catalogue.add_show(actor, film["movie_id"], hall[1]["screen_id"], day.isoformat(),
                                                       start.strftime("%H:%M"), language, fmt, prices), "Show scheduled.")

    shows = catalogue.admin_shows(theatre_ids)
    if not shows:
        st.info("No upcoming shows.")
        return
    st.dataframe(pd.DataFrame(shows)[["show_date", "show_time", "title", "theatre", "screen", "language", "format", "sold",
                                      "capacity", "status"]], hide_index=True, height=360,
                 column_config={"show_date": "Date", "show_time": "Time", "title": "Film", "theatre": "Theatre",
                                "screen": "Screen", "language": "Language", "format": "Format", "sold": "Sold",
                                "capacity": "Seats", "status": "Status"})
    active = [s for s in shows if s["status"] == "scheduled"]
    if not active:
        return
    st.subheader("Change a show")
    show = st.selectbox("Show", active, label_visibility="collapsed", format_func=lambda s:
                        f"{s['show_date']} {s['show_time']}  {s['title']}, {s['theatre']}, {s['screen']} ({s['sold']} sold)")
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
    names = ["Shows", "Price suggestions"] + (["Films", "Import from TMDB"] if actor["role"] == "super_admin" else [])
    tabs = st.tabs(names)
    with tabs[0]:
        _schedule(actor, theatre_ids)
    with tabs[1]:
        _pricing(actor, theatre_ids)
    if len(tabs) > 2:
        with tabs[2]:
            _films(actor)
        with tabs[3]:
            _tmdb(actor)
