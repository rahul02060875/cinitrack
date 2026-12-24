"""Builds the cinema around the seats and works out its light with Cycles, Blender's path tracer.

    blender -b --factory-startup -P tools/hall/hall.py -- <seat.blend> <textures> <folder> <job>

job: preview          a photograph from the back of the hall, to judge the design
     hall [size=RxP]  hall-RxP.glb, the room for one seating layout, with its light
     seats            seats.glb, one seat of each kind, lit folded and open

Blender is Z up. The screen stands at y = 0 and rows recede along -y, so (x, y, z) here is (x, z, -y) in three.js.
"""
import math, os, random, sys, time
import bpy
import bmesh
from mathutils import Matrix, Vector

SEATS, TEX, OUT, JOB = sys.argv[sys.argv.index("--") + 1:][:4]
FAST = "fast" in sys.argv
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "tools", "hall"))
from pack import pack
from services import layout                                          # the booking service's own geometry

ROWS, PER = [int(n) for n in next((a[5:] for a in sys.argv if a.startswith("size=")), "10x12").split("x")]
STEP = {"carpet": (.15, .13, .4), "fabric": (.4, .22, .3), "fabric2": (.4, .22, .3), "oak": (9, 9, .8), "raft": (.3, .3, 9), "soffit": (.3, .3, 9)}   # x, y, z spacing of light points
R = layout.room(ROWS, PER)
W, SW, SH, SY = R["width"], R["screen_width"], R["screen_height"], R["screen_y"]
PITCH, RISE, FIRST = R["row_pitch"], R["row_rise"], R["first_row_z"]
FRONT = FIRST - PITCH / 2                                           # where the first step begins
D = R["depth"] + 3.0                                                # a wide landing behind the last row
TOP = max(SY + SH / 2 + 1.7, D * .36)
BAYS, START = 7, 3.4                                                # wall bays, counted from the exit doors
BAY = (D - START - .25) / BAYS
rnd = random.Random(7); T0 = time.time(); say = lambda *a: print(f"[{time.time() - T0:.0f}s]", *a, flush=True)

bpy.ops.wm.open_mainfile(filepath=SEATS)
scene = bpy.context.scene
for ob in list(scene.objects): ob.hide_render = True; ob.hide_viewport = True
parts = {o.name: o for o in scene.objects}
BUDGET = {"std_back": 2100, "std_cushion": 1100, "rec_back": 3600, "rec_rest": 800}     # triangles a browser can draw 200 times
for name, most in BUDGET.items():
    ob = parts[name]; ob.hide_viewport = False; full = ob.copy(); full.data = ob.data.copy(); full.name = "full_" + name; scene.collection.objects.link(full); full.hide_render = True
    d = ob.modifiers.new("d", "DECIMATE"); d.ratio = min(1, most / (len(ob.data.polygons) * 2)); d.use_collapse_triangulate = True
    n = ob.modifiers.new("n", "DATA_TRANSFER"); n.object = full; n.use_loop_data = True; n.data_types_loops = {"CUSTOM_NORMAL"}; n.loop_mapping = "POLYINTERP_NEAREST"
    slim = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get())); ob.modifiers.clear(); ob.data = slim; ob.hide_viewport = full.hide_viewport = True
print("TRIANGLES", {k: sum(len(p.vertices) - 2 for p in o.data.polygons) for k, o in parts.items()}, flush=True)


# --- helpers --------------------------------------------------------------------------------
def material(name, colour=(.1, .1, .1), rough=.8, metal=0.0, photo=None, scale=1.0, tint=1.0, emit=None, spec=.5):
    m = bpy.data.materials.new(name); m.use_nodes = True; t = m.node_tree; b = t.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*colour, 1); b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal; b.inputs["Specular IOR Level"].default_value = spec
    if emit: b.inputs["Emission Color"].default_value = (*emit[0], 1); b.inputs["Emission Strength"].default_value = emit[1]
    if photo:
        co = t.nodes.new("ShaderNodeTexCoord"); mp = t.nodes.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (scale,) * 3; t.links.new(co.outputs["Object"], mp.inputs["Vector"])
        def image(kind, data):
            n = t.nodes.new("ShaderNodeTexImage"); n.image = bpy.data.images.load(f"{TEX}/{photo}/{photo}_1K-JPG_{kind}.jpg"); n.projection = "BOX"; n.projection_blend = .2
            if data: n.image.colorspace_settings.name = "Non-Color"
            t.links.new(mp.outputs["Vector"], n.inputs["Vector"]); return n
        mul = t.nodes.new("ShaderNodeMix"); mul.data_type = "RGBA"; mul.blend_type = "MULTIPLY"; mul.inputs["Factor"].default_value = 1
        t.links.new(image("Color", False).outputs["Color"], mul.inputs[6]); mul.inputs[7].default_value = (*[c * tint for c in colour], 1); t.links.new(mul.outputs[2], b.inputs["Base Color"])
        bump = t.nodes.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = .6; bump.inputs["Distance"].default_value = .004; t.links.new(image("Displacement", True).outputs["Color"], bump.inputs["Height"]); t.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


