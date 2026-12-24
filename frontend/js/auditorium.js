/* The interactive cinema: cameras, lighting and input. Every seat comes from the list Python sends,
   and its colour always reflects the status stored in SQLite. See hall/ for what things are made of. */
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { light, makeMaterials, painted } from './hall/materials.js';
import { Reel } from './hall/reel.js';
import { loadModel, Room } from './hall/room.js';
import { Seats } from './hall/seats.js';

const breathe = () => new Promise(done => setTimeout(done));        // keeps the page responsive while the hall is built

export class Auditorium {
  constructor(host, { room, seats, backdrop, crop, trailer, calm, onPick, onHover, onMode, onLights, onReel }) {
    Object.assign(this, { host, room, seats, calm, trailer, onPick, onHover, onMode, onLights, onReel, mode: 'overview', keys: new Set(), pad: { x: 0, y: 0 }, slow: 0, house: 1, up: true, curtain: 0, off: [] });
    this.byId = new Map(seats.map(s => [s.id, s]));
    this.depth = room.depth + 3; this.top = Math.max(room.screen_y + room.screen_height / 2 + 1.7, this.depth * .36);   // as in tools/hall/hall.py
    this.touch = matchMedia('(pointer: coarse)').matches;
    const renderer = this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5)); renderer.setClearColor(0x020403, 1);
    renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.35;
    renderer.domElement.setAttribute('aria-hidden', 'true');       // the 2D plan is the accessible view
    host.append(renderer.domElement);
    this.scene = new THREE.Scene(); this.camera = new THREE.PerspectiveCamera(50, 1, .05, 90); this.look = new THREE.Vector3();
    this.ready = this.build(backdrop, crop);
  }

  async build(backdrop, crop) {
    const { room: r, scene, renderer } = this;
    light.screen.value.set(r.screen_width / 2, r.screen_height / 2, r.screen_y, .16);
    light.picture.value = this.still = painted(256, 116, (g, w, h) => { const c = g.createLinearGradient(0, 0, w, h); c.addColorStop(0, '#16493f'); c.addColorStop(1, '#08110f'); g.fillStyle = c; g.fillRect(0, 0, w, h); });
    light.crop.value.set(1, 1, 0, 0);
    this.mats = makeMaterials(); this.interior = new Room(this, this.mats);
    const [{ scene: model }] = await Promise.all([loadModel('models/seats.glb'), this.interior.build(), document.fonts.load('700 40px Anek')]); if (this.dead) return;
    this.chairs = new Seats(this, this.mats, model); await breathe(); if (this.dead) return;
    this.setHouse(1); this.show(backdrop, crop); this.reflections();

    this.orbit = new OrbitControls(this.camera, renderer.domElement);
    Object.assign(this.orbit, { enabled: false, enableDamping: true, dampingFactor: .08, minDistance: 3, maxDistance: this.depth, maxPolarAngle: 1.5, screenSpacePanning: false });
    this.camera.position.set(0, 2.2, r.first_row_z * .95); this.look.set(0, r.screen_y, 0); this.camera.lookAt(this.look); this.resize();
    await renderer.compileAsync(scene, this.camera); if (this.dead) return;
    this.reel = new Reel(this); this.bind();
    this.last = performance.now(); this.tick = this.tick.bind(this); this.frame = requestAnimationFrame(this.tick);
    if (this.calm) this.curtain = 1; else gsap.to(this, { curtain: 1, duration: 2.4, delay: .6, ease: 'power1.inOut' });
    this.overview(true);
    if (!navigator.connection?.saveData) setTimeout(() => { if (!this.dead) this.reel.load(this.trailer); }, 1200);   // so that "Trailer" starts at once
  }
  /** Puts the film's still on the screen, without its black bars. */
  show(url, { top = 0, bottom = 0, x = .5 } = {}) {
    if (!url) return this.dress(this.still);
    new THREE.TextureLoader().setCrossOrigin('anonymous').load(url, t => {
      if (this.dead) return t.dispose();
      t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; this.still = t;
      const tall = 1 - top - bottom, a = t.image.width / t.image.height / tall, k = this.room.screen_width / this.room.screen_height, w = Math.min(1, k / a), h = tall * Math.min(1, a / k);
      light.crop.value.set(w, h, Math.max(0, Math.min(1 - w, x - w / 2)), bottom + (tall - h) * .55); this.dress(t);
    }, undefined, () => this.dress(this.still));
  }
  dress(t) { const c = light.crop.value, p = this.interior.picture; t.repeat.set(c.x, c.y); t.offset.set(c.z, c.w); light.picture.value = t; p.map = t; p.needsUpdate = true; this.lit = true; }

  /** What steel and leather mirror: a picture of the room itself, taken from the middle of the hall. */
  reflections() {
    const pmrem = new THREE.PMREMGenerator(this.renderer), r = this.room;
    this.scene.environment = pmrem.fromScene(this.scene, .02, .1, 60, { size: 128, position: new THREE.Vector3(0, 4 * r.row_rise + 2.4, r.first_row_z + 4 * r.row_pitch) }).texture; pmrem.dispose();
  }
  setHouse(v) {
    this.house = v; this.interior.setHouse(v);
    this.scene.environmentIntensity = .04 + .96 * v;
  }
  /** House lights: true is up, false is showtime. */
  dim(up, seconds = 1.6) {
    this.up = up; this.onLights?.(up); this.fade?.kill();
    const end = () => this.setHouse(up ? 1 : 0);
    if (this.calm) return end();
    const t = { v: this.house }; this.fade = gsap.to(t, { v: up ? 1 : 0, duration: seconds, ease: 'sine.inOut', onUpdate: () => this.setHouse(t.v), onComplete: end });
  }
  play() { this.reel.play(this.trailer); }
  stop() { this.reel.stop(); }

  aisleBands() {                                                    // x ranges people can walk in
    const { room: r } = this, half = r.width / 2, seating = r.seats_per_row * r.seat_pitch + r.aisles.length * r.aisle;
    const bands = [[-half + .15, -seating / 2 - .02], [seating / 2 + .02, half - .15]];
    r.aisles.forEach((after, i) => { const x = -seating / 2 + after * r.seat_pitch + i * r.aisle; bands.push([x + .02, x + r.aisle - .02]); });
    return bands;
  }
  setStatuses(seats) { for (const s of seats) { const mine = this.byId.get(s.id); if (mine) mine.status = s.status; } this.chairs?.update(seats, this.calm); }

  /* --- cameras ----------------------------------------------------------- */
  fly(position, target, seconds, done, fov = 50) {
    const cam = this.camera, look = this.look;
    this.flight?.kill(); this.orbit.enabled = false;
    const end = () => { cam.position.copy(position); look.copy(target); cam.lookAt(look); cam.fov = fov; cam.updateProjectionMatrix(); this.flight = null; done?.(); };
    if (this.calm || !seconds) return end();
    const a = cam.position.clone(), b = look.clone(), f = cam.fov, t = { k: 0 };
    this.flight = gsap.to(t, { k: 1, duration: seconds, ease: 'power2.inOut', onUpdate: () => { cam.position.lerpVectors(a, position, t.k); look.lerpVectors(b, target, t.k); cam.lookAt(look); cam.fov = f + (fov - f) * t.k; cam.updateProjectionMatrix(); }, onComplete: end });
  }
  setMode(mode, seat = null) { this.mode = mode; this.chairs.hover(null); this.onMode?.(mode, seat); }
  overview(first = false) {
    const r = this.room, narrow = this.host.clientWidth < this.host.clientHeight;
    const spot = new THREE.Vector3(0, this.top - .95, this.depth - (narrow ? .5 : 1.7)), target = new THREE.Vector3(0, r.rows * r.row_rise * .5, r.depth * .36);   // from the projection booth
    this.setMode('overview'); if (!first) this.dim(true);
    this.fly(spot, target, first ? 4.2 : 1.5, () => { this.orbit.target.copy(target); this.orbit.enabled = true; this.orbit.update(); }, narrow ? 78 : 56);
  }
  sit(id) {
    const s = this.byId.get(id), r = this.room;
    if (!s) return;
    this.setMode('seat', s); this.dim(false, 2.6);
    this.fly(new THREE.Vector3(s.x, s.y + r.eye_height, s.z - .02), new THREE.Vector3(0, r.screen_y, .16), 2.2, () => this.syncAngles(), 54);
  }
  walk() {
    const r = this.room, band = this.aisleBands().at(-1), x = (band[0] + band[1]) / 2, z = r.first_row_z + (r.rows - 1.2) * r.row_pitch;
    this.setMode('walk'); this.dim(true);
    this.fly(new THREE.Vector3(x, 1.62 + this.ground(z), z), new THREE.Vector3(0, r.screen_y * .8, 0), 1.8, () => this.syncAngles(), 65);
  }
  syncAngles() { const e = new THREE.Euler().setFromQuaternion(this.camera.quaternion, 'YXZ'); this.yaw = e.y; this.pitch = e.x; this.home = { yaw: e.y, pitch: e.x }; }
  ground(z) {
    const r = this.room, front = r.first_row_z - r.row_pitch / 2;
    return Math.min(r.rows - 1, Math.max(0, (z - front) / r.row_pitch - .5)) * r.row_rise;
  }
  step(dt) {
    const k = this.keys, f = (k.has('w') || k.has('arrowup')) - (k.has('s') || k.has('arrowdown')) + this.pad.y, s = (k.has('d') || k.has('arrowright')) - (k.has('a') || k.has('arrowleft')) + this.pad.x;
    const p = this.camera.position, goal = new THREE.Vector2(), speed = this.speed ||= new THREE.Vector2();
    if (f || s) goal.set(-Math.sin(this.yaw) * f + Math.cos(this.yaw) * s, -Math.cos(this.yaw) * f - Math.sin(this.yaw) * s).normalize().multiplyScalar(2.3);
    speed.lerp(goal, Math.min(1, dt * 9)); const x = p.x + speed.x * dt, z = p.z + speed.y * dt;
    if (this.open(x, p.z)) p.x = x; else speed.x = 0;
    if (this.open(p.x, z)) p.z = z; else speed.y = 0;
    this.stride = (this.stride || 0) + speed.length() * dt;          // a slight bob, so it feels like walking
    p.y += (this.ground(p.z) + 1.62 + (this.calm ? 0 : Math.sin(this.stride * 8) * .014) - p.y) * Math.min(1, dt * 8);
  }
  open(x, z) {                                                       // aisles, the front floor and the back landing
    const r = this.room, half = r.width / 2 - .45, last = r.first_row_z + (r.rows - 1) * r.row_pitch;
    if (Math.abs(x) > half || z < 2 || z > this.depth - .4) return false;
    if (z < r.first_row_z - .9 || z > last + .9) return true;
    return this.aisleBands().some(([a, b]) => x > a + .12 && x < b - .12);
  }

  /* --- input ------------------------------------------------------------- */
  bind() {
    const el = this.renderer.domElement, ray = new THREE.Raycaster(), at = new THREE.Vector2();
    let down = null, moved = false;
    const find = e => {
      const b = el.getBoundingClientRect(); at.set((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2);
      ray.setFromCamera(at, this.camera);
      const hit = ray.intersectObjects(this.chairs.groups.map(g => g.hit))[0];
      return hit ? hit.object.userData.list[hit.instanceId] : null;
    };
    this.find = find;
    const on = (target, type, fn, o) => { target.addEventListener(type, fn, o); this.off.push(() => target.removeEventListener(type, fn, o)); };
    on(el, 'pointerdown', e => { down = { x: e.clientX, y: e.clientY }; moved = false; if (this.mode !== 'overview') el.setPointerCapture(e.pointerId); });
    on(el, 'pointermove', e => {
      if (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 7) moved = true;
      if (down && moved && this.mode !== 'overview' && !this.flight) {
        this.yaw += e.movementX * .0034; this.pitch = Math.max(-1, Math.min(1, this.pitch + e.movementY * .0034));
        if (this.mode === 'seat') this.yaw = Math.max(this.home.yaw - 2, Math.min(this.home.yaw + 2, this.yaw));
      }
      if (e.pointerType !== 'touch' && !down) {
        const s = this.mode === 'seat' ? null : find(e);
        this.chairs.hover(s?.id ?? null); el.style.cursor = s ? 'pointer' : 'grab'; this.onHover?.(s, e.clientX, e.clientY);
      }
    });
    on(window, 'pointerup', () => { setTimeout(() => { down = null; }); });
    on(el, 'pointerleave', () => { this.chairs.hover(null); this.onHover?.(null); });
    on(el, 'click', e => { if (moved || this.flight && this.mode !== 'overview') return; const s = this.mode === 'seat' ? null : find(e); if (s) { this.onPick?.(s); if (e.pointerType !== 'touch') this.onHover?.(s, e.clientX, e.clientY); } });
    on(window, 'keydown', e => { if (this.mode === 'walk' && !/INPUT|SELECT/.test(e.target.tagName)) { const k = e.key.toLowerCase(); if (/^(w|a|s|d|arrow(up|down|left|right))$/.test(k)) { this.keys.add(k); e.preventDefault(); } } });
    on(window, 'keyup', e => this.keys.delete(e.key.toLowerCase()));
    on(window, 'blur', () => this.keys.clear());
    this.watch = new ResizeObserver(() => this.resize()); this.watch.observe(this.host);
  }
  /** Where a seat appears on the page, in pixels (used by the browser tests). */
  screenPoint(id) {
    const s = this.byId.get(id), b = this.renderer.domElement.getBoundingClientRect(), v = new THREE.Vector3(s.x, s.y + 1, s.z + .3).project(this.camera);
    return { x: b.left + (v.x + 1) / 2 * b.width, y: b.top + (1 - v.y) / 2 * b.height, settled: !this.flight };
  }
  resize() {
    const w = this.host.clientWidth, h = this.host.clientHeight; if (!w || !h) return;
    this.renderer.setSize(w, h); this.camera.aspect = w / h;
    this.shift = w > 900 ? 120 : 0;                                  // centre the hall in the space left of the booking panel
    if (this.shift) this.camera.setViewOffset(w, h, this.shift, 0, w, h); else this.camera.clearViewOffset(); this.camera.updateProjectionMatrix();
  }
  tick(t) {
    this.frame = requestAnimationFrame(this.tick);
    if (document.hidden || !this.host.clientWidth) { this.last = t; return; }
    const gap = t - this.last, dt = Math.min(.05, gap / 1000); this.last = t;
    if (!this.flight) this.slow = Math.max(0, this.slow + (gap > 30 ? 1 : -1));
    if (this.slow > 45) {                                            // weak GPU: lower the resolution a step at a time
      const ratio = this.renderer.getPixelRatio(); this.slow = 0;
      if (ratio > .75) { this.renderer.setPixelRatio(Math.max(.75, ratio * .85)); this.resize(); }
    }
    if (!this.flight) {
      if (this.mode === 'overview') { this.orbit.update(); this.indoors(); }
      else { if (this.mode === 'walk') this.step(dt); this.camera.quaternion.setFromEuler(new THREE.Euler(this.pitch, this.yaw, 0, 'YXZ')); }
    }
    this.chairs.animate(dt); this.interior.tick(t);
    const film = this.lit ? 1 : .25, flicker = this.reel.playing && !this.calm ? .82 + .2 * Math.sin(t * .0031) * Math.sin(t * .0083) + .1 * Math.sin(t * .021) : 1;
    light.glow.value = (3 - 1.6 * this.house) * this.curtain * film * flicker; this.interior.picture.color.setScalar(this.reel.playing ? 0 : (1.25 - .3 * this.house) * film * this.curtain);
    this.reel.place(t);
    this.renderer.render(this.scene, this.camera);
  }
  indoors() {                                                       // the camera stays inside the building
    const p = this.camera.position, w = this.room.width / 2 - .5; p.set(Math.max(-w, Math.min(w, p.x)), Math.min(this.top - .75, Math.max(this.ground(p.z) + 1.3, p.y)), Math.max(1.8, Math.min(this.depth - .4, p.z)));
  }
  dispose() {
    this.dead = true; cancelAnimationFrame(this.frame); this.flight?.kill(); this.fade?.kill(); gsap.killTweensOf(this); this.reel?.stop(true); this.reel?.drop(); this.watch?.disconnect(); this.off.forEach(f => f()); this.orbit?.dispose();
    this.scene.traverse(o => { o.geometry?.dispose(); o.dispose?.(); [].concat(o.material || []).forEach(m => { m.map?.dispose(); m.dispose(); }); });
    this.scene.environment?.dispose(); this.renderer.dispose(); this.renderer.domElement.remove();
  }
}
