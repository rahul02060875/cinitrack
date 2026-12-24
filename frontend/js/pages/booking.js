import { $, $$, calm, clock, date, html, icon, modal, money, nav, poster, send, summaryRows, toast } from '../ui.js';
import { unanswered } from '../bridge.js';

/* ======================= Choose seats ==================================== */
const LABEL = { available: 'Available', booked: 'Booked', selected: 'Yours', locked: 'On hold', unavailable: 'Unavailable' };
let hall = null, seats = [], byId = new Map(), chosen = new Set(), view = '3d', focus = null, ticker = null, poller = null, pending = null, expires = null, props = null, loading = 0;

const headline = s => html`${date(s.show_date, { weekday: 'short', day: 'numeric', month: 'short' })}, ${clock(s.show_time)} · ${s.theatre_name}, ${s.screen_name} · ${s.format} · ${s.language}`;
const left = () => expires ? Math.max(0, Math.round(expires - Date.now() / 1000 - props.skew)) : 0;
const steps = at => html`<ol class="steps">${['Seats', 'Food', 'Payment'].map((s, i) => html`<li ${i === at ? html`aria-current="step"` : ''} class="${i < at ? 'done' : ''}">${s}</li>`)}</ol>`;

function countdown() {
  clearInterval(ticker);
  const draw = () => {
    const el = $('#timer'), t = left(); if (!el) return;
    el.hidden = !expires; el.textContent = `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}`; el.classList.toggle('low', t < 60);
    el.setAttribute('aria-label', `Seats held for ${Math.floor(t / 60)} minutes ${t % 60} seconds`);
    if (expires && !t) { expires = null; clearInterval(ticker); toast('Your five minutes ran out, so the seats were released.', 'error'); props.page === 'seats' ? send('poll', {}, true) : send('nav', { page: 'seats', params: { show: props.data.show.show_id } }); }
  };
  draw(); ticker = setInterval(draw, 500);
}

