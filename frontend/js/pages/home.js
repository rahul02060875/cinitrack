import { Curtain } from '../curtain.js';
import { $, $$, calm, clock, date, dayName, html, icon, length, money, native, nav, picture, poster, SCRIPT, trailer } from '../ui.js';

const HOLD = 8500;                         // how long each film stays in the hero
const TABS = { English: 'English', Kannada: 'ಕನ್ನಡ', Hindi: 'हिन्दी', Telugu: 'తెలుగు', Tamil: 'தமிழ்', Malayalam: 'മലയാളം' };
let props = null, curtain = null, timer = null, index = 0, language = '', cleanup = [];

const count = (n, one) => `${n} ${n === 1 ? one : one + 's'}`;
const look = m => m.art?.look;
const trailerButton = (key, title, label = 'Watch the trailer') => html`<button class="btn big ghost" data-act="trailer" data-key="${key}" data-title="${title}">${icon('play')} ${label}</button>`;
/** The next real shows of a film, straight into the hall. */
const times = (m, limit) => (props.data.shows[m.movie_id] || []).slice(0, limit).map(s => html`<button class="slot" ${nav('seats', { show: s.show_id })}>
  <small>${dayName(s.show_date, props.now)}</small><b>${clock(s.show_time)}</b><small>${s.locality}</small></button>`);

/* --- hero ---------------------------------------------------------------- */
// A character still, when there is one, makes a better opening than the general backdrop.
const scene = m => look(m)?.hero || { url: m.backdrop, ...(/ytimg/.test(m.backdrop) ? m.art?.b : {}) };
const words = title => title.split(' ').map((w, i) => html`${i ? ' ' : ''}<span class="word"><span>${w}</span></span>`);
function slide(m, i) {
  const longest = Math.max(...m.title.split(' ').map(w => w.length));
  return html`<article class="slide ${i ? '' : 'on'}" aria-label="${m.title}" ${i ? html`inert` : ''}>
    ${look(m) ? html`<p class="as"><b>${look(m).actor}</b> as ${look(m).role}</p>` : native(m)}
    <h1 style="--fit:${Math.max(6, longest)}">${words(m.title)}</h1>
    <p class="facts">${m.language}<span></span>${m.genres.join(', ')}<span></span>${length(m)}</p>
    <div class="row">${m.bookable ? html`<button class="btn big" ${nav('movie', { id: m.movie_id })}>Book seats</button>` : ''}${m.trailer_key ? trailerButton(m.trailer_key, m.title) : ''}</div>
    <div class="slots">${times(m, 3)}</div></article>`;
}
function show(i) {
  const slides = $$('.slide'), buttons = $$('.queue button');
  if (!slides.length) return;
  const before = index; index = (i + slides.length) % slides.length;
  slides.forEach((s, k) => { s.classList.toggle('on', k === index); s.inert = k !== index; });
  $$('.hero-stills .pic').forEach((s, k) => s.classList.toggle('on', k === index));
  buttons.forEach((b, k) => { b.setAttribute('aria-current', k === index); if (k === index) { b.classList.remove('run'); void b.offsetWidth; b.classList.add('run'); } });
  curtain?.show(index).catch(() => flat());
  if (!calm && window.gsap) {
    const late = curtain ? (before === index ? .9 : .55) : 0;
    gsap.fromTo(slides[index].querySelectorAll('.word > span'), { yPercent: 112 }, { yPercent: 0, duration: 1.1, stagger: .09, delay: late, ease: 'expo.out', clearProps: 'all' });
    gsap.fromTo(slides[index].querySelectorAll(':scope > :not(h1)'), { y: 26, opacity: 0 }, { y: 0, opacity: 1, duration: .9, stagger: .07, delay: late + .25, ease: 'expo.out', clearProps: 'all' });
  }
}
function flat() { curtain?.dispose(); curtain = null; $('.hero')?.classList.add('flat'); }       // no WebGL: plain crossfading stills
function advance() {
  clearInterval(timer);
  if (!calm) timer = setInterval(() => { if (!document.hidden && scrollY < innerHeight * .7 && !$('.hero')?.matches('.paused, :focus-within')) show(index + 1); }, HOLD);
}

