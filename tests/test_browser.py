"""Drives the running app in Google Chrome, on a temporary database.

    python -m pytest tests/test_browser.py
Set SHOTS=<folder> to keep a screenshot of every step.
"""
import os
import re
import socket
import sqlite3
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect
expect.set_options(timeout=30000)          # a busy GPU can freeze the page for seconds
pytestmark = pytest.mark.browser
ROOT = Path(__file__).resolve().parent.parent
FRAME = 'iframe[title*="cinetrack_ui"]'
SIZES = {"desktop": {"width": 1440, "height": 900}, "mobile": {"width": 390, "height": 844}}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    folder = tmp_path_factory.mktemp("browser")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "DATABASE_PATH": str(folder / "theatre.db"), "APP_SECRET": "browser-test", "DEMO_DATA": "true",
           "ENABLE_PAYMENT_SIMULATOR": "true", "RAZORPAY_KEY_ID": "", "RAZORPAY_KEY_SECRET": "", "TMDB_ACCESS_TOKEN": "",
           "SUPERADMIN_EMAIL": "admin@example.com", "SUPERADMIN_PASSWORD": "admin-pass-1",
           "DEMO_CUSTOMER_EMAIL": "customer@example.com", "DEMO_CUSTOMER_PASSWORD": "customer-pass-1",
           "DEMO_OWNER_EMAIL": "owner@example.com", "DEMO_OWNER_PASSWORD": "owner-pass-1"}
    subprocess.run([sys.executable, "manage.py", "init"], cwd=ROOT, env=env, check=True, capture_output=True)
    with open(folder / "log.txt", "w") as log:
        server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
                                   "--server.port", str(port)], cwd=ROOT, env=env, stdout=log, stderr=log)
    url = f"http://localhost:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/_stcore/health", timeout=1)
            break
        except OSError:
            import time
            time.sleep(.2)
    yield {"url": url, "db": folder / "theatre.db", "log": folder / "log.txt"}
    server.terminate()
    server.wait(10)


@pytest.fixture(scope="module")
def chrome():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--ignore-gpu-blocklist", "--enable-gpu"])
        yield browser
        browser.close()


class Visitor:
    """One browser profile, with helpers that act inside the component."""

    def __init__(self, chrome, app, size, name):
        self.app, self.name, self.step = app, name, 0
        self.context = chrome.new_context(viewport=SIZES[size], has_touch=size == "mobile", accept_downloads=True)
        self.context.set_default_timeout(30000)
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.ui = self.page.frame_locator(FRAME)

    def open(self, query=""):
        self.page.goto(self.app["url"] + query)
        self.ui.locator("#nav .bar").wait_for(state="attached")
        return self

    def js(self, code):
        return next(f for f in self.page.frames if "cinetrack_ui" in f.url).evaluate(code)

    def shot(self, label, wait=700):
        if os.getenv("SHOTS"):
            self.page.wait_for_timeout(wait)
            self.step += 1
            self.page.screenshot(path=f"{os.environ['SHOTS']}/{self.name}-{self.step:02d}-{label}.png")

    def register(self, email):
        self.ui.get_by_label("Full name").fill("Browser Tester")
        self.ui.get_by_label("Email").fill(email)
        self.ui.get_by_label("Mobile number").fill("9876543210")
        self.ui.locator("#a-password").fill("browser-pass-1")
        self.ui.get_by_role("button", name="Create account").click()

    def until(self, condition, message):
        for _ in range(150):
            if self.js(condition):
                return
            self.page.wait_for_timeout(100)
        raise AssertionError(message)

    def hall_ready(self):
        self.ui.locator("#stage.ready").wait_for()
        self.until("window.cinetrackHall?.flight === null", "the camera move never finished")

    def click_seat_3d(self, label):
        """Click the seat's real position on the WebGL canvas."""
        point = self.js(f"(() => {{ const h = window.cinetrackHall; return h.screenPoint(h.seats.find(s => s.label === '{label}').id); }})()")
        self.page.mouse.click(point["x"], point["y"])


@pytest.fixture
def visit(chrome, app):
    made = []

    def make(size="desktop", name="visitor"):
        made.append(Visitor(chrome, app, size, name))
        return made[-1]
    yield make
    for v in made:
        v.context.close()
        assert v.errors == []


def rows(app, sql):
    db = sqlite3.connect(app["db"])
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def first_show(app):
    return rows(app, "SELECT show_id FROM shows JOIN screens USING (screen_id) WHERE theatre_id=1 AND starts_at > "
                     "strftime('%s','now') + 86400 ORDER BY starts_at LIMIT 1")[0][0]


