# Viva questions and answers

**1. What does the project do?**
Customers find a film, explore a 3D hall, choose seats, pay and get a QR ticket. Theatre owners add booking records, manage shows and prices, and see the collection for each film.

**2. Why Streamlit?**
The assessment requires it, and it keeps routing, sessions and logic in Python. Its standard widgets cannot draw a 3D hall, so the customer portal is a custom Streamlit component.

**3. What does bidirectional mean here?**
Python sends data to the component as `props`. JavaScript sends events back with `setComponentValue`. A seat click travels from Three.js to Python to SQLite, and the new status returns the same way.

**4. Why does Streamlit rerun the whole script, and how do you avoid handling an event twice?**
That is its execution model. Each event has a unique id. `portal.run` stores the last id it handled and ignores it on later reruns.

**5. Why does `bookings` have only five columns?**
The assessment fixes them. Everything else is in `booking_details`, linked by `booking_id`.

**6. How do you find the most booked movie?**
`SELECT movie_name, SUM(ticket_count) ... GROUP BY movie_name ORDER BY tickets DESC`, then take the first row. It sums tickets. It does not count bookings.

**6a. How is box-office collection worked out?**
For online bookings it is the ticket price paid after any discount. For counter records it is the ticket count times the theatre's counter price, saved at the time of sale. Food, fees, tax and cancelled bookings are left out. `analytics.box_office` groups the `booking_sales` view by film.

**6b. How does an owner see only their own theatre?**
`theatre_admins` links users to theatres. Each query filters by the theatre ids that the database returns for that user, not by anything the browser sends.

**6c. How does a customer's booking appear on the owner's screen?**
Both sides read one database. A part of the dashboard refreshes itself every three seconds. When the number or state of bookings has changed, the whole page is redrawn.

**6d. How do customers and owners share one login?**
The login only proves who you are. Python then reads the role from the database and opens the films or the console. Every owner function checks the role and the theatre again.

**6e. Are the numbers on the dashboard real?**
They are always counted from the database. For a demonstration an owner can load sample sales. These are marked in the database and by name, they can be removed with one click, and the forecast never learns from them.

**7. How do you prevent double booking?**
Three layers: a primary key on the seat hold, `BEGIN IMMEDIATE` transactions, and a unique index that allows one confirmed sale per seat and show. A test has 20 threads compete for one seat, and exactly one wins.

**8. What does `BEGIN IMMEDIATE` do?**
It takes SQLite's write lock at the start of the transaction. Nobody can change the seat between our check and our update.

**9. What is a partial unique index?**
One that covers only some rows. Ours has `WHERE status='confirmed'`, so a cancelled seat can be sold again.

**10. How do five-minute holds expire?**
Each hold stores `expires_at`. Queries ignore expired holds, and the next lock request deletes them. No background job is needed.

**11. Why store money as integers?**
Floats cannot represent values such as 0.1 exactly. Paise as integers avoid rounding errors.

**12. How do you know a payment is genuine?**
We check Razorpay's HMAC signature with our secret key. Then we fetch the payment from Razorpay and compare the order, amount, currency and status with our record.

**13. What if the browser sends a false success message?**
It cannot produce a valid signature without the secret key, so nothing is booked.

**14. What is idempotency?**
Doing something twice has the same effect as doing it once. If a callback and a webhook both report one payment, the second finds the payment id already saved and returns the same booking.

**15. What if the payment succeeds after the hold expires?**
If the seats are free, the booking is confirmed. If someone else has them, the payment is refunded in full.

**16. Why is the webhook a separate process?**
Streamlit cannot accept POST requests from other servers. The webhook uses Python's built-in HTTP server and the same `payments` functions.

**17. How are passwords stored?**
As Argon2id hashes. Argon2 is slow and uses a lot of memory, which makes guessing expensive. Each hash has its own salt.

**18. Hashing or encryption?**
Encryption can be reversed with a key. Hashing cannot. We only need to check a password, never read it.

**19. How does role-based access work?**
Each admin function reads the user's role and theatres from the database before it acts. Hiding a button is not security, so the check is in the service.

**20. How do you stop SQL injection?**
Values go through `?` placeholders. SQLite treats them as data, never as SQL.

**21. How is distance calculated?**
With the Haversine formula, which gives the shortest distance over a sphere from two latitude and longitude pairs. It is not road distance.

**22. How does clicking a 3D seat work?**
A raycaster sends a line from the camera through the mouse position. The first seat it meets is the one you clicked. Its instance number gives the seat id.

**23. What is instancing?**
Drawing many copies of one shape in a single GPU call. All the standard seats share one mesh, each with its own position and colour.

**23a. How does the 3D hall look realistic and still run smoothly?**
The slow part, following light as it bounces around the room, is done once in Blender. Each point of the model stores how much light it gets from the house lights and from the screen. The browser only mixes those two numbers. This is called baked lighting.

**24. How does the best-seat feature work?**
It lists every group of neighbouring free seats that fits the budget, scores each seat by its angles and distance, and picks the best group. If no row fits the group, it splits the group into two nearby blocks.

**25. How does a QR ticket work?**
The code holds the booking reference and an HMAC made with our secret. A changed code fails the check. Check-in runs one `UPDATE ... WHERE checked_in_at IS NULL`, so a second scan changes nothing and is refused.

**26. Which machine learning model do you use, and why does it sometimes refuse?**
A random forest that predicts tickets per show. It needs at least 60 finished shows over 14 days with sales. With less data the honest answer is "not enough history". It also shows its error next to a simple average.

**27. Does dynamic pricing change prices automatically?**
No. It creates a suggestion with a reason. Prices change only when an administrator approves.

**28. Why not use TMDB for showtimes?**
TMDB has film details, not theatre schedules. A film is bookable only if a row exists in `shows`.

**29. What are the main limitations?**
SQLite has one writer at a time, so this suits one server. Razorpay and TMDB need real keys to test against the live services.

**30. How did you use AI?**
An AI assistant generated the code from a written specification, wrote the tests, ran them and fixed what failed. The Git history and testing report show the stages.