function plan() {                                    // accessible 2D plan: real buttons with full labels
  const { room } = props.data, rows = Map.groupBy ? Map.groupBy(seats, s => s.row) : seats.reduce((m, s) => m.set(s.row, [...(m.get(s.row) || []), s]), new Map());
  return html`<div class="plan"><div class="plan-screen">Screen</div>${[...rows].map(([, list]) => html`<div class="plan-row" role="group" aria-label="Row ${list[0].label[0]}"><b>${list[0].label[0]}</b>${list.map(s => html`<button id="s${s.id}" class="seat ${s.status} ${s.category.toLowerCase()} ${room.aisles.includes(s.number) ? 'gap' : ''}" data-act="seat" data-id="${s.id}"
    aria-pressed="${s.status === 'selected'}" ${['available', 'selected'].includes(s.status) ? '' : html`aria-disabled="true"`} aria-label="Seat ${s.label}, ${s.category}, ${s.price ? money(s.price) : 'not on sale'}, ${LABEL[s.status]}">${s.category === 'Accessible' ? '♿' : s.number}</button>`)}<b>${list[0].label[0]}</b></div>`)}</div>`;
}
function tray() {
  const mine = seats.filter(s => chosen.has(s.id)), total = mine.reduce((n, s) => n + s.price, 0), f = byId.get(focus);
  return html`${f ? html`<div class="angle"><svg viewBox="0 0 120 74" role="img" aria-label="Screen fills ${Math.round(f.fills)} degrees of your view">${sightline(f)}</svg><div><b>View from ${f.label}: ${f.score}/100</b>
      <span>${f.distance.toFixed(1)} m away · ${Math.round(f.off_axis)}° off centre · ${Math.abs(Math.round(f.vertical))}° ${f.vertical >= 0 ? 'up' : 'down'}</span></div>
      ${hall ? html`<button class="btn small ghost" data-act="sit" data-id="${f.id}">Sit here</button>` : ''}</div>` : ''}
    ${mine.length ? html`<ul class="mine">${mine.map(s => html`<li><button data-act="look" data-id="${s.id}" title="Show view details"><b>${s.label}</b> ${s.category} ${money(s.price)}</button><button class="icon-btn" data-act="seat" data-id="${s.id}" aria-label="Remove seat ${s.label}">${icon('close')}</button></li>`)}</ul>`
      : html`<p class="muted">Tap a green seat, or let us pick the best ones.</p>`}
    ${props.user ? html`<button class="btn big" data-act="next" ${mine.length && !pending ? '' : html`disabled`}>${mine.length ? html`Continue with ${mine.length} ${mine.length === 1 ? 'seat' : 'seats'} · ${money(total)}` : 'Choose your seats'}</button>`
      : html`<button class="btn big" ${nav('login')}>Log in to choose seats</button>`}`;
}
function sightline(s) {                               // plan view: screen on top, the seat's cone of vision to it
  const { room } = props.data, k = 100 / room.width, x = 60 + s.x * k, y = Math.min(70, 8 + s.z * 58 / room.depth), w = room.screen_width * k / 2;
  return html`<path class="cone" d="M${x} ${y}L${60 - w} 7L${60 + w} 7Z"/><path class="scr" d="M${60 - w} 7Q60 3 ${60 + w} 7"/><circle cx="${x}" cy="${y}" r="3.500"/>`;
}
function refresh() {
  if (!$('#tray')) return;
  $('#tray').innerHTML = tray();
  if (view === '2d') { const id = document.activeElement?.id; $('#plan').innerHTML = plan(); if (id) document.getElementById(id)?.focus(); }
  hall?.setStatuses(seats);
}
function adopt(p) {                                   // take the server's truth, unless a newer click has not reached it yet
  props = p; expires = p.data.expires_at;
  if (!pending && !unanswered('seats')) chosen = new Set(p.data.seats.filter(s => s.status === 'selected').map(s => s.id));
  seats.length = 0;
  for (const s of p.data.seats) {
    const status = chosen.has(s.id) ? 'selected' : s.status === 'selected' ? 'available' : s.status;
    seats.push(Object.assign(byId.get(s.id) || {}, s, { status })); byId.set(s.id, seats.at(-1));
  }
  if (!chosen.has(focus)) focus = [...chosen].at(-1) ?? null;
}
function toggle(id) {
  const s = byId.get(id);
  if (!props.user) { focus = id; refresh(); return toast('Log in to choose seats. You can already sit here and see the view.'); }
  if (!['available', 'selected'].includes(s.status)) return toast(`${s.label} is ${LABEL[s.status].toLowerCase()}.`, 'error');
  if (!chosen.has(id) && chosen.size >= props.config.max_seats) return toast(`You can book up to ${props.config.max_seats} seats at a time.`, 'error');
  chosen.has(id) ? chosen.delete(id) : chosen.add(id);
  s.status = chosen.has(id) ? 'selected' : 'available'; focus = chosen.has(id) ? id : [...chosen].at(-1) ?? null;
  clearTimeout(pending);
  pending = setTimeout(() => { pending = null; send('seats', { show_id: props.data.show.show_id, seat_ids: [...chosen] }, true); refresh(); }, 260);
  refresh();
}
async function open3d() {
  const host = $('#stage'), turn = ++loading;
  try {
    const { Auditorium } = await import('../auditorium.js');
    if (turn !== loading || !host.isConnected) return;
    hall = new Auditorium(host, {
      room: props.data.room, seats, calm, backdrop: props.data.show.backdrop || props.data.show.poster, crop: props.data.show.art?.b, trailer: props.data.show.trailer_key,
      onPick: s => toggle(s.id),
      onHover: (s, x, y) => { const tip = $('#tip'); if (!tip) return; tip.hidden = !s; if (s) { tip.innerHTML = html`<b>${s.label}</b> ${s.category}<span>${s.price ? money(s.price) : ''} · ${LABEL[s.status]}</span><span>View ${s.score}/100</span>`; tip.style.transform = `translate(${Math.min(innerWidth - 170, x + 16)}px, ${Math.max(70, y - 60)}px)`; } },
      onMode: (mode, s) => { document.body.dataset.hall = mode; $('#where').textContent = mode === 'seat' ? `Sitting in ${s.label}` : mode === 'walk' ? 'Walking around' : ''; $$('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === (view === '2d' ? 'plan' : mode))); },
      onLights: up => $('[data-act="lights"]')?.setAttribute('aria-pressed', up),
      onReel: state => {
        const buttons = $$('[data-act="reel"]'), on = state === 'playing' || state === 'loading'; if (!buttons.length) return;
        for (const b of buttons) { b.setAttribute('aria-pressed', on); b.setAttribute('aria-label', on ? 'Stop the trailer' : 'Play the trailer on the screen'); b.innerHTML = html`${icon(on ? 'stop' : 'play')}<span>${on ? (b.classList.contains('btn') ? 'Stop the trailer' : 'Stop') : b.classList.contains('btn') ? 'Play the trailer' : 'Trailer'}</span>`; }
        const sound = $('[data-act="sound"]'); sound.hidden = state !== 'playing'; sound.setAttribute('aria-pressed', Boolean(hall?.reel.sound));
        if (state === 'failed') toast('The trailer could not start here. You can watch it from the film page.', 'error');
      },
    });
    await hall.ready; if (turn !== loading || !host.isConnected) return;
    window.cinetrackHall = hall;                       // lets the browser tests aim at real seats
    host.classList.add('ready'); refresh();
  } catch (error) {
    console.warn('3D view unavailable:', error);
    toast('3D is not available on this device, so here is the seat plan.'); setView('2d'); $('[data-mode="overview"]')?.setAttribute('disabled', '');
  }
}
function setView(next) {
  view = next; document.body.dataset.view = view;
  $('#plan').hidden = view !== '2d'; $('#stage').hidden = view === '2d';
  $$('[data-mode]').forEach(b => b.setAttribute('aria-pressed', view === '2d' ? b.dataset.mode === 'plan' : b.dataset.mode === hall?.mode));
  refresh();
}
const seatPage = {
  view(p) {
    byId = new Map(); seats = []; pending = null; focus = null; view = '3d'; adopt(p);
    const s = p.data.show, cats = [...new Map(seats.filter(x => x.price).map(x => [x.category, x.price]))];
    return html`<div class="hall-page"><div id="stage"><div class="stage-wait"><i></i>Opening the doors</div></div><div id="plan" hidden></div><div id="tip" class="tip" hidden></div>
      <div class="hall-top"><button class="icon-btn solid" ${nav('movie', { id: s.movie_id })} aria-label="Back to ${s.title}">${icon('left')}</button><div><h1>${s.title}</h1><p>${headline(s)}${p.data.samples ? html` <span class="tag">Some booked seats are samples</span>` : ''}</p></div>${steps(0)}<output id="timer" class="timer" hidden></output></div>
      <div class="modes" role="group" aria-label="View"><button data-act="mode" data-mode="overview" aria-label="3D">${icon('cube')}<span>3D</span></button><button data-act="mode" data-mode="walk" aria-label="Walk">${icon('walk')}<span>Walk</span></button><button data-act="mode" data-mode="plan" aria-label="2D plan">${icon('grid')}<span>2D plan</span></button><hr><button data-act="lights" aria-pressed="true" aria-label="House lights">${icon('bulb')}<span>Lights</span></button>${s.trailer_key ? html`<button data-act="reel" aria-pressed="false" aria-label="Play the trailer on the screen">${icon('play')}<span>Trailer</span></button><button data-act="sound" hidden aria-pressed="false" aria-label="Trailer sound">${icon('sound')}<span>Sound</span></button>` : ''}<button data-act="full" aria-label="Full screen">${icon('full')}<span>Full screen</span></button></div>
      <div id="where" class="where" aria-live="polite"></div>
      <div class="walk-help">Drag to look. Move with W A S D or the arrow keys.</div>
      <div class="pad" aria-hidden="true">${[['up', 0, 1], ['left', -1, 0], ['right', 1, 0], ['down', 0, -1]].map(([n, x, y]) => html`<button tabindex="-1" class="${n}" data-x="${x}" data-y="${y}">${icon('left')}</button>`)}</div>
      <div class="seated">${s.trailer_key ? html`<button class="btn small" data-act="reel" aria-pressed="false" aria-label="Play the trailer on the screen">${icon('play')}<span>Play the trailer</span></button>` : ''}<button class="btn small ghost" data-act="mode" data-mode="overview">Stand up</button></div>
      <aside class="hall-side"><details class="finder" ${innerWidth > 900 ? html`open` : ''}><summary>${icon('spark')} Find the best seats</summary><form data-form="best"><label class="pick"><span>People</span><select name="size">${Array.from({ length: p.config.max_seats }, (_, i) => html`<option ${i === 1 ? html`selected` : ''}>${i + 1}</option>`)}</select></label>
          <label class="pick"><span>Seat type</span><select name="category"><option value="">Any</option>${cats.map(([c, price]) => html`<option value="${c}">${c}, ${money(price)}</option>`)}</select></label>
          <label class="pick"><span>Total budget (₹)</span><input name="budget" type="number" min="0" step="10" placeholder="No limit"></label><button class="btn small">Pick for me</button></form></details>
        <div id="tray">${tray()}</div></aside>
      <ul class="legend" aria-label="Seat colours">${Object.entries(LABEL).map(([k, v]) => html`<li class="${k}">${v}</li>`)}</ul></div>`;
  },
  mount(root, p, first) {
    document.body.dataset.hall = 'overview'; document.body.dataset.view = '3d';
    open3d(); countdown();
    poller = setInterval(() => { if (!document.hidden && !pending) send('poll', {}, true); }, 7000);
    $$('.pad button').forEach(b => { const set = on => { if (hall) hall.pad = on ? { x: +b.dataset.x, y: +b.dataset.y } : { x: 0, y: 0 }; }; b.addEventListener('pointerdown', e => { e.preventDefault(); set(true); }); ['pointerup', 'pointerleave', 'pointercancel'].forEach(t => b.addEventListener(t, () => set(false))); });
  },
  update(p) { adopt(p); refresh(); countdown(); },
  leave() { loading++; clearInterval(ticker); clearInterval(poller); clearTimeout(pending); pending = null; hall?.dispose(); hall = null; window.cinetrackHall = null; if (document.fullscreenElement) document.exitFullscreen(); },
  actions: {
    seat: el => toggle(Number(el.dataset.id)), look: el => { focus = Number(el.dataset.id); refresh(); },
    sit: el => { if (view === '2d') setView('3d'); hall?.sit(Number(el.dataset.id)); },
    mode(el) { const m = el.dataset.mode; if (m === 'plan') return setView('2d'); if (view === '2d') setView('3d'); m === 'walk' ? hall?.walk() : hall?.overview(); },
    lights: () => hall?.dim(!hall.up), sound: () => hall?.reel.hush(hall.reel.sound),
    reel() { if (!hall) return; if (view === '2d') setView('3d'); hall.reel.on ? hall.stop() : (hall.play(), hall.dim(false)); },
    full() { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.().catch(() => toast('Full screen is blocked by this browser.')); },
    next: () => send('nav', { page: 'food', params: { show: props.data.show.show_id } }),
  },
  forms: { best(v, p) { if (!p.user) return toast('Log in to choose seats.'); send('recommend', { show_id: p.data.show.show_id, size: Number(v.size), category: v.category || null, budget: v.budget ? Math.round(Number(v.budget) * 100) : null }); } },
};

/* ======================= Food ============================================ */
let cart = {};
const cartTotal = p => p.data.menu.reduce((n, i) => n + i.price * (cart[i.item_id] || 0), 0);
const orderHead = (p, at) => html`<div class="order-head"><button class="icon-btn solid" ${nav(at === 1 ? 'seats' : 'food', { show: p.data.show.show_id })} aria-label="Back">${icon('left')}</button><div><h1>${at === 1 ? 'Something to eat?' : 'Review and pay'}</h1></div>${steps(at)}<output id="timer" class="timer"></output></div>`;
const PHOTOS = [['Popcorn', 'rawpixel', 'https://www.rawpixel.com/image/5956327/free-public-domain-cc0-photo', 'CC0'],
  ['Caramel popcorn', 'Randy Son Of Robert', 'https://www.flickr.com/photos/46042146@N00/322824722', 'CC BY 2.0'], ['Cola', 'Soumyadeep Paul', 'https://www.flickr.com/photos/56933894@N07/7175740569', 'CC BY 2.0'],
  ['Lime soda', 'homegets.com', 'https://www.flickr.com/photos/141436406@N04/43756969114', 'CC BY 2.0'], ['Nachos', 'jeffreyw', 'https://www.flickr.com/photos/7927684@N03/5109081500', 'CC BY 2.0'],
  ['Paneer roll', 'Shafana jasmine', 'https://commons.wikimedia.org/wiki/File:Paneer_kathi_roll_homemade.jpg', 'CC BY-SA 4.0'], ['Samosas', 'jeffgunn', 'https://www.flickr.com/photos/25483059@N08/4991706012', 'CC BY 2.0']];
const foodPage = {
  view(p) {
    props = p; cart = { ...p.data.cart }; expires = p.data.expires_at;
    const order = ['Popcorn', 'Combos', 'Drinks', 'Nachos', 'Snacks'], menu = [...p.data.menu].sort((a, b) => order.indexOf(a.category) - order.indexOf(b.category));
    return html`<div class="wrap page">${orderHead(p, 1)}<p class="muted">Pick up at the counter with your ticket.</p>
      <div class="menu">${menu.map(i => html`<div class="dish ${cart[i.item_id] ? 'on' : ''}">${i.image ? html`<img src="${i.image}" alt="${i.name}" width="960" height="720" decoding="async">` : html`<span class="dish-none" aria-hidden="true">${i.name[0]}</span>`}
        <div class="dish-copy"><strong>${i.name}</strong><p>${i.description}</p></div><div class="dish-buy"><b>${money(i.price)}</b>
        <div class="count" role="group" aria-label="${i.name} quantity"><button class="icon-btn" data-act="less" data-id="${i.item_id}" aria-label="Fewer">${icon('minus')}</button><output id="q${i.item_id}">${cart[i.item_id] || 0}</output><button class="icon-btn" data-act="extra" data-id="${i.item_id}" aria-label="More">${icon('plus')}</button></div></div></div>`)}</div>
      <details class="photo-credits"><summary>Photo credits</summary><p>${PHOTOS.map(([what, who, page, licence], k) => html`${k ? ' ' : ''}${what}: <a href="${page}" target="_blank" rel="noopener">${who}</a>, ${licence}.`)} All cropped and graded.</p></details>
      <div class="sticky"><button class="btn big" data-act="pay" id="to-pay"></button></div></div>`;
  },
  mount(root, p) { countdown(); foodPage.label(p); },
  label(p) { const t = cartTotal(p); $('#to-pay').textContent = t ? `Add ${money(t)} and continue` : 'Skip food and continue'; },
  leave() { clearInterval(ticker); },
  change(el, p, by) { const id = el.dataset.id; cart[id] = Math.max(0, Math.min(20, (cart[id] || 0) + by)); $('#q' + id).textContent = cart[id]; el.closest('.dish').classList.toggle('on', cart[id] > 0); foodPage.label(p); },
  actions: { less: (el, p) => foodPage.change(el, p, -1), extra: (el, p) => foodPage.change(el, p, 1), pay: (el, p) => send('food', { show_id: p.data.show.show_id, cart }) },
};

/* ======================= Payment ========================================= */
const MODES = {
  razorpay_test: ['Razorpay Test Mode', 'No real money is charged. Use Razorpay’s published test cards or UPI ids.'],
  simulator: ['Payment simulator', 'Razorpay keys are not set, so payments are simulated locally. No money moves and nothing leaves this computer.'],
  unconfigured: ['Payments are not set up', 'Add Razorpay Test Mode keys to .env, or enable the local simulator. See docs/API_CONFIGURATION.md.'],
};
const payPage = {
  view(p) {
    props = p; const { show: s, quote: q, offers } = p.data, m = MODES[p.config.payment_mode], usable = offers.filter(o => o.min_tickets <= q.seats.length); expires = q.expires_at;
    return html`<div class="wrap page">${orderHead(p, 2)}${m ? html`<p class="banner"><b>${m[0]}.</b> ${m[1]}</p>` : ''}
      <div class="two pay"><section class="panel order"><div class="order-film">${poster(s)}<div><h2>${s.title}</h2><p>${date(s.show_date, { weekday: 'long', day: 'numeric', month: 'long' })}, ${clock(s.show_time)}</p><p class="muted">${s.theatre_name}, ${s.screen_name}<br>${s.address}</p><p class="muted">${s.format} · ${s.language}</p></div></div>
          <h3>Seats</h3><ul class="lines">${q.seats.map(x => html`<li><span>${x.label} · ${x.category}</span><b>${money(x.price)}</b></li>`)}</ul>${q.food.length ? html`<h3>Food and drinks</h3><ul class="lines">${q.food.map(f => html`<li><span>${f.quantity} × ${f.name}</span><b>${money(f.quantity * f.price)}</b></li>`)}</ul>` : ''}</section>
        <section class="panel"><form class="offer" data-form="offer"><label class="field"><span>Offer code</span><input id="offer" name="code" value="${q.offer_code || ''}" maxlength="20" autocapitalize="characters" list="codes"></label><datalist id="codes">${offers.map(o => html`<option value="${o.code}">${o.description}</option>`)}</datalist><button class="btn small ghost">${q.offer_code ? 'Update' : 'Apply'}</button></form>
          ${usable.length && !q.offer_code ? html`<div class="codes">${usable.map(o => html`<button data-act="use" data-code="${o.code}"><b>${o.code}</b><span>${o.description}</span></button>`)}</div>` : ''}
          ${summaryRows(q)}<button class="btn big" data-act="pay" ${p.config.payment_mode === 'unconfigured' ? html`disabled` : ''}>Pay ${money(q.total)}</button>
          ${p.data.payment ? html`<button class="more" data-act="check">Paid already but not confirmed? Check payment status</button>` : ''}
          <p class="muted small-print">${p.config.payment_mode.startsWith('razorpay') ? 'Card, UPI, net banking and wallet details are entered on Razorpay, never on CineTrack.' : ''} Cancel up to ${s.cancel_cutoff_hours} hours before the show. ${s.refund_percent}% is refunded, excluding the convenience fee.</p></section></div></div>`;
  },
  mount() { countdown(); }, leave() { clearInterval(ticker); $$('dialog.modal').forEach(d => d.close()); },
  actions: { use: el => send('offer', { code: el.dataset.code }), pay: () => send('pay'), check: () => send('reconcile') },
  forms: { offer: v => send('offer', { code: v.code.trim() }) },
  command(c, p) { if (c.kind === 'pay') c.provider === 'simulator' ? simulate(c) : razorpay(c, p); },
};
function simulate(order) {
  const box = modal(html`<div class="sim"><p class="tag amber">Simulation. No money moves.</p><h2>${money(order.amount)}</h2><p class="muted">Order ${order.order_id}</p><label class="pick"><span>Pretend to pay with</span><select>${[['upi', 'UPI'], ['card', 'Card'], ['netbanking', 'Net banking'], ['wallet', 'Wallet']].map(([v, t]) => html`<option value="${v}">${t}</option>`)}</select></label>
    <div class="row"><button class="btn" data-r="ok">Simulate success</button><button class="btn danger" data-r="fail">Simulate failure</button></div><button class="more" data-r="cancel">Cancel payment</button></div>`);
  let done = false;
  const finish = (action, payload) => { if (done) return; done = true; box.close(); send(action, payload); };
  box.addEventListener('click', e => { const r = e.target.dataset.r, method = box.querySelector('select').value; if (r === 'cancel') box.close(); else if (r) finish('simulate', { order_id: order.order_id, method, succeed: r === 'ok' }); });
  box.addEventListener('close', () => finish('pay_stopped', { order_id: order.order_id, status: 'cancelled' }));
}
function loadCheckout() {
  return window.Razorpay ? Promise.resolve() : new Promise((ok, no) => { const s = document.createElement('script'); s.src = 'https://checkout.razorpay.com/v1/checkout.js'; s.onload = ok; s.onerror = () => { s.remove(); no(); }; document.head.append(s); });
}
async function razorpay(order, p) {
  try { await loadCheckout(); } catch { return toast('Razorpay could not be reached. Check your connection and try again.', 'error'); }
  let paid = false;
  const box = new window.Razorpay({
    key: order.key_id, order_id: order.order_id, amount: order.amount, currency: 'INR', name: 'CineTrack 3D', description: `${p.data.show.title} (${order.reference})`,
    prefill: { name: p.user.full_name, email: p.user.email, contact: '+91' + p.user.mobile }, theme: { color: '#0d5c4d' },
    // This callback only reports identifiers. Python verifies the signature and the payment itself.
    handler: r => { paid = true; send('pay_result', { order_id: r.razorpay_order_id, payment_id: r.razorpay_payment_id, signature: r.razorpay_signature }); },
    modal: { ondismiss: () => { if (!paid) send('pay_stopped', { order_id: order.order_id, status: 'cancelled' }); } },
  });
  box.on('payment.failed', r => send('pay_stopped', { order_id: order.order_id, status: 'failed', reason: r.error?.description || '' }));
  box.open();
}

/* ======================= Result ========================================== */
const donePage = {
  view(p) {
    const b = p.data.booking;
    if (b.status === 'refunded_unfulfilled') return html`<div class="wrap page narrow center"><h1>These seats were taken</h1><p>Your payment arrived after the five-minute hold ended, and someone else had booked the seats. We are refunding ${money(b.total)} in full.</p><button class="btn" ${nav('seats', { show: b.show_id })}>Choose other seats</button></div>`;
    return html`<div class="wrap page narrow"><div class="center"><span class="tick">${icon('check')}</span><h1>You’re booked</h1><p>Show this code at the door. It admits everyone on the booking once.</p></div>
      <article class="ticket" id="ticket"><div class="ticket-art">${poster(b)}</div><div class="ticket-body"><h2>${b.title}</h2><dl><div><dt>When</dt><dd>${date(b.show_date, { weekday: 'short', day: 'numeric', month: 'short' })}, ${clock(b.show_time)}</dd></div><div><dt>Where</dt><dd>${b.theatre_name}<br>${b.screen_name}</dd></div><div><dt>Seats</dt><dd>${b.seat_labels}</dd></div><div><dt>Paid</dt><dd>${money(b.total)}</dd></div></dl>
        ${b.food.length ? html`<p class="muted">${b.food.map(f => `${f.quantity} × ${f.name}`).join(', ')}</p>` : ''}</div><div class="ticket-qr"><img src="${p.data.qr}" alt="QR code for booking ${b.reference}"><code>${b.reference}</code></div></article>
      ${b.provider !== 'razorpay_live' ? html`<p class="center"><span class="tag amber">${b.provider === 'simulator' ? 'Simulated payment. No money was charged.' : 'Razorpay Test Mode. No money was charged.'}</span></p>` : ''}
      <div class="row middle"><button class="btn" data-act="download" data-id="${b.detail_id}">Download PDF ticket</button><button class="btn ghost" ${nav('account')}>My bookings</button></div></div>`;
  },
  mount() { if (!calm && window.gsap) { gsap.from('#ticket', { rotateX: 55, y: 80, opacity: 0, duration: 1.1, ease: 'power3.out', clearProps: 'all' }); gsap.from('.tick', { scale: 0, duration: .7, ease: 'back.out(2)' }); } },
  actions: { download: el => send('ticket', { detail_id: Number(el.dataset.id) }) },
};
export const pages = { seats: seatPage, food: foodPage, checkout: payPage, confirmation: donePage };
