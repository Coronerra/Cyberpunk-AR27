"""FAB (SMPL) results -> one Cyberpunk 2077 animation, written as a WolvenKit-style .anims.glb that replaces one
clip of a vanilla .anims (import with tools/wk_import_anims.fsx, pack with the WolvenKit CLI).

Method copied from AR27 (C:\\Users\\windows\\Desktop\\Video Converter\\tools\\retarget.py, read only): SMPL world
rotations -> per-bone world deltas; limbs aligned from the target's rest direction to SMPL's T-pose direction
(the A-pose vs T-pose difference); spine/neck/clavicles/feet keep the target's own rest shape; clip-wide level
from planted feet and facing turned forward; horizontal foot lock, ground snap, airborne lift for hops; resample
to 30 fps; optional loop blend.

Frames: the work is done in AR27's frame S (X right, Y forward, Z up). The glb is glTF G (X right, Y up, Z back;
the character faces -Z). K maps S -> G. Local rotations are the same in both (only the world frame changes).

Usage:
  python retarget_cp77.py <fab.pkl> <template.anims.glb> <clip name[,clip name...]> <out.glb> [--loop-blend 0.5]
         [--sheet out.png]
<template.anims.glb>: WolvenKit export of the vanilla .anims (gives the skeleton and the target clip's extras).
"""
import argparse
import json
import os
import pickle
import struct
import sys

import numpy as np
from scipy.spatial.transform import Rotation as R, Slerp

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import glb_bone_offset as glb  # noqa: E402

# Set by Cyberpunk AR27 (cp_pipeline.apply_fab_env) from the AR27 folder before this module is used; no built-in paths.
FAB_REPO = os.environ.get("FAB_REPO", "")

# AR27 frames: SMPL body -> S, camera -> S (subject facing the camera)
M = np.array([[-1, 0, 0], [0, 0, 1], [0, 1, 0]], float)
P = np.array([[-1, 0, 0], [0, 0, -1], [0, -1, 0]], float)
K = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)      # S -> glTF G
KR, KRi = R.from_matrix(K), R.from_matrix(K.T)

SMPL_PARENTS = [-1, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 9, 12, 13, 14, 16, 17, 18, 19, 20, 21]

# CP77 bone -> (SMPL joint, CP77 child for the rest direction, SMPL child for the T-pose direction).
# child None: no alignment, the bone keeps CP77's own rest shape and only gets the person's movement (AR27 rule:
# align only limbs; spine/neck/clavicles/feet differ by anatomy, aligning them gave sway-back and shrugs).
# CP77 has 4 spine bones and 2 neck bones; the extra one copies its parent's motion (rest local in between).
MAP = {
    "Hips": (0, None, None),
    "Spine": (3, None, None), "Spine1": (6, None, None), "Spine2": (9, None, None), "Spine3": (9, None, None),
    "Neck": (12, None, None), "Neck1": (12, None, None), "Head": (15, None, None),
    "LeftShoulder": (13, None, None), "RightShoulder": (14, None, None),
    "LeftArm": (16, "LeftForeArm", 18), "RightArm": (17, "RightForeArm", 19),
    "LeftForeArm": (18, "LeftHand", 20), "RightForeArm": (19, "RightHand", 21),
    "LeftHand": (20, "LeftHandMiddle1", 22), "RightHand": (21, "RightHandMiddle1", 23),
    "LeftUpLeg": (1, "LeftLeg", 4), "RightUpLeg": (2, "RightLeg", 5),
    "LeftLeg": (4, "LeftFoot", 7), "RightLeg": (5, "RightFoot", 8),
    "LeftFoot": (7, None, None), "RightFoot": (8, None, None),
}
FEET = ["LeftHeel", "RightHeel", "LeftToeBase", "RightToeBase"]
FOOT_FLAT = {"LeftFoot": (7, 0, 1), "RightFoot": (8, 2, 3)}   # bone: (SMPL ankle, FAB heel, toe contact channel)
ROOT_MOVER = "Hips"


# ---------------- skeleton from the WolvenKit glb ----------------
def load_glb_skeleton(path):
    js, bin_ = glb.read_glb(path)
    nodes = js["nodes"]
    joints = js["skins"][0]["joints"]
    par_node = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            par_node[c] = i
    jset = set(joints)
    # order bones so parents come first
    order, seen = [], set()

    def visit(i):
        if i in seen:
            return
        p = par_node.get(i)
        if p in jset:
            visit(p)
        seen.add(i)
        order.append(i)
    for j in joints:
        visit(j)
    names = [nodes[i]["name"] for i in order]
    pos = {i: k for k, i in enumerate(order)}
    parents = [pos.get(par_node.get(i), -1) for i in order]
    rest_t = np.array([nodes[i].get("translation", [0, 0, 0]) for i in order], float)
    rest_q = R.from_quat(np.array([nodes[i].get("rotation", [0, 0, 0, 1]) for i in order], float))
    # world transform of the non-joint ancestors (the "Armature" node) -> part of the root's frame
    top = []
    for i in order:
        p, chain = par_node.get(i), []
        while p is not None and p not in jset:
            chain.append(p)
            p = par_node.get(p)
        top.append(chain)
    for k, chain in enumerate(top):
        for a in chain:
            n = nodes[a]
            if any(abs(v) > 1e-6 for v in n.get("translation", [0, 0, 0])) or \
               any(abs(v - w) > 1e-6 for v, w in zip(n.get("rotation", [0, 0, 0, 1]), [0, 0, 0, 1])):
                raise SystemExit(f"non-identity armature node {n.get('name')}: not handled")
    return js, bin_, names, parents, rest_t, rest_q, order


def fk_world(parents, loc_t, loc_q):
    F, B = loc_t.shape[:2]
    wp = np.zeros((F, B, 3))
    wq = [None] * B
    for b in range(B):
        pb = parents[b]
        if pb < 0:
            wq[b], wp[:, b] = loc_q[b], loc_t[:, b]
        else:
            wq[b] = wq[pb] * loc_q[b]
            wp[:, b] = wp[:, pb] + wq[pb].apply(loc_t[:, b])
    return wp, wq