MAT = {
    "carpet": material("carpet", (.36, .34, .36), 1, photo="Carpet012", scale=.9, tint=1.25, spec=.1),
    "fabric": material("fabric", (.30, .28, .27), 1, photo="Fabric030", scale=1.1, spec=.1), "fabric2": material("fabric2", (.17, .165, .17), 1, photo="Fabric030", scale=1.1, spec=.1),
    "oak": material("oak", (.62, .5, .42), .55, photo="Wood049", scale=.55), "black": material("black", (.012, .012, .013), .9, spec=.1), "soffit": material("soffit", (.10, .098, .1), .95, spec=.1),
    "raft": material("raft", (.16, .155, .155), .9, spec=.15), "metal": material("metal", (.02, .021, .022), .45), "steel": material("steel", (.55, .55, .56), .3, 1.0),
}
HOUSE, WARM = [], (1.0, .62, .32)


def lamp(name, colour, power, house=True):
    m = material(name, (0, 0, 0), emit=(colour, power)); HOUSE.append((m, power, house)); return m


MAT["cove"] = lamp("cove", WARM, 20); MAT["spot"] = lamp("spot", (1, .82, .64), 1100); MAT["step"] = lamp("step", (1, .58, .26), 9)
MAT["exit"] = lamp("exit", (.05, 1, .36), 3); MAT["booth"] = lamp("booth", (.8, .9, 1), 1.2); MAT["film"] = lamp("film", (1, 1, 1), 0, False)
meshes = {}; say("materials")


def box(mat, x0, x1, y0, y1, z0, z1, r=0.0, group="shell", tilt=None):
    """Axis-aligned box, given in three.js room terms: x across, y up, z away from the screen."""
    bm = meshes.setdefault((group, mat), bmesh.new()); tmp = bmesh.new(); bmesh.ops.create_cube(tmp, size=1)
    bmesh.ops.scale(tmp, vec=(abs(x1 - x0), abs(z1 - z0), abs(y1 - y0)), verts=tmp.verts)
    if r: bmesh.ops.bevel(tmp, geom=tmp.edges[:], offset=r, segments=3, profile=.6, affect="EDGES")
    if tilt: bmesh.ops.rotate(tmp, cent=(0, 0, 0), matrix=Matrix.Rotation(tilt[1], 3, tilt[0]), verts=tmp.verts)
    bmesh.ops.translate(tmp, vec=((x0 + x1) / 2, -(z0 + z1) / 2, (y0 + y1) / 2), verts=tmp.verts)
    me = bpy.data.meshes.new("t"); tmp.to_mesh(me); tmp.free(); bm.from_mesh(me); bpy.data.meshes.remove(me)


def disc(mat, x, y, z, radius, down=True, group="shell"):
    bm = meshes.setdefault((group, mat), bmesh.new()); tmp = bmesh.new(); bmesh.ops.create_circle(tmp, cap_ends=True, radius=radius, segments=24)
    if down: bmesh.ops.reverse_faces(tmp, faces=tmp.faces)
    bmesh.ops.translate(tmp, vec=(x, -z, y), verts=tmp.verts); me = bpy.data.meshes.new("t"); tmp.to_mesh(me); tmp.free(); bm.from_mesh(me); bpy.data.meshes.remove(me)


floor_at = lambda z: max(0, min(ROWS - 1, math.floor((z - FRONT) / PITCH))) * RISE
seating = PER * R["seat_pitch"] + len(R["aisles"]) * R["aisle"]
bands = [(-W / 2, -seating / 2), (seating / 2, W / 2)]
for i, after in enumerate(R["aisles"]): x = -seating / 2 + after * R["seat_pitch"] + i * R["aisle"]; bands.append((x, x + R["aisle"]))

