"""The bidirectional Streamlit component that draws the customer portal.

render(props) sends a JSON-safe dict to frontend/js/app.js and returns the
latest browser event: {"id": ..., "action": ..., "payload": {...}} or None.
"""
import streamlit.components.v1 as components

import config

_component = components.declare_component("cinetrack_ui", path=str(config.FRONTEND_DIR))


def render(props):
    return _component(props=props, key="cinetrack", default=None)
