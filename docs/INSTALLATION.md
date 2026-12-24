# Installation guide

## You need

- Python 3.11 or newer
- A browser with WebGL. Without it, the seat page falls back to the 2D plan
- Git
- Google Chrome, only for the browser tests

## Steps (Windows PowerShell)

1. Create the virtual environment and install the packages.
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements.txt
   ```
2. Copy the settings file and edit it.
   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```
   Set `SUPERADMIN_EMAIL` and a long `SUPERADMIN_PASSWORD`. For a demonstration without Razorpay, set `RAZORPAY_KEY_ID=` (blank) and `ENABLE_PAYMENT_SIMULATOR=true`. The `DEMO_` lines create one customer and one theatre owner. Choose your own passwords, and leave them out on a real site.
3. Create the database.
   ```powershell
   .\.venv\Scripts\python manage.py init
   ```
4. Start the app.
   ```powershell
   .\.venv\Scripts\python -m streamlit run app.py
   ```

`init` is safe to repeat. The app also runs it at start-up, and sample theatres always have the next seven days scheduled.

## Look inside the database

The file is `database/theatre.db`. Open it with [DB Browser for SQLite](https://sqlitebrowser.org/), or:

```powershell
.\.venv\Scripts\python -c "from database import query; print(query('SELECT * FROM bookings'))"
```

Money is stored in paise: 20000 means ₹200.

## Test on a phone

The server accepts connections from this computer only. To test on your own network, start it with `--server.address 0.0.0.0` and open the Network URL that Streamlit prints. Browsers share a location only over HTTPS or on localhost, so "Use my location" will not work this way.

## If something goes wrong

| Problem | Fix |
|---|---|
| "Payments are not set up" at checkout | Add Razorpay test keys or enable the simulator in `.env`, then restart |
| An account opens the films, not the owner console | It is a customer account. Use **Register your theatre** in the footer to open a theatre with it, or let a Super Admin assign one in **Theatre and Screens**. To add a Super Admin, run `python manage.py create-admin` |
| You changed `SUPERADMIN_PASSWORD` and it has no effect | It is used only to create the first administrator. Change it in Profile |
| The dashboard graphs are nearly empty | Press **Load sample sales** on the dashboard. It works for the theatres marked Demo |
| A trailer says it is still loading | It streams from YouTube, so it depends on the connection. **Open on YouTube** plays it there |
| 3D is slow | The hall lowers its resolution on weak GPUs. Check that hardware acceleration is on in the browser. The 2D plan always works |
| Start again with an empty database | Stop the app, back up, delete `database/theatre.db*`, run `init` |
