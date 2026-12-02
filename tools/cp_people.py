"""Who is in a clip, and which detection belongs to the chosen person, per frame.

Copied from AR27 (C:\\Users\\windows\\Desktop\\Video Converter\\tools\\retarget.py, people_in / hidden_note /
facing_flips / load_fab's person selection; and tools\\app\\pipeline.py write_people), unchanged in behaviour.
"""
import json
import pickle

import numpy as np
from scipy.spatial.transform import Rotation as R

MERGE_GAP = 15
MIN_VISIBLE = 0.75
SHORT_GAP = 6
FLIP_DEG = 90.0
FLIP_BACK = 15


def _iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def people_in(frames, min_coverage=0.15):
    """One entry per person (tracks merged across short gaps / hidden-behind-someone gaps), first appearance
    order. See AR27 retarget.people_in for the full description."""
    T = len(frames)
    tracks = {}
    for t, fr in enumerate(frames):
        for p in fr["people"]:
            tracks.setdefault(int(p.get("track", 0)), {})[t] = [float(v) for v in np.asarray(p["box"])[:4]]

    def behind_someone(box, t, own):
        area = max(1e-9, (box[2] - box[0]) * (box[3] - box[1]))
        for k, bx in tracks.items():
            o = bx.get(t)
            if k in own or o is None:
                continue
            ix = max(0.0, min(box[2], o[2]) - max(box[0], o[0]))
            iy = max(0.0, min(box[3], o[3]) - max(box[1], o[1]))
            if ix * iy / area > 0.3:
                return True
        return False

    people = []
    for tid in sorted(tracks, key=lambda k: (min(tracks[k]), k)):
        boxes = tracks[tid]
        t0 = min(boxes)
        best, best_score = None, 0.0
        for g in people:
            if g["last"] >= t0:
                continue
            a, b = g["boxes"][g["last"]], boxes[t0]
            h = max(1.0, a[3] - a[1])
            dist = np.hypot((a[0] + a[2] - b[0] - b[2]) / 2, (a[1] + a[3] - b[1] - b[3]) / 2)
            if t0 - g["last"] <= MERGE_GAP:
                score = max(_iou(a, b), 0.31 if dist < 0.5 * h else 0.0)
            elif dist < h and behind_someone(a, g["last"], set(g["tracks"])) and behind_someone(b, t0, {tid}):
                score = 0.301
            else:
                continue
            if score > 0.3 and score > best_score:
                best, best_score = g, score
        if best is None:
            people.append(dict(id=tid, tracks=[tid], boxes=dict(boxes), first=t0, last=max(boxes)))
        else:
            best["tracks"].append(tid)
            best["boxes"].update(boxes)
            best["last"] = max(best["last"], max(boxes))
    for g in people:
        g["frames"] = len(g["boxes"])
        g["coverage"] = g["frames"] / max(1, T)
        g["main"] = g["coverage"] >= min_coverage
        seen = sorted(g["boxes"])
        gaps = [(b - a - 1, a + 1) for a, b in zip(seen, seen[1:])] or [(0, seen[0])]
        g["hidden"], g["hidden_at"] = max(gaps)
        g["visible"] = (g["frames"] + sum(n for n, _ in gaps if n <= SHORT_GAP)) / max(1, T)
    return people


def hidden_note(p, fps):
    vis = p.get("visible", p["coverage"])
    if vis >= MIN_VISIBLE:
        return ""
    why = ""
    if p.get("hidden", 0) > MERGE_GAP:
        a, T = p["hidden_at"], p["frames"] / max(1e-9, p["coverage"])
        why = (f": hidden (probably behind someone) for {(1 - vis) * T / fps:.1f} s of {T / fps:.1f} s, the "
               f"longest stretch {a / fps:.1f}-{(a + p['hidden']) / fps:.1f} s")
    return f"only visible in {vis:.0%} of the clip{why}"


