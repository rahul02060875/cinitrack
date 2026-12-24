import { $, html, icon, nav, send } from '../ui.js';

const field = (name, label, attrs, hint = '') => html`<label class="field"><span>${label}</span><input id="a-${name}" name="${name}" required ${attrs}>${hint ? html`<small>${hint}</small>` : ''}</label>`;
const password = (name, label, complete, hint = '') => html`<label class="field"><span>${label}</span><span class="with-eye"><input id="a-${name}" name="${name}" type="password" minlength="8" maxlength="128" required autocomplete="${complete}">
  <button type="button" class="icon-btn" data-act="eye" aria-label="Show password" aria-pressed="false">${icon('eye')}</button></span>${hint ? html`<small>${hint}</small>` : ''}</label>`;
const email = field('email', 'Email', html`type="email" autocomplete="email" maxlength="254"`);

const forms = {
  login: p => html`<h1>Welcome back</h1><p>Log in to choose seats and see your tickets.</p><form data-form="login">${email}${password('password', 'Password', 'current-password')}
    <button class="btn big">Log in</button></form>${p.config.email_reset ? html`<button class="more" ${nav('reset')}>Forgot your password?</button>` : ''}<p>New here? <button class="more" ${nav('register')}>Create an account</button></p>`,
  register: () => html`<h1>Create your account</h1><p>Your tickets and refunds will live here.</p><form data-form="register">${field('full_name', 'Full name', html`autocomplete="name" minlength="2" maxlength="80"`)}${email}
    ${field('mobile', 'Mobile number', html`type="tel" autocomplete="tel" inputmode="tel" maxlength="16"`)}${password('password', 'Password', 'new-password', 'At least 8 characters')}
    <button class="btn big">Create account</button></form><p>Already have an account? <button class="more" ${nav('login')}>Log in</button></p>`,
  reset: p => p.data.sent ? html`<h1>Enter your code</h1><p>If an account uses ${p.data.sent}, a six-digit code is on its way. It lasts 15 minutes.</p><form data-form="reset"><input type="hidden" name="email" value="${p.data.sent}">
    ${field('code', 'Reset code', html`inputmode="numeric" pattern="[0-9]{6}" autocomplete="one-time-code"`)}${password('password', 'New password', 'new-password', 'At least 8 characters')}<button class="btn big">Change password</button></form>`
    : html`<h1>Reset your password</h1><p>We will email you a code.</p><form data-form="ask">${email}<button class="btn big">Email me a code</button></form><p><button class="more" ${nav('login')}>Back to log in</button></p>`,
};
const make = name => ({
  view: p => html`<div class="auth"><div class="wall" aria-hidden="true">${[0, 1, 2, 3, 4].map(c => html`<div>${[0, 1, 2].flatMap(() => p.data.posters.slice(c).concat(p.data.posters.slice(0, c))).slice(0, 8).map(src => html`<img src="${src}" alt="">`)}</div>`)}</div>
    <section class="glass">${forms[name](p)}<p class="form-error" role="alert">${p.data.error || ''}</p></section></div>`,
  update(p) {                                   // keep typed values when the server rejects them
    if (p.data.error && $('.form-error')) $('.form-error').textContent = p.data.error;
    else { $('.glass').innerHTML = html`${forms[name](p)}<p class="form-error" role="alert"></p>`; }
    const b = $('.glass .btn'); if (b) b.disabled = false;
  },
  mount(root) { if (window.gsap && !matchMedia('(prefers-reduced-motion: reduce)').matches) gsap.from($('.glass', root), { y: 40, opacity: 0, rotateX: -8, duration: .9, ease: 'power3.out', clearProps: 'all' }); },
  actions: { eye(el) { const input = el.previousElementSibling, on = input.type === 'password'; input.type = on ? 'text' : 'password'; el.setAttribute('aria-pressed', on); el.setAttribute('aria-label', on ? 'Hide password' : 'Show password'); } },
  forms: {
    login: v => send('login', v), register: v => send('register', v), ask: v => send('reset_request', v), reset: v => send('reset_confirm', v),
  },
});
export const pages = { login: make('login'), register: make('register'), reset: make('reset') };
