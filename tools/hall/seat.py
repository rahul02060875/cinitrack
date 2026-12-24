"""Sculpts the two cinema seats in Blender.

    blender -b --factory-startup -P tools/hall/seat.py -- <textures> <out.blend> [preview.png]

The upholstery is real cloth: each cushion starts as sewn panels, the seams are held still and the
panels are inflated with a cloth simulation, which gives natural swelling and wrinkles.
Seat space: faces +Y, Z up, the origin is on the floor in the middle of the seat. Metres.
"""
import math, sys, time
import bpy
import bmesh
from mathutils import Matrix, Vector, noise

args = sys.argv[sys.argv.index("--") + 1:]
TEX, OUT = args[0], args[1]
T0 = time.time()
PREVIEW = args[2] if len(args) > 2 else None
smooth = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(max(0.0, min(1.0, (x - a) / (b - a))))
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def link(mesh, name):
    ob = bpy.data.objects.new(name, mesh); scene.collection.objects.link(ob); return ob


def block(name, size, segments, shape):
    """A box of size (w, depth, h) cut into segments, then bent by shape(x, y, z, face) -> (x, y, z)."""
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1)
    for axis, n in enumerate(segments):
        for k in range(1, n):
            no = Vector((0, 0, 0)); no[axis] = 1; co = Vector((0, 0, 0)); co[axis] = k / n - .5
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
    for v in bm.verts:
        unit = v.co.copy(); v.co = Vector(shape(unit.x * 2, unit.y * 2, unit.z * 2))   # unit runs -1..1 on each axis
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    return link(me, name)


def inflate(ob, held, pressure=3.0, frames=22, slack=.02, stiff=12):
    """Swells a cushion while the vertices chosen by held(unit index) -> weight stay on their seams."""
    group = ob.vertex_groups.new(name="seams")
    for i, w in enumerate(held):
        if w: group.add([i], w, "REPLACE")
    mod = ob.modifiers.new("cloth", "CLOTH"); s = mod.settings
    s.quality = 4; s.mass = .25; s.vertex_group_mass = "seams"; s.pin_stiffness = 1
    s.tension_stiffness = s.compression_stiffness = stiff; s.shear_stiffness = 6; s.bending_stiffness = .35; s.air_damping = 3
    s.use_pressure = True; s.uniform_pressure_force = pressure; s.shrink_min = -slack; s.effector_weights.gravity = 0
    mod.collision_settings.use_collision = False
    scene.frame_start, scene.frame_end = 1, frames; mod.point_cache.frame_start, mod.point_cache.frame_end = 1, frames
    for f in range(1, frames + 1): scene.frame_set(f)
    done = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    ob.modifiers.clear(); ob.vertex_groups.clear(); ob.data = done; scene.frame_set(1)
    print(f"SEWN {ob.name} {len(done.vertices)} points, {time.time() - T0:.0f}s", flush=True)


def finish(ob, material, crumple=.0016, levels=1):
    sub = ob.modifiers.new("sub", "SUBSURF"); sub.levels = sub.render_levels = levels
    done = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get())); ob.modifiers.clear(); ob.data = done
    if crumple:                                                    # the slow, soft unevenness of foam that has been sat on
        for v in done.vertices: v.co += v.normal * crumple * (noise.noise(v.co * 9) + .5 * noise.noise(v.co * 23))
    for p in done.polygons: p.use_smooth = True
    done.materials.clear(); done.materials.append(material); return ob


def turn(ob, angle, y, z):
    ob.data.transform(Matrix.Translation((0, y, z)) @ Matrix.Rotation(angle, 4, "X") @ Matrix.Translation((0, -y, -z))); return ob


def rounded(name, size, at, r, material, segments=3, taper=None):
    me = bpy.data.meshes.new(name); bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1); bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=segments, profile=.5, affect="EDGES"); bmesh.ops.translate(bm, vec=at, verts=bm.verts)
    if taper:
        for v in bm.verts: v.co = Vector(taper(*v.co))
    bm.to_mesh(me); bm.free(); ob = link(me, name); me.materials.append(material)
    for p in me.polygons: p.use_smooth = True
    ob.modifiers.new("wn", "WEIGHTED_NORMAL"); done = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get())); ob.modifiers.clear(); ob.data = done
    return ob


