import { $, $$, calm, date, html, icon, money, movieCard, nav, poster, runtime } from '../ui.js';

let timer = null, index = 0;
const LANGS = { English: 'A', Kannada: 'ಕ', Hindi: 'अ', Telugu: 'తె', Tamil: 'த', Malayalam: 'മ' };

function slide(m, i) {
  return html`<section class="slide ${i ? '' : 'on'}" style="--accent:${m.accent}" aria-label="${m.title}" ${i ? html`inert` : ''}>
    <img class="slide-bg" src="${m.backdrop}" alt="" ${i ? html`loading="lazy"` : ''}>
    <div class="wrap slide-body">
      <h1>${m.title}</h1>
      <p class="facts">${m.language}<span></span>${m.genres.join(' / ')}<span></span>${runtime(m.runtime)}${m.is_sample ? html`<em class="tag">Sample film</em>` : ''}</p>
      <p class="lead">${m.overview}</p>
      <div class="row">${m.bookable ? html`<button class="btn big" ${nav('movie', { id: m.movie_id })}>${icon('ticket')} Book seats</button>` : ''}
        <button class="btn big ghost" ${nav('movie', { id: m.movie_id })}>About the film</button></div>
    </div></section>`;
}
const section = (title, body, link) => html`<section class="wrap section"><div class="head" data-rise><h2>${title}</h2>${link || ''}</div>${body}</section>`;
const rail = (films, favs) => html`<div class="cards" data-stagger>${films.map(m => movieCard(m, favs))}</div>`;

function show(i) {
  const slides = $$('.slide'), dots = $$('.dots button');
  if (!slides.length) return;
  index = (i + slides.length) % slides.length;
  slides.forEach((s, k) => { s.classList.toggle('on', k === index); s.inert = k !== index; });
  dots.forEach((d, k) => d.setAttribute('aria-current', k === index));
  if (!calm && window.gsap) {
    gsap.fromTo(slides[index].querySelectorAll('.slide-body > *'), { y: 40, opacity: 0 }, { y: 0, opacity: 1, duration: .8, stagger: .08, ease: 'power3.out', clearProps: 'all' });
    gsap.fromTo(slides[index].querySelector('.slide-bg'), { scale: 1.140 }, { scale: 1.040, duration: 7, ease: 'power1.out' });
  }
}

const homePage = {
  view({ data, city }) {
    const { featured, now, upcoming, trending, theatres, offers, languages, next_show: next, favourites: favs } = data;
    return html`
    <div class="hero" aria-roledescription="carousel" aria-label="Featured films">${featured.map(slide)}
      <div class="wrap hero-ui"><div class="dots">${featured.map((m, i) => html`<button data-act="slide" data-i="${i}" aria-current="${!i}" aria-label="Show ${m.title}">${poster(m.poster, '')}</button>`)}</div></div></div>

    ${section(`Now showing in ${city}`, now.length ? rail(now, favs) : html`<p class="empty">No shows are scheduled in ${city} right now. Try another city.</p>`, html`<button class="more" ${nav('movies')}>All films ${icon('right')}</button>`)}
    ${trending.films.length ? section(trending.title, html`<ol class="ranks" data-stagger>${trending.films.map((m, i) => html`<li><button ${nav(m.movie_id ? 'movie' : 'tmdb', { id: m.movie_id || m.tmdb_id })}><b>${i + 1}</b>${poster(m.poster, m.title + ' poster')}<span><strong>${m.title}</strong><small>${m.note}</small></span></button></li>`)}</ol>`) : ''}

    <section class="immersive"><div class="immersive-art"><img data-drift src="img/auditorium.jpg" alt="The CineTrack 3D auditorium, seen from the back row"></div>
      <div class="wrap immersive-copy" data-rise><h2>Sit down before you pay</h2>
        <p>Every seat in the room is real, live and clickable. Walk the aisles, sit in F7, check how the screen fills your view, then book it.</p>
        ${next ? html`<button class="btn big" ${nav('seats', { show: next })}>${icon('cube')} Step inside a theatre</button>` : ''}</div></section>

    ${upcoming.length ? section('Coming soon', html`<div class="soon" data-stagger>${upcoming.map(m => html`<button ${nav(m.movie_id ? 'movie' : 'tmdb', { id: m.movie_id || m.tmdb_id })} style="--accent:${m.accent || '#8b5cf6'}"><img src="${m.backdrop || m.poster}" alt="" loading="lazy"><span><time>${date(m.release_date, { day: 'numeric', month: 'short' })}</time><strong>${m.title}</strong><small>${m.language}${m.genres[0] ? ` · ${m.genres[0]}` : ''}</small></span></button>`)}</div>`) : ''}

    ${section('Explore by language', html`<div class="langs" data-stagger>${languages.map(l => html`<button ${nav('movies', { language: l.name })}><b lang="x">${LANGS[l.name]}</b><span>${l.name}</span><small>${l.count} ${l.count === 1 ? 'film' : 'films'}</small></button>`)}</div>`)}

    ${theatres.length ? section(`Theatres in ${city}`, html`<div class="halls" data-stagger>${theatres.map(t => html`<button ${nav('theatres', { search: t.locality })}><strong>${t.name}</strong><span>${t.locality} · ${t.distance_km} km from ${data.near}</span><small>${t.formats.join(', ') || 'No shows yet'}${t.min_price ? ` · from ${money(t.min_price)}` : ''}</small></button>`)}</div>`, html`<button class="more" ${nav('theatres')}>Map and filters ${icon('right')}</button>`) : ''}

    ${offers.length ? section('Offers', html`<div class="offers" data-stagger>${offers.map(o => html`<div class="stub"><div><strong>${o.title}</strong><p>${o.description}</p></div><button data-act="copy" data-code="${o.code}" aria-label="Copy code ${o.code}"><code>${o.code}</code><small>Copy code</small></button></div>`)}</div>`) : ''}`;
  },
  mount(root) {
    show(0);
    clearInterval(timer);
    const hero = $('.hero', root);
    if (!calm) timer = setInterval(() => { if (!hero.matches(':hover, :focus-within') && !document.hidden) show(index + 1); }, 7000);
    hero.addEventListener('pointermove', e => { if (!calm && e.pointerType !== 'touch') { hero.style.setProperty('--px', `${(e.clientX / innerWidth - .5) * -26}px`); hero.style.setProperty('--py', `${(e.clientY / innerHeight - .5) * -16}px`); } });
  },
  leave() { clearInterval(timer); },
  actions: {
    slide: el => show(Number(el.dataset.i)),
    copy(el) {
      const label = el.querySelector('small'), code = el.dataset.code;
      const done = ok => { label.textContent = ok ? 'Copied' : 'Use at checkout'; };
      navigator.clipboard ? navigator.clipboard.writeText(code).then(() => done(true), () => done(false)) : done(false);
    },
  },
};
export const pages = { home: homePage };
