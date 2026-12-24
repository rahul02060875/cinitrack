# API configuration

All keys go in `.env`, which Git ignores. Never put them in source files. Restart the app after a change.

## TMDB (film details)

1. Create an account at themoviedb.org and open Settings, API.
2. Copy the **API Read Access Token** (the long one, not the short key).
3. Set `TMDB_ACCESS_TOKEN=...`

This turns on search, now playing, upcoming, trending, trailers, cast and recommendations, and **Import from TMDB** in the admin console. Responses are cached in SQLite for six hours.

With a token, the films also get their official posters.

TMDB does not supply local showtimes. A film can be booked only after an administrator schedules a show for it. TMDB asks for its logo beside the attribution text: download an approved logo from their site before you publish.

## Razorpay (payments)

1. Create a Razorpay account and switch the dashboard to **Test Mode**.
2. Generate API keys under Account & Settings.
3. Set `RAZORPAY_KEY_ID=rzp_test_...` and `RAZORPAY_KEY_SECRET=...`

When both are set, Razorpay is used and the simulator is off. The methods shown at checkout (UPI, cards, net banking, wallets) depend on your merchant account. Use the test cards and UPI ids in Razorpay's documentation.

### Webhooks

A webhook confirms a booking even if the customer closes the browser during payment. Streamlit cannot receive webhooks, so a small server runs beside it.

1. Set `RAZORPAY_WEBHOOK_SECRET` to a long random value.
2. Run `python manage.py webhook`. It listens on `127.0.0.1:8600`.
3. Expose `/webhooks/razorpay` over HTTPS, with a reverse proxy in production or a tunnel in development.
4. In the Razorpay dashboard, add that URL with the same secret and the events `payment.captured`, `payment.failed`, `refund.processed` and `refund.failed`.

Without webhooks, customers can press **Check payment status**. Refunds that Razorpay completes later stay "initiated" in CineTrack.

### Before taking real money

Live keys are refused unless `ALLOW_LIVE_PAYMENTS=true`. First complete Razorpay KYC, confirm the GST rates in `config.py` with an accountant, publish refund and privacy policies, and run webhooks over HTTPS.

## Payment simulator (development only)

`ENABLE_PAYMENT_SIMULATOR=true` works only when no Razorpay key is set. It creates a payment in a local table and signs it, then uses the same verification and confirmation code as Razorpay. Checkout, tickets and reports label it as simulated.

## Trailers and film pictures

Trailers play through YouTube's own player, and the stills come from YouTube. No key is needed. In the 3D hall the player sits behind the seats, so seats can cover part of it. YouTube's player terms do not allow anything in front of the player. For a public site, use a trailer file you have a licence for, or remove the Trailer button from the hall.

## Email (password reset)

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `SMTP_FROM`. "Forgot your password?" appears once these are set. The server must support STARTTLS.