# ---------------- SMPL / FAB (copied from AR27, single person) ----------------
def load_smpl_rest_joints():
    repo = os.environ.get("FAB_REPO") or FAB_REPO
    home = os.environ.get("FAB_HOME", "")
    if not repo or not home:
        raise RuntimeError("FAB_REPO / FAB_HOME are not set. Cyberpunk AR27 sets them from your AR27 folder "
                           "(config.json 'toolchain_root'); when running retarget_cp77.py by hand, set both first.")
    sys.path.insert(0, repo)
    from bench.body_models import load_smpl_pkl
    smpl_dir = os.path.join(home, "body_models", "smpl")
    m = load_smpl_pkl(os.path.join(smpl_dir, "SMPL_NEUTRAL.pkl"))
    return np.asarray(m["J_regressor"] @ m["v_template"], float)


def load_fab(path, person=None):
    """The chosen person (None: lowest track id per frame, one-person clips) -> pose (T,24,3), fps, contacts (T,16),
    cam_t (T,3). Missed frames between seen ones are slerp-filled (AR27)."""
    import cp_people
    with open(path, "rb") as f:
        r = pickle.load(f)
    chosen, seen = cp_people.choose(r["frames"], float(r["fps"]), person)
    poses, contacts, cam_t = [], [], []
    for p in chosen:
        poses.append(p.get("smpl_pose_smoothed", p["smpl_pose"]))
        contacts.append(p.get("contact_video", p.get("contact", np.zeros(16))))
        cam_t.append(p.get("cam_t_smoothed", p.get("cam_t", np.zeros(3))))
    poses, cam_t = np.array(poses, float).reshape(-1, 24, 3), np.array(cam_t, float)
    T = len(poses)
    if 1 < len(seen) < T:
        sa = np.array(seen)
        inner = np.setdiff1d(np.arange(sa[0], sa[-1] + 1), sa)
        if len(inner):
            for j in range(24):
                poses[inner, j] = Slerp(sa, R.from_rotvec(poses[sa, j]))(inner).as_rotvec()
            for k in range(3):
                cam_t[inner, k] = np.interp(inner, sa, cam_t[sa, k])
    return poses, float(r["fps"]), np.array(contacts, float), cam_t


def fk_rot(local):
    world = [None] * 24
    for j in range(24):
        world[j] = local[j] if SMPL_PARENTS[j] < 0 else world[SMPL_PARENTS[j]] * local[j]
    return world


def _perp(a):
    p = np.cross(a, [1, 0, 0])
    if np.linalg.norm(p) < 1e-6:
        p = np.cross(a, [0, 1, 0])
    return p / np.linalg.norm(p)


