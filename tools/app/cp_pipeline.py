"""Cyberpunk AR27 engine: video -> a Cyberpunk 2077 mod (.archive) that replaces stock animations.

The window (cp_gui.py) and the command line (cp_cli.py) both run a job through Job.run(), so everything the window
does can be repeated headless. Same job-file idea as AR27 (Skyrim).

Shares AR27's models: the body/hand trackers (FAB, FAH), their weights, SMPL/MANO and SAM 3D Body are read from the
AR27 install next to this app (config.json "toolchain_root"), never downloaded twice. Cyberpunk-only tools
(WolvenKit CLI, the .NET SDK that runs tools/wk_import_anims.fsx) and the game folder are extra config keys.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))           # ...\tools\app
TOOLS = os.path.dirname(HERE)                               # ...\tools
PROJECT = os.path.dirname(TOOLS)                            # the Cyberpunk AR27 folder
sys.path.insert(0, TOOLS)

APP_VERSION = "0.0.1"
CONFIG_PATH = os.path.join(HERE, "config.json")
# An installed AR27 keeps its config at <AR27 folder>\app\tools\app\config.json; Cyberpunk AR27 installed next to it
# (<AR27 folder>\cyberpunk\) reads it to find the shared models and venvs.
SIBLING_CONFIGS = [os.path.join(os.path.dirname(PROJECT), "app", "tools", "app", "config.json"),   # AR27 release zip
                   os.path.join(os.path.dirname(PROJECT), "tools", "app", "config.json")]            # AR27 repo layout


def ar27_root():
    """The AR27 folder this app is installed in (<AR27>\\cyberpunk\\...), or '' when it isn't inside one."""
    parent = os.path.dirname(PROJECT)
    return parent if os.path.exists(os.path.join(parent, "venv-fab", "Scripts", "python.exe")) else ""


_ROOT = ar27_root()
# Defaults follow the AR27 folder the installer set up. There are no built-in paths to anybody's PC: a development
# checkout outside an AR27 folder needs a tools/app/config.json (never shipped, never committed).
DEFAULT_CONFIG = {
    "toolchain_root": _ROOT,
    "game_dir": "",                                         # found automatically (Steam / GOG / Epic) if empty
    "wolvenkit_cli": os.path.join(_ROOT, "tools", "wolvenkit-cli", "WolvenKit.CLI.exe") if _ROOT else "",
    "dotnet": os.path.join(_ROOT, "tools", "dotnet-sdk", "dotnet.exe") if _ROOT else "",
    "cp77_cache": os.path.join(_ROOT, "cache", "cp77") if _ROOT else "",
}

DEFAULT_JOB = {
    "app": "cyberpunk_ar27", "job_version": 1,
    "video": "", "output_dir": "", "mod_name": "", "anim_name": "",
    "trim_start": 0.0, "trim_end": 0.0, "person": None, "reuse_tracking": True,
    "bodies": ["man_base", "woman_base"],
    "target": "inv_stand",                  # a TARGETS key, or "custom"
    "custom": {},                           # {body type: {"anims": depot path, "clips": [...]}}
    "fingers": True, "hand_orient": True, "hand_contact": True, "in_place": True, "airborne": True,
    "preview": True, "export_glb": False, "make_zip": True, "loop_blend": 0.5,
    "tweaks": {"male": {"shoulder_floor": 0.0, "shoulder_ratio": 0.3, "hinge_max_deg": 110.0},  # by sex
               "female": {"shoulder_floor": 0.0, "shoulder_ratio": 0.3, "hinge_max_deg": 110.0}},
    "studio": {"on": False, "mirror": False, "bones": {}, "move_cm": [0.0, 0.0, 0.0]},
}
BODY_PRESETS = {"male": {"shoulder_floor": 0.0, "shoulder_ratio": 0.3, "hinge_max_deg": 110.0},
                "female": {"shoulder_floor": 0.0, "shoulder_ratio": 0.3, "hinge_max_deg": 110.0}}

# Body types (2026-12-02). Every game animation set is built for ONE body rig (read from the .anims files): e.g.
# Jackie and other big men use man_big sets, so a male_average replacer never reaches them (and they T-pose where a
# man_big version is missing). Each body type gets its own file, retargeted onto that rig's own proportions.
# key: (label, rig in the game, sex for the presets, where its animations live)
RIG_DIR = r"base\characters\base_entities"
BODY_TYPES = {
    "man_base": ("Male V / average men", "man_base", "male", "npc\\generic_characters\\male_average, gameplay\\man_average"),
    "woman_base": ("Female V / average women", "woman_base", "female", "npc\\generic_characters\\female_average"),
    "man_big": ("Big men (Jackie, ...)", "man_big", "male", "npc\\generic_characters\\male_big, gameplay\\man_big"),
    "man_massive": ("Massive men", "man_massive", "male", "npc\\gameplay\\man_massive"),
    "man_fat": ("Fat men", "man_fat", "male", "npc\\generic_characters\\male_fat"),
    "man_small": ("Small men", "man_small", "male", ""),
    "woman_big": ("Big women", "woman_big", "female", ""),
    "woman_fat": ("Fat women", "woman_fat", "female", ""),
    "woman_small": ("Small women", "woman_small", "female", ""),
    "man_teen": ("Teen boys", "man_teen", "male", ""),
    "woman_teen": ("Teen girls", "woman_teen", "female", ""),
    "man_child": ("Children (boys)", "man_child", "male", "npc\\generic_characters\\male_child, man_child"),
    "woman_child": ("Children (girls)", "woman_child", "female", ""),
}
BODY_ORDER = list(BODY_TYPES)
# Child and teen body types added on Coronerra's request (2026-12-02). Same rules as every body type: stock animation
# replacers only, never adult content (README / disclaimer).
OLD_BODY = {"male": "man_base", "female": "woman_base"}       # job files from before body types
CHILD_TEEN = ("man_teen", "woman_teen", "man_child", "woman_child")

