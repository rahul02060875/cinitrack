import { $, $$, date, html, icon, money, nav, poster, send, toast } from '../ui.js';
import { showButtons } from './movies.js';

let map = null, markers = null, me = null, wait = null, now = {};
const AMENITIES = ['Parking', 'Dolby Atmos', 'Recliners', 'Food Court', 'EV Charging', 'Wheelchair Access'];
const apply = patch => { now = { ...now, ...patch }; send('nav', { page: 'theatres', params: now }); };

function list({ data, city, location }) {
  if (!data.theatres.length) return html`<p class="empty">No theatres in ${city} match. Remove a filter or search another locality.</p>`;
  return data.theatres.map(t => html`<article class="hall" id="t${t.theatre_id}"><header><div><h2>${t.name}</h2><p>${t.address}</p>
      <p class="muted">${t.distance_km} km from ${location ? 'you' : `central ${city}`}${t.min_price ? ` · ${money(t.min_price)} to ${money(t.max_price)}` : ''}${t.formats.length ? ` · ${t.formats.join(', ')}` : ''}</p></div>
      <button class="heart ${data.favourites.includes(t.theatre_id) ? 'on' : ''}" data-act="fav" data-kind="theatre" data-id="${t.theatre_id}" aria-pressed="${data.favourites.includes(t.theatre_id)}" aria-label="Save ${t.name}">${icon('heart')}</button></header>
    <p class="chips">${t.is_sample ? html`<span class="tag">Sample theatre</span>` : ''}${t.amenities.map(a => html`<span>${a}</span>`)}</p>
    ${t.films.length ? html`<p class="when">Next shows: ${date(t.next_date, { weekday: 'long', day: 'numeric', month: 'long' })}</p>${t.films.map(f => html`<div class="mini"><button ${nav('movie', { id: f.movie_id })} aria-label="About ${f.title}">${poster(f.poster, f.title + ' poster')}</button><div><strong>${f.title}</strong>${showButtons(f.shows)}</div></div>`)}`
      : html`<p class="muted">No shows scheduled yet.</p>`}</article>`);
}
function pins(p) {
  if (!map) return;
  markers.clearLayers();
  const points = p.data.theatres.map(t => {
    L.marker([t.latitude, t.longitude], { title: t.name, alt: t.name, icon: L.divIcon({ className: 'pin', html: '<i></i>', iconSize: [26, 26], iconAnchor: [13, 26] }) })
      .bindPopup(String(html`<b>${t.name}</b><br>${t.locality}, ${t.distance_km} km`)).on('click', () => document.getElementById(`t${t.theatre_id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })).addTo(markers);
    return [t.latitude, t.longitude];
  });
  me?.remove(); me = null;
  if (p.location) { me = L.circleMarker(p.location, { radius: 8, color: '#fff', weight: 2, fillColor: '#8b5cf6', fillOpacity: 1 }).bindPopup('You are here').addTo(map); points.push(p.location); }
  points.length ? map.fitBounds(points, { padding: [50, 50], maxZoom: 14 }) : map.setView(p.data.centre, 11);
}
const page = {
  soft: true,                                   // filter changes update in place
  view(p) {
    now = { ...p.params };
    return html`<div class="wrap page"><div class="head"><h1>Theatres in ${p.city}</h1><button class="btn small ghost" data-act="locate">${icon('locate')} Use my location</button></div>
      <div class="filters"><label class="pick grow"><span>Locality or name</span><input id="t-search" value="${now.search || ''}" placeholder="Try Indiranagar" maxlength="60"></label>
        <label class="pick"><span>Language</span><select id="t-lang" data-change="set" data-key="language"><option value="">Any</option>${p.config.languages.map(l => html`<option ${now.language === l ? html`selected` : ''}>${l}</option>`)}</select></label>
        <label class="pick"><span>Tickets from</span><select id="t-price" data-change="set" data-key="max_price"><option value="">Any price</option>${[150, 200, 300].map(v => html`<option value="${v * 100}" ${Number(now.max_price) === v * 100 ? html`selected` : ''}>Under ₹${v}</option>`)}</select></label>
        <label class="pick"><span>Sort by</span><select id="t-sort" data-change="set" data-key="sort">${[['distance', 'Distance'], ['price', 'Lowest price'], ['name', 'Name']].map(([v, t]) => html`<option value="${v}" ${now.sort === v ? html`selected` : ''}>${t}</option>`)}</select></label></div>
      <fieldset class="toggles"><legend class="sr">Facilities</legend>${AMENITIES.map(a => html`<label><input type="checkbox" data-change="amenity" value="${a}" ${(now.amenities || []).includes(a) ? html`checked` : ''}><span>${a}</span></label>`)}</fieldset>
      <div class="split"><div id="halls">${list(p)}</div><div id="map" role="region" aria-label="Map of theatres"></div></div></div>`;
  },
  mount(root, p) {
    map = L.map('map', { scrollWheelZoom: false }).setView(p.data.centre, 11);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors' }).addTo(map);
    markers = L.layerGroup().addTo(map); pins(p);
    $('#t-search').addEventListener('input', e => { clearTimeout(wait); wait = setTimeout(() => apply({ search: e.target.value.trim() }), 350); });
  },
  update(p) { $('#halls').innerHTML = html`${list(p)}`; $('.head h1').textContent = `Theatres in ${p.city}`; const c = $('#city'); if (c) c.value = p.city; pins(p); },
  leave() { map?.remove(); map = null; me = null; },
  changes: { set: el => apply({ [el.dataset.key]: el.value }), amenity: () => apply({ amenities: $$('.toggles input:checked').map(i => i.value) }) },
  actions: {
    locate(el) {
      if (!navigator.geolocation) return toast('This browser cannot share a location. Choose your city instead.', 'error');
      el.disabled = true;
      navigator.geolocation.getCurrentPosition(
        ({ coords }) => { el.disabled = false; send('locate', { lat: coords.latitude, lon: coords.longitude }); },
        () => { el.disabled = false; toast('Location was not shared. You can still choose a city or search a locality.', 'error'); }, { timeout: 10000, maximumAge: 300000 });
    },
  },
};
export const pages = { theatres: page };