def lathe(name, radius, height, at, material, wall=.004, sides=28):
    """A round cup holder: a ring with an open, dark well."""
    bm = bmesh.new(); rings = [(radius, 0), (radius, height), (radius - wall, height), (radius - wall, -.055), (0, -.055)]; loops = []
    for r, z in rings: loops.append([bm.verts.new((at[0] + r * math.cos(2 * math.pi * k / sides), at[1] + r * math.sin(2 * math.pi * k / sides), at[2] + z)) for k in range(sides)] if r else [bm.verts.new((at[0], at[1], at[2] + z))])
    for a, b in zip(loops, loops[1:]):
        for k in range(sides): bm.faces.new([a[k], a[(k + 1) % sides], b[(k + 1) % sides], b[k]] if len(b) > 1 else [a[k], a[(k + 1) % sides], b[0]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces); me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(material)
    for p in me.polygons: p.use_smooth = True
    return link(me, name)


# --- materials (previews and bakes; the browser uses the same photographs) ------------------
def material(name, colour, rough=.6, metal=0.0, photo=None, scale=6, bump=.4, sheen=0.0):
    m = bpy.data.materials.new(name); m.use_nodes = True; t = m.node_tree; b = t.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*colour, 1); b.inputs["Roughness"].default_value = rough; b.inputs["Metallic"].default_value = metal
    if "Sheen Weight" in b.inputs: b.inputs["Sheen Weight"].default_value = sheen; b.inputs["Sheen Roughness"].default_value = .4; b.inputs["Sheen Tint"].default_value = (*[min(1, c * 3 + .1) for c in colour], 1)
    if photo:
        co = t.nodes.new("ShaderNodeTexCoord"); mp = t.nodes.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (scale,) * 3; t.links.new(co.outputs["Object"], mp.inputs["Vector"])
        def image(path, data):
            n = t.nodes.new("ShaderNodeTexImage"); n.image = bpy.data.images.load(f"{TEX}/{path}"); n.projection = "BOX"; n.projection_blend = .3
            if data: n.image.colorspace_settings.name = "Non-Color"
            t.links.new(mp.outputs["Vector"], n.inputs["Vector"]); return n
        tone = image(photo[0], False); grey = t.nodes.new("ShaderNodeRGBToBW"); t.links.new(tone.outputs["Color"], grey.inputs["Color"])
        k = t.nodes.new("ShaderNodeMath"); k.operation = "MULTIPLY"; k.inputs[1].default_value = photo[2]; t.links.new(grey.outputs["Val"], k.inputs[0])
        mix = t.nodes.new("ShaderNodeVectorMath"); mix.operation = "SCALE"; mix.inputs[0].default_value = colour; t.links.new(k.outputs["Value"], mix.inputs["Scale"]); t.links.new(mix.outputs["Vector"], b.inputs["Base Color"])
        nm = t.nodes.new("ShaderNodeNormalMap"); nm.inputs["Strength"].default_value = bump; bm = image(photo[1], True); rgb = t.nodes.new("ShaderNodeBump"); rgb.inputs["Strength"].default_value = bump; rgb.inputs["Distance"].default_value = .002
        gb = t.nodes.new("ShaderNodeRGBToBW"); t.links.new(bm.outputs["Color"], gb.inputs["Color"]); t.links.new(gb.outputs["Val"], rgb.inputs["Height"]); t.links.new(rgb.outputs["Normal"], b.inputs["Normal"]); t.nodes.remove(nm)
    return m


cloth = material("cloth", (.018, .085, .055), .85, photo=("velour_velvet_diff_1k.jpg", "velour_velvet_nor_gl_1k.jpg", 9), scale=3.4, sheen=.8)
hide = material("hide", (.09, .012, .018), .42, photo=("leather_white_diff_1k.jpg", "leather_white_nor_gl_1k.jpg", 2.2), scale=3)
plastic = material("plastic", (.012, .013, .014), .48)
vinyl = material("vinyl", (.016, .016, .017), .42)
steel = material("steel", (.55, .56, .57), .28, 1.0)