# Light guard (Coronerra, 2026-12-02: teens/children are approved for STOCK idles/replacers only; no adult content).
# Applied to every body type; teens/children are held to a stricter list and to the game's own animation folder.
_SEP = r"(?:^|[\\/_.\- ])"
_END = r"(?:$|[\\/_.\- ])"
ADULT_RX = re.compile(_SEP + r"(?:sex|sexual|nude|naked|nsfw|porn|porno|erotic|bdsm|fetish|blowjob|handjob|orgasm)" + _END, re.I)
CHILD_RX = re.compile(_SEP + r"(?:romance|intimate|kiss|strip|stripper|lapdance|lap_dance|seduce|seduction)" + _END, re.I)


def check_target_safety(targets, log=print):
    """Refuse adult-content animation paths/clips for any body; hold teen/child types to stock, non-romantic animations.
    targets = {body type: (anims depot path, [clips])}. Raises RuntimeError."""
    for body, (path, clips) in targets.items():
        for s in [path] + list(clips):
            if ADULT_RX.search(s):
                raise RuntimeError(f"'{s}' looks like adult content. Cyberpunk AR27 only replaces stock, non-adult "
                                   "animations and will not make this one.")
        if body_key(body) in CHILD_TEEN:
            if not path.lower().replace("/", "\\").startswith("base\\animations\\"):
                raise RuntimeError(f"Teen and child body types only work with the game's own animation files "
                                   f"(base\\animations\\...), not '{path}'.")
            for s in [path] + list(clips):
                if CHILD_RX.search(s):
                    raise RuntimeError(f"'{s}' is a romantic/intimate animation: not allowed for teen and child "
                                       "body types. They are for stock idles and everyday animations only.")
            log(f"note: {BODY_TYPES[body_key(body)][0]}: stock replacers only (everyday idles; nothing adult or romantic)")


def body_key(b):
    return OLD_BODY.get(b, b)


def body_label(b):
    return BODY_TYPES.get(body_key(b), (b,))[0]


def body_sex(b):
    return BODY_TYPES.get(body_key(b), ("", "", "male"))[2]


def rig_path(b):
    r = BODY_TYPES[body_key(b)][1]
    return f"{RIG_DIR}\\{r}\\{r}.rig"

# Stock animations people can replace. Each: label, help, and per body (anims file in the game, clips in it).
UI_F, UI_M = r"base\animations\ui\female\ui_female.anims", r"base\animations\ui\male\ui_male.anims"
TARGETS = {
    "inv_stand": dict(
        label="V in the Inventory: standing (no weapon)",
        help="What V does in the Inventory / character screens with nothing equipped. Tested in game 2026-12-02.",
        woman_base=(UI_F, ["UI_full_shot", "ui_fullbody_shot"]), man_base=(UI_M, ["UI_full_shot", "ui_fullbody_shot"])),
    "inv_fists": dict(
        label="V in the Inventory: fists equipped",
        help="The Inventory idle when fists are equipped as the weapon.",
        woman_base=(UI_F, ["fists_idle"]), man_base=(UI_M, ["fists_idle"])),
    "inv_all_plain": dict(
        label="V in the Inventory: standing + fists",
        help="Both of the above.",
        woman_base=(UI_F, ["UI_full_shot", "ui_fullbody_shot", "fists_idle"]),
        man_base=(UI_M, ["UI_full_shot", "ui_fullbody_shot", "fists_idle"])),
    "custom": dict(label="Other game animation...",
                   help="Any .anims file in the game and the clips in it, per body type (use 'Find...' and "
                        "'List clips'). Each .anims belongs to one body type: Find... offers that type's files."),
}
TARGET_ORDER = ["inv_stand", "inv_fists", "inv_all_plain", "custom"]

STEPS = ["prepare", "body", "hands", "game", "retarget", "checks", "import", "package"]
SIGNUPS = [  # (name, file under toolchain_root, needed only with fingers on, where users get it): same as AR27
    ("SMPL (body model)", os.path.join("cache", "fab", "body_models", "smpl", "SMPL_NEUTRAL.pkl"), False,
     "smpl.is.tue.mpg.de"),
    ("SAM 3D Body", os.path.join("cache", "fab", "sam-3d-body-dinov3", "model_config.yaml"), False,
     "huggingface.co/facebook/sam-3d-body-dinov3"),
    ("MANO (hand model)", os.path.join("cache", "fah", "mano", "MANO_RIGHT.pkl"), True, "mano.is.tue.mpg.de"),
]
STEP_WARN, STEP_BLOCK = 25.0, 45.0      # deg per frame (AR27 rule)


