"""Small HTTP endpoint for Razorpay webhooks.

Streamlit cannot receive server-to-server POST requests, so this runs beside it:
    python manage.py webhook
"""
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
from services import payments
from services.errors import AppError

log = logging.getLogger("cinetrack.webhook")
MAX_BODY = 256 * 1024


class Handler(BaseHTTPRequestHandler):
    timeout = 15

    def _reply(self, status, text):
        body = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/webhooks/razorpay":
            return self._reply(404, "not found")
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            # Discard a bounded amount first, or the sender may see a reset
            # connection instead of this reply.
            if length.isdigit():
                self.rfile.read(min(int(length), 4 * MAX_BODY))
            self.close_connection = True
            return self._reply(413, "body too large or missing")
        body = self.rfile.read(int(length))
        try:
            result = payments.handle_webhook(body, self.headers.get("X-Razorpay-Signature"),
                                             self.headers.get("X-Razorpay-Event-Id"))
        except AppError as error:
            return self._reply(400, str(error))
        except Exception:
            log.exception("Webhook processing failed")
            return self._reply(500, "error")       # Razorpay will retry
        self._reply(200, result)

    def log_message(self, *args):
        pass                                       # never log request details


def serve(port=None):
    if not config.RAZORPAY_WEBHOOK_SECRET:
        raise SystemExit("Set RAZORPAY_WEBHOOK_SECRET in .env first.")
    server = ThreadingHTTPServer(("127.0.0.1", port or config.WEBHOOK_PORT), Handler)
    print(f"Webhook listening on http://127.0.0.1:{server.server_port}/webhooks/razorpay")
    server.serve_forever()