/* --- now showing: the still opens where you point ------------------------- */
function pane(m, i) {
  const saved = props.data.favourites.includes(m.movie_id), c = m.art?.b && /ytimg/.test(m.backdrop) ? m.art.b : {}, tall = 1 - (c.top || 0) - (c.bottom || 0);
  return html`<li class="pane ${i ? '' : 'on'}" style="--accent:${m.accent}">
    <img src="${m.backdrop || m.poster}" alt="" loading="lazy" style="height:${(100 / tall).toFixed(1)}%;top:${(-100 * (c.top || 0) / tall).toFixed(1)}%;--x:${-100 * (c.x ?? .5)}%">
    <button class="pane-tab" data-act="pane" aria-expanded="${!i}" aria-label="${m.title}, ${m.language}"><span>${m.title}</span></button>
    <div class="pane-body">${native(m)}<h3>${m.title}</h3><p>${m.language}, ${length(m)}</p><div class="slots">${times(m, 3)}</div>
      <div class="row"><button class="btn small" ${nav('movie', { id: m.movie_id })}>${count(m.show_count, 'show')} this week</button>
      <button class="heart ${saved ? 'on' : ''}" data-act="fav" data-kind="movie" data-id="${m.movie_id}" aria-pressed="${saved}" aria-label="Save ${m.title}">${icon('heart')}</button></div></div></li>`;
}
const reel = () => props.data.now.filter(m => !language || m.language === language).map(pane);
function openPane(li) {
  $$('.pane').forEach(p => { p.classList.toggle('on', p === li); p.querySelector('.pane-tab').setAttribute('aria-expanded', p === li); });
}

/* --- sections -------------------------------------------------------------- */
const character = m => { const c = look(m); return html`<section class="crown" aria-label="${c.actor} as ${c.role}"><div class="crown-pin">
  <div class="crown-art"><img src="${c.wide.url}" alt="${c.actor} as the ten-headed king ${c.role}" loading="lazy" style="object-position:${100 * (c.wide.x ?? .5)}% 40%"></div>
  ${[c.actor, c.role].map(w => html`<span class="crown-word" style="--n:${Math.max(c.actor.length, c.role.length)}" aria-hidden="true">${w}</span>`)}
  <div class="wrap crown-copy"><h2>${c.actor} is ${c.role}</h2><p>${c.text}</p><div class="row">${m.bookable ? html`<button class="btn big" ${nav('movie', { id: m.movie_id })}>Book ${m.title}</button>` : ''}
    ${trailerButton(c.video, `${c.role} Tandav`, `Play ${c.role} Tandav`)}</div></div></div></section>`; };

function season({ star, films }, city) {
  const open = films.filter(m => m.bookable).length;
  return html`<section class="season"><div class="wrap"><div class="season-head" data-rise><h2>The ${star} season</h2>
      <p>${count(films.length, 'film')}, newest first. ${open ? html`${open === films.length ? 'All' : open} on screen in ${city} this week.` : html`None are scheduled in ${city} this week.`}</p></div>
    <ol>${films.map(m => html`<li><button ${nav('movie', { id: m.movie_id })} data-still="${m.movie_id}">
      <span class="season-pic">${picture(m.backdrop, m.art?.b, 16 / 9)}</span><strong>${m.title}</strong>${native(m)}<small>${m.release_date?.slice(0, 4)}</small><small>${m.bookable ? count(m.show_count, 'show') : 'No shows here'}</small>${icon('arrow')}</button></li>`)}</ol></div>
    <div class="season-peek" aria-hidden="true">${films.map(m => html`<span data-for="${m.movie_id}">${picture(m.backdrop, m.art?.b, 16 / 9)}</span>`)}</div></section>`;
}
const walk = next => html`<section class="walk"><div class="walk-pin"><img src="img/auditorium.jpg" alt="The CineTrack 3D auditorium, seen from the aisle"><canvas aria-hidden="true"></canvas>
  <div class="wrap walk-copy"><div><h2>Find your seat before you pay for it</h2><p>This is the hall you book in. Walk down the aisle, sit in the row you like and look at the screen from there. Every free seat you see is really free.</p>
    ${next ? html`<button class="btn big" ${nav('seats', { show: next })}>Step inside</button>` : ''}</div></div></div></section>`;