# --- floor: broad steps, half-steps in the aisles, lit nosings ------------------------------
box("carpet", -W / 2, W / 2, -.2, 0, 0, FRONT, group="floor")
for i in range(ROWS):
    z = FRONT + i * PITCH; box("carpet", -W / 2, W / 2, -.2, i * RISE, z, D if i == ROWS - 1 else z + PITCH, group="floor")
    if i:
        for a, b in bands:
            box("carpet", a + .02, b - .02, (i - 1) * RISE, (i - .5) * RISE, z - .34, z, group="floor")
            for y, at in ((i * RISE - .035, z - .004), ((i - .5) * RISE - .035, z - .344)): box("step", a + .1, b - .1, y, y + .012, at - .006, at, group="floor")

# --- side walls: upholstered panels, and oak slats washed by a hidden strip ------------------
for s in (-1, 1):
    X = s * W / 2; inward = lambda d: X - s * d
    box("black", X, X + s * .1, 0, TOP, 0, D)
    for i in range(BAYS):
        z0 = START + i * BAY; low = floor_at(z0) + .16; slat, fab = z0 + .74, z0 + BAY
        heights = [low, low + (TOP - low) * .30, low + (TOP - low) * .64, TOP - .22]
        for k in range(3): box("fabric2" if (i + k) % 3 == 1 else "fabric", inward(.03), inward(.15 + .035 * ((i * 2 + k) % 3 == 0)), heights[k] + .012, heights[k + 1] - .012, slat + .05, fab - .03, .022)
        z = z0 + .05
        while z < slat - .05: box("oak", inward(.012), inward(.062), low, TOP - .22, z, z + .042, .004); z += .068
        for at in (z0 + .012, slat + .022): box("cove", inward(.02), inward(.032), low + .3, TOP - .5, at - .006, at + .006)
        if i in (1, 3, 5):                                          # surround speakers
            y = TOP - 1.5; box("metal", inward(.12), inward(.42), y, y + .62, z0 + .74 - .56, z0 + .74 - .16, .02, tilt=("Y", s * .22))
    # exit doors beside the screen
    box("metal", inward(.0), inward(.05), 0, 2.36, 1.5, 3.12, .008);
    for a in (1.56, 2.32): box("oak", inward(.03), inward(.075), .01, 2.26, a, a + .74, .006); box("steel", inward(.10), inward(.13), 1.0, 1.045, a + .1, a + .64, .012); box("steel", inward(.07), inward(.10), .99, 1.055, a + .12, a + .16)
    box("exit", inward(.05), inward(.075), 2.50, 2.74, 1.95, 2.67, .004)

# --- ceiling: a dark void with floating rafts, light spilling from behind their edges --------
box("black", -W / 2, W / 2, TOP, TOP + .1, 0, D)
RAFTS, z0 = 5, 2.9
length = (D - z0 - .3) / RAFTS
for i in range(RAFTS):
    a, b, y = z0 + i * length + .28, z0 + (i + 1) * length - .28, TOP - .55 + .10 * math.sin(i * 1.3)
    for xa, xb in ((-W / 2 + .85, -W / 6 - .16), (-W / 6 + .16, W / 6 - .16), (W / 6 + .16, W / 2 - .85)):
        box("raft", xa, xb, y, y + .13, a, b, .02)
        for q in ((xa + .22, xb - .22, a + .2, a + .23), (xa + .22, xb - .22, b - .23, b - .2), (xa + .2, xa + .23, a + .2, b - .2), (xb - .23, xb - .2, a + .2, b - .2)): box("cove", q[0], q[1], y + .15, y + .165, q[2], q[3])
        for zz in (a + (b - a) * .28, a + (b - a) * .72): disc("metal", (xa + xb) / 2, y - .003, zz, .085); disc("spot", (xa + xb) / 2, y - .006, zz, .05)
box("soffit", -W / 2, W / 2, TOP - .012, TOP - .002, 0, D)

# --- front wall, screen, low stage ----------------------------------------------------------
box("black", -W / 2, W / 2, 0, TOP, -.12, 0)
box("black", -SW / 2 - .22, SW / 2 + .22, SY + SH / 2 + .02, SY + SH / 2 + .22, 0, .2); box("black", -SW / 2 - .22, SW / 2 + .22, SY - SH / 2 - .22, SY - SH / 2 - .02, 0, .2)
for s in (-1, 1): box("black", s * (SW / 2 + .02), s * (SW / 2 + .22), SY - SH / 2 - .22, SY + SH / 2 + .22, 0, .2)
for s in (-1, 1):                                                   # fabric wings beside the screen
    for k in range(3): box("fabric2", s * (SW / 2 + .36), s * (W / 2 - .16), .55 + k * (TOP - .8) / 3 + .012, .55 + (k + 1) * (TOP - .8) / 3 - .012, .02, .14, .022)
