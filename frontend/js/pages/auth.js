import { $, $$, calm, html, icon, nav, poster, send } from '../ui.js';

let owner = false;                         // which login tab is open

const field = (name, label, attrs, hint = '') => html`<label class="field"><span>${label}</span><input id="a-${name}" name="${name}" required ${attrs}>${hint ? html`<small>${hint}</small>` : ''}</label>`;
const password = (name, label, complete, hint = '') => html`<label class="field"><span>${label}</span><span class="with-eye"><input id="a-${name}" name="${name}" type="password" minlength="8" maxlength="128" required autocomplete="${complete}">
  <button type="button" class="icon-btn" data-act="eye" aria-label="Show password" aria-pressed="false">${icon('eye')}</button></span>${hint ? html`<small>${hint}</small>` : ''}</label>`;
const email = field('email', 'Email', html`type="email" autocomplete="email" maxlength="254"`);

const TABS = [['customer', 'Customer'], ['owner', 'Theatre owner']];
const COPY = {
  customer: html`<h1>Welcome back</h1><p>Log in to hold seats and keep your tickets in one place.</p>`,
  owner: html`<h1>Your theatre, tonight</h1><p>Add bookings, see tickets sold, your most booked film and the box office for each one.</p>`,
};
const forms = {
  login: p => html`<div class="who-tabs" role="tablist" aria-label="Log in as">${TABS.map(([id, label]) => html`<button role="tab" data-act="as" data-as="${id}" aria-selected="${owner === (id === 'owner')}">${label}</button>`)}</div>
    <div id="who-copy">${COPY[owner ? 'owner' : 'customer']}</div><form data-form="login">${email}${password('password', 'Password', 'current-password')}<button class="btn big">Log in</button></form>
    ${p.config.email_reset ? html`<button class="more" ${nav('reset')}>Forgot your password?</button>` : ''}
    <p class="for-customer">New here? <button class="more" ${nav('register')}>Create an account</button></p>
    <p class="for-owner">Do you run a theatre? Create a customer account first, then ask the CineTrack administrator to link it to your theatre.</p>`,
  register: () => html`<h1>Create your account</h1><p>Your tickets and refunds will live here.</p><form data-form="register">${field('full_name', 'Full name', html`autocomplete="name" minlength="2" maxlength="80"`)}${email}
    ${field('mobile', 'Mobile number', html`type="tel" autocomplete="tel" inputmode="tel" maxlength="16"`)}${password('password', 'Password', 'new-password', 'At least 8 characters')}
    <button class="btn big">Create account</button></form><p>Already have an account? <button class="more" ${nav('login')}>Log in</button></p>`,
  reset: p => p.data.sent ? html`<h1>Enter your code</h1><p>If an account uses ${p.data.sent}, a six-digit code is on its way. It lasts 15 minutes.</p><form data-form="reset"><input type="hidden" name="email" value="${p.data.sent}">
    ${field('code', 'Reset code', html`inputmode="numeric" pattern="[0-9]{6}" autocomplete="one-time-code"`)}${password('password', 'New password', 'new-password', 'At least 8 characters')}<button class="btn big">Change password</button></form>`
    : html`<h1>Reset your password</h1><p>We will email you a code.</p><form data-form="ask">${email}<button class="btn big">Email me a code</button></form><p><button class="more" ${nav('login')}>Back to log in</button></p>`,
};
function column(films, c) {
  const start = c * 4 % (films.length || 1), turn = films.slice(start).concat(films.slice(0, start));
  return turn.concat(turn).slice(0, 10).map(f => poster(f));
}
const make = name => ({
  view(p) {
    owner = name === 'login' && Boolean(p.data.as_owner);
    return html`<div class="auth ${owner ? 'owner' : ''}"><div class="wall" aria-hidden="true">${[0, 1, 2].map(c => html`<div>${column(p.data.films, c)}</div>`)}</div>
      <section class="desk">${forms[name](p)}<p class="form-error" role="alert">${p.data.error || ''}</p></section></div>`;
  },
  update(p) {                                   // keep typed values when the server rejects them
    if (p.data.error && $('.form-error')) $('.form-error').textContent = p.data.error;
    else { owner = name === 'login' && Boolean(p.data.as_owner); $('.auth').classList.toggle('owner', owner); $('.desk').innerHTML = html`${forms[name](p)}<p class="form-error" role="alert"></p>`; }
    const b = $('.desk .btn'); if (b) b.disabled = false;
  },
  mount(root) { if (window.gsap && !calm) gsap.from($$('.desk > *', root), { y: 34, opacity: 0, duration: .9, stagger: .07, ease: 'expo.out', clearProps: 'all' }); },
  actions: {
    eye(el) { const input = el.previousElementSibling, on = input.type === 'password'; input.type = on ? 'text' : 'password'; el.setAttribute('aria-pressed', on); el.setAttribute('aria-label', on ? 'Hide password' : 'Show password'); },
    as(el) {
      owner = el.dataset.as === 'owner'; $('.auth').classList.toggle('owner', owner); $('.form-error').textContent = '';
      $$('.who-tabs button').forEach(b => b.setAttribute('aria-selected', b === el)); $('#who-copy').innerHTML = COPY[owner ? 'owner' : 'customer'];
    },
  },
  forms: {
    login: v => send('login', { ...v, as: owner ? 'owner' : 'customer' }), register: v => send('register', v), ask: v => send('reset_request', v), reset: v => send('reset_confirm', v),
  },
});
export const pages = { login: { ...make('login'), soft: true }, register: make('register'), reset: make('reset') };
