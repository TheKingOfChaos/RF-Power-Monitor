"""Turn a KiCad GLB from glTF's Y-up into Z-up, so the board lies flat in Z-up viewers (the Adom wiki).

kicad-cli exports the board with its thin axis on Y. This wraps the scene's root nodes in one node rotated
+90 degrees about X (Y becomes Z, the top side faces +Z); the meshes are not touched. A file that already
has the wrapper node is left as it is, so running it twice does no harm.

usage: python3 kicad/tools/glb_zup.py <in.glb> [<out.glb>]     (default: rewrite in.glb in place)
"""
import json
import math
import struct
import sys

WRAPPER = "z-up"


def main():
    src = sys.argv[1]
    dst = sys.argv[2] if len(sys.argv) > 2 else src
    data = open(src, "rb").read()
    magic, _version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        sys.exit(f"ERROR: {src} is not a GLB file")
    chunks, off = [], 12
    while off < length:
        clen, ctype = struct.unpack_from("<I4s", data, off)
        chunks.append([ctype, data[off + 8:off + 8 + clen]])
        off += 8 + clen
    if chunks[0][0] != b"JSON":
        sys.exit(f"ERROR: {src} has no JSON chunk first")
    gltf = json.loads(chunks[0][1].rstrip(b" \0"))
    scene = gltf["scenes"][gltf.get("scene", 0)]
    nodes = gltf.setdefault("nodes", [])
    if len(scene["nodes"]) == 1 and nodes[scene["nodes"][0]].get("name") == WRAPPER:
        print(f"OK: {dst}: already Z-up")
        if dst != src:
            open(dst, "wb").write(data)
        return
    h = math.sqrt(0.5)
    nodes.append({"name": WRAPPER, "rotation": [h, 0, 0, h], "children": scene["nodes"]})
    scene["nodes"] = [len(nodes) - 1]
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    chunks[0][1] = js
    body = b"".join(struct.pack("<I4s", len(c), t) + c for t, c in chunks)
    open(dst, "wb").write(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
    print(f"OK: {dst}: rotated to Z-up")


if __name__ == "__main__":
    main()
