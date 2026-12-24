"""Signed QR codes, PDF tickets and check-in at the theatre door."""
import hashlib
import hmac
import io
from datetime import datetime
from functools import lru_cache

import qrcode
import requests
from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

import config
from database import now, one, transaction
from services import audit, auth, booking
from services.errors import AppError


# --- QR payload ------------------------------------------------------------
def make_code(reference):
    """Reference plus an HMAC, so a ticket cannot be forged by guessing."""
    tag = hmac.new(config.app_secret(), f"ticket:{reference}".encode(), hashlib.sha256).hexdigest()
    return f"{reference}.{tag[:32]}"


def _code_ok(code):
    reference = code.partition(".")[0]
    return hmac.compare_digest(make_code(reference).encode(), code.encode())


def qr_image(code):
    return qrcode.make(code, box_size=8, border=2).convert("RGB")


def read_qr(image_bytes):
    """Decode a QR code from a photo or upload; None if there is none."""
    import cv2
    import numpy as np
    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
    return text or None


# --- check-in --------------------------------------------------------------
def inspect(actor, code):
    """Validate a scanned code and return its booking (without admitting)."""
    actor = auth.require_admin(actor)
    code = str(code or "").strip()
    row = one("SELECT detail_id FROM tickets WHERE code=?", (code,)) if _code_ok(code) else None
    if not row:
        raise AppError("This is not a valid CineTrack ticket.")
    detail = booking.get_detail(row["detail_id"])
    auth.require_theatre(actor, detail["theatre_id"])
    return detail


def check_in(actor, code):
    """Admit a ticket once. A second scan is refused."""
    detail = inspect(actor, code)
    if detail["status"] != "confirmed":
        raise AppError("This booking is not active, so the ticket cannot be used.")
    today = datetime.now(config.TIMEZONE).date().isoformat()
    if detail["show_date"] != today:
        raise AppError(f"This ticket is for {detail['show_date']}, not today.")
    with transaction() as db:
        # The IS NULL test and the update are one atomic step.
        admitted = db.execute(
            "UPDATE tickets SET checked_in_at=?, checked_in_by=? WHERE code=? AND checked_in_at IS NULL "
            "AND detail_id IN (SELECT detail_id FROM booking_details WHERE status='confirmed')",
            (now(), actor["user_id"], str(code).strip())).rowcount
        if admitted:
            audit.record(db, actor, "check_in", "ticket", detail["reference"])
    if not admitted:
        raise AppError("This ticket was already used for entry.")
    return detail


# --- PDF -------------------------------------------------------------------
@lru_cache(maxsize=64)
def _poster_bytes(poster):
    """Poster from our own frontend folder or TMDB's image server only."""
    try:
        if poster.startswith("https://image.tmdb.org/"):
            reply = requests.get(poster, timeout=8)
            reply.raise_for_status()
            return reply.content
        path = (config.FRONTEND_DIR / poster).resolve()
        if poster and path.is_relative_to(config.FRONTEND_DIR.resolve()) and path.is_file():
            return path.read_bytes()
    except requests.RequestException:
        pass
    return None


def _latin(text):
    """The built-in PDF fonts cover Latin text only."""
    return str(text).encode("cp1252", "replace").decode("cp1252")


def rupees(paise):
    return f"INR {paise / 100:,.2f}"


