/* Plays the official trailer on the cinema screen. The YouTube player sits behind the canvas, moved in step
   with the camera, and shows through a hole cut where the screen is. (Same maths as three's CSS3DRenderer.)
   YouTube is slow to arrive, so the player is fetched as soon as the hall is open and only waits for "play". */
import * as THREE from 'three';

const PLAYER = 'https://www.youtube-nocookie.com', WIDE = 1280, TALL = 720;

export class Reel {
  constructor(hall) { Object.assign(this, { hall, on: false, playing: false, sound: true, ready: false }); this.heard = this.heard.bind(this); }

  /** Fetch the player, out of sight, before anybody asks for it. */
  load(key) {
    if (!key || this.layer) return;
    const { hall } = this, layer = this.layer = Object.assign(document.createElement('div'), { className: 'reel-film' }), rig = this.rig = document.createElement('div');
    const film = this.film = Object.assign(document.createElement('iframe'), {
      width: WIDE, height: TALL, title: 'Official trailer', allow: 'autoplay; encrypted-media', referrerPolicy: 'strict-origin-when-cross-origin', tabIndex: -1,
      src: `${PLAYER}/embed/${encodeURIComponent(key)}?controls=0&disablekb=1&playsinline=1&rel=0&iv_load_policy=3&enablejsapi=1&origin=${encodeURIComponent(location.origin)}`,
    });
    Object.assign(rig.style, { position: 'absolute', inset: 0, transformStyle: 'preserve-3d' }); film.style.position = 'absolute'; layer.style.visibility = 'hidden';
    film.addEventListener('load', () => { clearInterval(this.knock); this.knock = setInterval(() => film.contentWindow?.postMessage(JSON.stringify({ event: 'listening', id: 1, channel: 'widget' }), '*'), 250); });   // until the player answers
    rig.append(film); layer.append(rig); hall.host.prepend(layer); addEventListener('message', this.heard);
    const { room: r } = hall, k = r.screen_width / WIDE, m = new THREE.Matrix4().makeScale(k, k, k).setPosition(0, r.screen_y, .16).elements;
    film.style.transform = `translate(-50%,-50%) matrix3d(${[m[0], m[1], m[2], m[3], -m[4], -m[5], -m[6], -m[7], ...m.slice(8)].join()})`;
  }
  play(key) {
    if (!key || this.on) return;
    this.on = true; this.sound = true; this.began = performance.now(); this.load(key); this.leader();
    this.wait = setTimeout(() => { if (!this.playing) this.fail('slow'); }, 60000);
    this.hall.onReel?.('loading'); if (this.ready) this.roll();
  }
  roll() {                                                          // with sound; muted only if the browser refuses that
    this.say('unMute'); this.say('setVolume', 85); this.say('seekTo', 0, true); this.say('playVideo');
    clearTimeout(this.nudge); this.nudge = setTimeout(() => { if (this.on && !this.playing && this.state !== 3) this.quiet(); }, 6000);
  }
  plain() { this.say('setOption', 'captions', 'track', {}); this.say('unloadModule', 'captions'); }      // the wide screen would cut captions in half
  quiet() { this.sound = false; this.say('mute'); this.say('playVideo'); }
  heard(e) {                                                        // the player reports when the picture is really moving
    if (e.origin !== PLAYER || e.source !== this.film?.contentWindow) return;
    let d; try { d = JSON.parse(e.data); } catch { return; }
    clearInterval(this.knock);
    if (!this.ready) { this.ready = true; for (const name of ['onStateChange', 'onError', 'onAutoplayBlocked', 'onApiChange']) this.say('addEventListener', name); if (this.on) this.roll(); }
    if (d.event === 'onError') { this.broken = true; if (this.on) this.fail(d.info); return; }
    if (d.event === 'onAutoplayBlocked') { if (this.on && !this.playing) this.quiet(); return; }
    if (d.event === 'onApiChange') return this.plain();
    const state = d.event === 'onStateChange' ? d.info : d.info?.playerState; if (state === undefined) return;
    this.state = state;
    if (this.on && state === 1 && !this.playing) this.cut(); else if (this.playing && state === 0) this.stop();
  }
  /** Until the film arrives the screen shows a leader, the clock hand that runs before a reel. */
  leader() {
    const p = this.hall.interior.picture, c = this.card = Object.assign(document.createElement('canvas'), { width: 1100, height: 500 });
    this.saved ??= p.map; this.strip = new THREE.CanvasTexture(c); this.strip.colorSpace = THREE.SRGBColorSpace; this.drawn = 0; this.draw(performance.now()); p.map = this.strip; p.needsUpdate = true;
  }
  draw(t) {
    if (t - this.drawn < 60) return; this.drawn = t;
    const c = this.card, g = c.getContext('2d'), { width: w, height: h } = c, x = w / 2, y = h * .43, turn = this.hall.calm ? 1 : (t - this.began) / 1600 % 1;
    g.fillStyle = '#d9cba6'; g.fillRect(0, 0, w, h);
    g.fillStyle = '#b8a77d'; g.beginPath(); g.moveTo(x, y); g.arc(x, y, w, -Math.PI / 2, -Math.PI / 2 + turn * Math.PI * 2); g.fill();
    g.strokeStyle = '#2b2417'; g.lineWidth = 3; g.beginPath(); g.moveTo(0, y); g.lineTo(w, y); g.moveTo(x, 0); g.lineTo(x, h); g.stroke();
    for (const r of [128, 150]) { g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.lineWidth = 6; g.stroke(); }
    g.fillStyle = '#d9cba6'; g.fillRect(x - 250, h - 96, 500, 74); g.fillStyle = '#2b2417'; g.font = '700 46px Anek, sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.fillText(t - this.began > 12000 ? 'YouTube is slow, still loading' : 'Trailer starting', x, h - 56, 480);
    this.strip.needsUpdate = true;
  }
  /** Cut the hole: the canvas writes nothing at all where the screen is, so the player behind it is seen. */
  cut() {
    const p = this.hall.interior.picture; this.playing = true; clearTimeout(this.wait); clearTimeout(this.nudge); this.layer.style.visibility = ''; this.plain();
    Object.assign(p, { map: null, opacity: 0, transparent: true, blending: THREE.NoBlending, needsUpdate: true }); this.hall.onReel?.('playing');
  }
  say(func, ...args) { this.film?.contentWindow?.postMessage(JSON.stringify({ event: 'command', func, args }), PLAYER); }
  hush(on) { this.sound = !on; this.say(on ? 'mute' : 'unMute'); if (!on) this.say('setVolume', 85); this.hall.onReel?.('playing'); }
  fail(why) { this.stop(true); this.drop(); this.hall.onReel?.('failed', why); }
  stop(quietly) {
    if (!this.on) return;
    clearTimeout(this.wait); clearTimeout(this.nudge); this.on = this.playing = false; this.say('pauseVideo'); if (this.layer) this.layer.style.visibility = 'hidden';
    Object.assign(this.hall.interior.picture, { map: this.saved, opacity: 1, transparent: false, blending: THREE.NormalBlending, needsUpdate: true }); this.saved = null; this.strip.dispose();
    if (!quietly) this.hall.onReel?.('stopped');
  }
  /** Take the player away altogether. */
  drop() { clearInterval(this.knock); removeEventListener('message', this.heard); this.layer?.remove(); this.layer = this.film = null; this.ready = false; }
  place(t) {
    if (this.on && !this.playing && !this.hall.calm) this.draw(t);
    if (!this.playing) return;
    const { camera: c, host } = this.hall, w = host.clientWidth, h = host.clientHeight; c.updateMatrixWorld();
    const f = c.projectionMatrix.elements[5] * h / 2, e = c.matrixWorldInverse.elements, v = [e[0], -e[1], e[2], e[3], e[4], -e[5], e[6], e[7], e[8], -e[9], e[10], e[11], e[12], -e[13], e[14], e[15]].map(n => Math.abs(n) < 1e-10 ? 0 : n);
    this.layer.style.transform = `translateX(${-this.hall.shift}px)`; this.layer.style.perspective = `${f}px`; this.rig.style.transform = `translateZ(${f}px) matrix3d(${v.join()}) translate(${w / 2}px,${h / 2}px)`;
  }
}
