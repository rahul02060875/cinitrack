import { $, $$, calm, html, icon, nav, poster, send } from '../ui.js';

const field = (name, label, attrs, hint = '') => html`<label class="field"><span>${label}</span><input id="a-${name}" name="${name}" required ${attrs}>${hint ? html`<small>${hint}</small>` : ''}</label>`;
const password = (name, label, complete, hint = '') => html`<label class="field"><span>${label}</span><span class="with-eye"><input id="a-${name}" name="${name}" type="password" minlength="8" maxlength="128" required autocomplete="${complete}">
  <button type="button" class="icon-btn" data-act="eye" aria-label="Show password" aria-pressed="false">${icon('eye')}</button></span>${hint ? html`<small>${hint}</small>` : ''}</label>`;
const email = field('email', 'Email', html`type="email" autocomplete="email" maxlength="254"`);
const account = html`${field('full_name', 'Your name', html`autocomplete="name" minlength="2" maxlength="80"`)}${email}
  ${field('mobile', 'Mobile number', html`type="tel" autocomplete="tel" inputmode="tel" maxlength="16"`)}${password('password', 'Password', 'new-password', 'At least 8 characters')}`;
// Customers and theatre owners sign up side by side. The login afterwards is the same for both.
const who = at => html`<nav class="who-tabs" aria-label="Kind of account">${[['register', 'I book tickets'], ['partner', 'I run a theatre']].map(([id, label]) => html`<button ${nav(id)} ${id === at ? html`aria-current="page"` : ''}>${label}</button>`)}</nav>`;

const forms = {
  login: p => html`<h1>Welcome back</h1><p>One login for your tickets and your theatre.</p><form data-form="login">${email}${password('password', 'Password', 'current-password')}<button class="btn big">Log in</button></form>
    ${p.config.email_reset ? html`<button class="more" ${nav('reset')}>Forgot your password?</button>` : ''}
    <p>New here? <button class="more" ${nav('register')}>Create an account</button></p><p>Run a theatre? <button class="more" ${nav('partner')}>Register it</button></p>`,
  register: () => html`${who('register')}<h1>Create your account</h1><p>Your tickets and refunds will live here.</p><form data-form="register">${account}
    <button class="btn big">Create account</button></form><p>Already have an account? <button class="more" ${nav('login')}>Log in</button></p>`,
  partner: p => html`${p.user ? '' : who('partner')}<h1>Open your theatre</h1><p>${p.user ? `You are logged in as ${p.user.full_name}. The same login will open your theatre.` : 'You get a dashboard with live bookings, box office and your own shows.'}</p>
    <form data-form="open">${p.user ? '' : html`${account}<h2>Your theatre</h2>`}${field('name', 'Theatre name', html`maxlength="120" autocomplete="organization"`)}
      <div class="two-up">${field('locality', 'Area', html`maxlength="80"`)}<label class="field"><span>City</span><select name="city" id="a-city">${p.cities.map(c => html`<option ${c === p.city ? html`selected` : ''}>${c}</option>`)}</select></label></div>
      ${field('address', 'Address', html`maxlength="250" autocomplete="street-address"`)}
      <div class="two-up">${field('rows', 'Rows in screen 1', html`type="number" min="3" max="20" value="10"`)}${field('per_row', 'Seats in each row', html`type="number" min="4" max="24" value="12"`)}</div>
      <button class="btn big">Open my theatre</button></form>${p.user ? '' : html`<p>Already have an account? <button class="more" ${nav('login')}>Log in</button> first, then register the theatre with it.</p>`}`,
  reset: p => p.data.sent ? html`<h1>Enter your code</h1><p>If an account uses ${p.data.sent}, a six-digit code is on its way. It lasts 15 minutes.</p><form data-form="reset"><input type="hidden" name="email" value="${p.data.sent}">
    ${field('code', 'Reset code', html`inputmode="numeric" pattern="[0-9]{6}" autocomplete="one-time-code"`)}${password('password', 'New password', 'new-password', 'At least 8 characters')}<button class="btn big">Change password</button></form>`
    : html`<h1>Reset your password</h1><p>We will email you a code.</p><form data-form="ask">${email}<button class="btn big">Email me a code</button></form><p><button class="more" ${nav('login')}>Back to log in</button></p>`,
};
function column(films, c) {
  const start = c * 4 % (films.length || 1), turn = films.slice(start).concat(films.slice(0, start));
  return turn.concat(turn).slice(0, 10).map(f => poster(f));
}
const draw = (name, p) => html`${forms[name](p)}<p class="form-error" role="alert">${p.data.error || ''}</p>`;
let drawnFor = null;                       // the form depends on who is logged in

const make = name => ({
  view(p) {
    drawnFor = p.user?.email;
    return html`<div class="auth"><div class="wall" aria-hidden="true">${[0, 1, 2].map(c => html`<div>${column(p.data.films, c)}</div>`)}</div><section class="desk">${draw(name, p)}</section></div>`;
  },
  update(p) {                                   // keep typed values when the server rejects them
    if (p.data.error && drawnFor === p.user?.email) $('.form-error').textContent = p.data.error;
    else {
      const typed = p.data.error ? Object.fromEntries($$('.desk [name]').map(i => [i.name, i.value])) : {};
      drawnFor = p.user?.email; $('.desk').innerHTML = draw(name, p);
      $$('.desk [name]').forEach(i => { if (typed[i.name]) i.value = typed[i.name]; });
    }
    $('.form-error').scrollIntoView({ block: 'nearest' });
    const b = $('.desk form .btn.big'); if (b) b.disabled = false;
  },
  mount(root) { if (window.gsap && !calm) gsap.from($$('.desk > *', root), { y: 34, opacity: 0, duration: .9, stagger: .07, ease: 'expo.out', clearProps: 'all' }); },
  actions: {
    eye(el) { const input = el.previousElementSibling, on = input.type === 'password'; input.type = on ? 'text' : 'password'; el.setAttribute('aria-pressed', on); el.setAttribute('aria-label', on ? 'Hide password' : 'Show password'); },
  },
  forms: { login: v => send('login', v), register: v => send('register', v), open: v => send('open_theatre', v), ask: v => send('reset_request', v), reset: v => send('reset_confirm', v) },
});
export const pages = { login: make('login'), register: make('register'), partner: make('partner'), reset: make('reset') };
