"""Console for theatre owners and Super Admins: access check, look, navigation and routing."""
from html import escape
from pathlib import Path

import streamlit as st

from admin import analytics, bookings, dashboard, offers, payments, programme, venues
from admin.shared import drawing
from services import auth, catalogue
from services.errors import AccessDenied

SECTIONS = {"Dashboard": dashboard, "Movies and Shows": programme, "Offers": offers, "Theatre and Screens": venues, "Bookings": bookings,
            "Payments and Refunds": payments, "Analytics": analytics}
CSS = Path(__file__).with_name("console.css")
MARK = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 34" fill="#ffb52e"><path d="M2 3h36v4H2z"/><path d="M4 7h13C17 18 13 27 4 32z"/>'
        '<path d="M36 7H23c0 11 4 20 13 25z"/></svg>')


def _keep_signed_in(state):
    """An owner arrives here straight from the login page, before the portal could store the session cookie."""
    command = state.command
    if command and command["kind"] == "session" and command["token"]:
        state.command = None
        st.html(f"<script>document.cookie='cinetrack_session={command['token']}; path=/; max-age={command['max_age']}; "
                "SameSite=Strict'</script>", unsafe_allow_javascript=True)


@st.fragment(run_every="6s")
def _watch(theatre_ids):
    """Outside the dashboard a new booking is announced, but the page is left alone: somebody may be typing."""
    dashboard.watch(theatre_ids, redraw=False)


def run(state):
    try:
        actor = auth.require_admin(state.user)          # role re-read from the database
        theatre_ids = auth.managed_theatre_ids(actor)
    except AccessDenied:
        state.page = "home"
        st.rerun()
    st.query_params.from_dict({"page": "admin"})        # so that a refresh stays here
    state.last_url = {"page": "admin"}
    st.html(f"<style>{CSS.read_text(encoding='utf-8')}</style>")
    _keep_signed_in(state)
    names = [t["name"] for t in catalogue.managed_theatres(actor)]
    title = "CineTrack administration" if actor["role"] == "super_admin" else names[0] if len(names) == 1 else "Your theatres"
    left, right = st.columns([6, 1.5], vertical_alignment="center")
    left.html(f'<div class="ct-top">{drawing(MARK, "ct-mark")}<div><h1>{escape(title)}</h1><p>{escape(actor["full_name"])}, {auth.ROLE_NAMES[actor["role"]]}</p></div></div>')
    if right.button("Book tickets", width="stretch", icon=":material/arrow_back:", help="Back to the customer site. You stay logged in."):
        state.page, state.params = "home", {}
        st.rerun()
    section = st.segmented_control("Section", list(SECTIONS), default="Dashboard", key="admin_section",
                                   label_visibility="collapsed") or "Dashboard"
    message = state.pop("admin_message", None)
    if message:
        st.success(message)
    if state.get("admin_toast"):
        st.toast(state.pop("admin_toast"), icon=":material/confirmation_number:")
    if not theatre_ids and actor["role"] != "super_admin":
        st.info("No theatre is linked to this account any more. Ask a Super Admin.")
        return
    if section != "Dashboard" and theatre_ids:
        _watch(theatre_ids)
    SECTIONS[section].render(actor, theatre_ids)
