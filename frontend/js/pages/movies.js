import { $, $$, clock, date, html, icon, length, money, movieCard, native, nav, picture, poster, weekday } from '../ui.js';
import { trailer } from '../trailer.js';

/* --- catalogue ----------------------------------------------------------- */
const pick = { genre: '', language: '', when: '' };
let q = '';
function matches(m) {
  const text = `${m.title} ${m.language} ${(m.genres || []).join(' ')} ${(m.cast || []).join(' ')}`.toLowerCase();
  return q.toLowerCase().split(/\s+/).every(w => text.includes(w)) && (!pick.genre || m.genres.includes(pick.genre))
    && (!pick.language || m.language === pick.language) && (!pick.when || (pick.when === 'now' ? m.bookable : m.upcoming));
}
const select = (name, label, options) => html`<label class="pick"><span>${label}</span><select id="f-${name}" data-change="filter" data-key="${name}">
  <option value="">Any</option>${options.map(([v, t]) => html`<option value="${v}" ${pick[name] === v ? html`selected` : ''}>${t}</option>`)}</select></label>`;
function results({ data }) {
  const films = data.films.filter(matches), extra = data.tmdb.map(g => ({ ...g, films: g.films.filter(m => (!pick.genre || m.genres.includes(pick.genre)) && (!pick.language || m.language === pick.language)) })).filter(g => g.films.length);
  return html`${films.length ? html`<div class="cards">${films.map(m => movieCard(m, data.favourites))}</div>` : html`<p class="empty">No films match. Clear a filter or try another word.</p>`}
    ${extra.map(g => html`<div class="head"><h2>${g.title}</h2><small>Film information from TMDB. Not on sale at CineTrack theatres.</small></div><div class="cards">${g.films.map(m => movieCard(m))}</div>`)}`;
}
const catalogue = {
  view(p) {
    q = p.params.q || ''; pick.genre = ''; pick.language = p.params.language || ''; pick.when = p.params.when || '';
    const genres = [...new Set([...p.data.films, ...p.data.tmdb.flatMap(g => g.films)].flatMap(m => m.genres))].sort();
    return html`<div class="wrap page"><div class="head"><h1>${q ? `Results for “${q}”` : 'Movies'}</h1></div>
      <div class="filters">${select('when', 'Showing', [['now', `Bookable in ${p.city}`], ['upcoming', 'Coming soon']])}${select('language', 'Language', p.config.languages.map(l => [l, l]))}${select('genre', 'Genre', genres.map(g => [g, g]))}</div>
      <div id="results">${results(p)}</div></div>`;
  },
  changes: { filter(el, p) { pick[el.dataset.key] = el.value; $('#results').innerHTML = results(p); } },
};

/* --- film detail --------------------------------------------------------- */
let dayIndex = 0, filter = { language: '', format: '' };
function facts(m) {
  return html`<p class="facts">${m.language}<span></span>${m.genres.join(' / ') || 'Genre not listed'}<span></span>${length(m)}<span></span>${date(m.release_date)}
    ${m.tmdb_rating ? html`<em class="tag">TMDB ${m.tmdb_rating.toFixed(1)}</em>` : ''}</p>`;
}
function banner(m, buttons) {
  return html`<div class="film-top"><div class="film-bg">${picture(m.backdrop || m.poster, m.art?.b, 2, '', true)}</div><div class="wrap film-head">${poster(m, 'film-poster')}
    <div>${native(m)}<h1>${m.title}</h1>${facts(m)}<p class="lead">${m.overview || 'No description is available yet.'}</p>${m.cast?.length ? html`<p class="cast"><b>Cast</b> ${m.cast.join(', ')}</p>` : ''}
    <div class="row">${buttons}${m.trailer_key ? html`<button class="btn ghost" data-act="trailer" data-key="${m.trailer_key}" data-title="${m.title}">${icon('play')} Trailer</button>` : ''}</div></div></div></div>`;
}
const showButton = s => html`<button class="time" ${nav('seats', { show: s.show_id })} ${s.available ? '' : html`disabled`}>
  <b>${clock(s.show_time)}</b><span>${s.format} · ${s.language}</span>
  <small class="${s.available < 25 ? 'low' : ''}">${s.available ? `${s.available} seats left` : 'Sold out'}</small>
  <em>${Object.entries(s.prices).filter(([c]) => c !== 'Accessible').map(([c, p]) => html`<i>${c} ${money(p)}</i>`)}</em></button>`;
