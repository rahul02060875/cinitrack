"""Section 1: tickets, most booked movie and box-office collection, then today's shows."""
import pandas as pd
import streamlit as st

from admin.shared import bars, csv_button, paise, rupees
from services import analytics, booking, catalogue


def _box_office(rows):
    st.subheader("Box-office collection by movie")
    if not rows:
        st.info("No ticket sales yet. Collections appear with the first booking.")
        return
    left, right = st.columns([2, 3], gap="large")
    with left:
        bars([r["movie_name"] for r in rows], [r["collection"] / 100 for r in rows], "%{y}: ₹%{x:,.0f}", horizontal=True,
             text=[rupees(round(r["collection"] / 100)) for r in rows])
    with right:
        table = [{"Movie": r["movie_name"], "Customers": r["customers"], "Tickets": r["tickets"], "Online": paise(r["online"]),
                  "Counter": paise(r["counter"]), "Collection": paise(r["collection"])} for r in rows]
        st.dataframe(pd.DataFrame(table), hide_index=True)
        csv_button(table, "box-office")
    st.caption("Ticket money after discounts. Food, booking fees and tax are not included, and cancelled bookings are left out. "
               "Counter sales are valued at the theatre's counter ticket price.")


def render(actor, theatre_ids):
    halls = catalogue.managed_theatres(actor)
    chosen = None
    if len(halls) > 1:
        chosen = st.selectbox("Theatre", [None, *halls], format_func=lambda t: "All theatres" if t is None else
                              f"{t['name']} ({t['city']})", width=360)
    scope = [chosen["theatre_id"]] if chosen else theatre_ids
    # A Super Admin's overall figures come from the whole mandatory table, including records without a theatre.
    records = None if actor["role"] == "super_admin" and not chosen else scope
    top, office, money = analytics.most_booked_movie(records), analytics.box_office(scope), analytics.summary(scope)

    a, b, c, d = st.columns(4)
    a.metric("Total tickets sold", f"{analytics.total_tickets_sold(records):,}")
    b.metric("Most booked movie", top["movie_name"] if top else "None yet")
    c.metric("Box-office collection", paise(sum(r["collection"] for r in office)))
    d.metric("Customers", f"{analytics.customer_count(scope):,}")
    st.caption("Tickets and most booked movie count every row of the bookings table, including bookings cancelled later.")
    if money["simulated_revenue"] or money["test_revenue"]:
        st.warning("Online bookings here were paid with the simulator or Razorpay Test Mode. No real money was received for them.")

    _box_office(office)

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("Tickets by movie")
        counts = analytics.movie_ticket_counts(records)
        if counts:
            bars([c["movie_name"] for c in counts], [c["tickets"] for c in counts], "%{y}: %{x} tickets",
                 horizontal=True, text=[f"{c['tickets']:,}" for c in counts])
        else:
            st.info("No bookings yet. Add a record under Bookings, or wait for the first online booking.")
    with right:
        st.subheader("Today's shows")
        today = [s for s in catalogue.admin_shows(scope) if s["show_date"] == catalogue.today().isoformat()
                 and s["status"] == "scheduled"]
        if today:
            st.dataframe(pd.DataFrame([{"Time": s["show_time"], "Film": s["title"], "Screen": f"{s['theatre']}, {s['screen']}",
                                        "Sold": f"{s['sold']}/{s['capacity']}"} for s in today]), hide_index=True, height=300)
        else:
            st.info("Nothing is scheduled today.")
        waiting = [r for r in booking.theatre_bookings(scope) if r["status"] == "cancellation_requested"]
        if waiting:
            st.warning(f"{len(waiting)} cancellation request(s) are waiting in Bookings.")
