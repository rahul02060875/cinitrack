import { $, $$, clock, date, html, icon, modal, money, nav, poster, send } from '../ui.js';

let tab = 'upcoming';
const STATUS = { confirmed: 'Confirmed', cancellation_requested: 'Cancellation requested', cancelled: 'Cancelled', refunded_unfulfilled: 'Not booked, refunded' };
const REFUND = { requested: 'Refund queued', initiated: 'Refund on its way', processed: 'Refund complete', failed: 'Refund delayed, our team is on it' };
const mode = b => b.provider === 'simulator' ? html`<span class="tag amber">Simulated payment</span>` : b.provider === 'razorpay_test' ? html`<span class="tag amber">Test mode</span>` : '';

function booking(b) {
  return html`<article class="pass ${b.status}"><div class="pass-art">${poster(b.poster, b.title + ' poster')}</div><div class="pass-body"><h2>${b.title}</h2>
    <p>${date(b.show_date, { weekday: 'short', day: 'numeric', month: 'short' })}, ${clock(b.show_time)} · ${b.format} · ${b.language}</p><p class="muted">${b.theatre_name}, ${b.screen_name}</p>
    <p><b>Seats ${b.seat_labels}</b> · ${money(b.total)}</p><p class="chips"><span class="tag ${b.status}">${STATUS[b.status]}</span>${b.checked_in_at ? html`<span>Used for entry</span>` : ''}${mode(b)}${b.refund_status ? html`<span>${REFUND[b.refund_status]}: ${money(b.refund_amount)}</span>` : ''}</p></div>
    <div class="pass-end"><code>${b.reference}</code>${b.ticket_code && ['confirmed'].includes(b.status) ? html`<button class="btn small" data-act="download" data-id="${b.detail_id}">Download ticket</button>` : ''}
      ${b.can_cancel ? html`<button class="btn small ghost" data-act="cancel" data-id="${b.detail_id}">Cancel booking</button>` : ''}</div></article>`;
}
const listOf = (rows, text) => rows.length ? rows.map(booking) : html`<p class="empty">${text}</p>`;
const tabs = {
  upcoming: ['Upcoming', p => html`${listOf(p.data.upcoming, 'No upcoming bookings.')}${p.data.upcoming.length ? '' : html`<button class="btn" ${nav('movies', { when: 'now' })}>Find a film</button>`}`],
  previous: ['Previous', p => listOf(p.data.previous, 'Films you have watched will appear here.')],
  refunds: ['Cancellations', p => listOf(p.data.refunds, 'No cancellations or refunds.')],
  saved: ['Favourites', p => html`${p.data.saved.movies.length || p.data.saved.theatres.length ? '' : html`<p class="empty">Tap the heart on a film or theatre to save it.</p>`}
    <div class="cards">${p.data.saved.movies.map(m => html`<article class="card"><button class="card-main" ${nav('movie', { id: m.movie_id })}><span class="card-art">${poster(m.poster, m.title + ' poster')}</span><span class="card-title">${m.title}</span><span class="card-meta">${m.language}</span></button><button class="heart on" data-act="fav" data-kind="movie" data-id="${m.movie_id}" aria-label="Remove ${m.title}">${icon('heart')}</button></article>`)}</div>
    ${p.data.saved.theatres.map(t => html`<div class="saved-hall"><button ${nav('theatres', { search: t.locality })}><strong>${t.name}</strong><span>${t.locality}, ${t.city}</span></button><button class="heart on" data-act="fav" data-kind="theatre" data-id="${t.theatre_id}" aria-label="Remove ${t.name}">${icon('heart')}</button></div>`)}`],
  profile: ['Profile', p => html`<div class="two"><form class="panel" data-form="profile"><h2>Your details</h2><label class="field"><span>Full name</span><input id="p-name" name="full_name" value="${p.user.full_name}" required maxlength="80" autocomplete="name"></label>
      <label class="field"><span>Mobile number</span><input id="p-mobile" name="mobile" value="${p.user.mobile}" required maxlength="16" type="tel" autocomplete="tel"></label><label class="field"><span>Email</span><input value="${p.user.email}" disabled></label><button class="btn">Save changes</button></form>
    <form class="panel" data-form="password"><h2>Change password</h2><label class="field"><span>Current password</span><input name="current" type="password" required autocomplete="current-password"></label><label class="field"><span>New password</span><input name="new" type="password" minlength="8" maxlength="128" required autocomplete="new-password"><small>At least 8 characters. Other devices will be logged out.</small></label><button class="btn">Change password</button></form></div>
    <button class="btn ghost" data-act="logout">Log out</button>`],
};
const page = {
  view(p) {
    return html`<div class="wrap page"><div class="head"><h1>Hello, ${p.user.full_name.split(' ')[0]}</h1></div>
      <div class="tabs" role="tablist">${Object.entries(tabs).map(([id, [label]]) => html`<button role="tab" id="tab-${id}" data-act="tab" data-id="${id}" aria-selected="${id === tab}">${label}</button>`)}</div><div id="tab" role="tabpanel">${tabs[tab][1](p)}</div></div>`;
  },
  mount(root, p, first) { if (first) { tab = tabs[p.params.tab] ? p.params.tab : 'upcoming'; page.actions.tab({ dataset: { id: tab } }, p); } },
  actions: {
    tab(el, p) { tab = el.dataset.id; $$('.tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.id === tab)); $('#tab').innerHTML = html`${tabs[tab][1](p)}`; },
    download: el => send('ticket', { detail_id: Number(el.dataset.id) }), logout: () => send('logout'),
    cancel(el, p) {
      const b = [...p.data.upcoming].find(x => x.detail_id === Number(el.dataset.id));
      const box = modal(html`<h2>Cancel ${b.title}?</h2><p>The theatre refunds ${b.refund_percent}% of tickets, food and their tax: <b>${money(b.refund_due)}</b>. The convenience fee is not refunded. Theatre staff review each request.</p>
        <form method="dialog"><label class="field"><span>Reason (optional)</span><input name="reason" maxlength="300"></label><div class="row"><button class="btn danger" value="yes">Request cancellation</button><button class="btn ghost" value="no">Keep booking</button></div></form>`);
      box.addEventListener('close', () => { if (box.returnValue === 'yes') send('cancel', { detail_id: b.detail_id, reason: box.querySelector('input').value }); });
    },
  },
  forms: { profile: v => send('profile', v), password: v => send('password', v) },
};
export const pages = { account: page };