def min_rot(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(np.dot(a, b))
    s = np.linalg.norm(v)
    if s < 1e-9:
        return R.identity() if c > 0 else R.from_rotvec(np.pi * _perp(a))
    return R.from_rotvec(v / s * np.arctan2(s, c))


def planted_mask(p, on=0.6, off=0.4):
    m = np.zeros(len(p), bool)
    state = False
    for i, v in enumerate(p):
        state = v > on if not state else v > off
        m[i] = state
    return m


def foot_lock_offsets(wp, contact, idx, smooth_sigma=1.5):
    T = wp.shape[0]
    masks = {bn: planted_mask(np.minimum(contact[:, h], contact[:, t])) for bn, (_, h, t) in FOOT_FLAT.items()}
    weights = {bn: np.minimum(contact[:, h], contact[:, t]) for bn, (_, h, t) in FOOT_FLAT.items()}
    off = np.zeros((T, 2))
    anchor, cur = {}, np.zeros(2)
    for f in range(T):
        num, den = np.zeros(2), 0.0
        for bn in FOOT_FLAT:
            p = wp[f, idx[bn], :2]
            if masks[bn][f]:
                if bn in anchor:
                    w = max(weights[bn][f], 1e-3)
                    num += w * (anchor[bn] - p)
                    den += w
            else:
                anchor.pop(bn, None)
        if den > 0:
            cur = num / den
        for bn in FOOT_FLAT:
            if masks[bn][f] and bn not in anchor:
                anchor[bn] = wp[f, idx[bn], :2] + cur
        off[f] = cur
    if smooth_sigma > 0:
        r = int(3 * smooth_sigma)
        k = np.exp(-0.5 * (np.arange(-r, r + 1) / smooth_sigma) ** 2)
        k /= k.sum()
        pad = np.pad(off, ((r, r), (0, 0)), mode="edge")
        off = np.stack([np.convolve(pad[:, i], k, mode="valid") for i in range(2)], 1)
    return off


def airborne_lift(dz_snap, cam_t, contact, cam_to_world, max_lift=0.85):
    """Extra hip height (m) while no foot is planted (hops). See AR27 retarget.airborne_lift."""
    T = len(dz_snap)
    e = cam_to_world.apply(cam_t)[:, 2] - dz_snap
    planted = np.minimum(contact[:, [0, 2]], contact[:, [1, 3]]).max(1)
    grounded = planted >= 0.5
    if grounded.sum() < 2 or grounded.all():
        return np.zeros(T), np.zeros(T)
    t = np.arange(T)
    base = np.interp(t, t[grounded], e[grounded])
    w = np.clip((0.5 - planted) / 0.3, 0, 1)
    k = np.exp(-0.5 * (np.arange(-4, 5) / 1.5) ** 2)
    k /= k.sum()
    w = np.convolve(np.pad(w, 4, mode="edge"), k, mode="valid")
    return np.clip(e - base, 0, max_lift) * w, w


def feet_up(D, contact):
    ups, wts = [], []
    for bn, (j, heel, toe) in FOOT_FLAT.items():
        w = np.minimum(contact[:, heel], contact[:, toe])
        ups.append(D[j].apply([0, 0, 1]) * w[:, None])
        wts.append(w)
    wsum = float(np.sum(wts))
    return np.sum(ups, axis=(0, 1)) / max(wsum, 1e-9), wsum


def blend_to_start(out_q, out_t, k):
    F = out_t.shape[0]
    k = min(k, F - 1)
    if k <= 0:
        return out_q, out_t
    w = np.zeros(F)
    s = np.arange(1, k + 1) / k
    w[F - k:] = s * s * (3 - 2 * s)
    new_q = []
    for q in out_q:
        a = q.as_quat()
        b = np.repeat(a[:1], F, 0)
        b[(a * b).sum(1) < 0] *= -1
        m = (1 - w)[:, None] * a + w[:, None] * b
        new_q.append(R.from_quat(m / np.linalg.norm(m, axis=1, keepdims=True)))
    return new_q, (1 - w)[:, None, None] * out_t + w[:, None, None] * out_t[:1]


def smooth(x, sigma):
    """Gaussian smooth along axis 0 (edges held)."""
    if sigma <= 0:
        return x
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(x, ((r, r),) + ((0, 0),) * (x.ndim - 1), mode="edge")
    flat = pad.reshape(pad.shape[0], -1)
    out = np.stack([np.convolve(flat[:, c], k, mode="valid") for c in range(flat.shape[1])], 1)
    return out.reshape((x.shape[0],) + x.shape[1:])


# ---------------- ported from AR27 (retarget.py): shoulders, hand-to-head IK, hands and fingers ----------------
# These work on glTF world positions/rotations (fk_world with the root's G-local rotation): Y is up.
UP_G = np.array([0, 1.0, 0])
CLAVICLES = {"R": ("RightShoulder", "RightArm", "RightForeArm"), "L": ("LeftShoulder", "LeftArm", "LeftForeArm")}
ARMS = {"R": ("RightArm", "RightForeArm", "RightHand", 21), "L": ("LeftArm", "LeftForeArm", "LeftHand", 20)}
# per side: thumb (palm bone, 1, 2), then index..pinky (1, 2, 3); the palm bones of the four fingers stay at rest
FINGER_NAMES = {s: [f"{s}InHandThumb", f"{s}HandThumb1", f"{s}HandThumb2"]
                + [f"{s}Hand{f}{k}" for f in ("Index", "Middle", "Ring", "Pinky") for k in (1, 2, 3)]
                for s in ("Left", "Right")}
FINGER_NAMES = {"L": FINGER_NAMES["Left"], "R": FINGER_NAMES["Right"]}
HAND_BONE = {"L": "LeftHand", "R": "RightHand"}


def shoulder_rhythm(parents, rest_t, rest_q, idx, loc_q, start=30.0, ratio=0.3, cap=35.0, floor_deg=0.0):
    """Raising an arm past `start` deg also lifts the clavicle (`ratio` deg per deg, up to `cap`); the upper arm
    keeps its world rotation. AR27 in-game run 4 (sunken shoulders on raised arms).
    Resting floor (AR27 run 6; CP77: Coronerra 2026-12-02, "square in the video but hang low"): the clavicle's elevation
    above the torso's horizontal never goes below the game's own rest elevation + floor_deg. SMPL's rest has raised
    collarbones, so relaxed arms pulled CP77's clavicles ~20 deg below their rest line (sloped shoulders).
    floor_deg=None: no floor."""
    T = len(loc_q[0])
    B = len(parents)
    _, wq = fk_world(parents, np.zeros((T, B, 3)), loc_q)
    _, rq = fk_world(parents, rest_t[None], [rest_q[b:b + 1] for b in range(B)])
    sp = idx["Spine3"]
    up = (wq[sp] * rq[sp][0].inv()).apply(UP_G)
    report = {}
    for side, (cl, ua, fa) in CLAVICLES.items():
        c, u = idx[cl], idx[ua]
        arm = wq[u].apply(np.repeat((rest_t[idx[fa]] / np.linalg.norm(rest_t[idx[fa]]))[None], T, 0))
        elev = np.degrees(np.arccos(np.clip((arm * -up).sum(1), -1, 1)))
        lift = np.clip((elev - start) * ratio, 0, cap)
        clen = np.linalg.norm(rest_t[u])
        cdir = wq[c].apply(np.repeat((rest_t[u] / clen)[None], T, 0))
        axis = np.cross(cdir, up)
        axis /= np.maximum(np.linalg.norm(axis, axis=1, keepdims=True), 1e-9)
        if floor_deg is not None:
            rest_dir = rq[c][0].apply(rest_t[u] / clen)
            e_rest = np.degrees(np.arcsin(np.clip(rest_dir @ UP_G, -1, 1)))
            e_cur = np.degrees(np.arcsin(np.clip((cdir * up).sum(1), -1, 1)))
            lift = np.maximum(lift, (e_rest + floor_deg) - e_cur)
        new_c = R.from_rotvec(axis * np.radians(lift)[:, None]) * wq[c]
        loc_q[c] = wq[parents[c]].inv() * new_c
        loc_q[u] = new_c.inv() * wq[u]
        report[side] = (float(elev.max()), float(lift.max()))
    return report


def smpl_positions(W, Js):
    T = len(W[0])
    Pp = np.zeros((T, 24, 3))
    for j in range(1, 24):
        pj = SMPL_PARENTS[j]
        Pp[:, j] = Pp[:, pj] + W[pj].apply(Js[j] - Js[pj])
    return Pp


def _any_perp(u):
    p = np.cross(u, UP_G)
    bad = np.linalg.norm(p, axis=1) < 1e-6
    p[bad] = np.cross(u[bad], np.array([1.0, 0, 0]))
    return p / np.linalg.norm(p, axis=1, keepdims=True)


def two_bone_ik(S, E, H, Tg):
    a = np.linalg.norm(E - S, axis=1)
    b = np.linalg.norm(H - E, axis=1)
    d_vec = Tg - S
    d = np.clip(np.linalg.norm(d_vec, axis=1), np.abs(a - b) + 1e-4, a + b - 1e-4)
    u = d_vec / np.maximum(np.linalg.norm(d_vec, axis=1, keepdims=True), 1e-9)
    side = (E - S) - ((E - S) * u).sum(1, keepdims=True) * u
    n = np.linalg.norm(side, axis=1, keepdims=True)
    v = np.where(n > 1e-6, side / np.maximum(n, 1e-9), _any_perp(u))
    cosA = np.clip((a * a + d * d - b * b) / (2 * a * d), -1, 1)
    sinA = np.sqrt(1 - cosA * cosA)
    return S + a[:, None] * (cosA[:, None] * u + sinA[:, None] * v), S + d[:, None] * u


def min_rot_batch(a, b):
    a = a / np.linalg.norm(a, axis=1, keepdims=True)
    b = b / np.linalg.norm(b, axis=1, keepdims=True)
    v = np.cross(a, b)
    s = np.linalg.norm(v, axis=1)
    ang = np.arctan2(s, (a * b).sum(1))
    axis = np.where(s[:, None] > 1e-9, v / np.maximum(s[:, None], 1e-12), 0.0)
    return R.from_rotvec(axis * ang[:, None])


def arm_to(parents, loc_q, idx, wp, wq, side, Tg):
    ua, fa, hd, _ = ARMS[side]
    S, E, H = wp[:, idx[ua]], wp[:, idx[fa]], wp[:, idx[hd]]
    E2, H2 = two_bone_ik(S, E, H, Tg)
    r1 = min_rot_batch(E - S, E2 - S)
    q_ua = r1 * wq[idx[ua]]
    h_after = E2 + r1.apply(H - E)
    r2 = min_rot_batch(h_after - E2, H2 - E2)
    q_fa = r2 * r1 * wq[idx[fa]]
    loc_q[idx[ua]] = wq[parents[idx[ua]]].inv() * q_ua
    loc_q[idx[fa]] = q_ua.inv() * q_fa
    loc_q[idx[hd]] = q_fa.inv() * wq[idx[hd]]


def hand_head_ik(parents, loc_t, loc_q, idx, Pp, cam_to_G, k, near=0.31, far=0.49):
    """A hand within `near` m of the person's head (fading out by `far`) is placed at the same offset from V's
    head (scaled by body height k), by bending shoulder and elbow; the hand keeps its world orientation."""
    wp, wq = fk_world(parents, loc_t, loc_q)
    head = idx["Head"]
    report = {}
    for side, (ua, fa, hd, jw) in ARMS.items():
        off = cam_to_G.apply(Pp[:, jw] - Pp[:, 15]) * k
        dist = np.linalg.norm(off, axis=1)
        s = np.clip((far - dist) / (far - near), 0, 1)
        w = s * s * (3 - 2 * s)
        if w.max() <= 0:
            report[side] = (0.0, 0)
            continue
        H = wp[:, idx[hd]]
        arm_to(parents, loc_q, idx, wp, wq, side, H + w[:, None] * (wp[:, head] + off - H))
        report[side] = (float(w.max()), int((w > 0.5).sum()))
    return report


def _palm_frame(wrist, index_base, middle_base, pinky_base):
    x = middle_base - wrist
    x = x / np.linalg.norm(x, axis=-1, keepdims=True)
    y = index_base - pinky_base
    y = y - (y * x).sum(-1, keepdims=True) * x
    y = y / np.linalg.norm(y, axis=-1, keepdims=True)
    return np.stack([x, y, np.cross(x, y)], -1)


FAH_MIN_RUN = 4
FAH_OUTLIER_DEG = 60.0


def load_fah_fingers(path, T):
    """Per side: (T,5,3,3) finger segment directions in FAH palm coordinates, seen mask, raw palm frames (camera).
    AR27's load_fah_fingers for one-person clips (highest-scoring hand per side)."""
    with open(path, "rb") as f:
        r = pickle.load(f)
    frames = r["frames"]
    if len(frames) != T:
        raise SystemExit(f"FAH has {len(frames)} frames, FAB has {T}: run both on the same clip")
    out = {}
    for side, want_right in (("R", True), ("L", False)):
        d = np.full((T, 5, 3, 3), np.nan)
        palms = np.full((T, 3, 3), np.nan)
        for t, fr in enumerate(frames):
            hands = [h for h in fr["pred"] if bool(h.get("is_right")) == want_right and not h.get("filled")]
            if not hands:
                continue
            j = np.asarray(max(hands, key=lambda h: h.get("score", 0))["joints3d"], float)
            F = _palm_frame(j[0], j[5], j[9], j[17])
            palms[t] = F
            for fi in range(5):
                c = j[1 + 4 * fi: 5 + 4 * fi]
                seg = c[1:] - c[:-1]
                seg = seg / np.linalg.norm(seg, axis=-1, keepdims=True)
                d[t, fi] = seg @ F
        seen = ~np.isnan(d[:, 0, 0, 0])
        t = 0
        while t < T:
            if seen[t]:
                e = t
                while e < T and seen[e]:
                    e += 1
                if e - t < FAH_MIN_RUN:
                    seen[t:e] = False
                t = e
            else:
                t += 1
        si = np.where(seen)[0]
        bad = []
        for n, t in enumerate(si):
            nb = si[max(0, n - 3): n + 4]
            med = np.median(d[nb], axis=0)
            med /= np.linalg.norm(med, axis=-1, keepdims=True)
            if np.degrees(np.arccos(np.clip((d[t] * med).sum(-1), -1, 1))).max() > FAH_OUTLIER_DEG:
                bad.append(t)
        seen[bad] = False
        d[~seen] = np.nan
        palms[~seen] = np.nan
        if seen.sum() == 0:
            out[side] = (None, seen, None)
            continue
        tt = np.arange(T)
        flat = d.reshape(T, -1)
        for c in range(flat.shape[1]):
            flat[:, c] = np.interp(tt, tt[seen], flat[seen, c])
        flat = smooth(flat, 1.0)
        d = flat.reshape(T, 5, 3, 3)
        out[side] = (d / np.linalg.norm(d, axis=-1, keepdims=True), seen, palms)
    return out


def apply_fingers(parents, loc_t, loc_q, rest_t, rest_q, idx, fingers, cam_to_world=None, hinge_max_deg=110.0):
    """AR27 apply_fingers: hand turned to FAH's palm frame (with plausibility guards against FAB's wrist), finger
    bones pointed along FAH's segments; finger middle/tip joints are hinges limited to -10..+110 deg."""
    T = loc_t.shape[0]
    B = len(parents)
    rp, rq = fk_world(parents, rest_t[None], [rest_q[b:b + 1] for b in range(B)])
    report = {}
    for side, (dirs, seen, palm_rot) in fingers.items():
        if dirs is None:
            report[side] = "no hand seen"
            continue
        fn = FINGER_NAMES[side]
        hd = idx[HAND_BONE[side]]
        hq = rq[hd][0]
        to_hand = lambda p: hq.inv().apply(p - rp[0, hd])
        Fsk = _palm_frame(np.zeros(3), to_hand(rp[0, idx[fn[3]]]), to_hand(rp[0, idx[fn[6]]]),
                          to_hand(rp[0, idx[fn[12]]]))
        target_hand = np.einsum("ij,tfkj->tfki", Fsk, dirs)
        _, wq = fk_world(parents, loc_t, loc_q)
        hand_q = wq[hd]
        if cam_to_world is not None and palm_rot is not None:
            old = hand_q
            raw_ok = ~np.isnan(palm_rot[:, 0, 0])
            fah_raw = np.full((T, 4), np.nan)
            ti = np.where(raw_ok)[0]
            fah_raw[ti] = R.from_matrix(cam_to_world.as_matrix()[None] @ palm_rot[ti] @ Fsk.T).as_quat()
            dis = np.full(T, np.inf)
            dis[ti] = np.degrees((old[ti].inv() * R.from_quat(fah_raw[ti])).magnitude())
            good = raw_ok & (dis <= 90.0)
            if good.sum() == 0:
                report[side + " hand turn vs FAB"] = "FAH orientation rejected in every frame; FAB kept"
            else:
                tg = np.where(good)[0]
                fq = (Slerp(tg, R.from_quat(fah_raw[tg]))(np.clip(np.arange(T), tg[0], tg[-1])) if len(tg) > 1
                      else R.from_quat(np.repeat(fah_raw[tg[:1]], T, 0))).as_quat()
                for i in range(1, T):
                    if (fq[i] * fq[i - 1]).sum() < 0:
                        fq[i] *= -1
                fq = smooth(fq, 1.0)
                fah_q = R.from_quat(fq / np.linalg.norm(fq, axis=1, keepdims=True))
                delta = old.inv() * fah_q
                change = np.degrees(delta.magnitude())
                w_raw = np.clip((100.0 - change) / 40.0, 0, 1)
                w = np.minimum(smooth(w_raw, 2.0), w_raw)
                hand_q = old * R.from_rotvec(delta.as_rotvec() * w[:, None])
                loc_q[hd] = wq[parents[hd]].inv() * hand_q
                report[side + " hand turn vs FAB"] = (
                    f"FAH frames kept {int(good.sum())}/{int(raw_ok.sum())}; turn mean {change.mean():.0f}, "
                    f"max {change.max():.0f} deg; full FAH in {int((w > 0.99).sum())}/{T} frames")
        flex_hand = Fsk[:, 1] / np.linalg.norm(Fsk[:, 1])
        # flexion direction: toward the palm. CP77's rest fingers are nearly straight, so read it from the palm
        # normal instead of AR27's rest curl: the palm side is where the thumb's palm bone hangs below the plane.
        P0 = [to_hand(rp[0, idx[fn[3 + 3 + k]]]) for k in range(3)]              # middle finger 1..3 at rest
        u0, v0 = P0[1] - P0[0], P0[2] - P0[1]
        u0, v0 = u0 - (u0 @ flex_hand) * flex_hand, v0 - (v0 @ flex_hand) * flex_hand
        curl = flex_hand @ np.cross(u0, v0)
        palm_n = np.cross(Fsk[:, 0], flex_hand)
        thumb_side = to_hand(rp[0, idx[fn[1]]]) @ palm_n
        flex_sign = (1.0 if curl >= 0 else -1.0) if abs(curl) > 1e-4 else (1.0 if thumb_side < 0 else -1.0)
        lo, hi = np.radians(-10.0), np.radians(hinge_max_deg)
        for fi in range(5):
            parent_q = hand_q
            if fi >= 1:   # the finger's palm bone (e.g. LeftInHandIndex) stays at rest under the hand
                palm_bone = fn[3 * fi][:-1].replace("Hand", "InHand", 1)        # LeftHandIndex1 -> LeftInHandIndex
                parent_q = hand_q * R.from_quat(np.repeat(rest_q[idx[palm_bone]].as_quat()[None], T, 0))
            prev_dir = None
            for k in range(3):
                b = idx[fn[3 * fi + k]]
                lr = R.from_quat(np.repeat(rest_q[b].as_quat()[None], T, 0))
                cand = parent_q * lr
                axis_local = rest_t[idx[fn[3 * fi + k + 1]]] if k < 2 else rest_q[b].inv().apply(rest_t[b])
                cur = cand.apply(np.repeat((axis_local / np.linalg.norm(axis_local))[None], T, 0))
                tgt = hand_q.apply(target_hand[:, fi, k])
                if fi >= 1 and k >= 1:
                    a = hand_q.apply(np.repeat(flex_hand[None], T, 0))
                    proj = lambda v: v - (v * a).sum(1, keepdims=True) * a
                    pp, cp, tp = proj(prev_dir), proj(cur), proj(tgt)
                    sang = lambda u, v: np.arctan2((a * np.cross(u, v)).sum(1), (u * v).sum(1))
                    want = np.clip(flex_sign * sang(pp, tp), lo, hi) * flex_sign
                    have = sang(pp, cp)
                    q = R.from_rotvec(a * (want - have)[:, None]) * cand
                else:
                    q = min_rot_batch(cur, tgt) * cand
                prev_dir = q.apply(np.repeat((axis_local / np.linalg.norm(axis_local))[None], T, 0))
                loc_q[b] = parent_q.inv() * q
                parent_q = q
        report[side] = f"seen {int(seen.sum())}/{T} frames (gaps interpolated); flex sign {flex_sign:+.0f}"
    return report


# ---------------- Studio: the user's own bone offsets ----------------
STUDIO_BONES = [  # (group, bone) in the order the window lists them
    ("Spine", "Hips"), ("Spine", "Spine"), ("Spine", "Spine1"), ("Spine", "Spine2"), ("Spine", "Spine3"),
    ("Spine", "Neck"), ("Spine", "Head"),
    ("Shoulders & Arms", "LeftShoulder"), ("Shoulders & Arms", "LeftArm"), ("Shoulders & Arms", "LeftForeArm"),
    ("Shoulders & Arms", "RightShoulder"), ("Shoulders & Arms", "RightArm"), ("Shoulders & Arms", "RightForeArm"),
    ("Hands", "LeftHand"), ("Hands", "RightHand"),
    ("Legs", "LeftUpLeg"), ("Legs", "LeftLeg"), ("Legs", "RightUpLeg"), ("Legs", "RightLeg"),
    ("Feet", "LeftFoot"), ("Feet", "LeftToeBase"), ("Feet", "RightFoot"), ("Feet", "RightToeBase"),
]
STUDIO_MOVE = "Hips"   # the "Body position" row moves this bone (cm)


def studio_mirror(name):
    if name.startswith("Left"):
        return "Right" + name[4:]
    if name.startswith("Right"):
        return "Left" + name[5:]
    return name


def studio_apply(parents, names, loc_t, loc_q, studio):
    """studio = {"bones": {bone: [x, y, z] deg}, "move_cm": [x, y, z], "mirror": bool}.
    Rotations are about V's own axes (X = V's right: bend forward/back; Y = up: turn; Z = V's back: lean sideways)
    at the bone's joint; everything below it follows. move_cm moves the whole body (X right, Y up, Z back).
    mirror: a Left/Right bone without its own value takes its partner's, mirrored (x, -y, -z)."""
    idx = {n: i for i, n in enumerate(names)}
    T = loc_t.shape[0]
    bones = {k: list(v) for k, v in (studio.get("bones") or {}).items() if any(abs(a) > 1e-6 for a in v)}
    if studio.get("mirror"):
        for k, v in list(bones.items()):
            m = studio_mirror(k)
            if m != k and m not in bones:
                bones[m] = [v[0], -v[1], -v[2]]
    done = []
    for b in range(len(names)):                      # parents first: an offset on a parent moves its children
        n = names[b]
        if n not in bones:
            continue
        _, wq = fk_world(parents, loc_t, loc_q)
        off = R.from_euler("xyz", bones[n], degrees=True)
        new = R.from_quat(np.repeat(off.as_quat()[None], T, 0)) * wq[b]
        loc_q[b] = (wq[parents[b]].inv() * new) if parents[b] >= 0 else new
        done.append(n)
    mv = np.asarray(studio.get("move_cm") or [0, 0, 0], float) / 100.0
    if np.abs(mv).max() > 0 and STUDIO_MOVE in idx:
        h = idx[STUDIO_MOVE]
        _, wq = fk_world(parents, loc_t, loc_q)
        loc_t[:, h] += wq[parents[h]].inv().apply(np.repeat(mv[None], T, 0)) if parents[h] >= 0 else mv
        done.append(f"body moved {np.round(mv * 100, 1).tolist()} cm")
    return {"bones": done}


def preview_video(path, clip, names, parents, out_t, out_q, fps, title=""):
    """Side-by-side preview: the video (left) and the animation as a stick figure from the front and the side."""
    import cv2
    idx = {nm: i for i, nm in enumerate(names)}
    wpG, _ = fk_world(parents, out_t, out_q)
    cap = cv2.VideoCapture(clip)
    vfps = cap.get(cv2.CAP_PROP_FPS) or fps
    frames = []
    while True:
        ok, img = cap.read()
        if not ok:
            break
        frames.append(img)
    cap.release()
    H = S = 540
    out = None
    sc = (S - 40) / 2.0
    for f in range(len(out_t)):
        t = f / fps
        vi = frames[min(len(frames) - 1, int(round(t * vfps)))] if frames else np.zeros((H, H, 3), np.uint8)
        vh, vw = vi.shape[:2]
        vid = cv2.resize(vi, (max(1, int(vw * H / vh)), H))
        panel = np.full((H, 2 * S, 3), 24, np.uint8)
        for col, horiz in enumerate((lambda p: -p[0], lambda p: -p[2])):
            ox, oy = col * S + S // 2, H - 20
            cv2.line(panel, (col * S + 10, oy), (col * S + S - 10, oy), (70, 70, 70), 1)
            for a, b in DRAW:
                c = (60, 60, 230) if "Right" in b else (230, 140, 60) if "Left" in b else (220, 220, 220)
                pa, pb = wpG[f, idx[a]], wpG[f, idx[b]]
                cv2.line(panel, (int(ox + horiz(pa) * sc), int(oy - pa[1] * sc)),
                         (int(ox + horiz(pb) * sc), int(oy - pb[1] * sc)), c, 3, cv2.LINE_AA)
            cv2.putText(panel, ("front" if col == 0 else "side"), (col * S + 10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (200, 200, 200), 1, cv2.LINE_AA)
        frame = np.concatenate([vid, panel], 1)
        cv2.putText(frame, f"{title}  {t:.1f}s", (10, H - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (240, 200, 60), 2,
                    cv2.LINE_AA)
        if out is None:
            out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (frame.shape[1], frame.shape[0]))
        out.write(frame)
    if out is not None:
        out.release()


# ---------------- retarget ----------------
def retarget(pkl, names, parents, rest_t, rest_q, fps_out=30.0, loop_blend=0.5, in_place=True, hand_ik=True,
             hands_pkl=None, shoulder_ratio=0.3, shoulder_floor=0.0, person=None, airborne=True, hand_orient=True, hinge_max_deg=110.0,
             studio=None):
    idx = {n: i for i, n in enumerate(names)}
    B = len(names)
    missing = [n for n in MAP if n not in idx] + [n for n in FEET if n not in idx]
    if missing:
        raise SystemExit(f"skeleton lacks {missing}")
    # rest world in G, then in S
    rp, rq = fk_world(parents, rest_t[None], [rest_q[b:b + 1] for b in range(B)])
    rest_wp = (K.T @ rp[0].T).T
    rest_wq = [KRi * q[0] for q in rq]
    Js = load_smpl_rest_joints()

    A = {}
    for bn, (j, child, jc) in MAP.items():
        if child is None:
            A[bn] = R.identity()
        else:
            A[bn] = min_rot(rest_wp[idx[child]] - rest_wp[idx[bn]], M @ (Js[jc] - Js[j]))

    pose, fps_in, contact, cam_t = load_fab(pkl, person)
    T = len(pose)
    W = fk_rot([R.from_rotvec(pose[:, j]) for j in range(24)])
    Pm, Mt = R.from_matrix(P), R.from_matrix(M.T)
    D = [Pm * W[j] * Mt for j in range(24)]
    up, wsum = feet_up(D, contact)
    if wsum <= 3.0:
        up = (D[9].apply([0, 0, 1])).mean(0)
    C1 = min_rot(up, np.array([0, 0, 1.0]))
    fwd = (C1 * D[0]).apply([0, 1, 0]).mean(0)
    fwd[2] = 0
    C = min_rot(fwd, np.array([0, 1.0, 0])) * C1
    D = [C * d for d in D]

    wq, loc_q = [None] * B, [None] * B
    for b in range(B):
        pb, bn = parents[b], names[b]
        if bn in A:
            wq[b] = D[MAP[bn][0]] * A[bn] * R.from_quat(np.repeat(rest_wq[b].as_quat()[None], T, 0))
            loc_q[b] = (wq[pb].inv() * wq[b]) if pb >= 0 else wq[b]
        else:
            loc_q[b] = R.from_quat(np.repeat(rest_q[b].as_quat()[None], T, 0))
            wq[b] = (wq[pb] * loc_q[b]) if pb >= 0 else KRi * loc_q[b]   # root: G local -> S world

    # positions in S: rest locals; foot lock (x, y) and ground snap (z) move the Hips
    loc_t = np.repeat(rest_t[None], T, 0)

    def world_pos():
        wpG, _ = fk_world(parents, loc_t, [q for q in loc_q_G()])
        return np.einsum("ij,tbj->tbi", K.T, wpG)

    def loc_q_G():   # the root keeps its G-local rotation; everything else is frame-invariant
        return loc_q

    # shoulders: lift the clavicle with arm elevation (AR27 scapulohumeral rhythm), before positions and IK
    rhythm = shoulder_rhythm(parents, rest_t, rest_q, idx, loc_q, ratio=shoulder_ratio, floor_deg=shoulder_floor)

    hips = idx[ROOT_MOVER]
    hp = parents[hips]
    wp = world_pos()
    if in_place:
        # keep the point between the feet where the vanilla pose has it (an idle must not wander). AR27's foot
        # lock anchored one foot when the feet came together for a hop and carried the body 20 cm sideways.
        mid = wp[:, [idx["LeftFoot"], idx["RightFoot"]], :2].mean(1)
        rest_mid = rest_wp[[idx["LeftFoot"], idx["RightFoot"]], :2].mean(0)
        lock_xy = smooth(rest_mid[None] - mid, 2.0)
    else:
        lock_xy = foot_lock_offsets(wp, contact, idx)
    feet = [idx[f] for f in FEET]
    rest_min = rest_wp[feet, 2].min()

    def move_hips(dS):   # world move in S -> Hips local translation
        _, wqG = fk_world(parents, loc_t, loc_q_G())
        dG = (K @ dS.T).T
        loc_t[:, hips] += wqG[hp].inv().apply(dG) if hp >= 0 else dG

    move_hips(np.c_[lock_xy, np.zeros(T)])
    wp = world_pos()
    dz = rest_min - wp[:, feet, 2].min(1)
    lift, air_w = airborne_lift(dz, cam_t, contact, C * Pm) if airborne else (np.zeros(T), np.zeros(T))
    move_hips(np.c_[np.zeros((T, 2)), dz + lift])

    cam_to_G = KR * C * Pm            # FAB camera coordinates -> glTF world
    # contact IK: a hand near the person's head lands at the same offset from V's head (AR27: fixed the salute)
    ik = {}
    if hand_ik:
        Pp = smpl_positions(W, Js)
        wpG, _ = fk_world(parents, loc_t, loc_q)
        k = (wpG[0, idx["Head"], 1] - wpG[0, idx["RightFoot"], 1]) / (Js[15, 1] - Js[8, 1])
        ik = hand_head_ik(parents, loc_t, loc_q, idx, Pp, cam_to_G, k)
    # hand orientation + fingers from FAH (after the IK, so they ride on the final arm)
    finger_report = {}
    if hands_pkl:
        finger_report = apply_fingers(parents, loc_t, loc_q, rest_t, rest_q, idx, load_fah_fingers(hands_pkl, T),
                                      cam_to_world=cam_to_G if hand_orient else None, hinge_max_deg=hinge_max_deg)
    studio_report = studio_apply(parents, names, loc_t, loc_q, studio) if studio else {}

    # resample to fps_out
    n_out = int(round((T - 1) / fps_in * fps_out)) + 1
    t_in = np.arange(T) / fps_in
    t_out = np.minimum(np.arange(n_out) / fps_out, t_in[-1])
    out_q = [Slerp(t_in, loc_q[b])(t_out) for b in range(B)]
    out_t = np.stack([np.stack([np.interp(t_out, t_in, loc_t[:, b, k]) for k in range(3)], -1)
                      for b in range(B)], 1)
    if loop_blend > 0:
        out_q, out_t = blend_to_start(out_q, out_t, int(round(loop_blend * fps_out)))
    info = dict(frames_in=T, fps_in=fps_in, frames_out=n_out, duration=(n_out - 1) / fps_out,
                level_source="planted feet" if wsum > 3 else "chest", C_deg=float(np.degrees(C.magnitude())),
                foot_lock_range_cm=[round(float(v) * 100, 1) for v in np.ptp(lock_xy, 0)],
                ground_snap_cm=[round(float(dz.min()) * 100, 1), round(float(dz.max()) * 100, 1)],
                max_hop_lift_cm=round(float(lift.max()) * 100, 1),
                airborne_frames=int((air_w > 0.5).sum()),
                in_place=in_place,
                shoulder_rhythm={s: f"arm elevation max {e:.0f} deg, clavicle lift max {l:.1f} deg"
                                 for s, (e, l) in rhythm.items()},
                hand_head_ik={s: f"max weight {w:.2f}, {n} frames > 0.5" for s, (w, n) in ik.items()},
                fingers=finger_report or "off (no --hands)",
                studio=studio_report or "off",
                A_deg={k: round(float(np.degrees(v.magnitude())), 1) for k, v in A.items() if v.magnitude() > 0})
    return out_t, out_q, info


def check_steps(names, out_q, limit=25.0):
    """Max per-frame rotation step of each bone's world rotation (deg)."""
    worst = []
    for b, q in enumerate(out_q):
        d = np.degrees((q[1:] * q[:-1].inv()).magnitude()) if len(q) > 1 else np.zeros(1)
        worst.append((float(d.max()), names[b], int(d.argmax()) + 1))
    worst.sort(reverse=True)
    return [w for w in worst if w[0] > limit], worst[:5]


# ---------------- glb writer ----------------
def write_anim_glb(js, bin_, names, order, out_t, out_q, fps, clips, out_path):
    """clips: list of (clip name, vanilla extras); every listed clip gets the same motion."""
    js = json.loads(json.dumps(js))
    bin_ = bytearray(bin_)
    js["animations"] = []
    F = out_t.shape[0]

    def add(arr, type_, minmax=False):
        nonlocal bin_
        arr = np.ascontiguousarray(arr, np.float32)
        while len(bin_) % 4:
            bin_.append(0)
        off = len(bin_)
        bin_ += arr.tobytes()
        js["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": arr.nbytes})
        acc = {"bufferView": len(js["bufferViews"]) - 1, "componentType": 5126, "count": int(arr.shape[0]),
               "type": type_}
        if minmax:
            flat = arr.reshape(arr.shape[0], -1)
            acc["min"] = [float(x) for x in flat.min(0)]
            acc["max"] = [float(x) for x in flat.max(0)]
        js["accessors"].append(acc)
        return len(js["accessors"]) - 1

    times = add(np.arange(F, dtype=np.float32) / fps, "SCALAR", minmax=True)
    samplers, channels = [], []
    js["animations"] = []
    for b, node in enumerate(order):
        q = out_q[b].as_quat()
        for i in range(1, F):                 # keep quaternion signs continuous
            if np.dot(q[i], q[i - 1]) < 0:
                q[i] = -q[i]
        for path, data, typ in (("translation", out_t[:, b], "VEC3"), ("rotation", q, "VEC4")):
            samplers.append({"input": times, "output": add(data, typ, minmax=True), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})
    for clip_name, extras in clips:
        ex = json.loads(json.dumps(extras))
        ex["fallbackFrameIndices"] = [0]
        ex["animEvents"] = None
        ex["frameClamping"] = False
        js["animations"].append({"name": clip_name, "samplers": samplers, "channels": channels, "extras": ex})
    js["buffers"][0]["byteLength"] = len(bin_)
    glb.write_glb(out_path, js, bin_)


# ---------------- contact sheet (stick figure, front + side) ----------------
DRAW = [("Hips", "Spine"), ("Spine", "Spine1"), ("Spine1", "Spine2"), ("Spine2", "Spine3"), ("Spine3", "Neck"),
        ("Neck", "Neck1"), ("Neck1", "Head"), ("Spine3", "LeftShoulder"), ("LeftShoulder", "LeftArm"),
        ("LeftArm", "LeftForeArm"), ("LeftForeArm", "LeftHand"), ("Spine3", "RightShoulder"),
        ("RightShoulder", "RightArm"), ("RightArm", "RightForeArm"), ("RightForeArm", "RightHand"),
        ("Hips", "LeftUpLeg"), ("LeftUpLeg", "LeftLeg"), ("LeftLeg", "LeftFoot"), ("LeftFoot", "LeftToeBase"),
        ("Hips", "RightUpLeg"), ("RightUpLeg", "RightLeg"), ("RightLeg", "RightFoot"), ("RightFoot", "RightToeBase")]


def sheet(path, names, parents, out_t, out_q, n=12, fps=30.0):
    """Row 1: front view as a camera in front of the character sees it (character's right on screen left, like
    the video). Row 2: side view, character facing screen right. Red = character's right, blue = left."""
    import cv2
    idx = {nm: i for i, nm in enumerate(names)}
    wpG, _ = fk_world(parents, out_t, out_q)
    F = len(out_t)
    frames = np.linspace(0, F - 1, n).astype(int)
    S, pad = 200, 10
    img = np.full((2 * S, n * S, 3), 255, np.uint8)
    sc = (S - 2 * pad) / 2.0
    for k, f in enumerate(frames):
        for row in range(2):
            ox, oy = k * S + S // 2, row * S + S - pad
            for a, b in DRAW:
                col = (40, 40, 220) if "Right" in b else (220, 90, 40) if "Left" in b else (40, 40, 40)   # BGR
                pts = []
                for pnt in (wpG[f, idx[a]], wpG[f, idx[b]]):
                    h = -pnt[0] if row == 0 else -pnt[2]        # front: -x; side: forward is -z
                    pts.append((int(ox + h * sc), int(oy - pnt[1] * sc)))
                cv2.line(img, pts[0], pts[1], col, 2)
            cv2.putText(img, f"{f / fps:.1f}s", (k * S + 4, row * S + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4,
                        (0, 0, 0), 1)
    cv2.imwrite(path, img)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pkl")
    ap.add_argument("template")
    ap.add_argument("clip")
    ap.add_argument("out")
    ap.add_argument("--loop-blend", type=float, default=0.5)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--sheet")
    ap.add_argument("--hands", help="FAH results .pkl (hand orientation + fingers)")
    ap.add_argument("--no-hand-ik", action="store_true")
    ap.add_argument("--foot-lock", action="store_true", help="AR27 foot lock instead of in-place (for moving clips)")
    ap.add_argument("--shoulder-ratio", type=float, default=0.3)
    a = ap.parse_args()
    js, bin_, names, parents, rest_t, rest_q, order = load_glb_skeleton(a.template)
    have = {x["name"]: x for x in js["animations"]}
    wanted = [c.strip() for c in a.clip.split(",") if c.strip()]
    lost = [c for c in wanted if c not in have]
    if lost:
        raise SystemExit(f"clips {lost} not in {a.template}")
    out_t, out_q, info = retarget(a.pkl, names, parents, rest_t, rest_q, a.fps, a.loop_blend,
                                  in_place=not a.foot_lock, hand_ik=not a.no_hand_ik, hands_pkl=a.hands,
                                  shoulder_ratio=a.shoulder_ratio)
    bad, top = check_steps(names, out_q)
    info["max_steps_deg"] = [f"{n} {d:.1f} @frame {f}" for d, n, f in top]
    info["step_blockers"] = [f"{n} {d:.1f} @frame {f}" for d, n, f in bad]
    write_anim_glb(js, bin_, names, order, out_t, out_q, a.fps, [(c, have[c].get("extras", {})) for c in wanted],
                   a.out)
    if a.sheet:
        sheet(a.sheet, names, parents, out_t, out_q, fps=a.fps)
    print(json.dumps(info, indent=1))
    if bad:
        print("BLOCKER: per-frame steps over 25 deg (see step_blockers)")


if __name__ == "__main__":
    main()