box("film", -SW / 2, SW / 2, SY - SH / 2, SY + SH / 2, .15, .16, group="film")
box("metal", -W / 2, W / 2, 0, .42, 0, 1.35, .02); box("cove", -W / 2 + .2, W / 2 - .2, .05, .062, 1.352, 1.36)

# --- back wall: panels, projection window, entrance -----------------------------------------
back = (ROWS - 1) * RISE; box("black", -W / 2, W / 2, 0, TOP, D, D + .1)
booth = min(TOP - 1.3, back + 3.3); door = W / 2 - 2.2
for k in range(6):
    a, b = -W / 2 + .15 + k * (W - .3) / 6, -W / 2 + .15 + (k + 1) * (W - .3) / 6
    for j, (lo, hi) in enumerate(((back + .16, back + 2.45), (back + 2.45, TOP - .22))):
        if not (j == 0 and b > door - .6): box("fabric2" if (k + j) % 2 else "fabric", a + .015, b - .015, lo + .012, hi - .012, D - .15, D - .03, .022)
box("metal", -.9, .9, booth - .34, booth + .34, D - .2, D - .1, .01); box("booth", -.8, .8, booth - .25, booth + .25, D - .205, D - .2)
box("metal", door - .12, door + 1.76, back, back + 2.36, D - .1, D, .008)
for a in (door - .04, door + .84): box("oak", a, a + .84, back + .01, back + 2.26, D - .13, D - .08, .006); box("steel", a + .12, a + .72, back + 1.0, back + 1.045, D - .19, D - .16, .012)
box("exit", door + .46, door + 1.18, back + 2.50, back + 2.74, D - .12, D - .095, .004)

say("boxes"); shell = []
for (group, mat), bm in meshes.items():
    me = bpy.data.meshes.new(f"{group}_{mat}"); bm.to_mesh(me); bm.free(); me.materials.append(MAT[mat])
    ob = bpy.data.objects.new(me.name, me); scene.collection.objects.link(ob); shell.append(ob)
    for p in me.polygons: p.use_smooth = True
    me.set_sharp_from_angle(angle=.6)

# --- the audience's side: every seat, as light objects sharing one mesh ----------------------
STATUS = {"cloth": (.020, .070, .050), "hide": (.020, .070, .050)}
for name, colour in STATUS.items():
    m = bpy.data.materials.get(name)
    if m:
        for n in m.node_tree.nodes:
            if n.type == "VECT_MATH": n.inputs[0].default_value = colour
HINGE, REST = Vector((0, -.20, .43)), Vector((0, .36, .40)); FOLD, OPEN, SHUT = 1.2, -.30, -1.5
placed = []; say("shell")


def put(name, at, local=Matrix(), colour=None):
    o = bpy.data.objects.new(name + "_i", parts[name].data); scene.collection.objects.link(o); o.matrix_world = Matrix.Translation(at) @ local; placed.append(o); return o


def seat(row, number, opened):
    x, y, z = layout.seat_position(row, number, PER); at = Vector((x, -z, y)); got = {}
    if layout.default_category(row, number, ROWS, PER) == "Premium":
        turn = Matrix.Translation(REST) @ Matrix.Rotation(OPEN if opened else SHUT, 4, "X")
        for n in ("rec_back", "rec_base"): got[n] = put(n, at)
        for n in ("rec_rest", "rec_pan"): got[n] = put(n, at, turn)
    else:
        turn = Matrix.Translation(HINGE) @ Matrix.Rotation(0 if opened else FOLD, 4, "X")
        for n in ("std_back", "std_base"): got[n] = put(n, at)
        for n in ("std_cushion", "std_pan"): got[n] = put(n, at, turn)
    return got


def seats(opened=None):
    arms = {}
    for row in range(ROWS):
        for n in range(1, PER + 1):
            seat(row, n, rnd.random() < .3 if opened is None else opened); x, y, z = layout.seat_position(row, n, PER)
            for d in (-.39, .39): arms[(row, round((x + d) * 50))] = (x + d, y, z, layout.default_category(row, n, ROWS, PER) == "Premium")
    for x, y, z, premium in arms.values(): put("console" if premium else "arm", Vector((x, -z, y)))


