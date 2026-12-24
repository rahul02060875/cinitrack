/* "Try a row": the view from every row of the hall, chosen on a side view of the stepped seats.
   Pictures: img/rows, filmed in the app's own 3D hall. Distances and scores come from the server (services/layout.py). */
import { $, $$, calm, html, icon, nav } from './ui.js';

const STEP = 5, W = 1280, H = 800, START = 5;                 // pictures per row; row F is where the preview comes to rest
const file = i => `img/rows/${String(i).padStart(2, '0')}.webp`;
const mix = (a, b, t) => a + (b - a) * t;

/** The hall from the side, drawn to scale in metres: x is the distance from the screen, y is height. */
function section({ room, rows }) {
  const step = room.row_pitch, first = room.first_row_z - .75, top = rows.at(-1);
  const floor = rows.map((r, i) => `H${(first + step * i).toFixed(2)}V${(-room.row_rise * i).toFixed(2)}`).join('');
  return html`<svg viewBox="-.3 -7 ${(top.z + 1.4).toFixed(2)} 8.1" aria-hidden="true">
    <path class="cone"></path><path class="sight"></path>
    <path class="floor" d="M-.3 1.1V0${floor}H${(top.z + 1.1).toFixed(2)}V1.1Z"/>
    <path class="sheet" d="M.16 ${-room.screen_y - room.screen_height / 2}v${room.screen_height}"/>
    ${rows.map((r, i) => html`<g class="chair" transform="translate(${r.z} ${-room.row_rise * i})"><path d="M-.34 0v-.42h.5M.12 -.42 .36 -1.12"/><text y=".74">${r.label}</text></g>`)}
    <circle class="ring" r=".46"/><circle class="head" r=".25"/></svg>`;
}

export const tryRows = (views, next) => html`<section class="try" aria-labelledby="try-title">
  <div class="try-view"><img src="${file(calm ? START * STEP : 0)}" alt="The cinema screen seen from the row you choose" loading="lazy" decoding="async"><canvas width="${W}" height="${H}" aria-hidden="true"></canvas></div>
  <div class="wrap"><div class="try-copy"><h2 id="try-title">Try any row before you book</h2><p>Drag along the seats and watch the screen change.</p>
    <div class="try-hall"><div class="try-slide">${section(views)}<input type="range" min="0" max="${views.rows.length - 1}" step="1" value="${calm ? START : 0}" aria-label="Row" style="left:${100 * (views.room.first_row_z - views.room.row_pitch / 2 + .3) / (views.rows.at(-1).z + 1.4)}%;width:${100 * views.room.row_pitch * views.rows.length / (views.rows.at(-1).z + 1.4)}%"></div></div>
    <div class="try-facts" aria-live="polite"><b>Row <span data-f="label"></span></b><dl><div><dt>From the screen</dt><dd data-f="distance"></dd></div><div><dt>You look</dt><dd data-f="look"></dd></div><div><dt>View score</dt><dd data-f="score"></dd></div></dl></div>
    ${next ? html`<button class="btn big" ${nav('seats', { show: next })}>Pick a real seat in 3D ${icon('right')}</button>` : ''}</div></div></section>`;

/** Returns a function that stops everything. */
export function mountRows(root, views) {
  const box = $('.try', root); if (!box) return () => {};
  const { room, rows } = views, input = $('input', box), canvas = $('canvas', box), g = canvas.getContext('2d'), frames = [], state = { at: Number(input.value) };
  const cone = $('.cone', box), sight = $('.sight', box), head = $('.head', box), ring = $('.ring', box), chairs = $$('.chair', box);
  const top = -room.screen_y - room.screen_height / 2, bottom = -room.screen_y + room.screen_height / 2, focal = H / 2 / Math.tan(Math.PI / 6);
  let shown = -1, played = calm, tween = null;

  const has = i => frames[i]?.complete && frames[i].naturalWidth;
  function near(i, by) { for (let k = i; k >= 0 && k <= (rows.length - 1) * STEP; k += by) if (has(k)) return k; return -1; }
  /** Pictures sit a quarter of a metre apart. In between, both are scaled about the screen to the true distance and blended. */
  function paint() {
    const f = state.at * STEP, a = near(Math.floor(f + 1e-6), -1), b = near(Math.ceil(f - 1e-6), 1);
    if (a < 0 && b < 0) return;
    const z = room.first_row_z + room.row_pitch * state.at;
    const place = (i, alpha) => {
      const own = room.first_row_z + room.row_pitch * i / STEP, k = own / z, x = W / 2 - focal * rows[0].x / own, y = H / 2 - focal * .35 / own;
      g.globalAlpha = alpha; g.drawImage(frames[i], x - x * k, y - y * k, W * k, H * k);
    };
    if (b < 0 || a === b || a < 0) place(a < 0 ? b : a, 1);
    else { place(b, 1); place(a, 1 - (f - a) / (b - a)); }
    g.globalAlpha = 1; canvas.classList.add('on');
  }
  function draw() {
    const i = Math.min(rows.length - 2, Math.floor(state.at)), t = state.at - i, eye = [mix(rows[i].z, rows[i + 1].z, t), -mix(rows[i].eye, rows[i + 1].eye, t)];
    cone.setAttribute('d', `M${eye}L.16 ${top}V${bottom}Z`); sight.setAttribute('d', `M.16 ${top}L${eye}L.16 ${bottom}`);
    for (const c of [head, ring]) { c.setAttribute('cx', eye[0]); c.setAttribute('cy', eye[1]); }
    const at = Math.round(state.at);
    if (at !== shown) {
      shown = at; const r = rows[at], up = Math.round(r.vertical), say = { label: r.label, distance: `${r.distance.toFixed(1)} m`, look: up > 1 ? `${up}° up` : up < -1 ? `${-up}° down` : 'Straight ahead', score: `${r.score} / 100` };
      $$('[data-f]', box).forEach(el => { el.textContent = say[el.dataset.f]; }); chairs.forEach((c, k) => c.classList.toggle('on', k === at));
      input.setAttribute('aria-valuetext', `Row ${r.label}, ${say.distance} from the screen, view score ${say.score}`);
    }
    paint();
  }
  function go(to, duration, ease = 'power3.out') {
    tween?.kill();
    if (calm || !window.gsap) { state.at = to; return draw(); }
    tween = gsap.to(state, { at: to, duration, ease, onUpdate: draw });
  }
  input.addEventListener('input', () => { played = true; go(Number(input.value), .3 + .12 * Math.abs(input.value - state.at)); });

  // Whole rows first, then the steps between them, so that the slider works as early as possible.
  const load = list => Promise.all(list.map(i => new Promise(done => { const im = frames[i] = new Image(); im.onload = im.onerror = done; im.src = file(i); })));
  const all = [...Array((rows.length - 1) * STEP + 1).keys()];
  let ready = null;
  const soon = new IntersectionObserver(([e]) => {
    if (!e.isIntersecting) return;
    soon.disconnect(); ready = load(all.filter(i => i % STEP === 0)).then(() => { draw(); return load(all.filter(i => i % STEP)); }).then(draw);
  }, { rootMargin: '900px 0px' });
  const seen = new IntersectionObserver(([e]) => {                  // one short ride to the best rows, without holding up the page
    if (!e.isIntersecting) return;
    seen.disconnect(); ready?.then(() => { if (!played && box.isConnected) { played = true; input.value = START; go(START, 2.6, 'power2.inOut'); } });
  }, { threshold: .4 });
  soon.observe(box); seen.observe(box); draw();
  return () => { soon.disconnect(); seen.disconnect(); tween?.kill(); };
}