def ticket_pdf(detail):
    """A single-page landscape ticket. `detail` comes from booking.get_detail."""
    if not detail["ticket_code"]:
        raise AppError("A ticket is issued only after payment is confirmed.")
    width, height = 720, 330
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(width, height))
    pdf.setTitle(f"CineTrack ticket {detail['reference']}")
    ink, violet, crimson = HexColor("#0a0a16"), HexColor("#a78bfa"), HexColor("#e11d48")
    pale, dim = HexColor("#f5f3ff"), HexColor("#a5a3c0")
    pdf.setFillColor(ink)
    pdf.rect(0, 0, width, height, stroke=0, fill=1)
    pdf.linearGradient(0, height, width, height, (HexColor("#7c3aed"), crimson), extend=False)

    # The gradient fills the page, so repaint everything below the top band.
    pdf.setFillColor(ink)
    pdf.rect(0, 0, width, height - 6, stroke=0, fill=1)

    image = _poster_bytes(detail["poster"])
    if image:
        pdf.drawImage(ImageReader(io.BytesIO(image)), 24, 45, 160, 240,
                      preserveAspectRatio=True, anchor="c")
    else:
        pdf.setFillColor(HexColor("#1b1836"))
        pdf.rect(24, 45, 160, 240, stroke=0, fill=1)

    left, y = 208, 288
    pdf.setFillColor(violet)
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(left, y, "CINETRACK 3D")
    pdf.setFillColor(pale)
    size = 24
    title = _latin(detail["title"])
    while size > 13 and pdf.stringWidth(title, "Helvetica-Bold", size) > 305:
        size -= 1
    pdf.setFont("Helvetica-Bold", size)
    y -= 28
    pdf.drawString(left, y, title)
    pdf.setFont("Helvetica", 9.5)
    pdf.setFillColor(dim)
    y -= 16
    pdf.drawString(left, y, f"{detail['language']}  |  {detail['format']}")

    def field(x, top, label, value, wrap=145, bold=True):
        pdf.setFillColor(dim)
        pdf.setFont("Helvetica", 7.5)
        pdf.drawString(x, top, label)
        pdf.setFillColor(pale)
        font = "Helvetica-Bold" if bold else "Helvetica"
        for i, line in enumerate(simpleSplit(_latin(value), font, 10, wrap)[:3]):
            pdf.setFont(font, 10)
            pdf.drawString(x, top - 13 - 12 * i, line)

    when = datetime.strptime(f"{detail['show_date']} {detail['show_time']}", "%Y-%m-%d %H:%M")
    field(left, 222, "THEATRE", detail["theatre_name"])
    field(left + 160, 222, "ADDRESS", detail["address"], bold=False)
    field(left, 174, "DATE", when.strftime("%a, %d %b %Y"))
    field(left + 160, 174, "TIME", when.strftime("%I:%M %p").lstrip("0"))
    field(left, 138, "SCREEN", detail["screen_name"])
    field(left + 160, 138, f"SEATS ({detail['ticket_count']} TICKETS)", detail["seat_labels"])
    field(left, 90, "CUSTOMER", detail["customer_name"])
    field(left + 160, 90, "AMOUNT PAID", rupees(detail["total"]))

    pdf.setStrokeColor(HexColor("#3b3765"))
    pdf.setDash(4, 4)
    pdf.line(538, 24, 538, height - 24)
    pdf.setDash()
    pdf.setFillColor(HexColor("#ffffff"))
    pdf.roundRect(558, 130, 140, 140, 8, stroke=0, fill=1)
    pdf.drawImage(ImageReader(qr_image(detail["ticket_code"])), 563, 135, 130, 130)
    pdf.setFillColor(dim)
    pdf.setFont("Helvetica", 7.5)
    pdf.drawCentredString(628, 108, "BOOKING REFERENCE")
    pdf.setFillColor(pale)
    pdf.setFont("Helvetica-Bold", 15)
    pdf.drawCentredString(628, 90, detail["reference"])
    pdf.setFillColor(dim)
    pdf.setFont("Helvetica", 7.5)
    pdf.drawCentredString(628, 70, "One scan admits the whole booking")
    note = {"simulator": "SIMULATED PAYMENT: NO MONEY WAS CHARGED",
            "razorpay_test": "RAZORPAY TEST MODE: NO MONEY WAS CHARGED"}.get(detail["provider"])
    if note:
        pdf.setFillColor(HexColor("#fbbf24"))
        pdf.setFont("Helvetica-Bold", 7.5)
        pdf.drawString(left, 26, note + ("  |  SAMPLE THEATRE" if detail["is_sample"] else ""))
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