def mood(house, film):
    """house and film: how bright the room lights and the picture are."""
    for m, power, is_house in HOUSE: m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = power * house if is_house else film


def camera(at, look, lens=None, fov=None, ortho=None):
    c = bpy.data.cameras.new("cam"); o = bpy.data.objects.new("cam", c); scene.collection.objects.link(o); scene.camera = o
    o.location = (at[0], -at[2], at[1]); d = Vector((look[0], -look[2], look[1])) - o.location; o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    c.sensor_fit = "VERTICAL"; c.clip_start = .02; c.clip_end = 100
    if fov: c.angle = math.radians(fov)
    return o


scene.render.engine = "CYCLES"; cy = scene.cycles; cy.use_denoising = True; cy.max_bounces = 4; cy.diffuse_bounces = 4; cy.glossy_bounces = 1; cy.sample_clamp_indirect = 6; cy.caustics_reflective = False
scene.world = bpy.data.worlds.new("w"); scene.world.color = (0, 0, 0)

# --- baked light ----------------------------------------------------------------------------
# The light falling on each point of the model is stored on the point itself: three numbers for the
# house lights (in colour) and one for light from the screen. The browser mixes the two.
def fine(ob, step):
    """Adds points, so soft shadows and pools of light have somewhere to live."""
    bm = bmesh.new(); bm.from_mesh(ob.data); bm.normal_update()
    unseen = lambda f: f.normal.z < -.7 if ob.name.startswith("floor") else (abs(f.calc_center_median().x) > W / 2 - .032 and abs(f.normal.x) > .9 and f.normal.x * f.calc_center_median().x > 0)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if unseen(f)], context="FACES")          # undersides, and backs against the wall
    for axis in range(3):
        lo, hi = min(v.co[axis] for v in bm.verts), max(v.co[axis] for v in bm.verts); n = int((hi - lo) / step[axis]); no = Vector((0, 0, 0)); no[axis] = 1
        for k in range(1, n):
            co = Vector((0, 0, 0)); co[axis] = lo + (hi - lo) * k / n; bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
    bm.to_mesh(ob.data); bm.free()


def light(objects, samples):
    """Light on every corner of the objects, averaged per point: arrays of (r, g, b)."""
    import numpy as np
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects:
        o.hide_viewport = False; o.select_set(True); me = o.data
        if "bake" not in me.color_attributes: me.color_attributes.new("bake", "FLOAT_COLOR", "POINT")
        me.color_attributes.active_color = me.color_attributes["bake"]
    bpy.context.view_layer.objects.active = objects[0]; cy.samples = samples
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, target="VERTEX_COLORS")
    out = []
    for o in objects:
        px = np.empty(len(o.data.vertices) * 4, np.float32); o.data.color_attributes["bake"].data.foreach_get("color", px); out.append(px.reshape(-1, 4)[:, :3].copy())
    for k, o in enumerate(objects):                                 # calm the last of the noise: average each point with its neighbours
        e = np.empty(len(o.data.edges) * 2, np.int64); o.data.edges.foreach_get("vertices", e); a, b = e[::2], e[1::2]; v = out[k]
        for _ in range(3):
            total, count = v.copy(), np.ones((len(v), 1), np.float32)
            np.add.at(total, a, v[b]); np.add.at(total, b, v[a]); np.add.at(count, a, 1); np.add.at(count, b, 1); v = total / count
        out[k] = v
    return out


def keep(objects, name, samples):
    """Bakes both moods and stores them as one colour attribute, square-root encoded (light = value^2 * 4)."""
    import numpy as np
    mood(1, 0); house = light(objects, samples); mood(0, 3); film = light(objects, samples); mood(1, 0)
    for o, h, f in zip(objects, house, film):
        px = np.concatenate([h, f.mean(1, keepdims=True)], 1); print("LIGHT", o.name, name, len(px), px.mean(0).round(3), px.max(0).round(2), flush=True)
        c = o.data.color_attributes.new(name, "FLOAT_COLOR", "POINT"); c.data.foreach_set("color", np.sqrt(np.clip(px / 4, 0, 1)).astype(np.float32).ravel())