# --- the tip-up seat ------------------------------------------------------------------------
def standard():
    W, H0, H1 = .275, .40, 1.17                                    # half width, bottom and top of the back
    def back(x, y, z):                                             # y = +1 is the front face
        v = (z + 1) / 2; h = H0 + (H1 - H0) * v
        w = W * (1 - .05 * smooth(.55, 1, v) - .03 * smooth(.25, 0, v))
        corner = max(0, abs(x) - .62) / .38; h -= .085 * (1 - math.sqrt(max(0, 1 - corner ** 2))) * smooth(.45, 1, v)
        X = x * w; wing = .05 * abs(x) ** 2.4                       # edges come forward and hold you
        lumbar = .022 * math.exp(-((h - .60) / .1) ** 2) + .03 * smooth(.93, 1.03, h) * smooth(1.2, 1.08, h)
        front = .055 + wing + lumbar + .028 * smooth(.6, .8, abs(x)) * smooth(1.05, .9, h); rear = -.045 + wing * .75 - .012 * math.sin(v * math.pi)
        return X, rear + (front - rear) * (y + 1) / 2, h
    NX, NY, NZ = 30, 3, 42
    b = block("back", (1, 1, 1), (NX, NY, NZ), back)
    seams, panels = [], []
    for v in b.data.vertices:                                      # recover the grid position from the shaping, to find the seams
        seams.append(0)
    # rebuild the grid order: same construction with no shaping gives the unit coordinates
    unit = block("unit", (1, 1, 1), (NX, NY, NZ), lambda x, y, z: (x, y, z)); near = lambda a, k, n: abs(a - k) < 1.01 / n
    lines = [(-1 + 2 * (h - H0) / (H1 - H0)) for h in (.62, .77, .92)]
    for i, u in enumerate(unit.data.vertices):
        x, y, z = u.co; edge = (abs(x) > .999) + (abs(y) > .999) + (abs(z) > .999); w = 1.0 if edge >= 2 else 0
        if y < -.999: w = max(w, .75 if abs(x) < .9 and abs(z) < .9 else .9)                       # the back shell is hard, thinly covered
        if y > .999:
            insert, head = abs(x) < .60, z > lines[2] + .01
            if near(abs(x), .60, NX) and not head: w = 1; b.data.vertices[i].co.y -= .012
            if near(z, lines[2], NZ): w = 1; b.data.vertices[i].co.y -= .013
            for l in lines[:2]:
                if near(z, l, NZ) and insert: w = 1; b.data.vertices[i].co.y -= .009
        seams[i] = w
    bpy.data.objects.remove(unit); inflate(b, seams, 3.2); finish(b, cloth); turn(b, .16, -.20, .42); b.data.transform(Matrix.Translation((0, -.20, 0)))

    def seat(x, y, z):                                             # y = +1 is the front edge, z = +1 the top
        w = .262 * (1 - .06 * smooth(.2, 1, y)); fall = .05 * smooth(.45, 1, y) ** 1.5
        cx, cy = max(0, abs(x) - .7) / .3, max(0, y - .72) / .28; pull = .05 * (1 - math.sqrt(max(0, 1 - min(1, cx * cy))))
        return x * w * (1 - pull), .245 + y * .245 - .03 * abs(x) ** 3 * (y > 0) * y, (.045 + .03 * smooth(.62, .8, abs(x)) * (1 - .6 * smooth(.2, 1, y)) - fall if z > 0 else -.055 + fall * .4) if abs(z) > .999 else (.045 - fall) * (z + 1) / 2 + (-.055 + fall * .4) * (1 - z) / 2
    N = (28, 28, 3); c = block("cushion", (1, 1, 1), N, seat); unit = block("unit", (1, 1, 1), N, lambda x, y, z: (x, y, z)); seams = []
    for i, u in enumerate(unit.data.vertices):
        x, y, z = u.co; edge = (abs(x) > .999) + (abs(y) > .999) + (abs(z) > .999); w = 1.0 if edge >= 2 else 0
        if z < -.999: w = 1
        if z > .999 and (near(abs(x), .62, N[0]) or (near(y, .5, N[1]) and abs(x) < .62)): w = 1; c.data.vertices[i].co.z -= .011
        seams.append(w)
    bpy.data.objects.remove(unit); inflate(c, seams, 3.6); finish(c, cloth)
    pan = rounded("pan", (.47, .42, .035), (0, .235, -.062), .014, plastic)
    rear = rounded("kick", (.50, .026, .36), (0, -.292, .47), .012, plastic, taper=lambda x, y, z: (x, y + .05 * (abs(x) / .27) ** 2.4 * .7 - (z - .42) * .16, z))
    foot = rounded("beam", (.44, .09, .07), (0, -.17, .36), .02, plastic)
    return {"std_back": [b], "std_cushion": [c], "std_pan": [pan], "std_base": [rear, foot]}


