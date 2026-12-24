"""Section 3: theatres, screen layouts and theatre staff."""
import plotly.graph_objects as go
import streamlit as st

import config
from admin.shared import INK, attempt, chart
from services import auth, catalogue, layout

AMENITIES = ["Parking", "Dolby Atmos", "Recliners", "Food Court", "EV Charging", "Wheelchair Access"]
# Category is also written as a letter on every seat, so colour is never the only cue.
SEAT_COLOURS = {"Silver": "#5c7a75", "Gold": "#a86f12", "Premium": "#b8452b", "Accessible": "#2a72b8"}


def _theatre_form(actor, theatres):
    options = ([None] if actor["role"] == "super_admin" else []) + theatres
    if not options:
        return
    chosen = st.selectbox("Theatre", options, index=min(1, len(options) - 1) if options[0] is None else 0,
                          format_func=lambda t: "Register a new theatre" if t is None else f"{t['name']} ({t['city']})")
    t = chosen or {"name": "", "address": "", "locality": "", "city": "Bengaluru", "latitude": 12.9716, "longitude": 77.5946,
                   "amenities": [], "cancel_cutoff_hours": 4, "refund_percent": 80, "counter_price": 20000}
    if t.get("is_sample"):
        st.caption("Sample theatre for demonstrations.")
    with st.form(f"theatre-{t.get('theatre_id')}"):
        a, b = st.columns(2)
        values = {"name": a.text_input("Name", t["name"], max_chars=120), "locality": b.text_input("Locality", t["locality"], max_chars=80),
                  "address": st.text_input("Address", t["address"], max_chars=250)}
        a, b, c = st.columns(3)
        values["city"] = a.selectbox("City", list(config.CITIES), list(config.CITIES).index(t["city"]))
        values["latitude"] = b.number_input("Latitude", -90.0, 90.0, t["latitude"], format="%.5f")
        values["longitude"] = c.number_input("Longitude", -180.0, 180.0, t["longitude"], format="%.5f")
        values["amenities"] = st.multiselect("Facilities", AMENITIES, [x for x in t["amenities"] if x in AMENITIES])
        a, b, c = st.columns(3)
        values["cancel_cutoff_hours"] = a.number_input("Cancellations close (hours before the show)", 0, 168, t["cancel_cutoff_hours"])
        values["refund_percent"] = b.number_input("Refund on cancellation (%)", 0, 100, t["refund_percent"])
        values["counter_price"] = 100 * int(c.number_input("Counter ticket price (₹)", 1, 10000, t["counter_price"] // 100, step=10,
                                                           help="Values the tickets you add by hand under Booking records."))
        if st.form_submit_button("Save theatre", type="primary"):
            attempt(lambda: catalogue.save_theatre(actor, values, t.get("theatre_id")), "Theatre saved.")
    if chosen and actor["role"] == "super_admin":
        label = "Hide from customers" if t["is_active"] else "Show to customers"
        if st.button(label):
            attempt(lambda: catalogue.set_theatre_active(actor, t["theatre_id"], not t["is_active"]), "Theatre updated.")


def _seat_plan(screen, seats):
    xs, ys, colours, texts, hovers = [], [], [], [], []
    for s in seats:
        x, _, _ = layout.seat_position(s["row_index"], s["number"], screen["seats_per_row"])
        xs.append(x)
        ys.append(-s["row_index"])
        colours.append(SEAT_COLOURS[s["category"]] if s["is_active"] else "#24403b")
        texts.append(s["category"][0] if s["is_active"] else "×")
        hovers.append(f"{s['label']}: {s['category']}{'' if s['is_active'] else ' (closed)'}")
    figure = go.Figure(go.Scatter(x=xs, y=ys, mode="markers+text", text=texts, hovertext=hovers, hoverinfo="text",
                                  textfont=dict(color="#fff", size=11), marker=dict(symbol="square", size=24, color=colours)))
    figure.add_annotation(x=0, y=1.2, text="Screen", showarrow=False, font=dict(color=INK))
    figure.update_xaxes(visible=False)
    figure.update_yaxes(tickvals=[-r for r in range(screen["row_count"])],
                        ticktext=[chr(65 + r) for r in range(screen["row_count"])], showgrid=False)
    chart(figure, 60 + 34 * screen["row_count"])
    st.caption("S Silver · G Gold · P Premium · A Accessible · × closed")