# ---------------- config ----------------
def find_game_dir():
    """Cyberpunk 2077 folder from Steam's library list, GOG's or Epic's registry entries; '' if not found."""
    cands = []
    try:
        import winreg
        for hive, key, val in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                               (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(hive, key) as k:
                    steam = winreg.QueryValueEx(k, val)[0]
                vdf = os.path.join(steam, "steamapps", "libraryfolders.vdf")
                libs = [steam]
                if os.path.exists(vdf):
                    libs += [m.replace("\\\\", "\\") for m in re.findall(r'"path"\s+"([^"]+)"',
                                                                        open(vdf, encoding="utf-8").read())]
                cands += [os.path.join(lib, "steamapps", "common", "Cyberpunk 2077") for lib in libs]
            except OSError:
                pass
        for key in (r"SOFTWARE\WOW6432Node\GOG.com\Games\1423049311", r"SOFTWARE\GOG.com\Games\1423049311"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                    cands.append(winreg.QueryValueEx(k, "path")[0])
            except OSError:
                pass
    except ImportError:
        pass
    cands += [r"C:\Program Files\Epic Games\Cyberpunk2077", r"C:\Program Files (x86)\GOG Galaxy\Games\Cyberpunk 2077"]
    for c in cands:
        if os.path.exists(os.path.join(c, "bin", "x64", "Cyberpunk2077.exe")):
            return os.path.normpath(c)
    return ""


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    for p in SIBLING_CONFIGS + [CONFIG_PATH]:                 # our own config wins over the sibling AR27's
        if os.path.exists(p):
            with open(p, encoding="utf-8-sig") as f:
                cfg.update({k: v for k, v in json.load(f).items() if v not in ("", None)})
    root = cfg["toolchain_root"]
    # AR27's installer names its venvs venv-fab / venv-fah; an older dev layout used .venv / .venv-fah
    new_style = os.path.exists(os.path.join(root, "venv-fab", "Scripts", "python.exe"))
    cfg.setdefault("fab_venv", os.path.join(root, "venv-fab" if new_style else ".venv"))
    cfg.setdefault("fah_venv", os.path.join(root, "venv-fah" if new_style else ".venv-fah"))
    cfg.setdefault("ffmpeg_bin", os.path.join(root, "tools", "ffmpeg", "bin"))
    if not cfg.get("game_dir"):
        cfg["game_dir"] = find_game_dir()
    apply_fab_env(cfg)
    return cfg


def apply_fab_env(cfg):
    """retarget_cp77 runs inside this process and needs FAB_HOME (SMPL) and FAB_REPO (SMPL loader), both under the
    AR27 folder (same pattern as AR27 Skyrim). Set them on the process before it is imported, and on it if already
    imported."""
    root = cfg.get("toolchain_root") or ""
    if not root:
        return
    os.environ["FAB_HOME"] = os.path.join(root, "cache", "fab")
    os.environ["FAB_REPO"] = os.path.join(root, "FAB")
    mod = sys.modules.get("retarget_cp77")
    if mod is not None:
        mod.FAB_REPO = os.environ["FAB_REPO"]


def save_config_keys(**kw):
    """Store keys in Cyberpunk AR27's own config.json (never the Skyrim one)."""
    cur = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8-sig") as f:
            cur = json.load(f)
    cur.update(kw)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=2)


def missing_signups(cfg=None, fingers=True):
    cfg = cfg or load_config()
    return [(n, site) for n, rel, hands, site in SIGNUPS
            if (fingers or not hands) and not os.path.exists(os.path.join(cfg["toolchain_root"], rel))]


def missing_tools(cfg=None):
    """What Cyberpunk AR27 needs besides AR27's models: [(what, how to fix)]."""
    cfg = cfg or load_config()
    out = []
    if not cfg.get("toolchain_root"):
        out.append(("AR27 folder", "install Cyberpunk AR27 inside your AR27 folder (it needs AR27's venv-fab), or set "
                                   "'toolchain_root' in tools/app/config.json"))
    if not cfg.get("game_dir") or not os.path.exists(os.path.join(cfg["game_dir"], "bin", "x64", "Cyberpunk2077.exe")):
        out.append(("Cyberpunk 2077 folder", "use 'Game...' to point at your Cyberpunk 2077 folder"))
    if not os.path.exists(cfg.get("wolvenkit_cli", "")):
        out.append(("WolvenKit CLI", "config.json 'wolvenkit_cli' (WolvenKit.CLI.exe, 10.x for game 2.5)"))
    if not os.path.exists(cfg.get("dotnet", "")):
        out.append((".NET SDK 10", "config.json 'dotnet' (dotnet.exe of the .NET 10 SDK)"))
    if not os.path.exists(os.path.join(cfg.get("fab_venv", ""), "Scripts", "python.exe")):
        out.append(("AR27 models and trackers", "install AR27 first; Cyberpunk AR27 uses its models"))
    return out


def game_version(cfg):
    try:
        import ctypes
        exe = os.path.join(cfg["game_dir"], "bin", "x64", "Cyberpunk2077.exe")
        size = ctypes.windll.version.GetFileVersionInfoSizeW(exe, None)
        buf = ctypes.create_string_buffer(size)
        ctypes.windll.version.GetFileVersionInfoW(exe, None, size, buf)
        val, ln = ctypes.c_void_p(), ctypes.c_uint()
        ctypes.windll.version.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(val), ctypes.byref(ln))
        langs = []
        if val.value and ln.value >= 4:
            raw = ctypes.string_at(val.value, ln.value)
            langs = [f"{int.from_bytes(raw[i:i + 2], 'little'):04x}{int.from_bytes(raw[i + 2:i + 4], 'little'):04x}"
                     for i in range(0, len(raw) - 3, 4)]
        for lc in langs + ["040904b0", "040904e4", "000004b0"]:
            val, ln = ctypes.c_void_p(), ctypes.c_uint()
            if ctypes.windll.version.VerQueryValueW(buf, f"\\StringFileInfo\\{lc}\\ProductVersion",
                                                    ctypes.byref(val), ctypes.byref(ln)) and val.value and ln.value:
                return ctypes.wstring_at(val.value, ln.value).rstrip("\x00").strip()
        return "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


