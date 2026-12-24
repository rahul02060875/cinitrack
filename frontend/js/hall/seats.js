/* The seats. Each one is a row from the database: the dye of its cloth, and whether its cushion is up or down, is its real status. */
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { painted } from './materials.js';

/* Real dyes: bottle green, oxblood, aubergine, ochre, ash. The photographs are mid-grey, so the dye is scaled up to match. */
export const DYE = { available: 0x1a5f48, booked: 0x781a28, selected: 0x5b2fb0, locked: 0xb07c10, unavailable: 0x54585a };
const LAMP = { available: 0x6dffb8, booked: 0xff5468, selected: 0xd3b2ff, locked: 0xffd661, unavailable: 0x8a9290 };
const HINGE = { std: [.43, .20], rec: [.40, -.36] }, FOLD = 1.2, OPEN = -.30, SHUT = -1.5;
const folded = status => status === 'available' || status === 'unavailable';

export class Seats {
  constructor(hall, mats, model) {
    Object.assign(this, { hall, seats: hall.seats, scene: hall.scene, room: hall.room, mats, groups: [], moving: new Set(), state: new Map(), m: new THREE.Matrix4(), c: new THREE.Color() });
    const pieces = name => { const o = model.getObjectByName(name); return o.isMesh ? [o] : o.children.filter(c => c.isMesh); };
    for (const kind of ['std', 'rec']) {
      const premium = kind === 'rec', list = this.seats.filter(s => (s.category === 'Premium') === premium); if (!list.length) continue;
      const group = { list, premium, hinge: HINGE[kind], still: [], moves: [], dyed: [], where: new Float32Array(list.length * 3) };
      list.forEach((s, i) => { group.where.set([folded(s.status) ? 0 : 1, ...this.brightness(s)], i * 3); });
      for (const [names, bucket] of [[premium ? ['rec_back', 'rec_base'] : ['std_back', 'std_base'], group.still], [premium ? ['rec_rest', 'rec_pan'] : ['std_cushion', 'std_pan'], group.moves]])
        for (const o of names.flatMap(pieces)) { const mesh = this.many(o, list, group.where); bucket.push(mesh); if (/cloth|hide/.test(o.material.name)) group.dyed.push(mesh); }
      const hit = group.hit = new THREE.InstancedMesh(mergeGeometries([ // follows the seat: cushion plus backrest
        new THREE.BoxGeometry(.76, .72, .75).translate(0, .36, -.06), new THREE.BoxGeometry(.76, premium ? 1.28 : 1.2, .26).translate(0, premium ? .64 : .6, premium ? .42 : .3)]), new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false }), list.length);
      list.forEach((s, i) => { hit.setMatrixAt(i, this.m.makeTranslation(s.x, s.y, s.z)); this.state.set(s.id, { s, status: s.status, group, i, open: folded(s.status) ? 0 : 1, dye: this.dye(s.status, new THREE.Color()), lamp: new THREE.Color(LAMP[s.status]) }); });
      hit.userData.list = list; hit.computeBoundingSphere(); this.scene.add(hit); this.groups.push(group);
    }
    this.arms(pieces); this.numbers(); this.access();
    for (const st of this.state.values()) this.place(st);
  }
  many(o, list, where) {
    const name = o.material.name, g = o.geometry; g.setAttribute('seat', new THREE.InstancedBufferAttribute(where, 3)); if (!g.attributes._open) g.setAttribute('_open', g.attributes._light);
    const mesh = new THREE.InstancedMesh(g, this.mats[name], list.length); mesh.frustumCulled = false;
    list.forEach((s, i) => mesh.setMatrixAt(i, this.m.makeTranslation(s.x, s.y, s.z))); this.scene.add(mesh); return mesh;
  }
  /** The model was lit in the middle of the hall; seats near the screen get more of its light, seats by the walls less from above. */
  brightness({ x, y, z }) {
    const r = this.room, area = (X, Y, Z) => 1 / (Math.hypot(X, r.screen_y - Y - .8, Z) ** 2 + r.screen_width * 3), mid = r.first_row_z + 4 * r.row_pitch;
    return [1 - .16 * (Math.abs(x) / (r.width / 2)) ** 3, Math.min(2.4, area(x, y, z) / area(0, 4 * r.row_rise, mid))];
  }
  dye(status, c) { return c.setHex(DYE[status]).multiplyScalar(3.4); }
  arms(pieces) {                                                    // shared by the two neighbours, like the real thing
    for (const premium of [false, true]) {
      const spots = new Map(), half = this.room.seat_pitch / 2;
      for (const s of this.seats) if ((s.category === 'Premium') === premium) for (const d of [-half, half]) spots.set(`${s.row}:${Math.round((s.x + d) * 50)}`, { x: s.x + d, y: s.y, z: s.z });
      const list = [...spots.values()]; if (!list.length) continue;
      const where = new Float32Array(list.flatMap(s => [0, ...this.brightness(s)]));
      for (const o of pieces(premium ? 'console' : 'arm')) { if (o.material.name === 'hide') o.material.name = 'armhide'; this.many(o, list, where); }
    }
  }
  numbers() {                                                       // small lit numbers on the back, in the colour of the seat's status
    const cols = 8, ray = new THREE.Raycaster(), back = {}, atlas = painted(1024, 512, g => { g.fillStyle = '#fff'; g.font = '700 82px Anek, Arial'; g.textAlign = 'center'; for (let n = 1; n <= 32; n++) g.fillText(n, ((n - 1) % cols + .5) * 128, Math.floor((n - 1) / cols) * 128 + 92); });
    for (const g of this.groups) {                                  // find the real surface of the backrest, wrinkles and all
      const mesh = new THREE.Mesh(g.still[0].geometry, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide })), y = g.premium ? 1.0 : .98; ray.set(new THREE.Vector3(0, y, 2), new THREE.Vector3(0, 0, -1)); const a = ray.intersectObject(mesh)[0]?.point.z ?? .4;
      ray.set(new THREE.Vector3(0, y + .07, 2), new THREE.Vector3(0, 0, -1)); const b = ray.intersectObject(mesh)[0]?.point.z ?? a; back[g.premium] = { y, z: a, tilt: Math.atan2(b - a, .07) };
    }
    this.order = new Map(); const plates = this.seats.map((s, i) => {
      const at = back[s.category === 'Premium'], g = new THREE.PlaneGeometry(.115, .115), uv = g.attributes.uv, c = (s.number - 1) % cols, row = Math.floor((s.number - 1) / cols); this.order.set(s.id, i);
      for (let k = 0; k < 4; k++) uv.setXY(k, (c + uv.getX(k)) / cols, 1 - (row + 1 - uv.getY(k)) / 4);
      return g.rotateX(at.tilt).translate(s.x, s.y + at.y, s.z + at.z + .008).setAttribute('color', new THREE.BufferAttribute(new Float32Array(12).fill(1), 3));
    });
    this.plates = new THREE.Mesh(mergeGeometries(plates), new THREE.MeshBasicMaterial({ map: atlas, transparent: true, depthWrite: false, vertexColors: true, polygonOffset: true, polygonOffsetFactor: -2 })); this.scene.add(this.plates);
  }
  access() {
    const list = this.seats.filter(s => s.category === 'Accessible'); if (!list.length) return;
    const symbol = painted(128, 128, g => { g.fillStyle = '#1d4ed8'; g.beginPath(); g.roundRect(4, 4, 120, 120, 20); g.fill(); g.strokeStyle = g.fillStyle = '#fff'; g.lineWidth = 9; g.lineCap = 'round'; g.beginPath(); g.arc(56, 26, 8, 0, 7); g.fill(); g.beginPath(); g.moveTo(56, 40); g.lineTo(58, 70); g.lineTo(84, 70); g.lineTo(94, 98); g.stroke(); g.beginPath(); g.arc(58, 82, 26, 2.3 - Math.PI * .15, Math.PI * 1.3, true); g.stroke(); });
    this.scene.add(new THREE.Mesh(mergeGeometries(list.map(s => new THREE.PlaneGeometry(.34, .34).rotateX(-Math.PI / 2).translate(s.x, s.y + .01, s.z - .52))), new THREE.MeshBasicMaterial({ map: symbol, transparent: true, opacity: .7, depthWrite: false })));
  }
  place(st) {
    const { group: g, i, s, open } = st, [y, z] = g.hinge, turn = g.premium ? SHUT + (OPEN - SHUT) * open : FOLD * (1 - open);   // the recliner's footrest, or the tip-up cushion
    this.m.makeRotationX(turn).setPosition(s.x, s.y + y, s.z + z); for (const mesh of g.moves) { mesh.setMatrixAt(i, this.m); mesh.instanceMatrix.needsUpdate = true; }
    this.c.copy(st.dye); if (s.id === this.hovered) this.c.multiplyScalar(2.1);
    for (const mesh of g.dyed) { mesh.setColorAt(i, this.c); mesh.instanceColor.needsUpdate = true; }
    g.where[i * 3] = open; for (const mesh of [...g.still, ...g.moves]) mesh.geometry.attributes.seat.needsUpdate = true;
    const c = this.plates.geometry.attributes.color, k = this.order.get(s.id) * 4; for (let q = 0; q < 4; q++) c.setXYZ(k + q, st.lamp.r, st.lamp.g, st.lamp.b); c.needsUpdate = true;
  }
  update(seats, instant) {
    for (const s of seats) { const st = this.state.get(s.id); if (!st || st.status === s.status) continue; st.status = s.status; this.moving.add(st); }
    if (instant) this.animate(9);
  }
  hover(id) { const old = this.hovered; if (old === id) return; this.hovered = id; for (const k of [old, id]) if (this.state.has(k)) this.place(this.state.get(k)); }
  /** Cushions drop and cloth changes colour over about a third of a second. */
  animate(dt) {
    const k = Math.min(1, 1 - Math.exp(-dt * 9)), c = new THREE.Color();
    for (const st of this.moving) {
      const open = folded(st.status) ? 0 : 1; st.open += (open - st.open) * k; st.dye.lerp(this.dye(st.status, c), k); st.lamp.lerp(c.setHex(LAMP[st.status]), k);
      if (Math.abs(open - st.open) < .004) { st.open = open; this.dye(st.status, st.dye); st.lamp.setHex(LAMP[st.status]); this.moving.delete(st); }
      this.place(st);
    }
  }
}
