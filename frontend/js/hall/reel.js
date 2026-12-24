/* Plays the official trailer on the cinema screen. The YouTube player sits behind the canvas, moved in step
   with the camera, and shows through a hole cut where the screen is. (Same maths as three's CSS3DRenderer.) */
import * as THREE from 'three';

const PLAYER = 'https://www.youtube-nocookie.com', WIDE = 1280, TALL = 720;

export class Reel {
  constructor(hall) { this.hall = hall; this.playing = false; this.heard = this.heard.bind(this); }

  play(key) {
    if (!key || this.layer) return;
    const { hall } = this, layer = this.layer = Object.assign(document.createElement('div'), { className: 'reel-film' }), rig = this.rig = document.createElement('div');
    const film = this.film = Object.assign(document.createElement('iframe'), {
      width: WIDE, height: TALL, title: 'Official trailer', allow: 'autoplay; encrypted-media', referrerPolicy: 'strict-origin-when-cross-origin', tabIndex: -1,
      src: `${PLAYER}/embed/${encodeURIComponent(key)}?autoplay=1&mute=1&controls=0&disablekb=1&playsinline=1&rel=0&iv_load_policy=3&enablejsapi=1&origin=${encodeURIComponent(location.origin)}`,
    });
    Object.assign(rig.style, { position: 'absolute', inset: 0, transformStyle: 'preserve-3d' }); film.style.position = 'absolute';
    film.addEventListener('load', () => { clearInterval(this.knock); this.knock = setInterval(() => film.contentWindow?.postMessage(JSON.stringify({ event: 'listening', id: 1, channel: 'widget' }), '*'), 300); });   // until the player answers
    rig.append(film); layer.append(rig); hall.host.prepend(layer); addEventListener('message', this.heard);
    const { room: r } = hall, k = r.screen_width / WIDE, m = new THREE.Matrix4().makeScale(k, k, k).setPosition(0, r.screen_y, .16).elements;
    film.style.transform = `translate(-50%,-50%) matrix3d(${[m[0], m[1], m[2], m[3], -m[4], -m[5], -m[6], -m[7], ...m.slice(8)].join()})`;
    this.sound = false; this.wait = setTimeout(() => { if (!this.playing) this.fail('slow'); }, 25000); hall.onReel?.('loading');
  }
  heard(e) {                                                        // the player reports when the picture is really moving
    if (e.origin !== PLAYER || e.source !== this.film?.contentWindow) return;
    let d; try { d = JSON.parse(e.data); } catch { return; }
    clearInterval(this.knock);
    const state = d.event === 'onStateChange' ? d.info : d.info?.playerState;
    if (d.event === 'onError') this.fail(d.info); else if (state === 1 && !this.playing) this.cut(); else if (state === 0) { this.say('seekTo', 0, true); this.say('playVideo'); }
  }
  cut() {
    const p = this.hall.interior.picture; this.playing = true; clearTimeout(this.wait);
    this.saved = p.map; p.map = null; p.opacity = 0; p.blending = THREE.NoBlending; p.needsUpdate = true; this.hall.onReel?.('playing');
  }
  say(func, ...args) { this.film?.contentWindow?.postMessage(JSON.stringify({ event: 'command', func, args }), PLAYER); }
  hush(on) { this.sound = !on; this.say(on ? 'mute' : 'unMute'); if (!on) this.say('setVolume', 80); this.hall.onReel?.('playing'); }
  fail(why) { this.stop(true); this.hall.onReel?.('failed', why); }
  stop(quiet) {
    if (!this.layer) return;
    clearTimeout(this.wait); clearInterval(this.knock); removeEventListener('message', this.heard); this.layer.remove(); this.layer = this.film = null;
    if (this.playing) { const p = this.hall.interior.picture; this.playing = false; p.map = this.saved; p.opacity = 1; p.blending = THREE.NormalBlending; p.needsUpdate = true; }
    if (!quiet) this.hall.onReel?.('stopped');
  }
  place() {
    if (!this.layer) return;
    const { camera: c, host } = this.hall, w = host.clientWidth, h = host.clientHeight; c.updateMatrixWorld();
    const f = c.projectionMatrix.elements[5] * h / 2, e = c.matrixWorldInverse.elements, v = [e[0], -e[1], e[2], e[3], e[4], -e[5], e[6], e[7], e[8], -e[9], e[10], e[11], e[12], -e[13], e[14], e[15]].map(n => Math.abs(n) < 1e-10 ? 0 : n);
    this.layer.style.transform = `translateX(${-this.hall.shift}px)`; this.layer.style.perspective = `${f}px`; this.rig.style.transform = `translateZ(${f}px) matrix3d(${v.join()}) translate(${w / 2}px,${h / 2}px)`;
  }
}