# ---------------- jobs ----------------
def new_job(**kw):
    j = json.loads(json.dumps(DEFAULT_JOB))
    j.update(kw)
    return j


def safe_name(s):
    s = re.sub(r"[^A-Za-z0-9_\-]+", "_", s or "").strip("_")
    return s or "clip"


def job_paths(j):
    """mod name, animation name, mod folder, work folder."""
    base = safe_name(os.path.splitext(os.path.basename(j["video"]))[0])
    mod = j.get("mod_name") or f"Cyberpunk AR27 - {base}"
    anim = safe_name(j.get("anim_name") or base)
    return mod, anim, os.path.join(j["output_dir"], mod), os.path.join(j["output_dir"], "_cp77ar27_work", anim)


def job_targets(j):
    """{body type: (anims depot path, [clips])} for the body types the job makes. A preset target covers only the
    body types it has files for (the Inventory presets: V's two bodies)."""
    t = TARGETS.get(j.get("target"), TARGETS["inv_stand"])
    custom = {body_key(k): v for k, v in (j.get("custom") or {}).items()}
    out = {}
    for b in j.get("bodies") or []:
        body = body_key(b)
        if j.get("target") == "custom":
            c = custom.get(body) or {}
            if c.get("anims") and c.get("clips"):
                out[body] = (c["anims"].replace("/", "\\"), list(c["clips"]))
        elif t.get(body):
            out[body] = t[body]
    return out


def skipped_bodies(j):
    """Ticked body types the chosen target has no file for (e.g. 'Big men' with an Inventory preset)."""
    have = job_targets(j)
    return [body_key(b) for b in j.get("bodies") or [] if body_key(b) not in have]


def source_key(j):
    return {"video": os.path.abspath(j["video"]), "mtime": os.path.getmtime(j["video"]),
            "trim": [j.get("trim_start", 0.0), j.get("trim_end", 0.0)]}


class Cancelled(Exception):
    pass


class NeedChoice(Exception):
    """The job stopped for a user choice (more than one person in the clip)."""


class NeedPerson(NeedChoice):
    def __init__(self, people):
        super().__init__("person")
        self.people = people


