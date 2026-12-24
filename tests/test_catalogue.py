from datetime import timedelta

import pytest

import config
from conftest import PRICES, make_theatre
from database import execute, query
from services import catalogue, location, tmdb
from services.errors import AppError


def add(boss, world, time, day=None, **kw):
    return catalogue.add_show(boss, world["movie"], kw.get("screen", world["screen"]), day or world["day"], time,
                              "Kannada", "2D", PRICES)


def test_show_creation_and_overlap(boss, world):
    # The 120-minute film at 18:00 occupies the screen until 20:20.
    for clash in ("16:00", "18:00", "20:19"):
        with pytest.raises(AppError, match="overlaps"):
            add(boss, world, clash)
    add(boss, world, "20:20")
    add(boss, world, "15:40")
    second = catalogue.add_screen(boss, world["theatre"], "Screen 2")
    add(boss, world, "18:00", screen=second)
    assert len(catalogue.admin_shows([world["theatre"]])) == 4


def test_show_validation(boss, world):
    with pytest.raises(AppError, match="future"):
        add(boss, world, "10:00", day=(catalogue.today() - timedelta(days=1)).isoformat())
    with pytest.raises(AppError, match="price"):
        catalogue.add_show(boss, world["movie"], world["screen"], world["day"], "09:00", "Kannada", "2D", {"Gold": 1})


def test_default_screen_has_120_seats_in_every_category(world):
    seats = catalogue.screen_seats(world["screen"])
    assert len(seats) == 120 and {s["category"] for s in seats} == set(config.SEAT_CATEGORIES)


def test_only_films_with_real_shows_are_bookable(boss, world):
    lonely = catalogue.save_movie(boss, {"title": "No Shows", "language": "Hindi", "runtime": 100})
    films = {m["movie_id"]: m for m in catalogue.list_movies("Bengaluru")}
    assert films[world["movie"]]["bookable"] and not films[lonely]["bookable"]
    assert not {m["movie_id"]: m for m in catalogue.list_movies("Chennai")}[world["movie"]]["bookable"]


def test_haversine_known_distance():
    km = location.haversine_km(*config.CITIES["Bengaluru"], *config.CITIES["Chennai"])
    assert km == pytest.approx(290, abs=3)
    assert location.haversine_km(1, 2, 1, 2) == 0


def test_theatre_filtering_and_sorting(boss, world):
    far = make_theatre(boss, "Far Hall", lat=13.10, lon=77.60, amenities=["Parking", "Recliners"], locality="Yelahanka")
    make_theatre(boss, "Chennai Hall", "Chennai", 13.08, 80.27)
    names = [t["name"] for t in location.find_theatres("Bengaluru")]
    assert names == ["Test Hall", "Far Hall"]
    assert location.find_theatres("Bengaluru", origin=(13.10, 77.60))[0]["theatre_id"] == far
    assert [t["name"] for t in location.find_theatres("Bengaluru", amenities=["Recliners"])] == ["Far Hall"]
    assert [t["name"] for t in location.find_theatres("Bengaluru", search="yelahanka")] == ["Far Hall"]
    assert [t["name"] for t in location.find_theatres("Bengaluru", language="Kannada")] == ["Test Hall"]
    assert location.find_theatres("Bengaluru", max_price=5000) == []
    assert location.valid_point({"lat": "nan?", "lon": 1}) is None


def test_favourites_toggle(alice, world):
    catalogue.toggle_favourite(alice["user_id"], "movie", world["movie"])
    assert catalogue.favourites(alice["user_id"])["movie"] == [world["movie"]]
    catalogue.toggle_favourite(alice["user_id"], "movie", world["movie"])
    assert catalogue.favourites(alice["user_id"])["movie"] == []
    with pytest.raises(AppError):
        catalogue.toggle_favourite(alice["user_id"], "movie", 9999)


# --- TMDB, using responses in the documented shape (no network) -------------
FILM = {"id": 42, "title": "Real Film", "overview": "Plot", "original_language": "kn", "release_date": "2026-01-02",
        "genre_ids": [18], "poster_path": "/p.jpg", "backdrop_path": None, "vote_average": 7.5}
DETAILS = {**FILM, "genres": [{"id": 18, "name": "Drama"}], "runtime": 130,
           "credits": {"cast": [{"name": "Lead"}]}, "recommendations": {"results": [FILM]},
           "videos": {"results": [{"site": "YouTube", "type": "Teaser", "key": "teaser00000"},
                                  {"site": "YouTube", "type": "Trailer", "key": "trailer0000", "official": True}]}}


@pytest.fixture
def fake_tmdb(monkeypatch):
    calls = []

    class Reply:
        def __init__(self, body): self.body = body
        def raise_for_status(self): pass
        def json(self): return self.body

    def get(url, params, timeout, headers):
        calls.append(url)
        assert headers["Authorization"] == "Bearer token" and "token" not in str(params)
        if "genre" in url:
            return Reply({"genres": [{"id": 18, "name": "Drama"}]})
        return Reply(DETAILS if url.endswith("/42") else {"results": [FILM]})

    monkeypatch.setattr(config, "TMDB_ACCESS_TOKEN", "token")
    monkeypatch.setattr(tmdb.requests, "get", get)
    return calls


def test_tmdb_parsing_and_cache(fake_tmdb):
    film = tmdb.discover("now", "2026-01-10")[0]
    assert (film["language"], film["genres"]) == ("Kannada", ["Drama"])
    assert film["poster"] == "https://image.tmdb.org/t/p/w500/p.jpg"
    used = len(fake_tmdb)
    tmdb.discover("now", "2026-01-10")
    assert len(fake_tmdb) == used                                   # served from the cache


def test_tmdb_import_is_not_bookable_until_scheduled(boss, fake_tmdb):
    movie_id = tmdb.import_movie(boss, 42)
    film = catalogue.get_movie(movie_id)
    assert (film["runtime"], film["trailer_key"], film["cast"]) == (130, "trailer0000", ["Lead"])
    assert not catalogue.list_movies()[0]["bookable"]
    with pytest.raises(AppError, match="already"):
        tmdb.import_movie(boss, 42)


def test_tmdb_outage_uses_stale_cache_or_explains(fake_tmdb, monkeypatch):
    tmdb.search("real")
    execute("UPDATE api_cache SET expires_at = expires_at - 90000")

    def down(*a, **k): raise tmdb.requests.ConnectionError()
    monkeypatch.setattr(tmdb.requests, "get", down)
    assert tmdb.search("real")[0]["title"] == "Real Film"
    with pytest.raises(AppError, match="unavailable"):
        tmdb.search("something else")


def test_foreign_keys_and_mandatory_table_shape():
    columns = [(c["name"], c["type"], c["notnull"], c["pk"]) for c in query("PRAGMA table_info(bookings)")]
    assert columns == [("booking_id", "INTEGER", 0, 1), ("customer_name", "TEXT", 1, 0), ("movie_name", "TEXT", 1, 0),
                       ("show_date", "DATE", 1, 0), ("ticket_count", "INTEGER", 1, 0)]
    with pytest.raises(Exception, match="FOREIGN KEY"):
        execute("INSERT INTO theatre_admins VALUES (999, 999)")
