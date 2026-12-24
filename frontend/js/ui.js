/* Shared helpers: safe templates, formatting, cards, motion. */
import { send } from './bridge.js';

class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
const escape = v => String(v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const show = v => v instanceof Raw ? v.s : Array.isArray(v) ? v.map(show).join('') : v === false || v == null ? '' : escape(v);
/** Template tag that escapes every value, so stored text can never become markup. */
export const html = (parts, ...values) => new Raw(parts.reduce((out, p, i) => out + p + (i < values.length ? show(values[i]) : ''), ''));

export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];
export const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
export const nav = (page, params = {}) => html`data-nav="${page}" data-params="${JSON.stringify(params)}"`;

export const money = paise => '₹' + (paise / 100).toLocaleString('en-IN', { minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2 });
export const clock = t => { const [h, m] = t.split(':').map(Number); return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`; };
const day = d => new Date(d + 'T00:00');
export const date = (d, o = { day: 'numeric', month: 'short', year: 'numeric' }) => d ? day(d).toLocaleDateString('en-IN', o) : 'Date to be announced';
export const weekday = d => day(d).toLocaleDateString('en-IN', { weekday: 'short' });
export const runtime = m => `${Math.floor(m / 60)}h ${m % 60}m`;

const paths = {
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>', pin: '<path d="M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.800-7 11-7 11Z"/><circle cx="12" cy="10" r="2.500"/>',
  heart: '<path d="M12 20s-8-5-8-11a4.500 4.500 0 0 1 8-2.800A4.500 4.500 0 0 1 20 9c0 6-8 11-8 11Z"/>', user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 4-7 8-7s7 2 8 7"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>', play: '<path d="M7 4v16l13-8Z"/>', close: '<path d="M5 5l14 14M19 5 5 19"/>',
  left: '<path d="m15 5-7 7 7 7"/>', right: '<path d="m9 5 7 7-7 7"/>', full: '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>', cube: '<path d="m12 3 8 4.500v9L12 21l-8-4.500v-9ZM12 12l8-4.500M12 12v9M12 12 4 7.500"/>',
  grid: '<path d="M4 4h6v6H4ZM14 4h6v6h-6ZM4 14h6v6H4ZM14 14h6v6h-6Z"/>', walk: '<circle cx="13" cy="4" r="2"/><path d="m9 21 3-7-3-3 2-5 4 3 3 1M12 14l3 7"/>', ticket: '<path d="M3 8V5h18v3a2.500 2.500 0 0 0 0 8v3H3v-3a2.500 2.500 0 0 0 0-8ZM14 5v14"/>', locate: '<circle cx="12" cy="12" r="6"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4"/>',
  minus: '<path d="M5 12h14"/>', plus: '<path d="M5 12h14M12 5v14"/>', spark: '<path d="M12 3v6M12 15v6M3 12h6M15 12h6"/>', menu: '<path d="M4 7h16M4 12h16M4 17h16"/>', check: '<path d="m5 12 5 5 9-10"/>',
};
export const icon = name => new Raw(`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${paths[name]}</svg>`);

export const poster = (src, alt, cls = '') => src
  ? html`<img class="${cls}" src="${src}" alt="${alt}" loading="lazy" decoding="async">`
  : html`<span class="no-poster ${cls}"><b>${alt.replace(/ poster$/, '')}</b></span>`;

export function movieCard(m, favourites = []) {
  const [page, params] = m.movie_id ? ['movie', { id: m.movie_id }] : ['tmdb', { id: m.tmdb_id }];
  const state = m.bookable ? 'Book seats' : m.upcoming ? `Opens ${date(m.release_date, { day: 'numeric', month: 'short' })}` : 'No shows here yet';
  return html`<article class="card" data-tilt>
    <button class="card-main" ${nav(page, params)} aria-label="${m.title}, ${m.language}. ${state}">
      <span class="card-art">${poster(m.poster, m.title + ' poster')}
        <span class="card-over"><span>${m.overview}</span><b class="${m.bookable ? 'go' : ''}">${state}</b></span></span>
      <span class="card-title">${m.title}</span>
      <span class="card-meta">${m.language}${m.genres?.length ? ` · ${m.genres[0]}` : ''}${m.tmdb_rating ? ` · TMDB ${m.tmdb_rating.toFixed(1)}` : ''}</span>
    </button>
    ${m.movie_id ? html`<button class="heart ${favourites.includes(m.movie_id) ? 'on' : ''}" data-act="fav" data-kind="movie" data-id="${m.movie_id}"
      aria-pressed="${favourites.includes(m.movie_id)}" aria-label="Save ${m.title}">${icon('heart')}</button>` : ''}
  </article>`;
}

export const summaryRows = q => html`<dl class="bill">
  <div><dt>Tickets (${q.seats?.length ?? q.ticket_count})</dt><dd>${money(q.ticket_subtotal)}</dd></div>
  ${q.food_subtotal ? html`<div><dt>Food and drinks</dt><dd>${money(q.food_subtotal)}</dd></div>` : ''}
  <div><dt>Convenience fee</dt><dd>${money(q.convenience_fee)}</dd></div>
  <div><dt>Taxes (GST)</dt><dd>${money(q.tax)}</dd></div>
  ${q.discount ? html`<div class="save"><dt>Discount (${q.offer_code})</dt><dd>−${money(q.discount)}</dd></div>` : ''}
  <div class="total"><dt>Total</dt><dd>${money(q.total)}</dd></div></dl>`;

export function toast(text, kind = 'info') {
  const el = document.createElement('div');
  el.className = `toast ${kind}`; el.textContent = text;
  $('#toasts').append(el);
  setTimeout(() => el.classList.add('out'), 5200);
  setTimeout(() => el.remove(), 5700);
}

export function modal(content, cls = '') {
  const el = document.createElement('dialog');
  el.className = `modal ${cls}`;
  el.innerHTML = html`<button class="icon-btn modal-x" aria-label="Close">${icon('close')}</button>${content}`;
  document.body.append(el);
  el.addEventListener('close', () => el.remove());
  el.addEventListener('click', e => { if (e.target === el || e.target.closest('.modal-x')) el.close(); });
  el.showModal();
  return el;
}
export const trailer = (key, title) => modal(html`<iframe class="trailer" title="${title} trailer" allow="autoplay; encrypted-media; fullscreen"
  src="https://www.youtube-nocookie.com/embed/${encodeURIComponent(key)}?autoplay=1"></iframe>`, 'wide');

/* --- motion ------------------------------------------------------------- */
export function enter(root) {
  if (calm || !window.gsap) return;
  gsap.registerPlugin(ScrollTrigger);
  $$('[data-rise]', root).forEach(el => gsap.from(el, { y: 36, opacity: 0, duration: .8, ease: 'power3.out', clearProps: 'all', scrollTrigger: { trigger: el, start: 'top 94%' } }));
  $$('[data-stagger]', root).forEach(el => gsap.from(el.children, { y: 44, opacity: 0, duration: .7, ease: 'power3.out', stagger: .05, clearProps: 'all', scrollTrigger: { trigger: el, start: 'top 90%' } }));
  $$('[data-drift]', root).forEach(el => gsap.fromTo(el, { yPercent: -7 }, { yPercent: 7, ease: 'none', scrollTrigger: { trigger: el.parentElement, scrub: true } }));
}
export function clearMotion() { window.ScrollTrigger?.getAll().forEach(t => t.kill()); }

document.addEventListener('pointermove', e => {
  if (calm || e.pointerType === 'touch') return;
  const card = e.target.closest?.('[data-tilt]');
  if (!card) return;
  const r = card.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
  card.style.setProperty('--rx', `${-y * 12}deg`); card.style.setProperty('--ry', `${x * 14}deg`);
  card.style.setProperty('--mx', `${(x + .5) * 100}%`); card.style.setProperty('--my', `${(y + .5) * 100}%`);
  if (!card.dataset.live) { card.dataset.live = 1; card.addEventListener('pointerleave', () => { delete card.dataset.live; card.style.cssText = ''; }, { once: true }); }
});

export function dust() {
  const canvas = $('#dust'), g = canvas.getContext('2d');
  if (calm) return;
  let motes = [];
  const fit = () => { canvas.width = innerWidth; canvas.height = innerHeight; motes = Array.from({ length: Math.min(70, innerWidth / 18) }, () => ({ x: Math.random() * innerWidth, y: Math.random() * innerHeight, r: Math.random() * 1.600 + .3, v: Math.random() * .22 + .05, p: Math.random() * 7 })); };
  addEventListener('resize', fit); fit();
  (function tick(t = 0) {
    requestAnimationFrame(tick);
    if (document.hidden || document.body.dataset.page === 'seats') return;
    g.clearRect(0, 0, canvas.width, canvas.height);
    for (const m of motes) {
      m.y -= m.v; m.x += Math.sin(t / 2600 + m.p) * .14; if (m.y < -4) m.y = canvas.height + 4;
      g.globalAlpha = .18 + .32 * Math.abs(Math.sin(t / 1900 + m.p)); g.fillStyle = m.p > 3.500 ? '#c4b5fd' : '#fda4af';
      g.beginPath(); g.arc(m.x, m.y, m.r, 0, 7); g.fill();
    }
  })();
}
export { send };
