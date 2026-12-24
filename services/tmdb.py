"""TMDB client: film information only. TMDB does not provide local showtimes."""
import hashlib
import json

import requests

import config
from database import now, one, transaction
from services.errors import AppError

API = "https://api.themoviedb.org/3"
IMAGE = "https://image.tmdb.org/t/p"
LANGUAGE_CODES = {"en": "English", "kn": "Kannada", "hi": "Hindi", "te": "Telugu", "ta": "Tamil", "ml": "Malayalam"}
_SPOKEN = "|".join(LANGUAGE_CODES)


def enabled():
    return bool(config.TMDB_ACCESS_TOKEN)


def _get(path, **params):
    """GET with a SQLite cache, so repeat visits do not call TMDB again."""
    if not enabled():
        raise AppError("TMDB is not configured. Add TMDB_ACCESS_TOKEN to .env.")
    raw = path + json.dumps(params, sort_keys=True)
    key = hashlib.sha256(raw.encode()).hexdigest()
    cached = one("SELECT body, expires_at FROM api_cache WHERE cache_key=?", (key,))
    if cached and cached["expires_at"] > now():
        return json.loads(cached["body"])
    try:
        reply = requests.get(API + path, params=params, timeout=10,
                             headers={"Authorization": f"Bearer {config.TMDB_ACCESS_TOKEN}"})
        reply.raise_for_status()
        body = reply.json()
    except (requests.RequestException, ValueError):
        if cached:                      # stale information beats none
            return json.loads(cached["body"])
        raise AppError("Film information is unavailable right now.") from None
    with transaction() as db:
        db.execute("DELETE FROM api_cache WHERE expires_at < ?", (now() - 7 * 86400,))
        db.execute("INSERT OR REPLACE INTO api_cache VALUES (?,?,?)",
                   (key, json.dumps(body), now() + config.TMDB_CACHE_SECONDS))
    return body


def _genres():
    return {g["id"]: g["name"] for g in _get("/genre/movie/list", language="en")["genres"]}


def _summary(item, genres):
    return {
        "tmdb_id": item["id"], "title": item.get("title") or "",
        "overview": item.get("overview") or "",
        "language": LANGUAGE_CODES.get(item.get("original_language"), item.get("original_language", "")),
        "release_date": item.get("release_date") or "",
        "genres": [genres[g] for g in item.get("genre_ids", []) if g in genres],
        "poster": f"{IMAGE}/w500{item['poster_path']}" if item.get("poster_path") else "",
        "backdrop": f"{IMAGE}/w1280{item['backdrop_path']}" if item.get("backdrop_path") else "",
        "tmdb_rating": item.get("vote_average") or None}


def _list(path, **params):
    genres = _genres()
    return [_summary(i, genres) for i in _get(path, **params).get("results", []) if i.get("title")]


def discover(kind, today):
    """'now', 'upcoming' or 'trending' in India, in the six supported languages."""
    if kind == "trending":
        return _list("/trending/movie/week")
    from datetime import date, timedelta
    day = date.fromisoformat(today)
    window = ((day - timedelta(days=45), day) if kind == "now"
              else (day + timedelta(days=1), day + timedelta(days=120)))
    return _list("/discover/movie", region="IN", with_original_language=_SPOKEN,
                 with_release_type="2|3", sort_by="popularity.desc",
                 **{"release_date.gte": window[0].isoformat(), "release_date.lte": window[1].isoformat()})


def search(text):
    text = str(text).strip()[:100]
    return _list("/search/movie", query=text, region="IN") if text else []


def details(tmdb_id):
    """Everything needed for a detail page or an import, in one request."""
    data = _get(f"/movie/{int(tmdb_id)}", append_to_response="credits,videos,recommendations")
    genres = {g["id"]: g["name"] for g in data.get("genres", [])}
    film = _summary({**data, "genre_ids": list(genres)}, genres)
    film["runtime"] = data.get("runtime") or 0
    film["cast"] = [c["name"] for c in data.get("credits", {}).get("cast", [])[:8]]
    videos = [v for v in data.get("videos", {}).get("results", [])
              if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")]
    videos.sort(key=lambda v: (v["type"] != "Trailer", not v.get("official")))
    film["trailer_key"] = videos[0]["key"] if videos else ""
    all_genres = _genres()
    film["recommendations"] = [_summary(r, all_genres) for r in
                               data.get("recommendations", {}).get("results", [])[:6]]
    return film


def dress_catalogue():
    """Give films without a TMDB id their official poster and rating.

    Runs at start-up when a token is set. Best effort: a film TMDB does not know
    keeps the pictures it has."""
    if not enabled():
        return 0
    from database import query
    dressed = 0
    try:
        for film in query("SELECT movie_id, title, language, release_date FROM movies WHERE tmdb_id IS NULL"):
            year = (film["release_date"] or "")[:4]
            match = next((f for f in search(film["title"]) if f["title"].lower() == film["title"].lower()
                          and f["language"] == film["language"] and f["release_date"][:4] == year), None)
            if not match or not match["poster"] or one("SELECT 1 FROM movies WHERE tmdb_id=?", (match["tmdb_id"],)):
                continue
            with transaction() as db:
                db.execute("UPDATE movies SET tmdb_id=?, tmdb_rating=?, poster=?, backdrop=COALESCE(NULLIF(?,''), backdrop) "
                           "WHERE movie_id=?", (match["tmdb_id"], match["tmdb_rating"], match["poster"], match["backdrop"],
                                                film["movie_id"]))
            dressed += 1
    except AppError:
        pass
    return dressed


def import_movie(actor, tmdb_id):
    """Copy a TMDB film into the catalogue so that shows can be scheduled."""
    from services import catalogue
    film = details(tmdb_id)
    if film["language"] not in config.LANGUAGES:
        raise AppError("Only films in the six supported languages can be imported.")
    return catalogue.save_movie(actor, {
        "tmdb_id": film["tmdb_id"], "title": film["title"], "overview": film["overview"],
        "genres": ",".join(film["genres"]), "language": film["language"],
        "runtime": film["runtime"] or 120, "release_date": film["release_date"] or None,
        "cast_names": ",".join(film["cast"]), "poster": film["poster"], "backdrop": film["backdrop"],
        "trailer_key": film["trailer_key"], "tmdb_rating": film["tmdb_rating"]})
