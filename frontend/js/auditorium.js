/* The interactive cinema. Every seat is generated from the seat list Python sends,
   and its colour always reflects the status stored in SQLite. */
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

const FABRIC = { available: 0x12a15a, booked: 0xb3162e, selected: 0x8b3dff, locked: 0xe0a800, unavailable: 0x4a4a55 };
const LED = { available: 0x3dff9a, booked: 0xff3b55, selected: 0xc79bff, locked: 0xffd84a, unavailable: 0x55555f };
const flat = g => g.index ? g.toNonIndexed() : g;
const box = (w, h, d, x, y, z, r = .03, rx = 0) => { const g = flat(new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2.01, h / 2.01, d / 2.01))); if (rx) g.rotateX(rx); return g.translate(x, y, z); };

/* A seat faces the screen (-z). Two models: standard, and a reclined premium one. */
function seatParts(premium) {
  const w = premium ? .62 : .54, fabric = [], frame = [], led = [];
  if (premium) {
    fabric.push(box(w, .17, .6, 0, .45, -.02, .07), box(w, .72, .17, 0, .86, .33, .08, .3), box(w * .72, .2, .13, 0, 1.17, .4, .06, .3), box(w * .92, .09, .36, 0, .33, -.46, .045, -.42));
  } else {
    fabric.push(box(w, .15, .5, 0, .45, 0, .06), box(w, .62, .13, 0, .8, .26, .06, .16), box(w * .8, .14, .1, 0, 1.08, .31, .05, .16));
  }
  for (const s of [-1, 1]) {
    frame.push(box(.075, .07, .48, s * .355, .665, .02, .03), box(.055, .56, .4, s * .355, .36, .06, .02));
  }
  frame.push(box(w * .9, .3, .36, 0, .2, .06, .02), flat(new THREE.CylinderGeometry(.05, .042, .075, 14, 1, true)).translate(.355, .715, -.15), flat(new THREE.TorusGeometry(.05, .012, 6, 16)).rotateX(Math.PI / 2).translate(.355, .752, -.15));
  led.push(box(w * .7, .022, .022, 0, premium ? 1.05 : .98, premium ? .5 : .375, .008));
  const merge = list => mergeGeometries(list.map(g => { g.deleteAttribute('uv'); return g; }));
  return { fabric: merge(fabric), frame: merge(frame), led: merge(led) };
}

function canvasTexture(w, h, draw) {
  const c = Object.assign(document.createElement('canvas'), { width: w, height: h });
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  return t;
}
const carpet = () => { const t = canvasTexture(256, 256, (g, w, h) => { g.fillStyle = '#1b1330'; g.fillRect(0, 0, w, h); for (let i = 0; i < 9000; i++) { g.fillStyle = ['#251a42', '#120c22', '#3a1838', '#1e1a4a'][Math.random() * 4 | 0]; g.fillRect(Math.random() * w, Math.random() * h, 2, 2); } }); t.wrapS = t.wrapT = THREE.RepeatWrapping; return t; };

export class Auditorium {
  constructor(host, { room, seats, backdrop, calm, onPick, onHover, onMode }) {
    Object.assign(this, { host, room, seats, calm, onPick, onHover, onMode, mode: 'overview', keys: new Set(), pad: { x: 0, y: 0 }, slow: 0 });
    this.byId = new Map(seats.map(s => [s.id, s]));
    this.touch = matchMedia('(pointer: coarse)').matches;
    const renderer = this.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(devicePixelRatio, this.touch ? 1.5 : 1.75));
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap; renderer.shadowMap.autoUpdate = false;
    renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.15;
    host.append(renderer.domElement);
    renderer.domElement.setAttribute('aria-hidden', 'true');       // the 2D plan is the accessible view

