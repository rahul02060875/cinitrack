"""Makes a .glb small for the web: names its materials, drops Blender's extra colours and stores numbers in fewer bytes.

    python tools/hall/pack.py <in.glb> <out.glb>
"""
import json, struct, sys

import numpy as np

SLOTS = {"arm": ["vinyl", "plastic", "steel"], "console": ["vinyl", "hide", "steel", "plastic"], "std_back": ["cloth"], "std_cushion": ["cloth"], "std_pan": ["plastic"], "std_base": ["plastic"],
         "rec_back": ["hide"], "rec_rest": ["hide"], "rec_pan": ["plastic"], "rec_base": ["plastic"]}
TYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def pack(source, target):
    data = open(source, "rb").read(); n = struct.unpack("<I", data[12:16])[0]; doc = json.loads(data[20:20 + n]); blob = data[28 + n:]

    def read(i):
        a = doc["accessors"][i]; v = doc["bufferViews"][a["bufferView"]]; w = WIDTH[a["type"]]
        x = np.frombuffer(blob, TYPES[a["componentType"]], a["count"] * w, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, w)
        return x / np.iinfo(x.dtype).max if a.get("normalized") else x

    out, views, accessors, materials = bytearray(), [], [], {}

    def write(x, kind, normalized=False, index=False, bounds=False):
        while len(out) % 4: out.append(0)
        raw = x if index or x.dtype == np.float32 or x.shape[1] * x.itemsize % 4 == 0 else np.pad(x, ((0, 0), (0, 4 // x.itemsize - x.shape[1] % (4 // x.itemsize))))
        views.append({"buffer": 0, "byteOffset": len(out), "byteLength": raw.nbytes, "target": 34963 if index else 34962, **({} if index else {"byteStride": raw.shape[1] * raw.itemsize})}); out.extend(raw.tobytes())
        code = next(k for k, t in TYPES.items() if t == x.dtype.type)
        accessors.append({"bufferView": len(views) - 1, "componentType": code, "count": len(x), "type": kind, **({"normalized": True} if normalized else {}), **({"min": x.min(0).tolist(), "max": x.max(0).tolist()} if bounds else {})}); return len(accessors) - 1

    names = {node["mesh"]: node["name"] for node in doc["nodes"] if "mesh" in node}
    for i, mesh in enumerate(doc["meshes"]):
        slots = SLOTS.get(names[i]) or [names[i].split("_")[-1]]
        for k, p in enumerate(mesh["primitives"]):
            a = p["attributes"]; new = {"POSITION": write(read(a["POSITION"]).astype(np.float32), "VEC3", bounds=True)}
            new["NORMAL"] = write(np.round(np.clip(read(a["NORMAL"]), -1, 1) * 127).astype(np.int8), "VEC3", True)
            if "TEXCOORD_0" in a: new["TEXCOORD_0"] = write(read(a["TEXCOORD_0"]).astype(np.float32), "VEC2")
            for light in ("_LIGHT", "_OPEN"):
                if light in a: new[light] = write(np.round(np.clip(read(a[light]), 0, 1) * 65535).astype(np.uint16), "VEC4", True)
            faces = read(p["indices"]); p["indices"] = write(faces.astype(np.uint16 if faces.max() < 65535 else np.uint32), "SCALAR", index=True)
            p["attributes"] = new; p["material"] = materials.setdefault(slots[k], len(materials))
    while len(out) % 4: out.append(0)
    doc.update(accessors=accessors, bufferViews=views, buffers=[{"byteLength": len(out)}], materials=[{"name": m} for m in materials], extensionsUsed=["KHR_mesh_quantization"], extensionsRequired=["KHR_mesh_quantization"])
    for extra in ("images", "textures", "samplers"): doc.pop(extra, None)
    text = json.dumps(doc, separators=(",", ":")).encode(); text += b" " * (-len(text) % 4)
    with open(target, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(out)) + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(out), b"BIN\0") + out)
    print("PACKED", target, (28 + len(text) + len(out)) // 1024, "KB", flush=True)


if __name__ == "__main__":
    pack(*sys.argv[1:3])
