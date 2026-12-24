"""Section 5: payment and refund tracking."""
import pandas as pd
import streamlit as st

from admin.shared import attempt, csv_button, paise, tidy
from services import gateways, payments

MODES = {"razorpay_test": "Razorpay Test Mode is active. No real money moves.",
         "razorpay_live": "Razorpay LIVE is active. Real money moves.",
         "simulator": "The local payment simulator is active because no Razorpay keys are set. No money moves.",
         "unconfigured": "Payments are switched off. Add Razorpay Test Mode keys to .env."}


def _when(seconds):
    return pd.Timestamp(seconds, unit="s", tz="UTC").tz_convert("Asia/Kolkata").strftime("%d %b %Y, %H:%M")


def render(actor, theatre_ids):
    st.info(MODES[gateways.mode()])
    rows = payments.list_payments(theatre_ids)
    paid, refunds = st.tabs(["Payments", "Refunds"])
    with paid:
        if rows:
            wanted = st.multiselect("Status", ["captured", "created", "failed", "cancelled"], default=["captured", "failed", "cancelled"], format_func=tidy)
            table = [{"Updated": _when(r["updated_at"]), "Booking": r["reference"], "Customer": r["customer_name"],
                      "Theatre": r["theatre_name"], "Amount": paise(r["amount"]), "Method": tidy(r["method"]), "Status": tidy(r["status"]),
                      "Provider": tidy(r["provider"]), "Order": r["order_id"], "Payment": r["payment_id"] or "",
                      "Note": r["failure_reason"]} for r in rows if r["status"] in wanted]
            st.dataframe(pd.DataFrame(table), hide_index=True, height=420)
            csv_button(table, "payments")
        else:
            st.info("No payments yet.")
    with refunds:
        refunded = [r for r in rows if r["refund_id"]]
        if not refunded:
            st.info("No refunds.")
            return
        table = [{"Booking": r["reference"], "Customer": r["customer_name"], "Refund": paise(r["refund_amount"]),
                  "Reason": r["refund_reason"], "Status": tidy(r["refund_status"]), "Provider": tidy(r["provider"])} for r in refunded]
        st.dataframe(pd.DataFrame(table), hide_index=True)
        csv_button(table, "refunds")
        for r in refunded:
            if r["refund_status"] in ("failed", "requested"):
                a, b = st.columns([5, 1], vertical_alignment="center")
                a.warning(f"{r['reference']}: the {paise(r['refund_amount'])} refund did not go through.")
                if b.button("Retry refund", key=f"retry-{r['refund_id']}"):
                    attempt(lambda: payments.retry_refund(actor, r["refund_id"]), "Refund sent again.")