const soon = m => html`<button class="soon" ${nav(m.movie_id ? 'movie' : 'tmdb', { id: m.movie_id || m.tmdb_id })} style="--accent:${m.accent || '#ffb52e'}">
  <span class="soon-art">${picture(m.backdrop || m.poster, m.art?.b, 16 / 9)}</span><time datetime="${m.release_date}"><b>${Number(m.release_date.slice(8))}</b><span>${date(m.release_date, { month: 'long' })}<br>${m.release_date.slice(0, 4)}</span></time>
  <span class="soon-copy">${native(m)}<strong>${m.title}</strong><small>${m.language}${m.cast?.length ? html`. ${m.cast.slice(0, 3).join(', ')}` : ''}</small></span></button>`;
const rank = (m, i) => html`<li><button ${nav(m.movie_id ? 'movie' : 'tmdb', { id: m.movie_id || m.tmdb_id })}><b>${i + 1}</b>${poster(m)}<span><strong>${m.title}</strong><small>${m.note}</small></span></button></li>`;

const homePage = {
  view(p) {
    props = p;
    const { data, city } = p, { featured, now, upcoming, trending, theatres, offers, next_show: next } = data;
    const spoken = [...new Set(now.map(m => m.language))], star = featured.concat(now).find(look);
    if (!spoken.includes(language)) language = '';
    return html`
    <section class="hero" aria-roledescription="carousel" aria-label="Featured films">
      <div class="hero-stills" aria-hidden="true">${featured.map((m, i) => { const s = scene(m); return html`${picture(s.url, s, 1.7, '', !i)}`; })}</div><canvas aria-hidden="true"></canvas>
      <div class="wrap hero-body">${featured.length ? featured.map(slide) : html`<article class="slide on"><h1 style="--fit:9">${words('Take your seat')}</h1><p class="lead">No films are scheduled in ${city} yet. Try another city.</p></article>`}
        <div class="queue" role="group" aria-label="Choose a featured film">${featured.map((m, i) => { const s = scene(m); return html`<button data-act="slide" data-i="${i}" aria-current="${!i}" aria-label="Show ${m.title}">${picture(s.url, s, 1.6)}<span>${m.title}</span></button>`; })}</div></div></section>

    <section class="wrap section"><div class="head" data-rise><h2>Now showing in ${city}</h2>
      ${spoken.length > 1 ? html`<div class="tongues" role="group" aria-label="Language"><button data-act="tongue" data-v="" aria-pressed="${!language}">All</button>${spoken.map(l => html`<button data-act="tongue" data-v="${l}" aria-pressed="${language === l}" aria-label="${l}" lang="${SCRIPT[l]}">${TABS[l] || l}</button>`)}</div>` : ''}</div>
      ${now.length ? html`<ul class="reel">${reel()}</ul>` : html`<p class="empty">No shows are scheduled in ${city} right now. Try another city.</p>`}</section>

    ${star ? character(star) : ''}
    ${data.season.films.length ? season(data.season, city) : ''}
    ${walk(next)}
    ${upcoming.length ? html`<section class="wrap section"><div class="head" data-rise><h2>Next on the marquee</h2><button class="more" ${nav('movies', { when: 'upcoming' })}>All upcoming films ${icon('right')}</button></div><div class="soons">${upcoming.map(soon)}</div></section>` : ''}
    ${trending.films.length ? html`<section class="wrap section"><div class="head" data-rise><h2>${trending.title}</h2></div><ol class="ranks" data-stagger>${trending.films.slice(0, 5).map(rank)}</ol></section>` : ''}
    <section class="wrap section last">
      ${theatres.length ? html`<div><div class="head" data-rise><h2>Theatres in ${city}</h2><button class="more" ${nav('theatres')}>Map and filters ${icon('right')}</button></div>
        <ul class="venues" data-stagger>${theatres.map(t => html`<li><button ${nav('theatres', { search: t.locality })}><strong>${t.locality}</strong><span>${t.name}${t.is_sample ? html` <em class="tag">Demo</em>` : ''}</span><small>${t.distance_km} km from ${data.near}</small><small>${t.min_price ? `From ${money(t.min_price)}` : 'No shows yet'}</small></button></li>`)}</ul></div>` : ''}
      ${offers.length ? html`<div><div class="head" data-rise><h2>Offers</h2></div><div class="offers" data-stagger>${offers.map(o => html`<div class="stub"><div><strong>${o.title}</strong><p>${o.description}</p></div><button data-act="copy" data-code="${o.code}" aria-label="Copy code ${o.code}"><code>${o.code}</code><small>Copy code</small></button></div>`)}</div></div>` : ''}</section>`;
  },

  mount(root, p, first) {
    props = p; cleanup = [];
    const hero = $('.hero', root), films = p.data.featured;
    const on = (target, type, fn) => { target.addEventListener(type, fn, { passive: true }); cleanup.push(() => target.removeEventListener(type, fn)); };
    if (first) index = 0;
    if (films.length && !calm) try { curtain = new Curtain($('canvas', hero), films.map(m => ({ ...scene(m), at: innerWidth > 900 ? .62 : .5 }))); } catch { curtain = null; }
    if (!curtain) hero.classList.add('flat');
    if (films.length) { show(index); advance(); }
    on(hero, 'pointermove', e => { if (curtain && e.pointerType === 'mouse') curtain.pointer = [e.clientX / innerWidth - .5, .5 - e.clientY / innerHeight]; });
    $$('.queue', hero).forEach(q => { on(q, 'pointerenter', () => hero.classList.add('paused')); on(q, 'pointerleave', () => hero.classList.remove('paused')); });

    const list = $('.reel', root);
    if (list) on(list, 'pointerover', e => { const li = e.target.closest('.pane'); if (li && e.pointerType === 'mouse' && innerWidth > 760) openPane(li); });

    const peek = $('.season-peek', root);                                    // a still follows the cursor along the season list
    if (peek && !calm && window.gsap && matchMedia('(hover:hover)').matches) {
      const x = gsap.quickTo(peek, 'x', { duration: .5, ease: 'power3' }), y = gsap.quickTo(peek, 'y', { duration: .5, ease: 'power3' }), ol = $('.season ol', root);
      on(ol, 'pointermove', e => { x(e.clientX); y(e.clientY); const id = e.target.closest('[data-still]')?.dataset.still; $$('span[data-for]', peek).forEach(s => s.classList.toggle('on', s.dataset.for === id)); peek.classList.add('on'); });
      on(ol, 'pointerleave', () => peek.classList.remove('on'));
    }
    if (!calm && window.gsap) { crown(root); stroll(root); }
  },
  update(p) {                                   // saving a film must not restart the page
    const same = pick => JSON.stringify(pick(p)) === JSON.stringify(pick(props));
    if (![x => x.city, x => x.location, x => x.user, x => x.data.now].every(same)) return false;
    props = p;
    $$('[data-act=fav]').forEach(b => { const on = p.data.favourites.includes(Number(b.dataset.id)); b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  },
  leave() { clearInterval(timer); curtain?.dispose(); curtain = null; cleanup.forEach(f => f()); cleanup = []; },
  actions: {
    slide(el) { show(Number(el.dataset.i)); advance(); },
    pane(el) { openPane(el.closest('.pane')); },
    tongue(el) {
      language = el.dataset.v; $$('.tongues button').forEach(b => b.setAttribute('aria-pressed', b === el)); $('.reel').innerHTML = html`${reel()}`;
      if (!calm && window.gsap) gsap.from('.pane', { yPercent: 12, opacity: 0, duration: .7, stagger: .04, ease: 'expo.out', clearProps: 'all' });
    },
    trailer: el => trailer(el.dataset.key, el.dataset.title),
    copy(el) {
      const label = el.querySelector('small'), done = ok => { label.textContent = ok ? 'Copied' : 'Use at checkout'; };
      navigator.clipboard ? navigator.clipboard.writeText(el.dataset.code).then(() => done(true), () => done(false)) : done(false);
    },
  },
};

/** One crowned face, then all ten: the picture opens from its middle as you scroll. */
function crown(root) {
  const section = $('.crown', root); if (!section) return;
  section.classList.add('live');
  const [a, b] = $$('.crown-word', section), shut = innerWidth > 760 ? 'inset(9% 40.5% 9% 40.5%)' : 'inset(14% 24% 14% 24%)';
  const line = gsap.timeline({ defaults: { ease: 'none' }, scrollTrigger: { trigger: section, start: 'top top', end: 'bottom bottom', scrub: .6 } });
  line.fromTo($('.crown-art', section), { clipPath: shut }, { clipPath: 'inset(0% 0% 0% 0%)', duration: 1, ease: 'power2.inOut' }, 0)
    .fromTo($('.crown-art img', section), { scale: 1.22 }, { scale: 1, duration: 1.3 }, 0)
    .to(a, { xPercent: -60, opacity: 0, duration: .55 }, .1).to(b, { xPercent: 60, opacity: 0, duration: .55 }, .1)
    .fromTo($('.crown-copy', section), { autoAlpha: 0, y: 60 }, { autoAlpha: 1, y: 0, duration: .4 }, .85);
  // A phone is too narrow for ten heads at once, so the picture pans across them instead.
  if (innerWidth <= 760) line.to($('.crown-art img', section), { keyframes: [{ objectPosition: '4% 40%', duration: .8 }, { objectPosition: '96% 40%', duration: 1.5 }, { objectPosition: '51.5% 40%', duration: .8 }] }, 1.35);
}

/** Scroll plays a walk from the doors to a seat, filmed in the app's own 3D hall. */
async function stroll(root) {
  const section = $('.walk', root), canvas = $('canvas', section), g = canvas.getContext('2d');
  let info; try { info = await (await fetch('img/walk/frames.json')).json(); } catch { return; }
  if (!section.isConnected) return;
  const frames = [], state = { at: 0 };
  let drawn = -1;
  const draw = () => {
    const want = Math.round(state.at); let i = want;
    while (i > 0 && !frames[i]?.complete) i--;                       // the nearest earlier frame that has arrived
    const f = frames[i]; if (!f?.naturalWidth || i === drawn) return;
    drawn = i; if (canvas.width !== f.naturalWidth) { canvas.width = f.naturalWidth; canvas.height = f.naturalHeight; }
    g.drawImage(f, 0, 0); section.classList.add('live');
  };
  const load = () => { for (let i = 0; i < info.count; i++) { frames[i] = new Image(); frames[i].onload = draw; frames[i].src = `img/walk/${String(i).padStart(2, '0')}.webp`; } };
  ScrollTrigger.create({ trigger: section, start: 'top bottom+=900', once: true, onEnter: load });
  gsap.to(state, { at: info.count - 1, ease: 'none', onUpdate: draw, scrollTrigger: { trigger: section, start: 'top 60%', end: 'bottom bottom', scrub: .8 } });
}
export const pages = { home: homePage };
