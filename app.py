"""CineTrack 3D entry point:  streamlit run app.py"""
import logging

import streamlit as st

from customer import portal
from services import auth, catalogue, seed

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
st.set_page_config(page_title="CineTrack 3D", page_icon="🎬", layout="wide", initial_sidebar_state="collapsed")

# The customer portal fills the window; Streamlit's own chrome is hidden.
PORTAL_CSS = """<style>
header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stStatusWidget"], footer {display:none !important}
.stApp, body {background:#071613; overflow:hidden}
.stMainBlockContainer {padding:0 !important; max-width:none !important}
iframe[title*="cinetrack_ui"] {position:fixed !important; inset:0; width:100vw !important; height:100vh !important;
  height:100dvh !important; border:0; z-index:10}
.stApp [data-testid="stElementContainer"] {opacity:1 !important; transition:none !important}  /* no fading during a refresh */
</style>"""


@st.cache_resource(show_spinner=False)
def prepare(day):
    """Create or upgrade the database once per process, and once a day after."""
    seed.initialise()
    return day


prepare(catalogue.today().isoformat())
state = portal.init_state()

# Re-read the account on every run, so a revoked session or role stops working at once.
if state.token is None and not state.get("cookie_checked"):
    state.cookie_checked = True
    state.token = st.context.cookies.get("cinetrack_session")
state.user = auth.resume_session(state.token)

if state.page == "admin" and state.user and state.user["role"] in auth.ADMIN_ROLES:
    from admin import console           # imported late: customers never need it
    console.run(state)
else:
    if state.page == "admin":
        state.page = "home"
    st.html(PORTAL_CSS)
    portal.run(state)