export const showButtons = shows => html`<div class="times">${shows.map(showButton)}</div>`;

function schedule({ data, city }) {
  const days = data.days;
  if (!days.length) return html`<p class="empty">No CineTrack theatre in ${city} has scheduled this film. Pick another city from the top bar.</p>`;
  const d = days[Math.min(dayIndex, days.length - 1)], all = days.flatMap(x => x.theatres.flatMap(t => t.shows));
  const options = key => [...new Set(all.map(s => s[key]))].sort();
  const list = d.theatres.map(t => ({ ...t, shows: t.shows.filter(s => (!filter.language || s.language === filter.language) && (!filter.format || s.format === filter.format)) })).filter(t => t.shows.length);
  return html`<div class="days" role="group" aria-label="Date">${days.map((x, i) => html`<button data-act="day" data-i="${i}" aria-pressed="${x === d}"><small>${weekday(x.date)}</small><b>${Number(x.date.slice(8))}</b><small>${date(x.date, { month: 'short' })}</small></button>`)}</div>
    <div class="filters">${['language', 'format'].map(k => html`<label class="pick"><span>${k === 'language' ? 'Language' : 'Format'}</span><select id="s-${k}" data-change="show" data-key="${k}"><option value="">Any</option>${options(k).map(v => html`<option ${filter[k] === v ? html`selected` : ''}>${v}</option>`)}</select></label>`)}</div>
    ${list.map(t => html`<article class="venue"><div><h3>${t.name}</h3>${t.is_sample ? html`<span class="tag">Demo theatre</span>` : ''}<p>${t.address}</p><p class="chips">${t.amenities.map(a => html`<span>${a}</span>`)}</p></div>${showButtons(t.shows)}</article>`)}
    ${list.length ? '' : html`<p class="empty">No shows match those filters on this date.</p>`}`;
}
const detail = {
  view(p) {
    const m = p.data.film, saved = p.data.favourites.includes(m.movie_id);
    return html`${banner(m, html`${p.data.days.length ? html`<button class="btn" data-act="jump">${icon('ticket')} Choose a show</button>` : ''}
      <button class="btn ghost ${saved ? 'on' : ''}" data-act="fav" data-kind="movie" data-id="${m.movie_id}" aria-pressed="${saved}">${icon('heart')} ${saved ? 'Saved' : 'Save'}</button>`)}
      <div class="wrap page" id="shows"><h2>Showtimes in ${p.city}</h2><div id="schedule">${schedule(p)}</div>
      ${p.data.similar.length ? html`<div class="head"><h2>You might also like</h2></div><div class="cards">${p.data.similar.map(x => movieCard(x, p.data.favourites))}</div>` : ''}</div>`;
  },
  mount(root, p, first) { if (first) { dayIndex = 0; filter = { language: '', format: '' }; $('#schedule').innerHTML = schedule(p); } },
  actions: {
    trailer: el => trailer(el.dataset.key, el.dataset.title), jump: () => $('#shows').scrollIntoView({ behavior: 'smooth' }),
    day(el, p) { dayIndex = Number(el.dataset.i); $('#schedule').innerHTML = schedule(p); $$('.days button')[dayIndex].focus(); },
  },
  changes: { show(el, p) { filter[el.dataset.key] = el.value; const id = el.id; $('#schedule').innerHTML = schedule(p); document.getElementById(id).focus(); } },
};
const external = {
  view(p) {
    const m = p.data.film;
    return html`${banner(m, html`<span class="notice">Not on sale at CineTrack theatres yet</span>`)}<div class="wrap page"><p class="muted">Film information from TMDB. Showtimes appear only when a CineTrack theatre schedules this film.</p>
      ${m.recommendations.length ? html`<div class="head"><h2>Recommended by TMDB</h2></div><div class="cards">${m.recommendations.map(x => movieCard(x))}</div>` : ''}</div>`;
  },
  actions: { trailer: el => trailer(el.dataset.key, el.dataset.title) },
};
export const pages = { movies: catalogue, movie: detail, tmdb: external };
