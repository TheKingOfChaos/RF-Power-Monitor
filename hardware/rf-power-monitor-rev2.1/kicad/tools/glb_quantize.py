"""Shrink a KiCad GLB with KHR_mesh_quantization: positions to 16-bit, normals to 8-bit and merges KiCad's per-face primitives.

kicad-cli writes 32-bit float positions and normals. With the solder mask, silkscreen and pads included the board
is over the size the Adom wiki's 3D viewer loads by itself. Each mesh's positions are stored as normalized int16 in
its own bounding box, and a child node carries the box's centre and scale; normals become normalized int8. Three.js
(the wiki viewer) and other glTF loaders read KHR_mesh_quantization without a decoder. Resolution: 1/65535 of
each mesh's size (about 1.5 um on the 100 mm board). A file that already uses the extension is left as it is.

usage: python3 kicad/tools/glb_quantize.py <in.glb> [<out.glb>]     (default: rewrite in.glb in place)
"""
import json
import struct
import sys

import numpy as np

EXT = "KHR_mesh_quantization"
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_glb(path):
    data = open(path, "rb").read()
    magic, _v, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        sys.exit(f"ERROR: {path} is not a GLB file")
    chunks, off = {}, 12
    while off < length:
        clen, ctype = struct.unpack_from("<I4s", data, off)
        chunks[ctype] = data[off + 8:off + 8 + clen]
        off += 8 + clen
    return json.loads(chunks[b"JSON"].rstrip(b" \0")), chunks.get(b"BIN\0", b""), data


def accessor_array(g, binc, ai):
    a = g["accessors"][ai]
    bv = g["bufferViews"][a["bufferView"]]
    dt = np.dtype(CT[a["componentType"]])
    n, k = a["count"], NC[a["type"]]
    start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride", 0) or dt.itemsize * k
    raw = np.frombuffer(binc, dtype=np.uint8, count=stride * (n - 1) + dt.itemsize * k, offset=start)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(n, dt.itemsize * k), strides=(stride, 1))
    return np.ascontiguousarray(rows).view(dt).reshape(n, k) if k > 1 else np.ascontiguousarray(rows).view(dt).reshape(n)


