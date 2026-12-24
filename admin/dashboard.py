"""Section 1: today at a glance, including the mandatory assessment figures."""
import pandas as pd
import streamlit as st

from admin.shared import bars, percent, rupees
from services import analytics, booking, catalogue


def render(actor, theatre_ids):
    numbers = analytics.summary(theatre_ids)
    if actor["role"] == "super_admin":
        # Straight from the mandatory `bookings` table.
        total, top, counts = (analytics.total_tickets_sold(), analytics.most_booked_movie(),
                              analytics.movie_ticket_counts())
        top_name = top["movie_name"] if top else None
        source = "From the bookings table: every ticket sold, including box-office records and later cancellations."
    else:
        frame = analytics.orders(theatre_ids)
        active = frame[frame["status"] != "cancelled"].groupby("movie")["tickets"].sum().sort_values(ascending=False)
        total, top_name = numbers["tickets"], numbers["top_movie"]
        counts = [{"movie_name": k, "tickets": int(v)} for k, v in active.items()]
        source = "Online bookings at your theatres, excluding cancellations."

    a, b, c, d = st.columns(4)
    a.metric("Total tickets sold", f"{total:,}")
    b.metric("Most booked movie", top_name or "None yet")
    c.metric("Net revenue", rupees(round(numbers["revenue"])))
    d.metric("Payment success", percent(numbers["payment_success_rate"]))
    st.caption(source)
    if numbers["simulated_revenue"] or numbers["test_revenue"]:
        st.warning(f"Revenue includes {rupees(numbers['simulated_revenue'])} simulated and "
                   f"{rupees(numbers['test_revenue'])} Razorpay Test Mode payments. No real money was received for these.")

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Tickets by movie")
        if counts:
            bars([c["movie_name"] for c in counts], [c["tickets"] for c in counts], "%{y}: %{x} tickets",
                 horizontal=True, text=[f"{c['tickets']:,}" for c in counts])
        else:
            st.info("No bookings yet. The first confirmed booking will appear here.")
    with right:
        st.subheader("Today's shows")
        today = [s for s in catalogue.admin_shows(theatre_ids) if s["show_date"] == catalogue.today().isoformat()
                 and s["status"] == "scheduled"]
        if today:
            st.dataframe(pd.DataFrame([{"Time": s["show_time"], "Film": s["title"], "Screen": f"{s['theatre']}, {s['screen']}",
                                        "Sold": f"{s['sold']}/{s['capacity']}"} for s in today]), hide_index=True, height=300)
        else:
            st.info("Nothing is scheduled today.")
        waiting = [r for r in booking.theatre_bookings(theatre_ids) if r["status"] == "cancellation_requested"]
        if waiting:
            st.warning(f"{len(waiting)} cancellation request(s) are waiting in Bookings.")
