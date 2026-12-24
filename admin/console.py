"""Console for theatre owners and Super Admins: access check, navigation and routing."""
import streamlit as st

from admin import analytics, bookings, dashboard, payments, programme, venues
from services import auth, catalogue
from services.errors import AccessDenied

SECTIONS = {"Dashboard": dashboard, "Movies and Shows": programme, "Theatre and Screens": venues, "Bookings": bookings,
            "Payments and Refunds": payments, "Analytics": analytics}
CSS = """<style>
/* Again here: the theme asks for the font before the first visitor's page has made it available. */
@font-face {font-family:"Anek Latin"; font-weight:100 800; src:url("component/components.cinetrack_ui.cinetrack_ui/vendor/fonts/anek-latin.woff2")}
header[data-testid="stHeader"], footer {display:none}
.stMainBlockContainer {padding-top:1.6rem; max-width:1280px}
[data-testid="stMetric"] {background:#0f2a26; padding:16px 18px; border-radius:12px; border-top:2px solid #ffb52e}
[data-testid="stMetricValue"] {font-variation-settings:"wdth" 110; font-weight:650}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {color:#1b1204 !important; font-weight:650}
h1 {font-size:2.1rem !important; padding:0 !important; font-variation-settings:"wdth" 118; font-weight:750 !important}
</style>"""


def _keep_signed_in(state):
    """An owner arrives here straight from the login page, before the portal could store the session cookie."""
    command = state.command
    if command and command["kind"] == "session" and command["token"]:
        state.command = None
        st.html(f"<script>document.cookie='cinetrack_session={command['token']}; path=/; max-age={command['max_age']}; "
                "SameSite=Strict'</script>", unsafe_allow_javascript=True)


def run(state):
    try:
        actor = auth.require_admin(state.user)          # role re-read from the database
        theatre_ids = auth.managed_theatre_ids(actor)
    except AccessDenied:
        state.page = "home"
        st.rerun()
    st.html(CSS)
    _keep_signed_in(state)
    left, middle, right = st.columns([6, 2, 1.2], vertical_alignment="center")
    names = [t["name"] for t in catalogue.managed_theatres(actor)]
    left.title("CineTrack administration" if actor["role"] == "super_admin" else names[0] if len(names) == 1 else "My theatres")
    middle.caption(f"{actor['full_name']} · {auth.ROLE_NAMES[actor['role']]}")
    if right.button("Exit", width="stretch", help="Back to the customer site"):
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