def main():
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src
    g, binc, data = read_glb(src)
    if EXT in g.get("extensionsUsed", []):
        print(f"OK: {dst}: already quantized")
        if dst != src:
            open(dst, "wb").write(data)
        return
    out = bytearray()
    views, accs = [], []

    def add(arr, ctype, atype, target, extra=None):
        while len(out) % 4:
            out.append(0)
        b = arr.tobytes()
        views.append({"buffer": 0, "byteOffset": len(out), "byteLength": len(b), **({"target": target} if target else {})})
        out.extend(b)
        acc = {"bufferView": len(views) - 1, "componentType": ctype, "count": int(arr.shape[0]), "type": atype}
        acc.update(extra or {})
        accs.append(acc)
        return len(accs) - 1

    def add_vec3_stride4(arr, ctype, target, extra):
        # int8/int16 VEC3 vertex attributes must keep each element 4-byte aligned: pad to 4 components
        pad = np.zeros((arr.shape[0], 4), dtype=arr.dtype)
        pad[:, :3] = arr
        idx = add(pad, ctype, "VEC3", target, extra)
        views[-1]["byteStride"] = pad.dtype.itemsize * 4
        return idx

    copied = {}

    def copy_acc(ai, target=None):
        if ai not in copied:
            a = g["accessors"][ai]
            arr = accessor_array(g, binc, ai)
            extra = {k: a[k] for k in ("min", "max", "normalized") if k in a}
            copied[ai] = add(arr, a["componentType"], a["type"], target, extra)
        return copied[ai]

    mesh_box = {}
    for mi, mesh in enumerate(g["meshes"]):
        pos = [accessor_array(g, binc, ai) for ai in {p["attributes"]["POSITION"] for p in mesh["primitives"]}]
        allp = np.concatenate(pos)
        lo, hi = allp.min(0), allp.max(0)
        centre = (lo + hi) / 2
        half = np.maximum((hi - lo) / 2, 1e-9)
        mesh_box[mi] = (centre, half)
        # KiCad writes one primitive per face group (21 000 on this board), which makes the JSON larger than the
        # geometry; primitives with the same material and mode, POSITION/NORMAL only and indexed, become one
        groups, keep = {}, []
        for p in mesh["primitives"]:
            if set(p["attributes"]) <= {"POSITION", "NORMAL"} and "indices" in p and "targets" not in p:
                groups.setdefault((p.get("material"), p.get("mode", 4), "NORMAL" in p["attributes"]), []).append(p)
            else:
                keep.append(p)
        new_prims = []
        for (mat, mode, has_n), prims in groups.items():
            vbase, pos_l, nrm_l, idx_l = {}, [], [], []
            nverts = 0
            for p in prims:
                key = (p["attributes"]["POSITION"], p["attributes"].get("NORMAL"))
                if key not in vbase:
                    vbase[key] = nverts
                    pa = accessor_array(g, binc, key[0])
                    pos_l.append(pa)
                    if has_n:
                        nrm_l.append(accessor_array(g, binc, key[1]))
                    nverts += len(pa)
                idx_l.append(accessor_array(g, binc, p["indices"]).astype(np.uint32) + vbase[key])
            pa = np.concatenate(pos_l)
            q = np.clip(np.round((pa - centre) / half * 32767), -32767, 32767).astype(np.int16)
            attrs = {"POSITION": add_vec3_stride4(q, 5122, 34962, {
                "normalized": True, "min": q.min(0).tolist(), "max": q.max(0).tolist()})}
            if has_n:
                nrm = np.concatenate(nrm_l)
                ln = np.linalg.norm(nrm, axis=1, keepdims=True)
                nrm = nrm / np.where(ln > 0, ln, 1)
                attrs["NORMAL"] = add_vec3_stride4(np.round(nrm * 127).astype(np.int8), 5120, 34962, {"normalized": True})
            idx = np.concatenate(idx_l)
            if nverts <= 65535:
                ia = add(idx.astype(np.uint16), 5123, "SCALAR", 34963)
            else:
                ia = add(idx, 5125, "SCALAR", 34963)
            prim = {"attributes": attrs, "indices": ia, "mode": mode}
            if mat is not None:
                prim["material"] = mat
            new_prims.append(prim)
        for p in keep:
            attrs = {}
            for k, ai in p["attributes"].items():
                if k == "POSITION":
                    pa = accessor_array(g, binc, ai)
                    q = np.clip(np.round((pa - centre) / half * 32767), -32767, 32767).astype(np.int16)
                    attrs[k] = add_vec3_stride4(q, 5122, 34962, {
                        "normalized": True, "min": q.min(0).tolist(), "max": q.max(0).tolist()})
                else:
                    attrs[k] = copy_acc(ai, 34962)
            p["attributes"] = attrs
            if "indices" in p:
                p["indices"] = copy_acc(p["indices"], 34963)
            new_prims.append(p)
        mesh["primitives"] = new_prims

    # the dequantization transform goes on a child node that takes over the mesh
    for node in list(g["nodes"]):
        if "mesh" in node:
            centre, half = mesh_box[node["mesh"]]
            child = {"mesh": node.pop("mesh"), "translation": centre.tolist(), "scale": half.tolist()}  # int16 normalized reads as -1..1
            g["nodes"].append(child)
            node.setdefault("children", []).append(len(g["nodes"]) - 1)

    # accessors outside the meshes (animations, skins) keep their data
    for key, holder in (("animations", "samplers"),):
        for anim in g.get(key, []):
            for s in anim.get(holder, []):
                s["input"] = copy_acc(s["input"])
                s["output"] = copy_acc(s["output"])

    g["accessors"], g["bufferViews"] = accs, views
    while len(out) % 4:
        out.append(0)
    g["buffers"] = [{"byteLength": len(out)}]
    g.setdefault("extensionsUsed", []).append(EXT)
    g.setdefault("extensionsRequired", []).append(EXT)
    js = json.dumps(g, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<I4s", len(js), b"JSON") + js + struct.pack("<I4s", len(out), b"BIN\0") + bytes(out)
    open(dst, "wb").write(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
    print(f"OK: {dst}: quantized, {len(data) / 1e6:.1f} -> {(12 + len(body)) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
