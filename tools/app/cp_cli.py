"""Cyberpunk AR27 from the command line (same engine and job files as the window).

  python cp_cli.py --job job.json [--set key=value ...]
  python cp_cli.py --video clip.mp4 --out D:\\CP_mods [--target inv_stand] [--bodies man_base,woman_base] [--person 3]
  body types: man_base, woman_base, man_big, man_massive, man_fat, man_small, woman_big, woman_fat, woman_small,
              man_teen, woman_teen, man_child, woman_child
  python cp_cli.py --list-clips base\\animations\\ui\\female\\ui_female.anims
  python cp_cli.py --find ui_female
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cp_pipeline as cp  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Cyberpunk AR27: video -> stock animation replacer (.archive)")
    ap.add_argument("--job")
    ap.add_argument("--video")
    ap.add_argument("--out", dest="output_dir")
    ap.add_argument("--target", choices=list(cp.TARGETS))
    ap.add_argument("--bodies")
    ap.add_argument("--person", type=int)
    ap.add_argument("--set", action="append", default=[], help="key=value (JSON value; dotted keys allowed)")
    ap.add_argument("--list-clips")
    ap.add_argument("--find")
    a = ap.parse_args()
    if a.list_clips:
        for n, d in cp.list_clips(a.list_clips):
            print(f"{n:45s} {d:6.2f} s")
        return 0
    if a.find:
        for p in cp.find_anims(a.find):
            print(p)
        return 0
    j = cp.new_job()
    if a.job:
        with open(a.job, encoding="utf-8-sig") as f:
            j.update(json.load(f))
    for k in ("video", "output_dir", "target"):
        if getattr(a, k):
            j[k] = getattr(a, k)
    if a.bodies:
        j["bodies"] = [cp.body_key(b) for b in a.bodies.split(",") if b]
    if a.person is not None:
        j["person"] = a.person
    for kv in a.set:
        k, v = kv.split("=", 1)
        try:
            v = json.loads(v)
        except ValueError:
            pass
        d = j
        parts = k.split(".")
        for p in parts[:-1]:
            d = d.setdefault(p, {})
        d[parts[-1]] = v
    job = cp.Job(j, log=print, progress=lambda i, n, f: None)
    try:
        res = job.run()
    except cp.NeedPerson as e:
        print("More than one person in this video. Run again with --person <id>:")
        for p in e.people:
            print(f"  --person {p['id']}   (person {p['label']}, in {p['coverage']:.0%} of the clip) {p['note']}")
        return 3
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