def test_full_booking_in_3d(visit, app):
    v = visit(name="booking").open()
    v.shot("home", 1500)
    v.ui.locator(".slide.on").get_by_role("button", name="Book seats").click()
    v.ui.get_by_role("heading", name="Showtimes in Bengaluru").wait_for()
    v.ui.locator(".days button").nth(1).click()
    v.shot("film")
    v.ui.locator(".time:not([disabled])").first.click()

    # An anonymous visitor may explore the hall, but must log in to hold a seat.
    v.hall_ready()
    v.shot("hall")
    v.click_seat_3d("F6")
    expect(v.ui.locator("#toasts")).to_contain_text("Log in")
    v.ui.get_by_role("button", name="Log in to choose seats").click()
    v.shot("login", 1200)
    v.ui.get_by_role("button", name="Create an account").click()
    v.register("journey@example.com")

    # Back in the same hall: click two seats on the WebGL canvas itself.
    v.hall_ready()
    v.click_seat_3d("F6")
    expect(v.ui.locator(".mine li")).to_have_count(1)
    v.click_seat_3d("F7")
    expect(v.ui.locator(".mine")).to_contain_text("F7")
    expect(v.ui.locator("#timer")).to_be_visible()
    for _ in range(100):                                    # Three.js -> Streamlit -> SQLite
        held = rows(app, "SELECT s.label FROM seat_reservations JOIN seats s USING (seat_id) ORDER BY 1")
        if len(held) == 2:
            break
        v.page.wait_for_timeout(100)
    assert held == [("F6",), ("F7",)]
    expect(v.ui.locator(".mine li")).to_have_count(2)        # an older reply must not undo the second click
    v.shot("selected")
    v.ui.get_by_role("button", name="Sit here").click()
    expect(v.ui.locator("#where")).to_have_text("Sitting in F7")
    v.shot("seat-view", 2300)
    assert v.js("window.cinetrackHall.up") is False                           # sitting down dims the house lights
    v.ui.get_by_role("button", name="House lights").click()
    v.until("window.cinetrackHall.house > .95", "the house lights did not come up")
    v.ui.get_by_role("button", name="Walk").click()
    expect(v.ui.locator("#where")).to_have_text("Walking around")
    v.hall_ready()
    before = v.js("window.cinetrackHall.camera.position.z")
    v.page.keyboard.down("s")
    v.until(f"window.cinetrackHall.camera.position.z > {before} + .3", "walking backwards did not move the camera")
    v.page.keyboard.up("s")
    v.shot("walk")
    v.ui.get_by_role("button", name="Continue with 2 seats").click()

    v.ui.get_by_role("heading", name="Something to eat?").wait_for()
    v.ui.get_by_role("group", name="Cola quantity").get_by_label("More").click()
    v.shot("food")
    v.ui.locator("#to-pay").click()
    v.ui.get_by_label("Offer code").fill("cine10")
    v.ui.get_by_role("button", name="Apply").click()
    expect(v.ui.locator(".bill")).to_contain_text("CINE10")
    v.shot("checkout")

    # A declined payment books nothing; the retry succeeds.
    v.ui.locator("[data-act=pay]").click()
    v.shot("simulator")
    v.ui.get_by_role("button", name="Simulate failure").click()
    expect(v.ui.locator("#toasts")).to_contain_text("payment failed")
    assert rows(app, "SELECT COUNT(*) FROM bookings") == [(0,)]
    v.ui.locator("[data-act=pay]").click()
    v.ui.get_by_role("button", name="Simulate success").click()
    v.ui.get_by_role("heading", name="You’re booked").wait_for()
    v.shot("ticket", 1500)
    assert rows(app, "SELECT customer_name, ticket_count FROM bookings") == [("Browser Tester", 2)]
    with v.page.expect_download() as download:
        v.ui.get_by_role("button", name="Download PDF ticket").click()
    assert Path(download.value.path()).read_bytes().startswith(b"%PDF")

    # The session survives a page reload; cancellation goes to the theatre.
    v.page.reload()
    v.ui.locator("#nav").get_by_role("button", name="My Bookings").click()
    v.ui.get_by_text("Seats F6, F7").wait_for()
    v.shot("account")
    v.ui.get_by_role("button", name="Cancel booking").click()
    v.ui.get_by_role("button", name="Request cancellation").click()
    v.ui.get_by_text("Cancellation requested", exact=True).wait_for()