def _screens(actor, theatres):
    if not theatres:
        st.info("Register a theatre first.")
        return
    theatre = st.selectbox("Theatre", theatres, format_func=lambda t: f"{t['name']} ({t['city']})", key="screen_theatre")
    with st.expander("Add a screen", icon=":material/add:"):
        with st.form("add_screen", border=False):
            a, b, c = st.columns(3)
            name = a.text_input("Screen name", max_chars=60)
            rows = b.number_input("Rows", 3, 20, 10)
            per_row = c.number_input("Seats per row", 4, 24, 12)
            if st.form_submit_button("Add screen", type="primary"):
                attempt(lambda: catalogue.add_screen(actor, theatre["theatre_id"], name, rows, per_row), "Screen added.")
    screens = catalogue.screens_of(theatre["theatre_id"])
    if not screens:
        return
    screen = st.selectbox("Screen", screens, format_func=lambda s: f"{s['name']} ({s['capacity']} open seats)")
    seats = catalogue.screen_seats(screen["screen_id"])
    left, right = st.columns([3, 2], gap="large")
    with left:
        _seat_plan(screen, seats)
    with right:
        with st.form("seats"):
            st.markdown("**Change seats**")
            rows = st.multiselect("Whole rows", [chr(65 + r) for r in range(screen["row_count"])])
            single = st.multiselect("Single seats", [s["label"] for s in seats])
            category = st.selectbox("Category", ["Keep as is", *config.SEAT_CATEGORIES])
            status = st.selectbox("Availability", ["Keep as is", "Open", "Closed"])
            if st.form_submit_button("Update seats", type="primary"):
                labels = {s["label"] for s in seats if s["label"][0] in rows} | set(single)
                attempt(lambda: catalogue.update_seats(
                    actor, screen["screen_id"], sorted(labels), None if category == "Keep as is" else category,
                    {"Open": True, "Closed": False}.get(status)), f"{len(labels)} seat(s) updated.")
        with st.form("resize"):
            st.markdown("**Change the size**")
            a, b = st.columns(2)
            new_rows = a.number_input("Rows", 3, 20, screen["row_count"])
            new_width = b.number_input("Seats per row", 4, 24, screen["seats_per_row"])
            st.caption("Resets categories. Not possible once the screen has bookings.")
            if st.form_submit_button("Rebuild layout"):
                attempt(lambda: catalogue.resize_screen(actor, screen["screen_id"], new_rows, new_width), "Layout rebuilt.")


def _staff(actor, theatres):
    st.dataframe([{**a, "role": auth.ROLE_NAMES[a["role"]]} for a in auth.list_admins(actor)], hide_index=True, column_order=["full_name", "email", "role", "theatres"],
                 column_config={"full_name": "Name", "email": "Email", "role": "Role", "theatres": "Theatres"})
    with st.form("staff"):
        st.markdown("**Assign a Theatre Owner**")
        email = st.text_input("Email of an existing account")
        chosen = st.multiselect("Theatres they manage", theatres, format_func=lambda t: f"{t['name']} ({t['city']})")
        st.caption("They register as a customer first. Leave the theatres empty to turn the account back into a customer.")
        if st.form_submit_button("Save access", type="primary"):
            attempt(lambda: auth.set_theatre_admin(actor, email, [t["theatre_id"] for t in chosen]), "Access updated.")


def render(actor, theatre_ids):
    theatres = catalogue.managed_theatres(actor)
    tabs = st.tabs(["Theatres", "Screens and seats"] + (["Staff access"] if actor["role"] == "super_admin" else []))
    with tabs[0]:
        _theatre_form(actor, theatres)
    with tabs[1]:
        _screens(actor, theatres)
    if len(tabs) > 2:
        with tabs[2]:
            _staff(actor, theatres)
