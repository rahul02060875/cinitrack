"""Helpers shared by the admin sections."""
import pandas as pd
import streamlit as st

from services.errors import AppError

ACCENT = "#e8a02c"
RAMP = [[0, "#16352f"], [0.35, "#6b4d1c"], [0.7, "#d18f25"], [1, "#ffe3ad"]]      # quiet to busy, dark to light
INK, DIM, GRID = "#f3ede0", "#a9bdb3", "#24504a"


def attempt(action, success):
    """Run a write. On success remember a message and rerun; else show why."""
    try:
        result = action()
    except AppError as error:
        st.error(str(error))
        return None
    st.session_state.admin_message = success.format(result) if isinstance(success, str) else success(result)
    st.rerun()


def rupees(value):
    return f"₹{value:,.2f}".removesuffix(".00")


def paise(value):
    return rupees((value or 0) / 100)


def percent(value):
    return "No data" if value is None else f"{value:.0f}%"


def csv_button(rows, name, label="Export CSV"):
    """Download rows as CSV. A leading = + - @ is neutralised so that a
    customer's name can never run as a spreadsheet formula."""
    frame = pd.DataFrame(rows)

    def safe(value):
        return "'" + value if isinstance(value, str) and value[:1] in "=+-@\t\r" and value else value
    st.download_button(label, frame.map(safe).to_csv(index=False).encode("utf-8-sig"), f"{name}.csv", "text/csv",
                       key=f"csv-{name}", disabled=frame.empty)


def chart(figure, height=320, value_axis="y"):
    figure.update_layout(
        height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Anek Latin, system-ui, sans-serif", color=DIM, size=14), showlegend=False, bargap=0.35,
        hoverlabel=dict(bgcolor="#143530", bordercolor=GRID, font=dict(color=INK)))
    # Gridlines only help along the axis that carries the values.
    figure.update_xaxes(gridcolor=GRID, zeroline=False, automargin=True, **({} if value_axis == "x" else {"showgrid": False}))
    figure.update_yaxes(gridcolor=GRID, zeroline=False, automargin=True, **({} if value_axis == "y" else {"showgrid": False}))
    st.plotly_chart(figure, width="stretch", theme=None, config={"displayModeBar": False})


def bars(labels, values, hover, horizontal=False, height=320, text=None):
    """A single-series bar chart. Labelled bars, one colour, no legend."""
    import plotly.graph_objects as go
    labels, values = list(labels), list(values)
    if horizontal:
        labels, values = labels[::-1], values[::-1]
        text = text[::-1] if text else None
    axes = dict(x=values, y=labels, orientation="h") if horizontal else dict(x=labels, y=values)
    figure = go.Figure(go.Bar(**axes, marker=dict(color=ACCENT, cornerradius=4), hovertemplate=hover + "<extra></extra>",
                              text=text, textposition="outside", textfont=dict(color=INK), cliponaxis=False))
    if horizontal:
        # Leave room on the right so the longest bar's label is not cut off.
        figure.update_xaxes(showgrid=False, showticklabels=not text, range=[0, (max(values, default=0) or 1) * 1.3])
        figure.update_yaxes(type="category")
        height = max(110, 42 * len(labels) + 30)
    else:
        figure.update_xaxes(type="category")
    chart(figure, height, value_axis="x" if horizontal else "y")