def export(objects, path):
    for o in objects:
        me = o.data
        if "bake" in me.color_attributes: me.color_attributes.remove(me.color_attributes["bake"])
        if not me.uv_layers:                                         # cloth and wood run at their real size, from the nearest side
            uv = me.uv_layers.new(name="uv"); k = {"oak": .55, "carpet": .9, "fabric": 1.1, "fabric2": 1.1, "cloth": 3.4, "hide": 3}.get(me.materials[0].name if me.materials else "", 2)
            for p in me.polygons:
                n = [abs(c) for c in p.normal]; a = n.index(max(n))
                for i in p.loop_indices: c = me.vertices[me.loops[i].vertex_index].co; uv.data[i].uv = ((c.y if a == 0 else c.x) * k, (c.y if a == 2 else c.z) * k) if me.materials and me.materials[0].name != "oak" else ((c.x + c.y) * k * 2, c.z * k)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objects: o.hide_viewport = False; o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_materials="PLACEHOLDER", export_animations=False, export_yup=True, export_attributes=True)
    pack(path, path)


if JOB == "preview":
    seats(); say("seats"); film = MAT["film"].node_tree; still = os.path.join(OUT, "still.jpg")
    if os.path.exists(still):
        n = film.nodes.new("ShaderNodeTexImage"); n.image = bpy.data.images.load(still); co = film.nodes.new("ShaderNodeTexCoord"); mp = film.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1 / SW, 1 / SW, .74 / SH); mp.inputs["Location"].default_value = (.5, 0, .5 - SY * .74 / SH)
        film.links.new(co.outputs["Object"], mp.inputs["Vector"]); sep = film.nodes.new("ShaderNodeSeparateXYZ"); com = film.nodes.new("ShaderNodeCombineXYZ"); film.links.new(mp.outputs["Vector"], sep.inputs[0]); film.links.new(sep.outputs["X"], com.inputs["X"]); film.links.new(sep.outputs["Z"], com.inputs["Y"]); film.links.new(com.outputs[0], n.inputs["Vector"])
        film.links.new(n.outputs["Color"], film.nodes["Principled BSDF"].inputs["Emission Color"])
    mood(1, 1.6); camera((0, TOP - .95, D - .45), (0, 1.9, D * .30), fov=52)
    scene.render.resolution_x, scene.render.resolution_y = (960, 600) if FAST else (1440, 900); cy.samples = 24 if FAST else 96
    scene.view_settings.view_transform = "AgX"; scene.view_settings.look = "AgX - Medium High Contrast"; scene.view_settings.exposure = .3
    scene.render.filepath = os.path.join(OUT, "preview.png"); bpy.ops.render.render(write_still=True)

if JOB == "hall":                                                   # the room, for one seating layout
    seats(False); glowing = {"cove", "spot", "step", "exit", "booth", "film"}
    solid = [o for o in shell if o.data.materials[0].name not in glowing]
    for o in solid:
        n = o.name.split("_")[-1]
        if n in STEP: fine(o, STEP[n])
    say("points", {o.name: len(o.data.vertices) for o in solid}); keep(solid, "_light", 16 if FAST else 40); export(shell, os.path.join(OUT, f"hall-{ROWS}x{PER}.glb"))
if JOB == "seats":                                                  # one seat of each kind, lit where it stands among its neighbours
    names = {"std": ("std_back", "std_cushion", "std_pan", "std_base"), "rec": ("rec_back", "rec_rest", "rec_pan", "rec_base")}; models = [parts[n] for g in names.values() for n in g] + [parts["arm"], parts["console"]]
    for opened, label in ((False, "_light"), (True, "_open")):
        for o in placed: bpy.data.objects.remove(o)
        placed.clear(); seats(opened); chosen = []
        for row, n in ((4, 6), (8, 6)):                              # single-user copies, so the light lands on the model itself
            x, y, z = layout.seat_position(row, n, PER)
            chosen += [o for o in placed if (o.matrix_world.translation - Vector((x, -z, y))).length < .75 and abs(o.matrix_world.translation.x - x) < .1 or (abs(o.matrix_world.translation.x - x - .39) < .02 and abs(o.matrix_world.translation.y + z) < .02)]
        for o in chosen: o.data = parts[o.name.split("_i")[0]].data
        others = [o for o in placed if o not in chosen]; twins = {}
        for o in others: k = o.data.name; twins[k] = twins.get(k) or o.data.copy(); o.data = twins[k]
        keep(chosen, label, 48 if FAST else 220)
    export(models, os.path.join(OUT, "seats.glb"))
print("DONE", JOB, flush=True)
