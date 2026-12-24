"""Admin shell: access check, six-section navigation and routing."""
import streamlit as st

from admin import analytics, bookings, dashboard, payments, programme, venues
from services import auth
from services.errors import AccessDenied

SECTIONS = {"Dashboard": dashboard, "Movies and Shows": programme, "Theatre and Screens": venues, "Bookings": bookings,
            "Payments and Refunds": payments, "Analytics": analytics}
CSS = """<style>
header[data-testid="stHeader"], footer {display:none}
.stMainBlockContainer {padding-top:1.6rem; max-width:1280px}
[data-testid="stMetric"] {background:#13122a; padding:16px 18px; border-radius:14px}
h1 {font-size:2rem !important; padding:0 !important}
</style>"""


def run(state):
    try:
        actor = auth.require_admin(state.user)          # role re-read from the database
        theatre_ids = auth.managed_theatre_ids(actor)
    except AccessDenied:
        state.page = "home"
        st.rerun()
    st.html(CSS)
    left, middle, right = st.columns([6, 2, 1.2], vertical_alignment="center")
    left.title("CineTrack administration")
    middle.caption(f"{actor['full_name']} · {'Super Admin' if actor['role'] == 'super_admin' else 'Theatre Admin'}")
    if right.button("Exit", width="stretch", help="Back to the customer portal"):
        state.page, state.params = "home", {}
        st.rerun()
    section = st.segmented_control("Section", list(SECTIONS), default="Dashboard", key="admin_section",
                                   label_visibility="collapsed") or "Dashboard"
    message = state.pop("admin_message", None)
    if message:
        st.success(message)
    if not theatre_ids and actor["role"] != "super_admin":
        st.info("No theatre is assigned to you yet. Ask a Super Admin.")
        return
    SECTIONS[section].render(actor, theatre_ids)