def armrest(x):
    top = rounded("armtop", (.088, .46, .05), (x, -.01, .635), .021, vinyl, 4, lambda X, y, z: (x + (X - x) * (1 + .25 * smooth(.02, .16, y)), y, z - .02 * smooth(.12, .24, y) + .008 * smooth(-.05, -.22, y)))
    post = rounded("armpost", (.042, .30, .60), (x, -.05, .31), .014, plastic, 3, lambda X, y, z: (X, y * (1 + .25 * (z < .1)) + .03 * smooth(.5, .1, z), z))
    foot = rounded("armfoot", (.07, .36, .02), (x, -.04, .012), .008, plastic)
    return [top, post, foot, lathe("cup", .046, .008, (x, .165, .654), steel)]


# --- the recliner ---------------------------------------------------------------------------
def recliner():
    W, H0, H1 = .305, .42, 1.22
    def back(x, y, z):
        v = (z + 1) / 2; h = H0 + (H1 - H0) * v; w = W * (1 - .04 * smooth(.6, 1, v))
        corner = max(0, abs(x) - .6) / .4; h -= .08 * (1 - math.sqrt(max(0, 1 - corner ** 2))) * smooth(.45, 1, v)
        wing = .035 * abs(x) ** 2.4; front = .085 + wing + .035 * math.exp(-((h - .62) / .11) ** 2) + .05 * smooth(.96, 1.06, h); rear = -.07 + wing * .4 - .02 * math.sin(v * math.pi)
        return x * w, rear + (front - rear) * (y + 1) / 2, h
    N = (30, 4, 42); near = lambda a, k, n: abs(a - k) < 1.01 / n
    b = block("rback", (1, 1, 1), N, back); unit = block("unit", (1, 1, 1), N, lambda x, y, z: (x, y, z)); seams = []; lines = [(-1 + 2 * (h - H0) / (H1 - H0)) for h in (.70, .96)]
    for i, u in enumerate(unit.data.vertices):
        x, y, z = u.co; edge = (abs(x) > .999) + (abs(y) > .999) + (abs(z) > .999); w = 1.0 if edge >= 2 else 0
        if y < -.999: w = max(w, .35 if abs(x) < .92 and abs(z) < .92 else .8)
        if y < -.999 and near(z, .15, N[2]): w = 1
        if y > .999:
            for l in lines:
                if near(z, l, N[2]): w = 1; b.data.vertices[i].co.y -= .02
            if near(abs(x), .34, N[0]) and z < lines[1]: w = 1; b.data.vertices[i].co.y -= .014
        seams.append(w)
    bpy.data.objects.remove(unit); inflate(b, seams, 5.2, 24, .035, 9); finish(b, hide, .0026); turn(b, .34, -.2, .42); b.data.transform(Matrix.Translation((0, -.16, .01)))

    def seat(x, y, z):
        fall = .035 * smooth(.6, 1, y); return x * .292, .06 + y * .30, (.50 - fall if z > 0 else .33) if abs(z) > .999 else .33 + (.17 - fall) * (z + 1) / 2
    N2 = (28, 28, 5); c = block("rseat", (1, 1, 1), N2, seat); unit = block("unit", (1, 1, 1), N2, lambda x, y, z: (x, y, z)); seams = []
    for i, u in enumerate(unit.data.vertices):
        x, y, z = u.co; edge = (abs(x) > .999) + (abs(y) > .999) + (abs(z) > .999); w = 1.0 if edge >= 2 else 0
        if z < -.999: w = 1
        if z > .999 and (near(abs(x), .34, N2[0]) or near(y, -.1, N2[1])): w = 1; c.data.vertices[i].co.z -= .016
        seams.append(w)
    bpy.data.objects.remove(unit); inflate(c, seams, 5.0, 24, .035, 9); finish(c, hide, .0026)

    def rest(x, y, z): return x * .28, .19 + y * .19, z * .04         # footrest, hinged at its near edge
    N3 = (26, 18, 3); f = block("rest", (1, 1, 1), N3, rest); unit = block("unit", (1, 1, 1), N3, lambda x, y, z: (x, y, z)); seams = []
    for i, u in enumerate(unit.data.vertices):
        x, y, z = u.co; edge = (abs(x) > .999) + (abs(y) > .999) + (abs(z) > .999); w = 1.0 if edge >= 2 else 0
        if z < -.999: w = 1
        if z > .999 and near(abs(x), .34, N3[0]): w = 1; f.data.vertices[i].co.z -= .012
        seams.append(w)
    bpy.data.objects.remove(unit); inflate(f, seams, 4.6, 22, .03, 9); finish(f, hide, .002)
    skirt = rounded("skirt", (.56, .54, .27), (0, .03, .185), .02, hide); plate = rounded("plate", (.44, .28, .02), (0, .19, -.05), .008, plastic); feet = rounded("plinth", (.50, .46, .06), (0, .02, .03), .01, plastic)
    return {"rec_back": [b, c, skirt], "rec_rest": [f], "rec_pan": [plate], "rec_base": [feet]}


