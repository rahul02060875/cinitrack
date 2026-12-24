/* Shell: navigation, footer, routing between page modules, one-off commands. */
import { connect } from './bridge.js';
import { $, $$, calm, clearMotion, enter, html, icon, nav, send, toast } from './ui.js';
import * as home from './pages/home.js';
import * as movies from './pages/movies.js';
import * as theatres from './pages/theatres.js';
import * as access from './pages/auth.js';
import * as booking from './pages/booking.js';
import * as account from './pages/account.js';

const PAGES = { ...home.pages, ...movies.pages, ...theatres.pages, ...access.pages, ...booking.pages, ...account.pages };
let props = null, page = null, shown = '', lastToast = null, lastCommand = null, skeleton = null;

const NAV = [['home', 'Home'], ['movies', 'Movies'], ['theatres', 'Theatres'], ['account', 'My Bookings']];
const MARK = html`<svg viewBox="0 0 40 34" aria-hidden="true"><path d="M2 3h36v4H2z"/><path d="M4 7h13C17 18 13 27 4 32z"/><path d="M36 7H23c0 11 4 20 13 25z"/></svg>`;
function drawNav() {
  const { user, city, cities } = props, active = { movie: 'movies', tmdb: 'movies' }[props.page] || props.page;
  $('#nav').innerHTML = html`<div class="bar">
    <button class="logo" ${nav('home')} aria-label="CineTrack 3D, home">${MARK}<b>CineTrack</b><i>3D</i></button>
    <nav aria-label="Main"><button class="icon-btn burger" data-act="burger" aria-label="Menu" aria-expanded="false">${icon('menu')}</button>
      <div class="links">${NAV.map(([id, label]) => html`<button ${nav(id)} ${active === id ? html`aria-current="page"` : ''}>${label}</button>`)}
      ${user && user.role !== 'customer' ? html`<button ${nav('admin')}>${user.role === 'super_admin' ? 'Admin' : 'My theatre'}</button>` : ''}</div></nav>
    <form class="find" data-form="find" role="search"><label for="find-q" class="sr">Search films</label>${icon('search')}<input id="find-q" name="q" maxlength="80" placeholder="Search films, actors" value="${props.params.q || ''}"></form>
    <label class="city">${icon('pin')}<span class="sr">City</span><select id="city" data-change="city">${cities.map(c => html`<option ${c === city ? html`selected` : ''}>${c}</option>`)}</select></label>
    ${user ? html`<button class="btn small ghost who" ${nav('account', { tab: 'profile' })}>${icon('user')}<span>${user.full_name.split(' ')[0]}</span></button>`
      : html`<button class="btn small" ${nav('login')}>Log in</button>`}</div>`;
}
function drawFooter() {
  $('#footer').innerHTML = html`<div class="wrap foot">
    <div><h2>Films</h2><button ${nav('movies', { when: 'now' })}>Now showing</button><button ${nav('movies', { when: 'upcoming' })}>Coming soon</button><button ${nav('theatres')}>Theatres near you</button></div>
    <div><h2>Your account</h2><button ${nav('account')}>My bookings</button><button ${nav('account', { tab: 'refunds' })}>Refunds</button><button ${nav('account', { tab: 'profile' })}>Profile</button></div>
    <div><h2>Theatre owners</h2>${props.user && props.user.role !== 'customer' ? html`<button ${nav('admin')}>Open your theatre</button>` : html`<button ${nav('partner')}>Register your theatre</button>${props.user ? '' : html`<button ${nav('login')}>Log in</button>`}`}</div>
    <div class="credits"><p>The films are real. Theatres marked Demo, and their showtimes, are samples: a CineTrack ticket for them does not admit you anywhere.</p>
      <p>Stills come from each film’s official trailers on YouTube and belong to their owners.${props.config.tmdb ? ' This product uses the TMDB API but is not endorsed or certified by TMDB.' : ''} Maps © OpenStreetMap contributors.</p></div></div>
    <p class="wordmark" aria-hidden="true">CineTrack</p>`;
}

