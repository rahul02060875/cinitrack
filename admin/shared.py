"""Helpers shared by the admin sections: writes, money, charts and small pieces of HTML."""
import json
import math
from base64 import b64encode
from html import escape

import pandas as pd
import streamlit as st

from services.errors import AppError

GOLD, BLUE, FLAME = "#c98524", "#3f8fd0", "#d0573a"            # online, counter, attention: checked for colour-blind readers
ACCENT = GOLD
RAMP = [[0, "#16352f"], [0.35, "#6b4d1c"], [0.7, "#d18f25"], [1, "#ffe3ad"]]      # quiet to busy, dark to light
INK, DIM, GRID, PANEL = "#f3ede0", "#a9bdb3", "#24504a", "#0d2420"
RANGES = {"Last 7 days": 7, "Last 30 days": 30, "All time": None}


def attempt(action, success):
    """Run a write. On success remember a message and rerun; else show why."""
    try:
        result = action()
    except AppError as error:
        st.error(str(error))
        return None
    st.session_state.admin_message = success.format(result) if isinstance(success, str) else success(result)
    st.rerun()


# --- numbers ----------------------------------------------------------------
def grouped(value):
    """12345678 as 1,23,45,678: the way Indian readers group digits."""
    sign, digits = "-" if value < 0 else "", str(abs(int(value)))
    head, tail = digits[:-3], digits[-3:]
    while len(head) > 2:
        head, tail = head[:-2], head[-2:] + "," + tail
    return sign + (head + "," if head else "") + tail


def rupees(value):
    value = round(float(value), 2)
    fraction = f"{abs(value) % 1:.2f}"[1:]
    return f"₹{grouped(value)}{'' if fraction == '.00' else fraction}"


def short(value):
    """₹12.3 lakh, for places without room."""
    for size, word in ((1e7, "crore"), (1e5, "lakh")):
        if abs(value) >= size:
            return f"₹{value / size:.1f} {word}"
    return rupees(round(value))


def axis_money(value):
    """₹2 lakh, ₹2.5 lakh: round numbers beside a chart."""
    for size, word in ((1e7, "crore"), (1e5, "lakh")):
        if value >= size:
            return f"₹{value / size:g} {word}"
    return rupees(value)


def paise(value):
    return rupees((value or 0) / 100)


def percent(value):
    return "No data" if value is None else f"{value:.0f}%"


def tidy(word):
    """cancellation_requested as "Cancellation requested", upi as "UPI"."""
    return {"upi": "UPI", "netbanking": "Net banking", "razorpay_test": "Razorpay test"}.get(word, (word or "").replace("_", " ").capitalize())


def csv_button(rows, name, label="Export CSV"):
    """Download rows as CSV. A leading = + - @ is neutralised so that a
    customer's name can never run as a spreadsheet formula."""
    frame = pd.DataFrame(rows)

    def safe(value):
        return "'" + value if isinstance(value, str) and value[:1] in "=+-@\t\r" and value else value
    st.download_button(label, frame.map(safe).to_csv(index=False).encode("utf-8-sig"), f"{name}.csv", "text/csv",
                       key=f"csv-{name}", disabled=frame.empty, icon=":material/download:")


def clock(text):
    hour, minute = map(int, text.split(":"))
    return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


# --- HTML pieces ------------------------------------------------------------
def still(film, cls="ct-still"):
    """A film's still, cropped like on the customer site. Without one, a plain panel with the title's first letter."""
    url = (film or {}).get("backdrop") or ""
    if not url.startswith("https://"):
        return f'<span class="{cls} ct-none">{escape((film or {}).get("title", "?")[:1])}</span>'
    crop = json.loads(film.get("art") or "{}").get("b", {})
    top, bottom = crop.get("top", 0), crop.get("bottom", 0)
    tall = 1 - top - bottom
    return (f'<span class="{cls}"><img src="{escape(url)}" alt="" loading="lazy" style="height:{100 / tall:.1f}%;top:{-100 * top / tall:.1f}%;'
            f'object-position:{100 * crop.get("x", .5):.0f}% 50%"></span>')


def drawing(markup, cls):
    """An SVG as a picture: st.html removes SVG written straight into the page."""
    return f'<img class="{cls}" alt="" src="data:image/svg+xml;base64,{b64encode(markup.encode()).decode()}">'


def spark(values, width=290, height=44):
    """A tiny trend line. The number beside it carries the value, so it has no axes."""
    values = [float(v) if v == v else 0.0 for v in values]
    head = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width + 5} {height}" fill="none" stroke="#d8922a" stroke-width="2" stroke-linejoin="round">'
    if len(values) < 2 or max(values) <= 0:
        return drawing(f'{head}<path d="M0 {height - 2}H{width}"/></svg>', "ct-spark")
    top, step = max(values), width / (len(values) - 1)
    points = [(i * step, height - 3 - (height - 8) * v / top) for i, v in enumerate(values)]
    line = "L".join(f"{x:.1f} {y:.1f}" for x, y in points)
    x, y = points[-1]
    return drawing(f'{head}<path d="M0 {height}L{line}V{height}Z" fill="#d8922a" fill-opacity=".15" stroke="none"/>'
                   f'<path d="M{line}"/><circle cx="{x:.1f}" cy="{y:.1f}" r="3.6" fill="#ffb52e" stroke="none"/></svg>', "ct-spark")


