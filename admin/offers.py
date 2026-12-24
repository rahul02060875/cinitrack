"""Offers: a code made here appears at once on the customer home page and works at checkout."""
from html import escape

import streamlit as st

import config
from admin.shared import attempt, grouped, heading, paise
from services import catalogue


def _new(actor, halls):
    heading("New offer", "Customers see it on the home page of your city and type the code at checkout.")
    with st.form("add_offer", border=False, clear_on_submit=False):
        places = [*halls, None] if actor["role"] == "super_admin" else halls
        hall = st.selectbox("Theatre", places, format_func=lambda t: "Every theatre" if t is None else f"{t['name']} ({t['city']})")
        a, b = st.columns([1.5, 1])
        title = a.text_input("Headline", max_chars=60, placeholder="Family Sunday")
        code = b.text_input("Code", max_chars=14, placeholder="FAMILY20")
        a, b, c = st.columns(3)
        percent = a.number_input("Discount (%)", 1, 60, 15, step=5)
        limit = b.number_input("At most (₹)", 10, 2000, 200, step=10)
        least = c.number_input("Tickets needed", 1, config.MAX_SEATS_PER_BOOKING, 1)
        if st.form_submit_button("Publish offer", type="primary"):
            attempt(lambda: catalogue.add_offer(actor, hall and hall["theatre_id"], code, title, percent, limit * 100, least),
                    "{} is live. Customers can use it now.")


def render(actor, theatre_ids):
    halls = catalogue.managed_theatres(actor)
    if not halls:
        st.info("Register a theatre first.")
        return
    left, right = st.columns([1, 1.35], gap="medium")
    with left.container(key="ct-panel-offer-new"):
        _new(actor, halls)
    with right.container(key="ct-panel-offer-list"):
        heading("Your offers", "How often each code was used in your theatres, and what it cost you.")
        for o in catalogue.managed_offers(actor, theatre_ids):
            mine = o["theatre_id"] or actor["role"] == "super_admin"
            card, switch = st.columns([5, 1.15], vertical_alignment="center")
            used = f"Used {grouped(o['uses'])} time{'' if o['uses'] == 1 else 's'}, {paise(o['given'])} given" if o["uses"] else "Not used yet"
            card.html(f'<div class="ct-offer {"" if o["is_active"] else "ct-off"}"><strong>{escape(o["title"])}{" (sample)" if o["is_demo"] else ""}</strong><code>{escape(o["code"])}</code>'
                      f'<p>{escape(o["description"])}</p><small>{used}{"" if o["is_active"] else ". Switched off"}</small></div>')
            if mine:
                if switch.button("Switch off" if o["is_active"] else "Switch on", key=f"offer-{o['code']}", width="stretch"):
                    attempt(lambda: catalogue.set_offer_active(actor, o["code"], not o["is_active"]), f"{o['code']} is {'off' if o['is_active'] else 'on'}.")
            else:
                switch.caption("Set by CineTrack")
