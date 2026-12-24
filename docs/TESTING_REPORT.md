# Testing report

Final run: 24 December 2026, on the committed code.

| Suite | Passed | Failed | Time |
|---|---|---|---|
| Backend | 73 | 0 | about 30 s |
| Browser (Google Chrome) | 8 | 0 | about 3 min, in two parallel groups |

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
| `test_owner.py` | 8 | Each user logs in on the right tab, an owner's records stay in their theatre, box office adds online and counter sales and leaves out cancelled bookings, and the sample data can be created twice without duplicates |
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
| Full booking in 3D | Film, showtime, sign-up, two seats clicked on the 3D canvas, view from the seat, house lights, walk, food, offer code, declined payment, successful payment, PDF download, page reload, cancellation request |
| Two customers | A seat held by one customer is blocked for the other, and becomes free again when released |
| Login, filters and history | Wrong password message, film filters, browser Back button |
| Pages scroll by hand | Real mouse wheel and Page Down on four pages, and a finger swipe at phone size |
| Pages fit the screen (desktop, 1440 × 900) | No page scrolls sideways |
| Pages fit the screen (mobile, 390 × 844) | No page scrolls sideways |
| Admin console | Add a booking record, then open all six sections |
| Theatre owner | A customer is refused on the owner tab. The owner logs in, adds a counter record, sees it in the totals, and stays logged in after a refresh |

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
| A second seat clicked quickly turned green again for a moment, although it was held | An older reply from the server no longer replaces a newer click |
| Nobody could scroll the customer site by hand, although every test passed | Streamlit marks the component's frame as not scrollable, and the tests had scrolled by script. The page now turns scrolling on, and a test uses real input |
| The trailer on the cinema screen started only sometimes | The page repeats its first message until the YouTube player answers |
| The page dimmed while Streamlit refreshed in the background | The fade is switched off for the customer site |

**The full booking failures.** One run did not show the offer discount within 5 seconds. Another read the camera position while the camera was still moving. Diagnostics on the second failure showed the page frozen for up to 4.6 seconds while two Chrome groups shared the laptop's graphics chip. The test relied on short limits and fixed pauses, so it now waits for each condition instead.

In the last session, tests also failed several times while the laptop ran on battery and shared its processor with Blender and other Chrome windows. Pages then took up to 10 seconds to open. The limits are now 30 seconds, and every test has passed on the final code, run in three groups.

The missing discount was never reproduced: it appeared correctly in all 51 repeated attempts. Overload is therefore the likely cause of that failure, but it is not proven. The full booking test has passed three times in a row under the same load since the change.

## 3D performance

Measured at 1366 × 768 on the same laptop, with other programs running:

| View | Frames per second |
|---|---|
| Whole hall | 54 to 73 |
| From a seat | 80 to 88 |
| Walking | 64 to 77 |

The hall opens in 4.6 to 7.2 seconds. The first visit also downloads about 7 MB of models and textures.

## What was not tested

- **Razorpay:** a real Test Mode payment, refund and webhook delivery. The code uses the official SDK, but it has only met stand-in responses.
- **TMDB:** a live search and import.
- **Trailers in the hall:** tested by hand with one film, not in the automatic tests, because they depend on YouTube.
- **Email:** delivery of password reset codes through a real mail server.
- **Location:** the browser's permission prompt for "Use my location".
- **Other browsers and devices:** only desktop Chrome was used. The mobile test is Chrome at phone size, not a real phone.
- **Heavy traffic:** the concurrency tests check correctness with up to 20 simultaneous requests, not speed under load.
- **Forecast accuracy:** the model was tested on generated history. Its accuracy on real sales is unknown.
