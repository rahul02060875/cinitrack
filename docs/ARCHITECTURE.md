# System architecture

## Overview

```mermaid
flowchart LR
  subgraph Browser
    UI[Portal component<br/>HTML, CSS, JS, GSAP]
    HALL[Three.js auditorium]
    ADM[Admin console<br/>Streamlit widgets]
  end
  subgraph Python
    APP[app.py] --> PORTAL[customer/portal.py]
    APP --> CONSOLE[admin/console.py]
    PORTAL --> SVC[services/]
    CONSOLE --> SVC
    HOOK[webhook server] --> SVC
  end
  HALL <--> UI
  UI <-->|props and events| APP
  ADM <--> APP
  SVC --> DB[(theatre.db)]
  SVC --> TMDB[TMDB API]
  SVC --> RZP[Razorpay API]
  UI -->|hosted checkout| RZP
  UI --> OSM[OpenStreetMap tiles]
  RZP -->|signed webhook| HOOK
```

Rules live in `services/`, which never imports Streamlit. The portal, the admin console, the webhook server and the tests all call the same functions, so no screen can skip a check.

## How JavaScript and Python talk

Streamlit reruns `app.py` from the top on every interaction.

1. JavaScript calls `send("seats", {show_id, seat_ids})`. The event has a unique id and waits in a queue.
2. Streamlit reruns. `portal.run` sees an id it has not handled, calls `_seats`, and reruns once more.
3. Fresh page data and `ack: <id>` go back as props. JavaScript redraws and sends the next event.

The seat page also polls every seven seconds, which is how one customer sees another's seats change.

## How a booking reaches the owner

The dashboard's **Live bookings** list is a Streamlit fragment that runs every three seconds. It draws the newest bookings, then compares `analytics.pulse`, a cheap fingerprint of the theatre's sales, with the previous one. Only when it differs is the whole page redrawn, so the totals and graphs follow. In the other sections the same check shows a notice and leaves the page alone, because the owner may be filling in a form.

## Data flow

### Level 0

```mermaid
flowchart LR
  C[Customer] -->|account, seats, payment| S((CineTrack 3D))
  S -->|shows, seat status, ticket| C
  A[Theatre staff] -->|shows, prices, decisions| S
  S -->|reports, requests| A
  S <-->|film details| T[TMDB]
  S <-->|orders, payments, refunds| R[Razorpay]
```

### Level 1: booking

```mermaid
flowchart TD
  C[Customer] -->|seat clicks| L((1 Lock seats))
  L <--> SR[(seat_reservations)]
  C -->|food, offer| Q((2 Price order))
  SR --> Q
  P[(show_prices, food_items, offers)] --> Q
  Q --> D[(booking_details, booking_seats, booking_food)]
  D --> O((3 Create payment order)) --> PAY[(payments)]
  O <--> R[Razorpay]
  R -->|payment id, signature| V((4 Verify payment))
  PAY --> V
  V --> F((5 Confirm))
  F --> B[(bookings)]
  F --> T[(tickets)]
  F -->|seats lost| RF[(refunds)]
  T -->|PDF and QR| C
```

## Confirming a payment

```mermaid
sequenceDiagram
  participant B as Browser
  participant P as payments.py
  participant R as Razorpay
  participant D as SQLite
  B->>P: order id, payment id, signature
  P->>P: check HMAC-SHA256 signature
  P->>R: fetch payment
  R-->>P: order, amount, currency, status
  P->>P: all must match our own record
  P->>D: BEGIN IMMEDIATE
  alt seats still free
    P->>D: bookings row, seats confirmed, ticket issued
  else seats taken
    P->>D: queue full refund
  end
  P->>D: COMMIT
  P-->>B: ticket or refund notice
```

| Situation | Result |
|---|---|
| The same callback or webhook arrives twice | The existing booking is returned. Nothing is added |
| A second payment for one booking | Refunded |
| Payment arrives after the hold ended, seats free | Confirmed |
| Payment arrives after the hold ended, seats taken | Refunded in full |
| Payment fails or is cancelled | The order stays open for a retry until the hold ends |
| The gateway fails during a refund | Marked failed. An administrator can retry it safely |

## Preventing double booking

1. `seat_reservations` has the primary key `(show_id, seat_id)`, so only one customer can hold a seat.
2. Writes use `BEGIN IMMEDIATE`, so SQLite handles competing buyers one after another.
3. `booking_seats` has a unique index on `(show_id, seat_id) WHERE status='confirmed'`. The database refuses a second sale even if the code has a bug.

## 3D auditorium

`services/layout.py` defines the room in metres. Python uses it to score seats, and the browser uses the same numbers to place them.

The view score starts at 100. It loses up to 35 points for sitting off centre, up to 40 when the screen fills much more or less than 45° of your vision, and up to 25 for looking up or down. These weights are a design choice, not an industry standard.

### How the hall is made

The hall is built once in Blender and drawn live in the browser.

1. `tools/hall/seat.py` sculpts a standard seat and a recliner. The padding is inflated with a cloth simulation, which gives it real creases.
2. `tools/hall/hall.py` builds the room around the same seat positions as `services/layout.py`. Blender's path tracer then works out how much light reaches each point: once for the house lights and once for the screen.
3. `tools/hall/pack.py` compresses the result into `frontend/models/`.
4. In the browser, each surface mixes the two stored lights. That is how the house lights dim and how the film lights the room without any slow real-time shadows.

What stays live: the seat colour (from the database), folded or open cushions, the picture or trailer on the screen, the reflections, the lights and the camera. Seats are drawn with instanced meshes, so a full hall needs only a few draw calls. A raycaster finds the clicked seat. On a weak GPU the hall lowers its resolution.

**The trailer on the screen** (`frontend/js/hall/reel.js`). A web page cannot copy a YouTube video into a 3D picture. So the player sits behind the 3D canvas, follows the camera, and shows through a hole where the screen is. It is fetched when the hall opens and waits, so that Play starts it quickly. Until the film arrives, the screen shows a turning clock hand.

Halls of 10 × 12, 8 × 10 and 12 × 16 seats have their own models. Any other size stretches the nearest one and draws plain steps. To light another size properly, build the seats once and then the hall:

```
blender -b --factory-startup -P tools/hall/seat.py -- <textures> seat.blend
blender -b --factory-startup -P tools/hall/hall.py -- seat.blend <textures> frontend/models hall size=9x14
```

Then add `[9, 14]` to `SIZES` in `frontend/js/hall/room.js`. `<textures>` is a folder with the ambientCG sets `Carpet012`, `Fabric030` and `Wood049` (1K JPG).

## Security

| Risk | Protection |
|---|---|
| Stolen passwords | Argon2id hashes. Five login attempts per 15 minutes |
| Session theft | Random 256-bit token, stored only as a hash, 12-hour life, `SameSite=Strict` |
| A customer registering a theatre to get more access | The account gains that one new theatre only. Five attempts a day. A Super Admin can hide the theatre |
| A customer calling owner functions, or an owner opening another theatre | Each owner service re-reads the role and theatre list from the database |
| SQL injection | Parameterised queries |
| Script injection | The `html` template escapes every value |
| Changed prices | The browser never sends a price. Python calculates all amounts |
| Forged payments or webhooks | HMAC checks in constant time, plus a server-side fetch |
| Forged tickets | QR codes carry an HMAC |
| Spreadsheet formulas in CSV | Risky leading characters are neutralised |
