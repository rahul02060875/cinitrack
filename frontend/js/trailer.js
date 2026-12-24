/* The official trailer in a pop-up. On a slow line YouTube's player needs many seconds to arrive, so it is
   fetched before it is asked for, and the wait is shown instead of a black box. */
import { $, $$, html, icon, modal } from './ui.js';

const PLAYER = 'https://www.youtube-nocookie.com';
let warmed = false;

/** Load the player once, out of sight, so the browser has it when somebody presses play. */
function warm(key) {
  if (warmed || !key || navigator.connection?.saveData) return;
  warmed = true;
  const f = Object.assign(document.createElement('iframe'), { className: 'film-warm', title: 'Trailer player', tabIndex: -1, src: `${PLAYER}/embed/${encodeURIComponent(key)}` });
  f.setAttribute('aria-hidden', 'true'); f.addEventListener('load', () => setTimeout(() => f.remove(), 25000)); document.body.append(f);
}
const hint = e => warm(e.target.closest?.('[data-act=trailer]')?.dataset.key);
for (const type of ['pointerover', 'touchstart', 'focusin']) document.addEventListener(type, hint, { passive: true });
setTimeout(() => (window.requestIdleCallback || setTimeout)(() => warm($$('[data-act=trailer]')[0]?.dataset.key)), 5000);

export function trailer(key, title) {
  const id = encodeURIComponent(key), box = modal(html`<div class="film-box"><iframe class="trailer" title="${title} trailer" allow="autoplay; encrypted-media; fullscreen; picture-in-picture" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"
      src="${PLAYER}/embed/${id}?autoplay=1&playsinline=1&rel=0&enablejsapi=1&origin=${encodeURIComponent(location.origin)}"></iframe>
    <div class="film-wait"><img src="https://i.ytimg.com/vi/${id}/hqdefault.jpg" alt=""><p role="status">Loading the trailer</p><i></i></div></div>
    <div class="film-foot"><strong>${title}</strong><a href="https://www.youtube.com/watch?v=${id}" target="_blank" rel="noopener">Open on YouTube ${icon('arrow')}</a></div>`, 'wide');
  const film = $('iframe', box), wait = $('.film-wait', box), say = text => { $('p', wait).textContent = text; }, timers = [];
  const reveal = () => { wait.classList.add('gone'); timers.forEach(clearTimeout); };
  const knock = setInterval(() => film.contentWindow?.postMessage(JSON.stringify({ event: 'listening', id: 1, channel: 'widget' }), '*'), 400);     // until the player answers
  let answered = false;
  const heard = e => {
    if (e.origin !== PLAYER || e.source !== film.contentWindow) return;
    let d; try { d = JSON.parse(e.data); } catch { return; }
    clearInterval(knock);
    const state = d.event === 'onStateChange' ? d.info : d.info?.playerState;
    if (d.event === 'onError') { wait.classList.remove('gone'); wait.classList.add('failed'); say('YouTube will not play this trailer here. Open it on YouTube instead.'); return; }
    if (state === 1) { reveal(); return; }
    if (state === 3) say('Almost there');
    if (!answered) { answered = true; timers.push(setTimeout(reveal, 9000)); }      // ready but not started: leave the player's own play button in reach
  };
  timers.push(setTimeout(() => say('Still loading. YouTube is slow on this connection.'), 9000));
  timers.push(setTimeout(() => { if (!answered) { say('YouTube did not answer. Check your connection, or open the trailer on YouTube.'); wait.classList.add('failed'); } }, 45000));
  addEventListener('message', heard);
  box.addEventListener('close', () => { clearInterval(knock); timers.forEach(clearTimeout); removeEventListener('message', heard); });
}
