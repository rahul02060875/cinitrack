"""Section 4: booking records, cancellation requests and ticket check-in."""
import pandas as pd
import streamlit as st

from admin.shared import attempt, csv_button, paise
from services import analytics, booking, catalogue, payments, tickets
from services.errors import AppError


def _register(actor):
    """Mandatory features 1 and 2: add and view records in `bookings`."""
    with st.form("record", clear_on_submit=True):
        st.markdown("**Add a booking record**")
        a, b, c, d = st.columns([2, 2, 1, 1])
        name = a.text_input("Customer name", max_chars=80)
        movie = b.text_input("Movie name", max_chars=200)
        day = c.date_input("Show date")
        count = d.number_input("Tickets", 1, 500, 1)
        if st.form_submit_button("Add record", type="primary"):
            attempt(lambda: catalogue.add_booking_record(actor, name, movie, day.isoformat(), int(count)),
                    "Booking record {} added.")
    st.caption("For counter sales. Online bookings add their own record when payment is verified.")
    rows = analytics.booking_records()
    if not rows:
        st.info("No booking records yet.")
        return
    st.dataframe(pd.DataFrame(rows), hide_index=True, height=380, column_config={
        "booking_id": "Booking ID", "customer_name": "Customer", "movie_name": "Movie", "show_date": "Show date",
        "ticket_count": "Tickets"})
    csv_button(rows, "booking-records")


def _orders(theatre_ids):
    rows = booking.theatre_bookings(theatre_ids)
    if not rows:
        st.info("No online bookings yet.")
        return
    find = st.text_input("Find by reference, customer or film").lower()
    table = [{"Reference": r["reference"], "Customer": r["customer_name"], "Film": r["title"], "Theatre": r["theatre_name"],
              "Show": f"{r['show_date']} {r['show_time']}", "Seats": r["seat_labels"], "Paid": paise(r["total"]),
              "Status": r["status"].replace("_", " "), "Payment": r["provider"], "Refund": r["refund_status"] or "",
              "Entered": "Yes" if r["checked_in_at"] else ""} for r in rows
             if find in f"{r['reference']} {r['customer_name']} {r['title']}".lower()]
    st.dataframe(pd.DataFrame(table), hide_index=True, height=420)
    csv_button(table, "online-bookings")


def _requests(actor, theatre_ids):
    waiting = [r for r in booking.theatre_bookings(theatre_ids) if r["status"] == "cancellation_requested"]
    if not waiting:
        st.info("No cancellation requests are waiting.")
    for r in waiting:
        a, b, c = st.columns([6, 1.4, 1], vertical_alignment="center")
        a.markdown(f"**{r['reference']}** {r['customer_name']}, {r['title']}, {r['show_date']} {r['show_time']}, seats {r['seat_labels']}")
        a.text(f"Reason: {r['cancel_reason'] or 'not given'}. Policy refund: {paise(booking.refund_due(r))} of {paise(r['total'])}.")
        if b.button("Approve and refund", key=f"ok-{r['detail_id']}", type="primary"):
            attempt(lambda: payments.decide_cancellation(actor, r["detail_id"], True), "Booking cancelled and refund sent.")
        if c.button("Decline", key=f"no-{r['detail_id']}"):
            attempt(lambda: payments.decide_cancellation(actor, r["detail_id"], False), "Request declined. The ticket is valid again.")


def _check_in(actor):
    how = st.segmented_control("Read the ticket with", ["Camera", "Photo", "Typed code"], default="Photo") or "Photo"
    code = None
    if how == "Typed code":
        code = st.text_input("Ticket code")
    else:
        picture = (st.camera_input("Point the camera at the QR code") if how == "Camera"
                   else st.file_uploader("Photo of the QR code", ["png", "jpg", "jpeg"]))
        if picture:
            code = tickets.read_qr(picture.getvalue())
            if not code:
                st.error("No QR code was found. Try again, closer and in focus.")
    if not code:
        return
    try:
        detail = tickets.inspect(actor, code)
    except AppError as error:
        st.error(str(error))
        return
    st.subheader(detail["title"])
    st.markdown(f"**{detail['ticket_count']} admission(s), seats {detail['seat_labels']}**  \n{detail['customer_name']}, "
                f"{detail['show_date']} {detail['show_time']}, {detail['theatre_name']}, {detail['screen_name']}")
    if detail["checked_in_at"]:
        when = pd.Timestamp(detail["checked_in_at"], unit="s", tz="UTC").tz_convert("Asia/Kolkata")
        st.error(f"Already used for entry at {when:%d %b, %I:%M %p}. Do not admit.")
    elif st.button("Admit", type="primary"):
        attempt(lambda: tickets.check_in(actor, code), f"Admitted {detail['reference']}: seats {detail['seat_labels']}.")


def render(actor, theatre_ids):
    names = (["Booking records"] if actor["role"] == "super_admin" else []) + ["Online bookings", "Cancellation requests", "Ticket check-in"]
    tabs = dict(zip(names, st.tabs(names)))
    if "Booking records" in tabs:
        with tabs["Booking records"]:
            _register(actor)
    with tabs["Online bookings"]:
        _orders(theatre_ids)
    with tabs["Cancellation requests"]:
        _requests(actor, theatre_ids)
    with tabs["Ticket check-in"]:
        _check_in(actor)
