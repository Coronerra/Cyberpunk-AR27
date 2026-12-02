"""Gate 0 tool: add a fixed local rotation to one bone in every animation of a WolvenKit-exported .anims.glb.

Edits the rotation keyframes in place (same accessor sizes), so the file layout WolvenKit wrote is kept.

Usage:
  python glb_bone_offset.py <in.glb> <out.glb> --bone RightArm --axis z --deg 45 [--only name1,name2]
"""
import argparse
import json
import math
import struct

import numpy as np

COMP = {5126: (np.float32, 4), 5122: (np.int16, 2), 5123: (np.uint16, 2), 5120: (np.int8, 1), 5121: (np.uint8, 1)}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def read_glb(path):
    data = open(path, "rb").read()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF" and version == 2, "not a glTF 2 binary"
    off = 12
    js = bin_ = None
    while off < length:
        clen, ctype = struct.unpack_from("<I4s", data, off)
        chunk = data[off + 8: off + 8 + clen]
        if ctype == b"JSON":
            js = json.loads(chunk.decode("utf-8"))
        elif ctype == b"BIN\x00":
            bin_ = bytearray(chunk)
        off += 8 + clen
    return js, bin_


def write_glb(path, js, bin_):
    j = json.dumps(js, separators=(",", ":")).encode("utf-8")
    j += b" " * ((4 - len(j) % 4) % 4)
    b = bytes(bin_) + b"\x00" * ((4 - len(bin_) % 4) % 4)
    total = 12 + 8 + len(j) + 8 + len(b)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<I4s", len(j), b"JSON") + j)
        f.write(struct.pack("<I4s", len(b), b"BIN\x00") + b)


def accessor_view(js, bin_, idx):
    acc = js["accessors"][idx]
    bv = js["bufferViews"][acc["bufferView"]]
    dtype, size = COMP[acc["componentType"]]
    n = NCOMP[acc["type"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride", size * n)
    assert stride == size * n, "interleaved accessors not handled"
    arr = np.frombuffer(bin_, dtype=dtype, count=acc["count"] * n, offset=start).reshape(acc["count"], n)
    return acc, arr, start


def qmul(a, b):
    # glTF quaternions are (x, y, z, w)
    ax, ay, az, aw = a.T
    bx, by, bz, bw = b
    return np.stack([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ], axis=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--bone", default="RightArm")
    ap.add_argument("--axis", default="z", choices="xyz")
    ap.add_argument("--deg", type=float, default=45.0)
    ap.add_argument("--only", default="")
    a = ap.parse_args()

    js, bin_ = read_glb(a.inp)
    nodes = [n.get("name") for n in js["nodes"]]
    if a.bone not in nodes:
        raise SystemExit(f"bone {a.bone} not in nodes; first nodes: {nodes[:20]}")
    node = nodes.index(a.bone)
    half = math.radians(a.deg) / 2
    v = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[a.axis]
    dq = np.array([v[0] * math.sin(half), v[1] * math.sin(half), v[2] * math.sin(half), math.cos(half)])
    only = {s for s in a.only.split(",") if s}

    done, missing = [], []
    for anim in js.get("animations", []):
        name = anim.get("name", "?")
        if only and name not in only:
            continue
        ch = [c for c in anim["channels"] if c["target"].get("node") == node and c["target"]["path"] == "rotation"]
        if not ch:
            missing.append(name)
            continue
        smp = anim["samplers"][ch[0]["sampler"]]
        acc, arr, start = accessor_view(js, bin_, smp["output"])
        if acc["componentType"] != 5126:
            raise SystemExit(f"{name}: rotation accessor is not float ({acc['componentType']})")
        new = qmul(arr.astype(np.float64), dq).astype(np.float32)
        bin_[start:start + new.nbytes] = new.tobytes()
        if "min" in acc or "max" in acc:  # glTF validators check these bounds
            acc["min"] = [float(x) for x in new.min(axis=0)]
            acc["max"] = [float(x) for x in new.max(axis=0)]
        done.append(f"{name} ({acc['count']} keys)")
    write_glb(a.out, js, bin_)
    print(f"bone {a.bone}: +{a.deg} deg about local {a.axis} in {len(done)} animations")
    for d in done:
        print("  ok  ", d)
    for m in missing:
        print("  NO CHANNEL (left unchanged):", m)


if __name__ == "__main__":
    main()