def test_two_customers_see_each_others_seats(visit, app):
    show = first_show(app)
    a, b = visit(name="a").open("?page=register"), visit(name="b")
    a.ui.locator("#nav").get_by_role("button", name="Log in").click()
    a.ui.get_by_role("button", name="Create an account").click()
    a.register("a@example.com")
    a.ui.locator(".who").wait_for()
    a.open(f"?page=seats&show={show}")
    a.ui.get_by_role("button", name="2D plan").click()
    a.ui.get_by_role("button", name="Seat D5,").click()
    expect(a.ui.get_by_role("button", name="Seat D5,")).to_have_attribute("aria-pressed", "true")
    a.page.wait_for_timeout(700)
    b.open(f"?page=seats&show={show}")
    b.ui.get_by_role("button", name="2D plan").click()
    expect(b.ui.get_by_role("button", name="Seat D5,")).to_have_attribute("aria-disabled", "true")
    a.ui.get_by_role("button", name="Seat D5,").click()     # let go: B sees it within one poll
    expect(b.ui.get_by_role("button", name="Seat D5,")).not_to_have_attribute("aria-disabled", "true", timeout=12000)
    a.ui.locator(".finder select[name=size]").select_option("4")
    a.ui.get_by_role("button", name="Pick for me").click()
    expect(a.ui.locator(".mine li")).to_have_count(4)
    a.shot("plan")


def test_login_errors_filters_and_history(visit):
    v = visit(name="browse").open()
    v.ui.locator("#nav").get_by_role("button", name="Log in").click()
    v.ui.get_by_label("Email").fill("nobody@example.com")
    v.ui.locator("#a-password").fill("wrong-password")
    v.ui.locator(".desk").get_by_role("button", name="Log in").click()
    expect(v.ui.locator(".form-error")).to_have_text("Email or password is incorrect.")
    assert v.ui.get_by_label("Email").input_value() == "nobody@example.com"
    v.ui.get_by_role("button", name="Show password").click()
    assert v.ui.locator("#a-password").get_attribute("type") == "text"

    v.ui.locator("#nav").get_by_role("button", name="Movies").click()
    v.ui.get_by_role("heading", name="Movies").wait_for()
    v.ui.get_by_label("Language").select_option("Kannada")
    expect(v.ui.locator("#results .card")).to_have_count(6)
    v.shot("movies")
    v.ui.locator("#nav").get_by_role("button", name="Theatres").click()
    expect(v.ui.locator(".hall")).to_have_count(3)
    v.shot("theatres", 2500)
    v.ui.locator("#t-search").fill("white")
    expect(v.ui.locator(".hall")).to_have_count(1)
    v.ui.locator("#city").select_option("Chennai")
    v.ui.locator("#t-search").fill("")
    v.ui.get_by_role("heading", name="CineTrack T. Nagar").wait_for()
    v.page.go_back()
    v.ui.get_by_role("heading", name="Movies", exact=True).wait_for()


def test_pages_scroll_by_hand(visit, app):
    """Real wheel, keyboard and finger input. Scripts can scroll a frame that people cannot, so scrollTo proves nothing."""
    film = rows(app, "SELECT movie_id FROM shows LIMIT 1")[0][0]
    v = visit(name="wheel").open()
    v.page.keyboard.press("PageDown")                       # without clicking the page first
    v.until("scrollY > 200", "Page Down did not scroll the home page")
    for query in ("", "?page=movies", f"?page=movie&id={film}", "?page=theatres"):
        v.open(query)
        v.page.mouse.move(700, 500)
        v.page.mouse.wheel(0, 600)
        v.until("scrollY > 200", f"the mouse wheel did not scroll {query or 'the home page'}")

    phone = visit("mobile", name="swipe").open("?page=movies")
    touch = phone.context.new_cdp_session(phone.page)
    touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 190, "y": 650}]})
    for y in range(620, 220, -30):
        touch.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 190, "y": y}]})
        phone.page.wait_for_timeout(16)
    touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    phone.until("scrollY > 200", "a finger swipe did not scroll the page")


@pytest.mark.parametrize("size", ["desktop", "mobile"])
def test_pages_fit_the_screen(visit, app, size):
    v = visit(size, name=f"fit-{size}")
    film = rows(app, "SELECT movie_id FROM shows LIMIT 1")[0][0]
    for query in ("", "?page=movies", f"?page=movie&id={film}", "?page=theatres", f"?page=seats&show={first_show(app)}"):
        v.open(query)
        if "seats" in query:
            v.hall_ready()
        v.shot(query.split("=")[1].split("&")[0] if query else "home", 1200)
        assert v.js("document.documentElement.scrollWidth <= innerWidth"), f"{query} scrolls sideways"
    if size == "mobile":
        v.ui.get_by_role("button", name="2D plan").click()
        v.shot("plan")
    v.open().ui.locator("#nav [data-nav=login]").click()
    v.ui.locator(".desk").wait_for()
    v.shot("login", 1200)