const actions = {
  fav(el) { props.user ? send('favourite', { kind: el.dataset.kind, id: Number(el.dataset.id) }) : go('login'); },
  burger(el) { const open = $('.links').classList.toggle('open'); el.setAttribute('aria-expanded', open); },
};

function go(target, params = {}) {
  if (target === 'admin') return send('admin');
  clearTimeout(skeleton);
  skeleton = setTimeout(() => {
    if (target !== props.page && !['seats', 'login', 'register', 'partner'].includes(target)) {
      page?.leave?.(); page = null; shown = ''; clearMotion();
      $('#main').innerHTML = '<div class="wrap sk-page"><i class="sk sk-title"></i><div class="sk-row"><i class="sk"></i><i class="sk"></i><i class="sk"></i><i class="sk"></i><i class="sk"></i></div></div>';
    }
  }, 220);
  send('nav', { page: target, params });
}

function runCommand(c) {
  if (!c || c.id === lastCommand) return;
  lastCommand = c.id;
  if (c.kind === 'session') {
    const secure = location.protocol === 'https:' ? '; Secure' : '';
    document.cookie = `cinetrack_session=${c.token}; Path=/; Max-Age=${c.max_age}; SameSite=Strict${secure}`;
  } else if (c.kind === 'download') {
    const bytes = Uint8Array.from(atob(c.data), ch => ch.charCodeAt(0));
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([bytes], { type: c.mime })), download: c.name });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  } else page?.command?.(c, props);
}

function render(next) {
  const first = !props, changed = first || next.page !== props.page || JSON.stringify(next.params) !== JSON.stringify(props.params) && !PAGES[next.page].soft;
  props = next;
  props.skew = props.now - Date.now() / 1000;              // server clock minus browser clock
  clearTimeout(skeleton);
  const state = JSON.stringify([next.page, next.params, next.data, next.user, next.city, next.location]);
  if (state !== shown) {
    const main = $('#main'), module = PAGES[next.page];
    // A page may patch itself in place; returning false asks for a full redraw.
    if (!changed && page === module && module.update && module.update(props) !== false) { if ($('#nav').innerHTML === '') drawNav(); }
    else {
      const keep = document.activeElement?.id, top = scrollY;
      page?.leave?.(); clearMotion();
      page = module; document.body.dataset.page = next.page;
      drawNav(); drawFooter();
      main.innerHTML = module.view(props);
      module.mount?.(main, props, changed);
      if (changed) {
        $('#toasts').textContent = ''; scrollTo(0, 0); if (!first) main.focus({ preventScroll: true }); enter(main);
        if (!calm && window.gsap) gsap.fromTo(main, { opacity: 0 }, { opacity: 1, duration: .4, clearProps: 'opacity' });
      } else { scrollTo(0, top); if (keep) document.getElementById(keep)?.focus({ preventScroll: true }); }
    }
    shown = state;
  }
  if (next.toast && next.toast.id !== lastToast) { lastToast = next.toast.id; toast(next.toast.text, next.toast.kind); }
  runCommand(next.command);
}

document.addEventListener('click', e => {
  const link = e.target.closest('[data-nav]'), act = e.target.closest('[data-act]');
  if (act) { (page?.actions?.[act.dataset.act] || actions[act.dataset.act])?.(act, props, e); return; }
  if (link) { e.preventDefault(); go(link.dataset.nav, JSON.parse(link.dataset.params || '{}')); }
});
document.addEventListener('submit', e => {
  const form = e.target.closest('[data-form]');
  if (!form) return;
  e.preventDefault();
  const values = Object.fromEntries(new FormData(form));
  if (form.dataset.form === 'find') return go('movies', { q: values.q.trim() });
  page?.forms?.[form.dataset.form]?.(values, props, form);
});
document.addEventListener('change', e => {
  if (e.target.dataset.change === 'city') send('city', { city: e.target.value });
  else if (e.target.dataset.change) page?.changes?.[e.target.dataset.change]?.(e.target, props);
});
addEventListener('scroll', () => $('#nav').classList.toggle('stuck', scrollY > 20), { passive: true });

connect(render, on => $('#progress').classList.toggle('on', on));