    const scene = this.scene = new THREE.Scene();
    scene.background = new THREE.Color(0x05040b);
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), .04).texture; scene.environmentIntensity = .16; pmrem.dispose();
    this.camera = new THREE.PerspectiveCamera(50, 1, .05, 120);
    this.buildRoom(backdrop); this.buildSeats(); this.buildLights();

    this.orbit = new OrbitControls(this.camera, renderer.domElement);
    Object.assign(this.orbit, { enableDamping: true, dampingFactor: .08, minDistance: 3, maxDistance: room.depth * 1.35, maxPolarAngle: 1.46, enablePan: true, screenSpacePanning: false });
    this.composer = null;
    if (!this.touch) {
      this.composer = new EffectComposer(renderer);
      this.composer.addPass(new RenderPass(scene, this.camera));
      this.composer.addPass(new UnrealBloomPass(new THREE.Vector2(512, 512), .32, .5, .88));
      this.composer.addPass(new OutputPass());
    }
    this.bind(); this.resize(); this.overview(true);
    this.last = performance.now(); this.tick = this.tick.bind(this); this.frame = requestAnimationFrame(this.tick);
  }

  /* --- building ---------------------------------------------------------- */
  buildRoom(backdrop) {
    const { room: r, scene } = this, W = r.width, D = r.depth, top = r.screen_y + r.screen_height / 2 + 1.5, rug = carpet();
    this.top = top;
    const mat = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: .92, ...o });
    const add = (geometry, material, x = 0, y = 0, z = 0, shadow = true) => { const m = new THREE.Mesh(geometry, material); m.position.set(x, y, z); m.receiveShadow = shadow; scene.add(m); return m; };
    const floorMat = mat(0xffffff, { map: rug });
    rug.repeat.set(W / 2, 2);

    const front = r.first_row_z - r.row_pitch / 2;
    add(new THREE.BoxGeometry(W, .2, front), floorMat, 0, -.1, front / 2);
    const steps = [], leds = [], ledX = [...this.aisleBands()];
    for (let i = 0; i < r.rows; i++) {                               // raked seating platforms
      const last = i === r.rows - 1, depth = last ? D - (front + i * r.row_pitch) : r.row_pitch, h = i * r.row_rise + .2;
      add(new THREE.BoxGeometry(W, h, depth), floorMat, 0, h / 2 - .2, front + i * r.row_pitch + depth / 2);
      if (!i) continue;
      for (const [a, b] of ledX) {                                   // stairs: a half-step and a lit nosing per row
        const w = b - a - .1, x = (a + b) / 2, z = front + i * r.row_pitch, y = i * r.row_rise;
        steps.push(new THREE.BoxGeometry(w, r.row_rise / 2, .34).translate(x, y - r.row_rise * .75, z - .17));
        leds.push(new THREE.BoxGeometry(w, .025, .025).translate(x, y - .005, z + .01), new THREE.BoxGeometry(w, .02, .02).translate(x, y - r.row_rise / 2, z - .335));
      }
    }
    const stairs = add(mergeGeometries(steps), mat(0x2a2146)); stairs.castShadow = true;
    add(mergeGeometries(leds), new THREE.MeshBasicMaterial({ color: 0xffb45e, toneMapped: false }), 0, 0, 0, false);

    // Walls are one-sided planes: solid from inside, invisible from the overview camera outside.
    const wall = (w, h, x, y, z, ry, color = 0x15112a) => { const m = add(new THREE.PlaneGeometry(w, h), mat(color), x, y, z); m.rotation.y = ry; return m; };
    wall(W, top, 0, top / 2, 0, 0, 0x08070f); wall(D, top, -W / 2, top / 2, D / 2, Math.PI / 2); wall(D, top, W / 2, top / 2, D / 2, -Math.PI / 2); wall(W, top, 0, top / 2, D, Math.PI);
    const ceiling = add(new THREE.PlaneGeometry(W, D), mat(0x07060e), 0, top, D / 2); ceiling.rotation.x = Math.PI / 2;
    const stars = new Float32Array(420).map((_, i) => [(Math.random() - .5) * W, top - .03, Math.random() * D][i % 3]);
    this.stars = new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(stars, 3)), new THREE.PointsMaterial({ color: 0xcfd6ff, size: .035, toneMapped: false })); scene.add(this.stars);

    // Acoustic fins and wall lamps
    const fins = [], lamps = [], count = Math.floor((D - 3) / .55);
    for (const s of [-1, 1]) for (let i = 0; i < count; i++) {
      const z = 2.4 + i * .55;
      if (i % 6 === 3) lamps.push(new THREE.BoxGeometry(.05, .5, .12).translate(s * (W / 2 - .08), top * .52 + z * .05, z));
      else fins.push(new THREE.BoxGeometry(.1, top * .62, .3).translate(s * (W / 2 - .05), top * .55, z));
    }
    add(mergeGeometries(fins), mat(0x2b1f4d, { roughness: .8 }));
    add(mergeGeometries(lamps), new THREE.MeshBasicMaterial({ color: 0xffa763, toneMapped: false }), 0, 0, 0, false);

    // Screen, frame and curtains
    const sw = r.screen_width, sh = r.screen_height;
    add(new THREE.BoxGeometry(sw + .34, sh + .34, .08), mat(0x020204, { roughness: .6 }), 0, r.screen_y, .1);
    this.picture = new THREE.MeshBasicMaterial({ color: 0x8890b8, toneMapped: false });
    add(new THREE.PlaneGeometry(sw, sh), this.picture, 0, r.screen_y, .16, false);
    new THREE.TextureLoader().setCrossOrigin('anonymous').load(backdrop, t => {
      if (this.dead) return t.dispose();
      t.colorSpace = THREE.SRGBColorSpace; const a = t.image.width / t.image.height, k = r.screen_width / r.screen_height;
      a > k ? (t.repeat.x = k / a, t.offset.x = (1 - k / a) / 2) : (t.repeat.y = a / k, t.offset.y = (1 - a / k) / 2);
      this.picture.map = t; this.picture.color.set(0xf2f2f2); this.picture.needsUpdate = true;
    }, undefined, () => {});
    const gap = Math.max(.7, (W - sw) / 2 - .25);
    for (const s of [-1, 1]) {
      const g = new THREE.PlaneGeometry(gap, sh + 1, 40, 1), p = g.attributes.position;
      for (let i = 0; i < p.count; i++) p.setZ(i, Math.sin(p.getX(i) * 22) * .08);
      g.computeVertexNormals(); add(g, mat(0x7d0f26, { roughness: .75, side: THREE.DoubleSide }), s * (sw / 2 + .2 + gap / 2), r.screen_y - .2, .3);
    }
    add(new THREE.BoxGeometry(W * .94, .45, 1.1), mat(0x0c0a14, { roughness: .4 }), 0, .22, .6);

    // Emergency exits
    const sign = canvasTexture(256, 96, (g, w, h) => { g.fillStyle = '#04994a'; g.fillRect(0, 0, w, h); g.fillStyle = '#fff'; g.font = '800 62px Manrope, Arial'; g.textAlign = 'center'; g.fillText('EXIT', w / 2, 70); });
    for (const s of [-1, 1]) {
      const door = add(new THREE.PlaneGeometry(1.25, 2.15), mat(0x241b3d, { roughness: .5 }), s * (W / 2 - .02), 1.08, 1.750); door.rotation.y = -s * Math.PI / 2;
      const m = add(new THREE.PlaneGeometry(.8, .3), new THREE.MeshBasicMaterial({ map: sign, toneMapped: false }), s * (W / 2 - .1), 2.5, 1.750, false); m.rotation.y = -s * Math.PI / 2;
    }
    // Projector beam
    const beam = new THREE.Mesh(new THREE.ConeGeometry(1, 1, 4, 1, true).rotateY(Math.PI / 4).translate(0, -.5, 0), new THREE.MeshBasicMaterial({ color: 0x9fb4ff, transparent: true, opacity: .018, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
    const from = new THREE.Vector3(0, top - .5, D - .2), to = new THREE.Vector3(0, r.screen_y, .2);
    beam.position.copy(from); beam.scale.set(sw * .7, from.distanceTo(to), sh * .7); beam.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), to.clone().sub(from).normalize()); scene.add(beam); this.beam = beam;
  }

  aisleBands() {                                                    // x ranges people can walk in
    const { room: r } = this, half = r.width / 2, seating = r.seats_per_row * r.seat_pitch + r.aisles.length * r.aisle;
    const bands = [[-half + .15, -seating / 2 - .02], [seating / 2 + .02, half - .15]];
    r.aisles.forEach((after, i) => { const x = -seating / 2 + after * r.seat_pitch + i * r.aisle; bands.push([x + .02, x + r.aisle - .02]); });
    return bands;
  }

  buildSeats() {
    const { seats, scene } = this, m = new THREE.Matrix4();
    this.groups = [];
    const fabric = new THREE.MeshPhysicalMaterial({ roughness: .78, sheen: .6, sheenRoughness: .5 }), frame = new THREE.MeshStandardMaterial({ color: 0x14141c, roughness: .42, metalness: .35 }), glow = new THREE.MeshBasicMaterial({ toneMapped: false });
    for (const premium of [false, true]) {
      const list = seats.filter(s => (s.category === 'Premium') === premium);
      if (!list.length) continue;
      const parts = seatParts(premium), group = { list };
      for (const [key, material] of [['fabric', fabric], ['frame', frame], ['led', glow]]) {
        const mesh = group[key] = new THREE.InstancedMesh(parts[key], material, list.length);
        list.forEach((s, i) => mesh.setMatrixAt(i, m.makeTranslation(s.x, s.y, s.z)));
        mesh.castShadow = key !== 'led'; mesh.receiveShadow = key !== 'led'; mesh.computeBoundingSphere(); scene.add(mesh);
      }
      const hit = group.hit = new THREE.InstancedMesh(mergeGeometries([   // follows the seat: cushion plus backrest
        new THREE.BoxGeometry(.76, .72, .75).translate(0, .36, -.06), new THREE.BoxGeometry(.76, premium ? 1.28 : 1.16, .24).translate(0, premium ? .64 : .58, premium ? .38 : .27)]), new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }), list.length);
      list.forEach((s, i) => hit.setMatrixAt(i, m.makeTranslation(s.x, s.y, s.z))); hit.userData.list = list; hit.computeBoundingSphere(); scene.add(hit);
      this.groups.push(group);
    }
    // Seat numbers on the backs, drawn from one texture atlas
    const cols = 8, atlas = canvasTexture(512, 256, g => { g.fillStyle = '#fff'; g.font = '700 40px Manrope, Arial'; g.textAlign = 'center'; for (let n = 1; n <= 32; n++) g.fillText(n, ((n - 1) % cols) * 64 + 32, Math.floor((n - 1) / cols) * 64 + 47); });
    const plates = seats.map(s => {
      const premium = s.category === 'Premium', g = new THREE.PlaneGeometry(.26, .26), uv = g.attributes.uv, c = (s.number - 1) % cols, row = Math.floor((s.number - 1) / cols);
      for (let i = 0; i < 4; i++) uv.setXY(i, (c + uv.getX(i)) / cols, 1 - (row + 1 - uv.getY(i)) / 4);
      return g.rotateX(premium ? .3 : .16).translate(s.x, s.y + (premium ? .86 : .81), s.z + (premium ? .427 : .334));
    });
    scene.add(new THREE.Mesh(mergeGeometries(plates), new THREE.MeshBasicMaterial({ map: atlas, transparent: true, opacity: .85, depthWrite: false })));

    // Row letters at both ends, and floor symbols for accessible places
    const rows = new Map(seats.map(s => [s.row, s]));
    const ends = this.room.seats_per_row * this.room.seat_pitch / 2 + this.room.aisles.length * this.room.aisle / 2 + .3;
    for (const s of rows.values()) for (const side of [-1, 1]) {
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: canvasTexture(64, 64, g => { g.fillStyle = '#ddd6fe'; g.font = '800 46px Manrope, Arial'; g.textAlign = 'center'; g.fillText(s.label[0], 32, 48); }), depthWrite: false }));
      sprite.position.set(side * ends, s.y + .75, s.z); sprite.scale.setScalar(.42); scene.add(sprite);
    }
    const access = seats.filter(s => s.category === 'Accessible');
    if (access.length) {
      const symbol = canvasTexture(128, 128, g => { g.fillStyle = '#1d4ed8'; g.beginPath(); g.roundRect(4, 4, 120, 120, 20); g.fill(); g.strokeStyle = g.fillStyle = '#fff'; g.lineWidth = 9; g.lineCap = 'round'; g.beginPath(); g.arc(56, 26, 8, 0, 7); g.fill(); g.beginPath(); g.moveTo(56, 40); g.lineTo(58, 70); g.lineTo(84, 70); g.lineTo(94, 98); g.stroke(); g.beginPath(); g.arc(58, 82, 26, 2.300 - Math.PI * .15, Math.PI * 1.3, true); g.stroke(); });
      scene.add(new THREE.Mesh(mergeGeometries(access.map(s => new THREE.PlaneGeometry(.55, .55).rotateX(-Math.PI / 2).translate(s.x, s.y + .012, s.z - .72))), new THREE.MeshStandardMaterial({ map: symbol, transparent: true, emissive: 0x1d4ed8, emissiveIntensity: .25 })));
    }
    // Marker that floats over the hovered seat
    this.marker = new THREE.Mesh(new THREE.TorusGeometry(.34, .014, 8, 40).rotateX(Math.PI / 2), new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false })); this.marker.visible = false; scene.add(this.marker);
    this.paint();
  }

  buildLights() {
    const { scene, room: r } = this;
    scene.add(new THREE.HemisphereLight(0xa9a4ff, 0x2a1530, .85));
    const shine = new THREE.SpotLight(0x9db2ff, 260, 0, .95, .8, 1.7);   // light bouncing off the screen
    shine.position.set(0, r.screen_y, .8); shine.target.position.set(0, 0, r.depth * .7); scene.add(shine, shine.target);
    const key = new THREE.SpotLight(0xffe0c0, 420, 0, .85, .7, 1.8);
    key.position.set(r.width * .22, this.top + 4, r.depth * .85); key.target.position.set(0, 0, r.depth * .5); key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -.0006; key.shadow.normalBias = .02; key.shadow.camera.near = 1; key.shadow.camera.far = 45; scene.add(key, key.target);
    for (const s of [-1, 1]) for (const z of [.4, .8]) { const p = new THREE.PointLight(0xff8a45, 14, 9, 1.8); p.position.set(s * (r.width / 2 - .5), this.top * .55, r.depth * z); scene.add(p); }
    this.renderer.shadowMap.needsUpdate = true;
  }

  /* --- status ------------------------------------------------------------ */
  paint() {
    const c = new THREE.Color();
    for (const g of this.groups) {
      g.list.forEach((s, i) => { g.fabric.setColorAt(i, c.setHex(FABRIC[s.status])); g.led.setColorAt(i, c.setHex(LED[s.status])); });
      g.fabric.instanceColor.needsUpdate = g.led.instanceColor.needsUpdate = true;
    }
  }
  setStatuses(seats) { for (const s of seats) { const mine = this.byId.get(s.id); if (mine) mine.status = s.status; } this.paint(); }

  /* --- cameras ----------------------------------------------------------- */
  fly(position, target, seconds, done, fov = 50) {
    const cam = this.camera, look = this.look ||= new THREE.Vector3();
    this.flight?.kill(); this.orbit.enabled = false;
    const end = () => { cam.position.copy(position); look.copy(target); cam.lookAt(look); cam.fov = fov; cam.updateProjectionMatrix(); this.flight = null; done?.(); };
    if (this.calm || !seconds) return end();
    const a = cam.position.clone(), b = look.clone(), f = cam.fov, t = { k: 0 };
    this.flight = gsap.to(t, { k: 1, duration: seconds, ease: 'power2.inOut', onUpdate: () => { cam.position.lerpVectors(a, position, t.k); look.lerpVectors(b, target, t.k); cam.lookAt(look); cam.fov = f + (fov - f) * t.k; cam.updateProjectionMatrix(); }, onComplete: end });
  }
  setMode(mode, seat = null) {
    this.mode = mode; this.beam.visible = mode === 'overview'; this.stars.visible = mode !== 'overview';   // one reads well outside, one inside
    this.onMode?.(mode, seat); }
  overview(first = false) {
    const r = this.room, narrow = this.host.clientWidth < this.host.clientHeight, target = new THREE.Vector3(0, 1.1, r.depth * (narrow ? .52 : .5));
    const spot = new THREE.Vector3(0, r.depth * (narrow ? 1.02 : .6), r.depth * (narrow ? 1.42 : 1.2));
    if (first) { this.camera.position.set(0, 3, r.first_row_z * .6); (this.look ||= new THREE.Vector3()).set(0, r.screen_y, 0); }
    this.setMode('overview');
    this.fly(spot, target, first ? 2.6 : 1.5, () => { this.orbit.target.copy(target); this.orbit.enabled = true; this.orbit.update(); });
  }
  sit(id) {
    const s = this.byId.get(id), r = this.room;
    if (!s) return;
    this.setMode('seat', s); this.marker.visible = false;
    this.fly(new THREE.Vector3(s.x, s.y + r.eye_height, s.z - .02), new THREE.Vector3(0, r.screen_y, .16), 1.8, () => this.syncAngles(), 62);
  }
  walk() {
    const r = this.room, band = this.aisleBands().at(-1), x = (band[0] + band[1]) / 2;
    this.setMode('walk'); this.marker.visible = false;
    this.fly(new THREE.Vector3(x, 1.6 + this.ground(r.first_row_z + 2), r.first_row_z + 2), new THREE.Vector3(0, r.screen_y, 0), 1.6, () => this.syncAngles(), 65);
  }
  syncAngles() { const e = new THREE.Euler().setFromQuaternion(this.camera.quaternion, 'YXZ'); this.yaw = e.y; this.pitch = e.x; this.home = { yaw: e.y, pitch: e.x }; }
  ground(z) {
    const r = this.room, front = r.first_row_z - r.row_pitch / 2;
    return Math.min(r.rows - 1, Math.max(0, (z - front) / r.row_pitch - .5)) * r.row_rise;
  }
  step(dt) {
    const k = this.keys, f = (k.has('w') || k.has('arrowup')) - (k.has('s') || k.has('arrowdown')) + this.pad.y, s = (k.has('d') || k.has('arrowright')) - (k.has('a') || k.has('arrowleft')) + this.pad.x;
    const p = this.camera.position, r = this.room;
    if (f || s) {
      const v = 2.6 * dt / Math.max(1, Math.hypot(f, s)), x = p.x + (-Math.sin(this.yaw) * f + Math.cos(this.yaw) * s) * v, z = p.z + (-Math.cos(this.yaw) * f - Math.sin(this.yaw) * s) * v;
      if (this.open(x, p.z)) p.x = x;
      if (this.open(p.x, z)) p.z = z;
    }
    p.y += (this.ground(p.z) + 1.62 - p.y) * Math.min(1, dt * 8);
    void r;
  }
  open(x, z) {                                                       // aisles, the front floor and the back landing
    const r = this.room, half = r.width / 2 - .35, last = r.first_row_z + (r.rows - 1) * r.row_pitch;
    if (Math.abs(x) > half || z < 1.5 || z > r.depth - .4) return false;
    if (z < r.first_row_z - .9 || z > last + .8) return true;
    return this.aisleBands().some(([a, b]) => x > a + .12 && x < b - .12);
  }

  /* --- input ------------------------------------------------------------- */
  bind() {
    const el = this.renderer.domElement, ray = new THREE.Raycaster(), at = new THREE.Vector2();
    let down = null, moved = false;
    const find = e => {
      const b = el.getBoundingClientRect(); at.set((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2);
      ray.setFromCamera(at, this.camera);
      const hit = ray.intersectObjects(this.groups.map(g => g.hit))[0];
      return hit ? hit.object.userData.list[hit.instanceId] : null;
    };
    this.find = find;
    const on = (target, type, fn, o) => { target.addEventListener(type, fn, o); (this.off ||= []).push(() => target.removeEventListener(type, fn, o)); };
    on(el, 'pointerdown', e => { down = { x: e.clientX, y: e.clientY }; moved = false; if (this.mode !== 'overview') el.setPointerCapture(e.pointerId); });
    on(el, 'pointermove', e => {
      if (down && Math.hypot(e.clientX - down.x, e.clientY - down.y) > 7) moved = true;
      if (down && moved && this.mode !== 'overview' && !this.flight) {
        this.yaw += e.movementX * .0034; this.pitch = Math.max(-1, Math.min(1, this.pitch + e.movementY * .0034));
        if (this.mode === 'seat') this.yaw = Math.max(this.home.yaw - 1.5, Math.min(this.home.yaw + 1.5, this.yaw));
      }
      if (e.pointerType !== 'touch' && !down) {
        const s = this.mode === 'seat' ? null : find(e);
        this.marker.visible = !!s; if (s) this.marker.position.set(s.x, s.y + 1.32, s.z + .1);
        el.style.cursor = s ? 'pointer' : 'grab'; this.onHover?.(s, e.clientX, e.clientY);
      }
    });
    on(window, 'pointerup', () => { setTimeout(() => { down = null; }); });
    on(el, 'pointerleave', () => { this.marker.visible = false; this.onHover?.(null); });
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
    this.renderer.setSize(w, h); this.composer?.setSize(w, h); this.camera.aspect = w / h; this.camera.updateProjectionMatrix();
  }
  tick(t) {
    this.frame = requestAnimationFrame(this.tick);
    if (document.hidden || !this.host.clientWidth) { this.last = t; return; }
    const gap = t - this.last, dt = Math.min(.05, gap / 1000); this.last = t;
    if (gap > 45) this.slow++; else this.slow = Math.max(0, this.slow - 1);
    if (this.slow > 40) {                                            // weak GPU: drop effects, then resolution
      if (this.composer) this.composer = null; else this.renderer.setPixelRatio(Math.max(.75, this.renderer.getPixelRatio() * .75)); this.slow = 0;
    }
    if (!this.flight) {
      if (this.mode === 'overview') this.orbit.update();
      else { if (this.mode === 'walk') this.step(dt); this.camera.quaternion.setFromEuler(new THREE.Euler(this.pitch, this.yaw, 0, 'YXZ')); }
    }
    if (this.marker.visible) this.marker.rotation.y = t / 600;
    this.composer ? this.composer.render() : this.renderer.render(this.scene, this.camera);
  }
  dispose() {
    this.dead = true; cancelAnimationFrame(this.frame); this.flight?.kill(); this.watch.disconnect(); this.off.forEach(f => f()); this.orbit.dispose();
    this.scene.traverse(o => { o.geometry?.dispose(); [].concat(o.material || []).forEach(m => { m.map?.dispose(); m.dispose(); }); });
    this.scene.environment?.dispose(); this.renderer.dispose(); this.renderer.domElement.remove();
  }
}