def test_admin_console(visit, app):
    """Customers cannot open it; a Super Admin can use all six sections."""
    v = visit(name="admin").open("?page=admin")
    expect(v.ui.locator(".slide.on h1")).to_be_visible()                      # sent to the home page instead
    v.ui.locator("#nav").get_by_role("button", name="Log in").click()
    v.ui.get_by_label("Email").fill("admin@example.com")
    v.ui.locator("#a-password").fill("admin-pass-1")
    v.ui.locator(".desk").get_by_role("button", name="Log in").click()
    v.ui.locator("#nav").get_by_role("button", name="Admin").click()
    page = v.page
    page.get_by_text("Total tickets sold").wait_for()

    def section(name):
        page.get_by_role("radio", name=name, exact=True).or_(page.get_by_role("button", name=name, exact=True)).first.click()

    section("Bookings")
    page.get_by_label("Customer name").fill("Counter Customer")
    movie = page.get_by_label("Movie name")                                   # pick a film, or type one that is not listed
    movie.click()
    movie.fill("Counter Film")
    movie.press("Enter")
    page.get_by_label("Ticket count", exact=True).fill("7")
    page.get_by_role("button", name="Add record").click()
    page.get_by_text(re.compile(r"Booking record \d+ added")).wait_for()
    assert rows(app, "SELECT movie_name, ticket_count FROM bookings WHERE customer_name='Counter Customer'") == [("Counter Film", 7)]
    v.shot("bookings")
    for name, proof in (("Movies and Shows", "Change a show"), ("Theatre and Screens", "Save theatre"),
                        ("Payments and Refunds", "simulator is active"), ("Analytics", "Net revenue"), ("Dashboard", "Most booked movie")):
        section(name)
        page.get_by_text(proof).first.wait_for()
        page.wait_for_timeout(400)
        assert page.locator("[data-testid=stException]").count() == 0, name
        v.shot(name.split()[0].lower())


def test_theatre_owner(visit, app):
    """An owner logs in on their own tab and sees only their theatre: records, tickets, top film and box office."""
    v = visit(name="owner").open()
    v.ui.locator("#nav").get_by_role("button", name="Log in").click()

    def log_in(email, password):
        v.ui.get_by_role("tab", name="Theatre owner").click()
        v.ui.get_by_label("Email").fill(email)
        v.ui.locator("#a-password").fill(password)
        v.ui.locator(".desk").get_by_role("button", name="Log in").click()

    log_in("customer@example.com", "customer-pass-1")                         # a customer is not let in here
    expect(v.ui.locator(".form-error")).to_contain_text("This is a customer account")
    log_in("owner@example.com", "owner-pass-1")
    page = v.page
    page.get_by_text("Box-office collection by movie").wait_for()
    expect(page.get_by_text("CineTrack Indiranagar").first).to_be_visible()

    page.get_by_role("radio", name="Bookings", exact=True).or_(page.get_by_role("button", name="Bookings", exact=True)).first.click()
    page.get_by_label("Customer name").fill("Walk-in Guest")
    movie = page.get_by_label("Movie name")
    movie.click()
    movie.fill("Kaatera")
    movie.press("Enter")
    page.get_by_label("Ticket count", exact=True).fill("3")
    page.get_by_role("button", name="Add record").click()
    page.get_by_text(re.compile(r"Booking record \d+ added")).wait_for()
    assert rows(app, """SELECT b.movie_name, b.ticket_count, t.name FROM bookings b JOIN counter_sales c USING (booking_id)
        JOIN theatres t USING (theatre_id) WHERE b.customer_name = 'Walk-in Guest'""") == [("Kaatera", 3, "CineTrack Indiranagar")]
    page.get_by_role("radio", name="Dashboard", exact=True).or_(page.get_by_role("button", name="Dashboard", exact=True)).first.click()
    page.get_by_text("Total tickets sold").wait_for()
    expect(page.locator("[data-testid=stMetric]").first).to_contain_text("3")
    v.shot("owner")
    page.reload()                                                             # still logged in after a refresh
    v.ui.locator("#nav .bar").or_(page.get_by_text("Total tickets sold")).first.wait_for(state="attached")
    assert any(c["name"] == "cinetrack_session" for c in v.context.cookies())