def ago(seconds):
    if seconds < 60:
        return "just now"
    for size, word in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = int(seconds // size)
            return f"{n} {word}{'' if n == 1 else 's'} ago"


def heading(text, note=""):
    st.html(f'<div class="ct-head"><h2>{escape(text)}</h2>{f"<p>{escape(note)}</p>" if note else ""}</div>')


# --- charts -----------------------------------------------------------------
def chart(figure, height=320, value_axis="y", legend=False, key=None):
    figure.update_layout(
        height=height, margin=dict(l=8, r=8, t=34 if legend else 8, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Anek Latin, system-ui, sans-serif", color=DIM, size=14), showlegend=legend, bargap=0.3,
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK, size=14), itemclick=False, itemdoubleclick=False),
        hoverlabel=dict(bgcolor="#143530", bordercolor=GRID, font=dict(color=INK)), dragmode=False)
    # Gridlines only help along the axis that carries the values.
    figure.update_xaxes(gridcolor=GRID, zeroline=False, automargin=True, **({} if value_axis == "x" else {"showgrid": False}))
    figure.update_yaxes(gridcolor=GRID, zeroline=False, automargin=True, **({} if value_axis == "y" else {"showgrid": False}))
    st.plotly_chart(figure, width="stretch", theme=None, key=key, config={"displayModeBar": False, "scrollZoom": False})


def bars(labels, values, hover, horizontal=False, height=320, text=None, colour=ACCENT, detail=None):
    """A single-series bar chart. Labelled bars, one colour, no legend. `detail` is shown on hover as %{customdata}."""
    import plotly.graph_objects as go
    labels, values = list(labels), list(values)
    if horizontal:
        labels, values = labels[::-1], values[::-1]
        text, detail = text[::-1] if text else None, detail[::-1] if detail else None
    axes = dict(x=values, y=labels, orientation="h") if horizontal else dict(x=labels, y=values)
    figure = go.Figure(go.Bar(**axes, marker=dict(color=colour, cornerradius=4), hovertemplate=hover + "<extra></extra>", customdata=detail,
                              text=text, textposition="outside", textfont=dict(color=INK), cliponaxis=False))
    if horizontal:
        # Leave room on the right so the longest bar's label is not cut off.
        figure.update_xaxes(showgrid=False, showticklabels=not text, range=[0, (max(values, default=0) or 1) * (1.12 + .024 * max(map(len, text or [""])))])
        figure.update_yaxes(type="category")
        height = max(110, 42 * len(labels) + 30)
    else:
        figure.update_xaxes(type="category")
    chart(figure, height, value_axis="x" if horizontal else "y")


def daily(frame, first, last, height=330, key=None):
    """Money per day, online and counter stacked, with every day of the range on the axis."""
    import plotly.graph_objects as go
    days = pd.date_range(first, last).date
    figure = go.Figure()
    for source, name, colour in (("online", "Online", GOLD), ("counter", "Counter", BLUE)):
        sums = frame[frame["source"] == source].groupby("date")["collection"].sum().reindex(days, fill_value=0)
        figure.add_bar(x=list(days), y=sums.values, name=name, marker=dict(color=colour, line=dict(color=PANEL, width=1.5)),
                       customdata=[rupees(v) for v in sums.values], hovertemplate="%{customdata}")
    figure.update_layout(barmode="stack", hovermode="x unified", barcornerradius=4)
    figure.update_xaxes(type="date", hoverformat="%a %d %b", tickformat="%d %b", **({"dtick": 86400000} if len(days) <= 10 else {}))
    top = float(frame.groupby("date")["collection"].sum().max()) if len(frame) else 0
    step = 100.0
    if top > 400:
        size = 10 ** math.floor(math.log10(top / 4))
        step = next(m * size for m in (1, 2, 2.5, 5, 10) if m * size >= top / 4)
    ticks = [step * i for i in range(6)]
    figure.update_yaxes(tickvals=ticks, ticktext=[axis_money(v) for v in ticks], range=[0, max(top, step) * 1.06])
    chart(figure, height, legend=True, key=key)


def heat(share, rows, columns, hover, title, height=310, key=None):
    """Weekday by hour, quiet to busy."""
    import plotly.graph_objects as go
    figure = go.Figure(go.Heatmap(z=share, x=columns, y=rows, colorscale=RAMP, zmin=0, xgap=3, ygap=3, hoverongaps=False,
                                  hovertemplate=hover + "<extra></extra>", colorbar=dict(title=dict(text=title, side="right"), thickness=10, outlinewidth=0, nticks=4)))
    figure.update_yaxes(autorange="reversed", showgrid=False)
    figure.update_xaxes(showgrid=False, type="category")
    chart(figure, height, key=key)