# ---------------- game files (vanilla .anims, cached per game version) ----------------
class GameFiles:
    def __init__(self, cfg, log=print, runner=None):
        self.cfg, self.log = cfg, log
        self.run = runner or self._run_plain
        self.root = os.path.join(cfg["cp77_cache"], safe_name(game_version(cfg)))
        self.depot = os.path.join(self.root, "depot")
        self.glb = os.path.join(self.root, "glb")

    def _run_plain(self, args, env, label):
        r = subprocess.run(args, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise RuntimeError(f"{label} failed (exit {r.returncode}):\n{(r.stdout + r.stderr)[-1500:]}")
        return r.stdout

    def archives(self):
        pc = os.path.join(self.cfg["game_dir"], "archive", "pc")
        return [os.path.join(pc, d) for d in ("content", "ep1") if os.path.isdir(os.path.join(pc, d))]

    def anims(self, depot_path):
        """The vanilla .anims (extracted once into the cache) -> its path."""
        dst = os.path.join(self.depot, depot_path)
        if not os.path.exists(dst):
            self.log(f"game: extracting {depot_path} from your game")
            os.makedirs(self.depot, exist_ok=True)
            rx = "^" + re.escape(depot_path) + "$"
            self.run([self.cfg["wolvenkit_cli"], "extract", *self.archives(), "-o", self.depot, "-r", rx],
                     dict(os.environ), "WolvenKit extract")
            if not os.path.exists(dst):
                raise RuntimeError(f"{depot_path} is not in your game's archives. Check the path (use Find...).")
        return dst

    def template(self, depot_path):
        """WolvenKit's glb export of the vanilla .anims (skeleton + every clip), cached -> its path."""
        out = os.path.join(self.glb, os.path.basename(depot_path) + ".glb")
        if not os.path.exists(out):
            src = self.anims(depot_path)
            os.makedirs(self.glb, exist_ok=True)
            self.log(f"game: reading {os.path.basename(depot_path)} (skeleton and clips)")
            self.run([self.cfg["wolvenkit_cli"], "export", src, "-o", self.glb, "-gp", self.cfg["game_dir"]],
                     dict(os.environ), "WolvenKit export")
            if not os.path.exists(out):
                raise RuntimeError(f"WolvenKit did not export {depot_path}")
        return out

    def rig_of(self, depot_path):
        """The body rig an .anims is built for (its depot path), read from the file (cached as JSON)."""
        src = self.anims(depot_path)
        js = src + ".json"
        if not os.path.exists(js):
            self.run([self.cfg["wolvenkit_cli"], "convert", "s", src], dict(os.environ), "WolvenKit convert")
        with open(js, encoding="utf-8-sig") as f:
            return json.load(f)["Data"]["RootChunk"]["rig"]["DepotPath"]["$value"]

    def clips(self, depot_path):
        """[(clip name, duration s)] of a game .anims."""
        sys.path.insert(0, TOOLS)
        import glb_bone_offset as g
        js, b = g.read_glb(self.template(depot_path))
        out = []
        for a in js.get("animations", []):
            dur = 0.0
            for s in a["samplers"]:
                acc = js["accessors"][s["input"]]
                dur = max(dur, float((acc.get("max") or [0])[0]))
            out.append((a["name"], round(dur, 2)))
        return out

    def find(self, text):
        """.anims paths in the game whose path contains `text` (cached archive listings)."""
        lists = os.path.join(self.root, "lists")
        os.makedirs(lists, exist_ok=True)
        hits = set()
        for d in self.archives():
            for a in sorted(os.listdir(d)):
                if not a.endswith(".archive") or a.startswith("lang_") or "audio" in a or "video" in a:
                    continue
                lf = os.path.join(lists, a + ".txt")
                if not os.path.exists(lf):
                    txt = self.run([self.cfg["wolvenkit_cli"], "archive", os.path.join(d, a), "-l"],
                                   dict(os.environ), "WolvenKit list")
                    with open(lf, "w", encoding="utf-8") as f:
                        f.write(txt)
                with open(lf, encoding="utf-8") as f:
                    for line in f:
                        s = line.strip()
                        if s.endswith(".anims") and text.lower() in s.lower():
                            hits.add(s)
        return sorted(hits)


# ---------------- the motion after the user's adjustments (pipeline and 3D preview share this) ----------------
def finish_motion(names, parents, pre_t, pre_q, job):
    """Studio offsets (if 'Use the Studio' is on), then the loop blend. Returns (out_t, out_q, studio report)."""
    import retarget_cp77 as rc
    t, q = pre_t.copy(), list(pre_q)
    st = job.get("studio") or {}
    rep = rc.studio_apply(parents, names, t, q, st) if st.get("on") else {}
    lb = int(round(float(job.get("loop_blend", 0.0)) * 30.0))
    if lb > 0:
        q, t = rc.blend_to_start(q, t, lb)
    return t, q, rep


def save_preview(path, previews, fps):
    """{body type: (names, parents, t, q)} before the user's adjustments -> preview.npz (for the 3D preview)."""
    import numpy as np
    d = {"bodies": np.array(list(previews)), "fps": float(fps)}
    for i, (body, (names, parents, t, q)) in enumerate(previews.items()):
        d[f"names{i}"] = np.array(names)
        d[f"parents{i}"] = np.array(parents)
        d[f"t{i}"] = np.asarray(t, np.float32)
        d[f"q{i}"] = np.stack([r.as_quat() for r in q]).astype(np.float32)
    np.savez_compressed(path, **d)


def load_preview(path):
    import numpy as np
    from scipy.spatial.transform import Rotation as R
    z = np.load(path, allow_pickle=False)
    out = {}
    for i, body in enumerate(str(b) for b in z["bodies"]):
        out[body] = ([str(x) for x in z[f"names{i}"]], [int(x) for x in z[f"parents{i}"]],
                     z[f"t{i}"].astype(float), [R.from_quat(q) for q in z[f"q{i}"].astype(float)])
    return out, float(z["fps"])


# ---------------- the job ----------------
class Job:
    def __init__(self, job, log=print, progress=None, config=None):
        self.job = json.loads(json.dumps(job))
        self.cfg = config or load_config()
        self._log_cb = log
        self._progress_cb = progress or (lambda i, n, f: None)
        self._cancel = False
        self._proc = None
        self._log_lines = []

    def log(self, msg):
        self._log_lines.append(msg)
        self._log_cb(msg)

    def cancel(self):
        self._cancel = True
        if self._proc and self._proc.poll() is None:
            self._proc.kill()

    def _check_cancel(self):
        if self._cancel:
            raise Cancelled()

    def _step(self, i, frac=0.0):
        self._check_cancel()
        self._progress_cb(i, STEPS[i], frac)

    def _env(self, fah=False):
        e = dict(os.environ)
        root = self.cfg["toolchain_root"]
        e["HF_HOME"] = os.path.join(root, "cache", "hf")
        e["PATH"] = self.cfg["ffmpeg_bin"] + os.pathsep + e.get("PATH", "")
        if fah:
            e["FAH_HOME"] = os.path.join(root, "cache", "fah")
            e["FAH_SAM3D"] = os.path.join(root, "cache", "fab", "sam-3d-body-dinov3")
            e["MANO_DIR"] = os.path.join(root, "cache", "fah", "mano")
            e["TORCHDYNAMO_DISABLE"] = "1"
            e["PATH"] = os.path.join(self.cfg["fah_venv"], "Scripts") + os.pathsep + e["PATH"]
        else:
            e["FAB_HOME"] = os.path.join(root, "cache", "fab")
            e["PATH"] = os.path.join(self.cfg["fab_venv"], "Scripts") + os.pathsep + e["PATH"]
        e["PYTHONIOENCODING"] = "utf-8"
        return e

    def _dotnet_env(self):
        """Environment for `dotnet fsi tools/wk_import_anims.fsx`. WolvenKit reads its import settings
        (ImportFormat=Anims, ForceCompressedEncoding) from appsettings.json in the running program's folder, which
        under fsi is the SDK's FSharp folder: keep a copy of the WolvenKit CLI's appsettings.json there."""
        import glob
        wk = os.path.dirname(self.cfg["wolvenkit_cli"])
        src = os.path.join(wk, "appsettings.json")
        for fs in glob.glob(os.path.join(os.path.dirname(self.cfg["dotnet"]), "sdk", "*", "FSharp")):
            dst = os.path.join(fs, "appsettings.json")
            if os.path.exists(src) and (not os.path.exists(dst) or open(src, "rb").read() != open(dst, "rb").read()):
                shutil.copy2(src, dst)
        e = dict(os.environ)
        e.update(DOTNET_ROOT=os.path.dirname(self.cfg["dotnet"]), DOTNET_MULTILEVEL_LOOKUP="0",
                 DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1", CP77AR27_WK_DIR=wk)
        return e

    def _run(self, args, env, label, show=("[fab-video]", "results ->", "Error", "error", "total:", "Imported")):
        self.log(f"{label}: " + " ".join(f'"{a}"' if " " in str(a) else str(a) for a in args))
        try:
            self._proc = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                          encoding="utf-8", errors="replace",
                                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except PermissionError as e:
            raise RuntimeError(f"{label}: Windows refused to start {os.path.basename(str(args[0]))} ({e}). Usually "
                               "antivirus scanning a newly installed program: wait a minute and try again.") from e
        out, tail = [], []
        for line in self._proc.stdout:
            line = line.rstrip()
            if line:
                out.append(line)
                tail = (tail + [line])[-40:]
                if any(k in line for k in show):
                    self.log("   " + line.strip())
        code = self._proc.wait()
        self._check_cancel()
        return code, "\n".join(out), tail

    def _run_ok(self, args, env, label):
        code, out, tail = self._run(args, env, label)
        if code != 0:
            raise RuntimeError(f"{label} failed (exit {code}). Last output:\n" + "\n".join(tail[-15:]))
        return out

    def run(self):
        t0 = time.time()
        j = self.job
        if not j.get("video") or not os.path.exists(j["video"]):
            raise RuntimeError("Choose a video file first.")
        if not j.get("output_dir"):
            raise RuntimeError("Choose an output folder first.")
        miss = missing_signups(self.cfg, j.get("fingers", True))
        if miss:
            raise RuntimeError("These free sign-up downloads aren't set up yet: " + ", ".join(n for n, _ in miss) +
                               ". Run AR27's install.bat after downloading them.")
        tools = missing_tools(self.cfg)
        if tools:
            raise RuntimeError("Cyberpunk AR27 can't find: " + "; ".join(f"{a} ({b})" for a, b in tools))
        apply_fab_env(self.cfg)
        targets = job_targets(j)
        if not targets:
            raise RuntimeError("Tick at least one body type that the chosen game animation has a file for.")
        check_target_safety(targets, self.log)
        mod, anim, out_mod, work = job_paths(j)
        os.makedirs(work, exist_ok=True)
        self.log(f"Cyberpunk AR27 {APP_VERSION}; game {game_version(self.cfg)} at {self.cfg['game_dir']}")

        # 1-2: prepare + body
        clip, body_pkl = self._track(j, work)
        # people: more than one -> the user picks (window), unless the job already says who
        import cp_people
        people = cp_people.write_people(body_pkl, clip, os.path.join(work, "people.json"),
                                        os.path.join(work, "people.png"))
        person = j.get("person")
        if len(people) > 1 and person is None:
            self.log(f"{len(people)} people in this video: choose who to convert (panel on the right).")
            raise NeedPerson(people)
        if len(people) <= 1:
            person = None
        # 3: hands
        self._step(2)
        hands_pkl = None
        if j.get("fingers", True):
            hands_pkl = os.path.join(work, "hands.pkl")
            if not os.path.exists(hands_pkl):
                fah = os.path.join(self.cfg["fah_venv"], "Scripts", "fah-video.exe")
                self._run_ok([fah, clip, "--no-render", "--results", hands_pkl], self._env(fah=True), "FAH (hands)")
            else:
                self.log("FAH (hands): reused")
        # 4: game files
        self._step(3)
        gf = GameFiles(self.cfg, self.log, runner=lambda a, e, l: self._run_ok(a, e, l))
        templates = {b: gf.template(path) for b, (path, _c) in targets.items()}
        for b in skipped_bodies(j):
            self.log(f"note: '{body_label(b)}' is ticked, but this target has no animation for that body type")
        for body, (path, clips) in targets.items():
            rig = gf.rig_of(path)
            if rig.lower() != rig_path(body).lower():
                raise RuntimeError(f"{os.path.basename(path)} is built for {rig.split(chr(92))[-1]}, not for "
                                   f"'{body_label(body)}' ({rig_path(body).split(chr(92))[-1]}). Pick a file of that "
                                   "body type (Find... lists them), or tick the body type it belongs to.")
            have = {n for n, _d in gf.clips(path)}
            bad = [c for c in clips if c not in have]
            if bad:
                raise RuntimeError(f"{os.path.basename(path)} has no clip(s) {bad}. Use 'List clips' to see them.")
        # 5: retarget per body
        self._step(4)
        import numpy as np
        import retarget_cp77 as rc
        raw = os.path.join(work, "raw")
        shutil.rmtree(raw, ignore_errors=True)
        results, reports, previews = {}, {}, {}
        for k, (body, (path, clips)) in enumerate(targets.items()):
            self._step(4, k / max(1, len(targets)))
            js, bin_, names, parents, rest_t, rest_q, order = rc.load_glb_skeleton(templates[body])
            sex = body_sex(body)
            tw = dict(BODY_PRESETS[sex], **((j.get("tweaks") or {}).get(sex) or {}))
            # the animation BEFORE the user's adjustments (saved for the 3D preview), then Studio + loop blend
            # applied by finish_motion(): the same function the 3D preview uses, so the preview = the export
            pre_t, pre_q, info = rc.retarget(
                body_pkl, names, parents, rest_t, rest_q, 30.0, 0.0,
                in_place=j.get("in_place", True), hand_ik=j.get("hand_contact", True), hands_pkl=hands_pkl,
                shoulder_ratio=float(tw["shoulder_ratio"]), shoulder_floor=float(tw["shoulder_floor"]), person=person, airborne=j.get("airborne", True),
                hand_orient=j.get("hand_orient", True), hinge_max_deg=float(tw["hinge_max_deg"]), studio=None)
            previews[body] = (names, parents, pre_t, pre_q)
            out_t, out_q, sr = finish_motion(names, parents, pre_t, pre_q, j)
            info["studio"] = sr or "off"
            have = {a["name"]: a for a in js["animations"]}
            dst = os.path.join(raw, path + ".glb")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            rc.write_anim_glb(js, bin_, names, order, out_t, out_q, 30.0,
                              [(c, have[c].get("extras", {})) for c in clips], dst)
            results[body] = (names, parents, out_t, out_q)
            reports[body] = info
            self.log(f"retarget ({body_label(body)}): {info['frames_out']} frames, {info['duration']:.1f} s -> "
                     f"{', '.join(clips)} in {os.path.basename(path)}")
            for key in ("shoulder_rhythm", "hand_head_ik", "fingers", "studio"):
                self.log(f"   {key}: {info.get(key)}")
        save_preview(os.path.join(work, "preview.npz"), previews, 30.0)
        # 6: checks (per-bone step per frame)
        self._step(5)
        worst_all = []
        for body, (names, parents, out_t, out_q) in results.items():
            for b, q in enumerate(out_q):
                d = np.degrees((q[1:] * q[:-1].inv()).magnitude()) if len(q) > 1 else np.zeros(1)
                worst_all.append((float(d.max()), body, names[b], int(d.argmax()) + 1))
        worst_all.sort(reverse=True)
        top = worst_all[0] if worst_all else (0, "", "", 0)
        self.log(f"checks: biggest step {top[0]:.1f} deg/frame ({top[1]} {top[2]}, frame {top[3]}); "
                 f"warn > {STEP_WARN:g}, stop > {STEP_BLOCK:g}")
        if top[0] > STEP_BLOCK:
            raise RuntimeError(f"A bone jumps {top[0]:.0f} degrees in one frame ({top[1]} {top[2]}, frame {top[3]}): "
                               "that would show as a pop. Try trimming the clip around it, or a clearer video.")
        if top[0] > STEP_WARN:
            self.log(f"WARNING: {top[2]} moves {top[0]:.0f} deg in one frame; watch for a pop there.")
        # 7: import into the game's format (WolvenKit, via tools/wk_import_anims.fsx)
        self._step(6)
        build = os.path.join(work, "build")
        shutil.rmtree(build, ignore_errors=True)
        for body, (path, _c) in targets.items():
            dst = os.path.join(build, path)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(gf.anims(path), dst)
        fsx = os.path.join(TOOLS, "wk_import_anims.fsx")
        code, out, tail = self._run([self.cfg["dotnet"], "fsi", fsx, raw, build, self.cfg["game_dir"]],
                                    self._dotnet_env(), "WolvenKit import")
        files = {p for p, _c in targets.values()}
        m = re.search(r"Imported (\d+)/(\d+)", out)
        if not m or int(m.group(1)) != len(files) or int(m.group(2)) != len(files):
            raise RuntimeError("WolvenKit could not import the animation. Last output:\n" + "\n".join(tail[-15:]))
        # 8: package
        self._step(7)
        res = self._package(j, mod, anim, out_mod, work, build, targets, results, clip, reports)
        res["seconds"] = int(time.time() - t0)
        self.log(f"Done in {res['seconds']} s: {res.get('zip') or res['archive']}")
        with open(os.path.join(out_mod, "cp77ar27_log.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(self._log_lines))
        self._progress_cb(len(STEPS), "done", 0.0)
        return res

    def _track(self, j, work):
        """prepare (trim into the work folder) + body (FAB); reused when this work folder tracked the same video."""
        src = source_key(j)
        src_file = os.path.join(work, "source.json")
        reuse = False
        if j.get("reuse_tracking", True) and os.path.exists(src_file):
            with open(src_file, encoding="utf-8") as f:
                reuse = json.load(f) == src
        self._step(0)
        clip = os.path.join(work, "clip.mp4")
        if reuse and os.path.exists(clip):
            self.log("prepare: same video and trim as last time; reusing the tracking")
        else:
            for stale in ("clip.mp4", "body.pkl", "hands.pkl", "source.json", "people.json", "people.png"):
                if os.path.exists(os.path.join(work, stale)):
                    os.remove(os.path.join(work, stale))
            reuse = False
            args = [os.path.join(self.cfg["ffmpeg_bin"], "ffmpeg.exe"), "-y", "-loglevel", "error"]
            if j.get("trim_start", 0) > 0:
                args += ["-ss", f"{j['trim_start']:.3f}"]
            args += ["-i", j["video"]]
            if j.get("trim_end", 0) > 0:
                args += ["-t", f"{max(0.1, j['trim_end'] - j.get('trim_start', 0)):.3f}"]
            args += ["-an", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", clip]
            self._run_ok(args, self._env(), "prepare")
            with open(src_file, "w", encoding="utf-8") as f:
                json.dump(src, f)
        self._step(1)
        body_pkl = os.path.join(work, "body.pkl")
        if reuse and os.path.exists(body_pkl):
            self.log("FAB (body): reused")
        else:
            fab = os.path.join(self.cfg["fab_venv"], "Scripts", "fab-video.exe")
            self._run_ok([fab, clip, "--no-render", "--results", body_pkl, "--eager", "--tracker", "oc"],
                         self._env(), "FAB (body)")
        return clip, body_pkl

    def _package(self, j, mod, anim, out_mod, work, build, targets, results, clip, reports):
        os.makedirs(out_mod, exist_ok=True)
        arc_name = "CyberpunkAR27_" + safe_name(anim)
        packdir = os.path.join(work, "pack", arc_name)
        shutil.rmtree(os.path.join(work, "pack"), ignore_errors=True)
        for path in {p for p, _c in targets.values()}:
            dst = os.path.join(packdir, path)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(build, path), dst)
        mod_dir = os.path.join(out_mod, "archive", "pc", "mod")
        os.makedirs(mod_dir, exist_ok=True)
        self._run_ok([self.cfg["wolvenkit_cli"], "pack", packdir, "-o", mod_dir], dict(os.environ), "WolvenKit pack")
        archive = os.path.join(mod_dir, arc_name + ".archive")
        if not os.path.exists(archive):
            raise RuntimeError("WolvenKit did not write the .archive")
        res = {"mod_dir": out_mod, "archive": archive, "targets": {b: [os.path.basename(p), c]
                                                                    for b, (p, c) in targets.items()}}
        if j.get("export_glb"):
            gdir = os.path.join(out_mod, "_for_blender_wolvenkit")
            os.makedirs(gdir, exist_ok=True)
            for body, (path, _c) in targets.items():
                shutil.copy2(os.path.join(work, "raw", path + ".glb"), os.path.join(gdir, f"{anim}_{body}.anims.glb"))
            res["glb"] = gdir
        if j.get("preview", True):
            import retarget_cp77 as rc
            body = "woman_base" if "woman_base" in results else next(iter(results))
            names, parents, out_t, out_q = results[body]
            pv = os.path.join(out_mod, f"{anim}_preview.mp4")
            rc.preview_video(pv, clip, names, parents, out_t, out_q, 30.0, title=f"{anim} ({body})")
            res["preview"] = pv
        self._write_readme(out_mod, mod, anim, arc_name, j, targets)
        with open(os.path.join(out_mod, "job.json"), "w", encoding="utf-8") as f:
            json.dump(j, f, indent=2)
        if j.get("make_zip", True):
            z = os.path.join(j["output_dir"], safe_name(mod) + ".zip")
            with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(archive, os.path.join("archive", "pc", "mod", arc_name + ".archive"))
                zf.write(os.path.join(out_mod, "README.txt"), "README_CyberpunkAR27_" + safe_name(anim) + ".txt")
            res["zip"] = z
        return res

    def _write_readme(self, out_mod, mod, anim, arc_name, j, targets):
        lines = [f"{mod}", "=" * len(mod), "",
                 f"Made with Cyberpunk AR27 {APP_VERSION} (Coronerra's Animation Revolution) from a video.",
                 "Cyberpunk AR27 is by That Guy (Coronerra). Apache-2.0; anyone who shares it, or a changed version, must credit him.",
                 f"Game version it was made from: {game_version(self.cfg)}", "",
                 "WHAT IT REPLACES (stock animations, nothing new is added)"]
        for body, (path, clips) in targets.items():
            lines.append(f"  {body_label(body)} ({body}): {path}: {', '.join(clips)}")
        lines += ["",
                  "INSTALL",
                  f"  Copy archive\\pc\\mod\\{arc_name}.archive into <Cyberpunk 2077>\\archive\\pc\\mod\\",
                  "  (or install the zip with Vortex / MO2). Remove it to go back to the game's own animation.",
                  "  Only one mod can replace the same .anims file: if another mod replaces it too, only one wins",
                  "  (archive\\pc\\mod loads in ASCII order of the file names).", "",
                  "NOTES",
                  "  - The .anims file inside is a full copy of the game's file with the clips above replaced.",
                  "  - Not for adult content. FAB/FAH model weights are research / non-commercial only:",
                  "    this mod and the tool are free. You need the rights to the video you used.", ""]
        with open(os.path.join(out_mod, "README.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))


def list_clips(depot_path, cfg=None, log=print):
    return GameFiles(cfg or load_config(), log).clips(depot_path)


def find_anims(text, cfg=None, log=print):
    return GameFiles(cfg or load_config(), log).find(text)