def console(x):                                                    # the wide arm between two recliners
    top = rounded("ctop", (.150, .60, .06), (x, .0, .635), .026, vinyl, 4); body = rounded("cbody", (.132, .56, .59), (x, -.01, .315), .016, hide)
    return [top, body, lathe("ccup", .046, .008, (x, .185, .662), steel), rounded("pad", (.05, .085, .006), (x, .06, .666), .002, plastic)]


PARTS = {**standard(), "arm": armrest(0), **recliner(), "console": console(0)}
made = {}
for name, obs in PARTS.items():
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs: o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    if len(obs) > 1: bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active; ob.name = ob.data.name = name; made[name] = ob
print("POLYS", {k: len(o.data.polygons) for k, o in made.items()})
bpy.ops.wm.save_as_mainfile(filepath=OUT)

if PREVIEW:                                                        # a studio shot of both seats, front and back
    HINGE, REST = Vector((0, -.20, .43)), Vector((0, .36, .40))
    def place(name, at, spin=0, local=Matrix()):
        o = made[name].copy(); scene.collection.objects.link(o); o.matrix_world = Matrix.Translation(at) @ Matrix.Rotation(spin, 4, "Z") @ local; return o
    tip = lambda a: Matrix.Translation(HINGE) @ Matrix.Rotation(a, 4, "X")
    for k, (spin, at) in enumerate([(math.pi, (-1.75, 0, 0)), (0, (-.35, 0, 0))]):
        for s in (0, 1):
            p = Vector(at) + Matrix.Rotation(spin, 3, "Z") @ Vector((s * .78 - .39, 0, 0)); fold = 1.2 if s else 0
            for n in ("std_back", "std_base"): place(n, p, spin)
            for n in ("std_cushion", "std_pan"): place(n, p, spin, tip(fold))
        for s in (0, 1, 2): place("arm", Vector(at) + Matrix.Rotation(spin, 3, "Z") @ Vector((s * .78 - .78, 0, 0)), spin)
    for spin, at in ((math.pi, (1.15, 0, 0)), (0, (2.2, 0, 0))):
        for n in ("rec_back", "rec_base"): place(n, at, spin)
        for n in ("rec_rest", "rec_pan"): place(n, at, spin, Matrix.Translation(REST) @ Matrix.Rotation(-.35, 4, "X"))
        for s in (-1, 1): place("console", Vector(at) + Vector((s * .39, 0, 0)), spin)
    for o in made.values(): o.hide_render = True
    floor = rounded("floor", (14, 14, .1), (0, 0, -.05), .01, material("floor", (.05, .05, .052), .7))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); scene.collection.objects.link(cam); cam.data.lens = 48; cam.location = (.6, -5.2, 2.05); cam.rotation_euler = (Vector((.25, 0, .58)) - cam.location).to_track_quat("-Z", "Y").to_euler(); scene.camera = cam
    for at, size, power, col in (((-3, -3, 3.4), 2, 170, (1, .86, .7)), ((4, -1.5, 3), 1.6, 120, (.75, .87, 1)), ((0, 2.6, 3.6), 3, 150, (1, .93, .85))):
        l = bpy.data.lights.new("l", "AREA"); l.size = size; l.energy = power; l.color = col; o = bpy.data.objects.new("l", l); o.location = at; o.rotation_euler = (Vector((0, 0, .5)) - Vector(at)).to_track_quat("-Z", "Y").to_euler(); scene.collection.objects.link(o)
    scene.world = bpy.data.worlds.new("w"); scene.world.color = (.01, .01, .012)
    scene.render.engine = "CYCLES"; scene.cycles.samples = 40; scene.cycles.use_denoising = True; scene.cycles.max_bounces = 5
    scene.view_settings.view_transform = "AgX"; scene.view_settings.exposure = .4; scene.render.resolution_x, scene.render.resolution_y = 1280, 640
    scene.render.filepath = PREVIEW; bpy.ops.render.render(write_still=True)
