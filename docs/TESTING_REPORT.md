# Testing report

Final run: 24 December 2026, on the committed code.

| Suite | Passed | Failed | Time |
|---|---|---|---|
| Backend | 65 | 0 | 20 s |
| Browser (Google Chrome) | 6 | 0 | about 1 min 40 s, in two parallel groups |

**Environment:** Windows 11, Python 3.13, Streamlit 1.69.0, Intel Core i7-1255U with Iris Xe graphics.

**Not covered:** the live Razorpay and TMDB services. No API keys were available, so those tests use stand-in responses. See [What was not tested](#what-was-not-tested).

## How to run

```
pip install -r requirements-dev.txt
python -m pytest                          # everything
python -m pytest -m "not browser"         # backend only
python -m pytest tests/test_browser.py    # needs Google Chrome
```

Every test uses a temporary database. `database/theatre.db` is never touched.

## Backend tests

| File | Tests | What they prove |
|---|---|---|
| `test_auth.py` | 14 | Passwords are hashed, input is validated on the server, logins are rate limited, SQL injection fails, sessions expire, and customers cannot call admin functions. Theatre admins are limited to their own theatres |
| `test_catalogue.py` | 11 | Overlapping shows are refused, only films with real shows can be booked, distances and filters are correct, and TMDB data is parsed, cached and survives an outage |
| `test_booking.py` | 11 | Holds last five minutes, the server calculates prices, and seat suggestions respect budget, category and access needs |
| `test_payments.py` | 21 | Forged signatures and wrong amounts are rejected, repeated callbacks confirm once, late payments are confirmed or refunded, and refunds can be retried |
| `test_tickets_analytics.py` | 8 | QR codes scan correctly, a ticket admits once, the five mandatory features work, and forecasts are refused without enough history |

### Concurrency

| Situation | Result |
|---|---|
| 20 customers request the same seat at once | One gets it |
| Two customers pay for the same seat at once | One is booked and the other is refunded |
| Two scanners read one ticket at once | One admits |
| Code bypasses the service and writes a second booking for a seat | The database refuses it |

## Browser tests

These start the real app and use it as a visitor would.

| Test | Journey |
|---|---|
| Full booking in 3D | Film, showtime, sign-up, two seats clicked on the 3D canvas, view from the seat, walk, food, offer code, declined payment, successful payment, PDF download, page reload, cancellation request |
| Two customers | A seat held by one customer is blocked for the other, and becomes free again when released |
| Login, filters and history | Wrong password message, film filters, browser Back button |
| Pages fit the screen (desktop, 1440 × 900) | No page scrolls sideways |
| Pages fit the screen (mobile, 390 × 844) | No page scrolls sideways |
| Admin console | Add a booking record, then open all six sections |

Each test also fails if the page raises a JavaScript error.

## Problems found and fixed

| Problem | Fix |
|---|---|
| Clicking the top of one seat selected the seat behind it | The click area now follows the cushion and the backrest |
| Reloading after a booking reopened the seat hall | Private pages no longer put themselves in the address |
| View buttons had no accessible name on mobile | Labels added |
| The admin console opened slowly the first time | scikit-learn loads only when a forecast is requested |
| A theatre admin could edit films shared by every theatre | Only Super Admins can edit films |
| An oversized webhook sometimes got a dropped connection instead of an error | The server reads a limited amount before it replies. The test then passed 8 times in a row |
| The admin test expected booking number 1 | The test accepts any number |
| The full booking test failed twice, at different steps, when two Chrome groups ran together | See below |

**The full booking failures.** One run did not show the offer discount within 5 seconds. Another read the camera position while the camera was still moving. Diagnostics on the second failure showed the page frozen for up to 4.6 seconds while two Chrome groups shared the laptop's graphics chip. The test relied on short limits and fixed pauses, so it now waits for each condition for up to 15 seconds.

The missing discount was never reproduced: it appeared correctly in all 51 repeated attempts. Overload is therefore the likely cause of that failure, but it is not proven. The full booking test has passed three times in a row under the same load since the change.

## 3D performance

Measured with nothing else running, three times, at 1440 × 900:

| Step | Result |
|---|---|
| Hall ready to use | 3.9 to 4.5 s |
| Longest freeze while opening, behind the loading screen | 0.5 to 1.2 s |
| Longest freeze when starting to walk | 0.2 to 0.3 s |

## What was not tested

- **Razorpay:** a real Test Mode payment, refund and webhook delivery. The code uses the official SDK, but it has only met stand-in responses.
- **TMDB:** a live search and import.
- **Email:** delivery of password reset codes through a real mail server.
- **Location:** the browser's permission prompt for "Use my location".
- **Other browsers and devices:** only desktop Chrome was used. The mobile test is Chrome at phone size, not a real phone.
- **Heavy traffic:** the concurrency tests check correctness with up to 20 simultaneous requests, not speed under load.
- **Forecast accuracy:** the model was tested on generated history. Its accuracy on real sales is unknown.