def facing_flips(dets, times):
    if len(dets) < 3:
        return []
    rot = R.from_rotvec([np.asarray(p["smpl_pose"]).reshape(-1, 3)[0] for p in dets])

    def deg(i, k):
        return np.degrees((rot[i] * rot[k].inv()).magnitude())

    def far(i, ref):
        return deg(i, ref) >= FLIP_DEG + 35.0 * max(0, times[i] - times[ref] - 1)

    out, ref, i = [], 0, 1
    while i < len(dets):
        if not far(i, ref):
            ref, i = i, i + 1
            continue
        back = next((j for j in range(i + 1, len(dets)) if times[j] - times[i] <= FLIP_BACK
                     and deg(j, i) >= FLIP_DEG and deg(j, ref) < FLIP_DEG), None)
        if back is None:
            ref, i = i, i + 1
            continue
        out.extend(range(max(1, i - 1), min(len(dets) - 1, back + 1)))
        ref, i = back, back + 1
    return sorted(set(out))


def choose(frames, fps, person=None):
    """Per frame, the chosen person's detection (gaps held from the nearest seen frame) + the seen frame indices.
    person=None: the lowest track id in each frame (one-person clips)."""
    T = len(frames)
    chosen = [None] * T
    if person is None:
        for t, fr in enumerate(frames):
            if not fr["people"]:
                raise SystemExit(f"frame {t} has no person")
            chosen[t] = min(fr["people"], key=lambda q: q.get("track", 0))
        return chosen, list(range(T))
    people = people_in(frames)
    g = next((p for p in people if int(person) in p["tracks"]), None)
    if g is None:
        found = ", ".join(f"{p['id']} ({p['coverage']:.0%})" for p in people if p["main"]) or "none"
        raise SystemExit(f"person {person} is not in this clip's tracking (people found: {found})")
    want = set(g["tracks"])
    for t, fr in enumerate(frames):
        mine = [p for p in fr["people"] if int(p.get("track", 0)) in want]
        if mine:
            chosen[t] = max(mine, key=lambda q: q.get("det_score", 0.0))
    seen = [t for t in range(T) if chosen[t] is not None]
    for i in facing_flips([chosen[t] for t in seen], seen):
        chosen[seen[i]] = None
    seen = [t for t in range(T) if chosen[t] is not None]
    if g["visible"] < MIN_VISIBLE:
        raise SystemExit(f"person {person} is {hidden_note(g, fps)}. The converter needs to see a person in at least "
                         f"{MIN_VISIBLE:.0%} of the clip. Use a clip where they stay in view, or trim to where they "
                         f"are visible (frames {g['first']}-{g['last']} at {fps:.0f} fps)")
    for t in range(T):
        if chosen[t] is None:
            chosen[t] = chosen[min(seen, key=lambda s: (abs(s - t), s))]
    return chosen, seen


def write_people(body_pkl, clip, out_json, out_png):
    """people.json (main people, numbered 1.., with a box per frame, for the window's picker) + a labelled image."""
    with open(body_pkl, "rb") as f:
        r = pickle.load(f)
    main = [p for p in people_in(r["frames"]) if p["main"]]
    for i, p in enumerate(main):
        p["label"] = i + 1
    T = len(r["frames"])
    data = {"frames": T, "fps": float(r["fps"]), "size": [int(v) for v in r["size"]], "clip": clip,
            "people": [{k: (p[k] if k != "boxes" else {str(t): [round(v, 1) for v in b] for t, b in p[k].items()})
                        for k in ("id", "label", "tracks", "frames", "coverage", "first", "last", "boxes", "hidden",
                                  "hidden_at", "visible") if k in p}
                       for p in main]}
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(data, f)
    try:
        import cv2
        best = max(range(T), key=lambda t: (sum(str(t) in p["boxes"] for p in data["people"]), -abs(t - T // 2)))
        cap = cv2.VideoCapture(clip)
        cap.set(cv2.CAP_PROP_POS_FRAMES, best)
        ok, img = cap.read()
        cap.release()
        if ok:
            for p in data["people"]:
                b = p["boxes"].get(str(best))
                if b:
                    x0, y0, x1, y1 = (int(v) for v in b)
                    cv2.rectangle(img, (x0, y0), (x1, y1), (240, 200, 60), 3)
                    cv2.putText(img, str(p["label"]), (x0 + 8, y0 + 44), cv2.FONT_HERSHEY_SIMPLEX, 1.6,
                                (240, 200, 60), 4)
            cv2.imwrite(out_png, img)
    except Exception:  # noqa: BLE001
        pass
    fps = max(1.0, float(r["fps"]))
    return [dict(id=p["id"], label=p["label"], coverage=p["coverage"], note=hidden_note(p, fps))
            for p in data["people"]]
