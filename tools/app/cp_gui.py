"""Cyberpunk AR27: the window. Video in, Cyberpunk 2077 stock-animation replacer (.archive) out.

Built on AR27's Skyrim window (look, layout, people panel, This PC bars, WARNING button, number boxes). The OAR,
OStim, Camera angles and Pack builder tabs are left out (Cyberpunk has no OAR or OStim). Everything this window
does runs through cp_pipeline.Job, so it can also be done from cp_cli.py with the same job file.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cp_pipeline as cp  # noqa: E402

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD  # optional
    HAVE_DND = True
except Exception:  # noqa: BLE001
    HAVE_DND = False

APP_DIR = os.path.dirname(os.path.abspath(__file__))
LAST_JOB = os.path.join(APP_DIR, "cp_last_job.json")
APP_NAME = "Cyberpunk AR27"
APP_VERSION = cp.APP_VERSION
BANNER = os.path.join(APP_DIR, "assets", "cp_ar27_banner.jpg")
ICON = os.path.join(APP_DIR, "assets", "cp_ar27.ico")
BANNER_MAX_H = 150
# dark theme from the Cyberpunk banner: near-black, neon cyan accent, magenta and gold highlights
C = dict(bg="#07080f", panel="#10121d", field="#171a2a", border="#2b2f4a", text="#e6e8f2", dim="#8d91aa",
         accent="#38d6f5", accent_dark="#1a8fb0", gold="#e8c35a", magenta="#d65cf0", warn="#e8a33c", bad="#e5534b")
MODES = [  # (key, tab title, what the tab makes)
    ("animation", "Animation", "Video -> a Cyberpunk 2077 mod (.archive) that replaces stock animations, for V and "
                               "the game's other body types (big men like Jackie, massive, fat, small...). Stock "
                               "animations only: nothing new is added to the game."),
    ("studio", "Studio", "Bone-by-bone fine-tuning for the whole clip. Tick 'Use the Studio', set the sliders, then "
                         "'Make again' (re-runs take seconds: the tracking is reused)."),
]
STUDIO_ROT, STUDIO_POS = 45, 50
PREV_W, PREV_H = 380, 430
VIDEO_TYPES = [("Video", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"), ("All files", "*.*")]
TWEAKS = [  # key, label, min, max, resolution, tooltip
    ("shoulder_floor", "Shoulder height at rest (deg vs game rest)", -10.0, 15.0, 0.5,
     "Raise if shoulders look dropped/sloped; lower if they look shrugged. 0 = never lower than the game's own "
     "rest shoulder line."),
    ("shoulder_ratio", "Shoulder lift when arms go up", 0.0, 0.6, 0.05,
     "How much the shoulder (clavicle) rises as the arm is raised past 30 degrees."),
    ("hinge_max_deg", "Max finger bend (degrees)", 60.0, 120.0, 5.0,
     "Limit on how far finger joints curl toward the palm."),
]
FIND_HINT = {"man_base": "male_average", "woman_base": "female_average", "man_big": "male_big",
             "man_massive": "man_massive", "man_fat": "male_fat", "man_small": "man_small", "woman_big": "woman_big",
             "woman_fat": "woman_fat", "woman_small": "woman_small", "man_teen": "teen", "woman_teen": "female_teen",
             "man_child": "male_child", "woman_child": "child"}
BONE_LABEL = {"Hips": "Hips", "Spine": "Spine (lower)", "Spine1": "Spine (middle)", "Spine2": "Spine (upper)",
              "Spine3": "Chest", "Neck": "Neck", "Head": "Head"}


def bone_label(n):
    if n in BONE_LABEL:
        return BONE_LABEL[n]
    side = "L " if n.startswith("Left") else "R " if n.startswith("Right") else ""
    rest = n[4:] if n.startswith("Left") else n[5:] if n.startswith("Right") else n
    return side + {"Shoulder": "clavicle", "Arm": "upper arm", "ForeArm": "forearm", "Hand": "hand",
                   "UpLeg": "thigh", "Leg": "calf", "Foot": "foot", "ToeBase": "toes"}.get(rest, rest)


class Tooltip:
    def __init__(self, widget, text):
        self.w, self.text, self.tip = widget, text, None
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")

    def show(self, _e=None):
        if self.tip:
            return
        x = self.w.winfo_rootx() + 10
        y = self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.tip = tk.Toplevel(self.w)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        tk.Label(self.tip, text=self.text, bg=C["field"], fg=C["text"], wraplength=340, justify="left",
                 relief="solid", bd=1, padx=6, pady=4, font=("Segoe UI", 9)).pack()

    def hide(self, _e=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None


class App:
    def __init__(self, root, initial_video=None):
        self.root = root
        self.worker = None
        self.job_runner = None
        self.q = queue.Queue()
        self.last_result = None
        self.person = None
        self.people = None
        self._pv_cap = None
        self._pv_img = None
        self._pv_geom = None
        self._pv_fps = 30.0
        self.studio_vars = {}
        self.p3d, self._p3d_after = None, None
        root.title(f"{APP_NAME}: Converter v{APP_VERSION}")
        root.geometry("1420x1025")
        root.minsize(1240, 760)
        self._apply_theme()
        try:
            root.iconbitmap(default=ICON)
        except tk.TclError:
            pass
        self._build()
        self._load_job_into_form(self._initial_job())
        if initial_video:
            self.var["video"].set(initial_video)
            self._video_changed()
        root.after(100, self._poll)
        root.after(1200, self._check_setup)

    def _check_setup(self):
        try:
            cfg = cp.load_config()
            miss = cp.missing_signups(cfg)
            tools = cp.missing_tools(cfg)
        except Exception:  # noqa: BLE001
            return
        lines = []
        if miss:
            lines.append("AR27's free sign-up downloads aren't set up yet:\n" +
                         "\n".join(f"  - {n} ({s})" for n, s in miss) +
                         "\nRun AR27's install.bat after downloading them (Cyberpunk AR27 shares AR27's models).")
        if tools:
            lines.append("Cyberpunk AR27 can't find:\n" + "\n".join(f"  - {a}: {b}" for a, b in tools))
        if lines:
            messagebox.showinfo(APP_NAME, "\n\n".join(lines))

    # ---------- look (AR27's theme, Cyberpunk colours) ----------
    def _apply_theme(self):
        r = self.root
        r.configure(bg=C["bg"])
        s = ttk.Style(r)
        s.theme_use("clam")
        s.configure(".", background=C["bg"], foreground=C["text"], fieldbackground=C["field"],
                    bordercolor=C["border"], lightcolor=C["border"], darkcolor=C["border"],
                    troughcolor=C["field"], focuscolor=C["accent"], selectbackground=C["accent_dark"],
                    selectforeground="#ffffff", font=("Segoe UI", 10))
        s.configure("TFrame", background=C["bg"])
        s.configure("TLabel", background=C["bg"], foreground=C["text"])
        s.configure("Dim.TLabel", background=C["bg"], foreground=C["dim"])
        s.configure("TLabelframe", background=C["bg"], bordercolor=C["border"], relief="solid")
        s.configure("TLabelframe.Label", background=C["bg"], foreground=C["magenta"], font=("Segoe UI Semibold", 11))
        s.configure("TCheckbutton", background=C["bg"], foreground=C["text"], indicatorbackground=C["field"],
                    indicatorforeground=C["accent"])
        s.map("TCheckbutton", background=[("active", C["bg"])], foreground=[("disabled", C["dim"])],
              indicatorbackground=[("selected", C["accent_dark"]), ("active", C["border"])])
        s.configure("TEntry", fieldbackground=C["field"], foreground=C["text"], insertcolor=C["text"], padding=4)
        s.configure("TCombobox", fieldbackground=C["field"], background=C["field"], foreground=C["text"],
                    arrowcolor=C["accent"], padding=3)
        s.map("TCombobox", fieldbackground=[("readonly", C["field"])], foreground=[("readonly", C["text"])],
              selectbackground=[("readonly", C["field"])], selectforeground=[("readonly", C["text"])])
        r.option_add("*TCombobox*Listbox.background", C["field"])
        r.option_add("*TCombobox*Listbox.foreground", C["text"])
        r.option_add("*TCombobox*Listbox.selectBackground", C["accent_dark"])
        s.configure("TButton", background=C["panel"], foreground=C["text"], bordercolor=C["border"], padding=(10, 5))
        s.map("TButton", background=[("active", C["border"]), ("disabled", C["bg"])],
              foreground=[("disabled", C["dim"])])
        s.configure("Small.TButton", background=C["panel"], foreground=C["text"], bordercolor=C["border"],
                    padding=(6, 5))
        s.map("Small.TButton", background=[("active", C["border"]), ("disabled", C["bg"])],
              foreground=[("disabled", C["dim"])])
        s.configure("Accent.TButton", background=C["accent_dark"], foreground="#ffffff",
                    font=("Segoe UI Semibold", 11), padding=(18, 7))
        s.map("Accent.TButton", background=[("active", C["accent"]), ("disabled", C["panel"])],
              foreground=[("disabled", C["dim"])])
        s.configure("TNotebook", background=C["bg"], bordercolor=C["border"])
        s.configure("TNotebook.Tab", background=C["panel"], foreground=C["dim"], padding=(14, 4))
        s.map("TNotebook.Tab", background=[("selected", C["field"])], foreground=[("selected", C["accent"])])
        s.configure("Horizontal.TProgressbar", background=C["accent"], troughcolor=C["field"], bordercolor=C["border"])
        s.configure("Vertical.TScrollbar", background=C["panel"], troughcolor=C["bg"], arrowcolor=C["dim"])

    def _build_banner(self, parent):
        self.banner_lbl = tk.Label(parent, bg=C["bg"], bd=0, highlightthickness=0)
        self.banner_lbl.pack(fill="x")
        self._banner_src = None
        try:
            from PIL import Image
            self._banner_src = Image.open(BANNER)
        except Exception:  # noqa: BLE001
            self.banner_lbl.config(text=f"{APP_NAME}  v{APP_VERSION}", fg=C["gold"], font=("Georgia", 22, "bold"))
            return
        self._banner_w = 0
        self.banner_lbl.bind("<Configure>", self._fit_banner)
        tk.Label(self.banner_lbl, text=f"Version {APP_VERSION}", bg=C["bg"], fg=C["gold"],
                 font=("Georgia", 20, "bold")).place(relx=0.81, rely=0.5, anchor="center")
        warn = tk.Button(self.banner_lbl, text="☠  WARNING  ☠", command=self._show_warning,
                         bg=C["bg"], fg="#ff3b30", activebackground="#2a0d0d", activeforeground="#ff6b60",
                         font=("Segoe UI Symbol", 18, "bold"), relief="flat", bd=0, cursor="hand2",
                         highlightthickness=1, highlightbackground="#ff3b30", padx=12, pady=2)
        warn.place(relx=0.19, rely=0.5, anchor="center")
        Tooltip(warn, "Disclaimer, and how to avoid malware hidden in mods. Please read.")

    def _fit_banner(self, event):
        w = max(200, event.width)
        if abs(w - self._banner_w) < 8:
            return
        self._banner_w = w
        from PIL import Image, ImageTk
        iw, ih = self._banner_src.size
        scale = min(w / iw, BANNER_MAX_H / ih)
        img = self._banner_src.resize((max(1, int(iw * scale)), max(1, int(ih * scale))), Image.LANCZOS)
        self._banner_img = ImageTk.PhotoImage(img)
        self.banner_lbl.config(image=self._banner_img, height=img.size[1])

    def _show_warning(self):
        import webbrowser
        import disclaimer
        if getattr(self, "_warn_win", None) and self._warn_win.winfo_exists():
            self._warn_win.lift()
            return
        w = self._warn_win = tk.Toplevel(self.root)
        w.title(f"{APP_NAME}: {disclaimer.TITLE}")
        w.configure(bg=C["bg"])
        w.geometry("780x760")
        tk.Label(w, text="☠  WARNING  ☠", bg=C["bg"], fg="#ff3b30", font=("Segoe UI Symbol", 22, "bold")).pack(
            pady=(10, 4))
        fr = ttk.Frame(w)
        fr.pack(fill="both", expand=True, padx=12)
        t = tk.Text(fr, wrap="word", bg=C["panel"], fg=C["text"], relief="flat", padx=14, pady=10,
                    font=("Segoe UI", 11), cursor="arrow", highlightthickness=0)
        sb = ttk.Scrollbar(fr, command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        t.tag_configure("h1", font=("Georgia", 22, "bold"), foreground="#ff3b30", justify="center",
                        spacing1=10, spacing3=10)
        t.tag_configure("h2", font=("Georgia", 14, "bold"), foreground=C["gold"], spacing1=10, spacing3=4)
        t.tag_configure("p", spacing3=8)
        t.tag_configure("b", font=("Segoe UI", 12, "bold"), foreground=C["text"], spacing1=6, spacing3=8)
        t.tag_configure("bullet", lmargin1=8, lmargin2=26, spacing3=6)
        t.tag_configure("link", foreground=C["accent"], underline=True, lmargin1=8, lmargin2=26, spacing3=6)
        t.tag_configure("inlink", foreground=C["accent"], underline=True)
        for i, (style, v) in enumerate(disclaimer.CONTENT):
            if style == "link":
                text, url = v
                tag = f"url{i}"
                t.insert("end", "→ " + text + "\n", ("link", tag))
                t.tag_bind(tag, "<Button-1>", lambda _e, u=url: webbrowser.open(u))
            elif style == "bullet":
                t.insert("end", "•  " + v + "\n", "bullet")
            elif style in ("rich", "richp"):
                base = "bullet" if style == "rich" else "p"
                if style == "rich":
                    t.insert("end", "•  ", base)
                for k, part in enumerate(v):
                    if isinstance(part, str):
                        t.insert("end", part, base)
                        continue
                    tag = f"url{i}_{k}"
                    t.insert("end", part[0], (base, "inlink", tag))
                    t.tag_bind(tag, "<Button-1>", lambda _e, u=part[1]: webbrowser.open(u))
                t.insert("end", "\n", base)
            else:
                t.insert("end", v + "\n", style)
        t.config(state="disabled")
        ttk.Button(w, text="I understand", command=w.destroy, style="Accent.TButton").pack(pady=10)

    # ---------- small widgets ----------
    def _num_box(self, parent, var, lo, hi, res=1.0, width=5, signed=False):
        """AR27's typed-value box next to a slider (Enter / Tab / click away applies; clamped to the range)."""
        dec = 0 if res >= 1 else (2 if res >= 0.01 else 3)

        def fmt():
            try:
                x = float(var.get())
            except (tk.TclError, ValueError):
                return ""
            if dec == 0 and abs(x) < 0.5:
                return "0"
            return f"{x:+.{dec}f}" if signed else f"{x:.{dec}f}"
        e = tk.Entry(parent, width=width, justify="right", relief="flat", bd=0, highlightthickness=1,
                     highlightbackground=C["border"], highlightcolor=C["accent"], bg=C["field"], fg=C["accent"],
                     insertbackground=C["text"], font=("Segoe UI", 9))

        def show(*_a):
            if self.root.focus_get() is e:
                return
            e.delete(0, "end")
            e.insert(0, fmt())

        def apply(_ev=None):
            try:
                x = float(e.get().strip().replace(",", "."))
                x = max(lo, min(hi, x))
                var.set(round(round(x / res) * res, dec))
            except ValueError:
                pass
            e.after_idle(lambda: (e.delete(0, "end"), e.insert(0, fmt())))
            if _ev is not None and _ev.keysym in ("Return", "KP_Enter"):
                self.root.focus_set()
        for ev in ("<Return>", "<KP_Enter>", "<FocusOut>"):
            e.bind(ev, apply)
        e.bind("<FocusIn>", lambda _ev: e.select_range(0, "end"))
        var.trace_add("write", show)
        show()
        Tooltip(e, f"Type a value ({lo:g} to {hi:g}) and press Enter, or drag the bar.")
        return e

    def _slider(self, parent, var, lo, hi, res, length=190):
        return tk.Scale(parent, from_=lo, to=hi, resolution=res, orient="horizontal", variable=var, length=length,
                        showvalue=False, width=12, sliderlength=18, bg=C["accent_dark"], troughcolor=C["field"],
                        activebackground=C["accent"], highlightthickness=0, bd=0, sliderrelief="flat")

    # ---------- layout ----------
    def _build(self):
        self.var = {}
        pad = dict(padx=6, pady=3)
        self._build_banner(self.root)
        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True)
        self._build_people(body)
        main = ttk.Frame(body, padding=8)
        main.pack(side="left", fill="both", expand=True)
        self.tabs = ttk.Notebook(main)
        self.tabs.pack(fill="x")
        self.pages = {}
        for key, title, what in MODES:
            pg = ttk.Frame(self.tabs, padding=(6, 4, 6, 0))
            self.tabs.add(pg, text=f"   {title}   ")
            ttk.Label(pg, text=what, style="Dim.TLabel", wraplength=900).pack(anchor="w", pady=(0, 4))
            self.pages[key] = pg

        # 1. video and output (Animation tab)
        pg = self.pages["animation"]
        io = ttk.LabelFrame(pg, text="1. Video and output", padding=6)
        io.pack(fill="x", pady=(0, 4))
        self.var["video"] = tk.StringVar()
        ttk.Label(io, text="Video:").grid(row=0, column=0, sticky="w", **pad)
        e = ttk.Entry(io, textvariable=self.var["video"])
        e.grid(row=0, column=1, sticky="ew", **pad)
        e.bind("<FocusOut>", lambda _e: self._video_changed())
        ttk.Button(io, text="Browse...", command=self._browse_video).grid(row=0, column=2, **pad)
        drop_text = ("Drop a video file here" if HAVE_DND else
                     "Tip: drag a video onto 'Cyberpunk AR27' to open it here")
        self.drop = tk.Label(io, text=drop_text, height=1, pady=4, bg=C["field"], fg=C["accent"], relief="flat",
                             highlightthickness=1, highlightbackground=C["accent_dark"], font=("Segoe UI", 10, "italic"))
        self.drop.grid(row=1, column=0, columnspan=3, sticky="ew", **pad)
        if HAVE_DND:
            for target in (self.drop, e):
                target.drop_target_register(DND_FILES)
                target.dnd_bind("<<Drop>>", self._on_drop)
        self.info = ttk.Label(io, text="No video selected.", style="Dim.TLabel")
        self.info.grid(row=2, column=0, columnspan=3, sticky="w", **pad)
        self.var["output_dir"] = tk.StringVar()
        ttk.Label(io, text="Output folder:").grid(row=3, column=0, sticky="w", **pad)
        oe = ttk.Entry(io, textvariable=self.var["output_dir"])
        oe.grid(row=3, column=1, sticky="ew", **pad)
        oe.bind("<FocusOut>", lambda _e: self._people_refresh())
        ttk.Button(io, text="Browse...", command=self._browse_out).grid(row=3, column=2, **pad)
        self.var["mod_name"] = tk.StringVar()
        ttk.Label(io, text="Mod name:").grid(row=4, column=0, sticky="w", **pad)
        ttk.Entry(io, textvariable=self.var["mod_name"]).grid(row=4, column=1, sticky="ew", **pad)
        ttk.Label(io, text="(blank = from the video's name)", style="Dim.TLabel").grid(row=4, column=2, sticky="w")
        io.columnconfigure(1, weight=1)

        row2 = ttk.Frame(pg)
        row2.pack(fill="x")
        self._build_target(row2, pad)
        self._build_options(row2)
        self._build_studio(self.pages["studio"])

        # actions (shared, under the tabs)
        act = ttk.Frame(main)
        act.pack(fill="x", pady=(6, 0))
        self.btn_go = ttk.Button(act, text="Process video", command=self._start, style="Accent.TButton")
        self.btn_go.pack(side="left")
        self.btn_cancel = ttk.Button(act, text="Cancel", command=self._cancel, state="disabled", style="Small.TButton")
        self.btn_cancel.pack(side="left", padx=4)
        pb = ttk.Button(act, text="3D preview...", command=self._open_preview3d, style="Small.TButton")
        pb.pack(side="left", padx=(8, 0))
        Tooltip(pb, "See the animation in 3D (turn, zoom, play), with the Studio settings applied live. Needs one "
                    "run first (Process video); after that it updates as you move the Studio sliders.")
        self.var["studio_on"] = tk.BooleanVar(value=False)
        scb = ttk.Checkbutton(act, text="Use the Studio", variable=self.var["studio_on"])
        scb.pack(side="left", padx=(12, 0))
        Tooltip(scb, "Apply the Studio tab's bone-by-bone fine-tuning. Off = the animation as tracked.")
        ttk.Button(act, text="Save job...", command=self._save_job, style="Small.TButton").pack(side="left", padx=(10, 4))
        ttk.Button(act, text="Load job...", command=self._load_job, style="Small.TButton").pack(side="left")
        gb = ttk.Button(act, text="Game...", command=self._game_folder, style="Small.TButton")
        gb.pack(side="left", padx=(16, 0))
        Tooltip(gb, "Where Cyberpunk 2077 is installed (found automatically for Steam / GOG / Epic).")
        self.btn_open = ttk.Button(act, text="Output", command=self._open_out, state="disabled", style="Small.TButton")
        self.btn_open.pack(side="right")
        self.btn_prev = ttk.Button(act, text="Video", command=self._open_preview, state="disabled", style="Small.TButton")
        self.btn_prev.pack(side="right", padx=4)
        Tooltip(self.btn_open, "Open the output folder (the zip is selected).")
        Tooltip(self.btn_prev, "Play the preview video (the original next to the animation, front and side).")
        self.tabs.bind("<<NotebookTabChanged>>", self._on_tab)
        self.prog = ttk.Progressbar(main, maximum=len(cp.STEPS))
        self.prog.pack(fill="x", pady=(4, 0))
        self.step_lbl = ttk.Label(main, text="Ready.", foreground=C["accent"])
        self.step_lbl.pack(anchor="w")

        bottom = ttk.Frame(main)
        bottom.pack(fill="both", expand=True, pady=(4, 0))
        adj = ttk.LabelFrame(bottom, text="4. Manual adjustment (men / women body types; hover for help)",
                             padding=6)
        adj.pack(side="left", fill="y", padx=(0, 4))
        nb = ttk.Notebook(adj)
        nb.pack(fill="x")
        self.tweak_vars = {}
        for body in ("male", "female"):
            fr = ttk.Frame(nb, padding=4)
            nb.add(fr, text="Men" if body == "male" else "Women")
            self.tweak_vars[body] = {}
            for i, (k, lab, lo, hi, res, tip) in enumerate(TWEAKS):
                v = tk.DoubleVar()
                self.tweak_vars[body][k] = v
                lw = ttk.Label(fr, text=lab)
                lw.grid(row=i, column=0, sticky="w", padx=4, pady=2)
                sc = self._slider(fr, v, lo, hi, res)
                sc.grid(row=i, column=1, sticky="w", pady=2)
                self._num_box(fr, v, lo, hi, res, width=6).grid(row=i, column=2, sticky="w", padx=(4, 0))
                for w in (lw, sc):
                    Tooltip(w, tip)
            ttk.Button(fr, text=f"Reset to {body} preset", command=lambda b=body: self._reset_tweaks(b)).grid(
                row=len(TWEAKS), column=0, sticky="w", pady=4)
        lf = ttk.LabelFrame(bottom, text="Log", padding=4)
        lf.pack(side="left", fill="both", expand=True)
        self.logbox = tk.Text(lf, height=9, wrap="word", font=("Consolas", 9), bg=C["panel"], fg=C["text"],
                              insertbackground=C["text"], relief="flat", highlightthickness=1,
                              highlightbackground=C["border"], selectbackground=C["accent_dark"])
        sb = ttk.Scrollbar(lf, command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=sb.set)
        self.logbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        # the 3D preview follows every setting it shows
        for v in list(self.studio_vars.values()) + [self.var["studio_on"], self.var["studio_mirror"],
                                                    self.var["loop_blend"]]:
            v.trace_add("write", lambda *_a: self._preview_dirty())

    def _build_target(self, parent, pad):
        an = ttk.LabelFrame(parent, text="2. Which game animation to replace", padding=6)
        an.pack(side="left", fill="both", expand=True, padx=(0, 4))
        r = ttk.Frame(an)
        r.grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(r, text="Body types:").grid(row=0, column=0, sticky="nw", padx=(0, 4))
        for i, k in enumerate(cp.BODY_ORDER):
            self.var[f"body_{k}"] = tk.BooleanVar(value=k in ("man_base", "woman_base"))
            cb = ttk.Checkbutton(r, text=cp.body_label(k), variable=self.var[f"body_{k}"],
                                 command=self._custom_rows)
            cb.grid(row=i // 3, column=1 + i % 3, sticky="w", padx=4)
            Tooltip(cb, f"Rig {cp.BODY_TYPES[k][1]}. Every game animation is made for one body type; each ticked "
                        "type gets its own file, fitted to its own proportions."
                        + (" Teens and children: the game's own everyday animations only (nothing adult or romantic)."
                           if k in cp.CHILD_TEEN else ""))
        ttk.Label(an, text="Replace:").grid(row=1, column=0, sticky="w", **pad)
        self.var["target_label"] = tk.StringVar()
        tc = ttk.Combobox(an, textvariable=self.var["target_label"], state="readonly", width=44,
                          values=[cp.TARGETS[k]["label"] for k in cp.TARGET_ORDER])
        tc.grid(row=1, column=1, columnspan=2, sticky="w", **pad)
        tc.bind("<<ComboboxSelected>>", lambda _e: self._target_changed())
        self.target_help = ttk.Label(an, text="", style="Dim.TLabel", wraplength=470)
        self.target_help.grid(row=2, column=0, columnspan=3, sticky="w", **pad)
        # custom: any .anims + clips, one pair of rows per ticked body type (_custom_rows)
        self.custom = ttk.Frame(an)
        self.custom.grid(row=3, column=0, columnspan=3, sticky="ew")
        for k in cp.BODY_ORDER:
            self.var[f"c_{k}_anims"] = tk.StringVar()
            self.var[f"c_{k}_clips"] = tk.StringVar()
        for k in ("anim_name", "trim_start", "trim_end"):
            self.var[k] = tk.StringVar()
        ttk.Label(an, text="Animation name:").grid(row=4, column=0, sticky="w", **pad)
        ttk.Entry(an, textvariable=self.var["anim_name"], width=24).grid(row=4, column=1, sticky="w", **pad)
        ttk.Label(an, text="Trim (s): start").grid(row=5, column=0, sticky="w", **pad)
        tr = ttk.Frame(an)
        tr.grid(row=5, column=1, sticky="w")
        ttk.Entry(tr, textvariable=self.var["trim_start"], width=6).pack(side="left")
        ttk.Label(tr, text=" end").pack(side="left")
        ttk.Entry(tr, textvariable=self.var["trim_end"], width=6).pack(side="left")
        ttk.Label(tr, text=" (0 = full)").pack(side="left")
        an.columnconfigure(1, weight=1)

    def _build_options(self, parent):
        op = ttk.LabelFrame(parent, text="3. Options", padding=6)
        op.pack(side="left", fill="both")
        opts = [("fingers", "Track fingers (FAH)", "Fingers and wrists follow the video's hands."),
                ("hand_orient", "Hand orientation from FAH", "Turn the wrists to match the tracked hands."),
                ("hand_contact", "Hand-to-head contact fix", "A hand near the head lands on V's head (salutes)."),
                ("in_place", "Stay in place", "Keep V where the game stands them (an idle must not wander). Off = "
                                              "lock planted feet instead (for clips that move around)."),
                ("airborne", "Keep jumps", "Lift V off the floor when both feet leave the ground."),
                ("preview", "Make a preview video", "The video next to the animation, front and side."),
                ("export_glb", "Also export .glb", "The animation as a WolvenKit-style glb, "
                                                                         "for fine-tuning in Blender / WolvenKit."),
                ("make_zip", "Make a zip", "A zip with archive\\pc\\mod\\..., next to the folder, to install with "
                                                        "Vortex or MO2.")]
        half = (len(opts) + 1) // 2
        for i, (k, lab, tip) in enumerate(opts):
            self.var[k] = tk.BooleanVar()
            cb = ttk.Checkbutton(op, text=lab, variable=self.var[k])
            cb.grid(row=i % half, column=i // half, sticky="w", padx=6, pady=1)
            Tooltip(cb, tip)
        ttk.Label(op, text="Loop blend (s):").grid(row=half, column=0, sticky="w", padx=6, pady=(6, 0))
        self.var["loop_blend"] = tk.DoubleVar()
        lr = ttk.Frame(op)
        lr.grid(row=half + 1, column=0, columnspan=2, sticky="w", padx=6)
        self._slider(lr, self.var["loop_blend"], 0.0, 1.5, 0.01, length=200).pack(side="left")
        self._num_box(lr, self.var["loop_blend"], 0.0, 1.5, 0.01).pack(side="left", padx=4)
        ttk.Label(lr, text="s (0 = no blend)").pack(side="left")

    def _build_studio(self, pg):
        import retarget_cp77 as rc
        top = ttk.Frame(pg)
        top.pack(fill="x")
        self.var["studio_mirror"] = tk.BooleanVar(value=False)
        mb = ttk.Checkbutton(top, text="Mirror left / right", variable=self.var["studio_mirror"])
        mb.pack(side="left")
        Tooltip(mb, "A left or right bone you leave at 0 copies its partner's setting, mirrored.")
        ttk.Button(top, text="Reset all to 0", command=self._studio_reset).pack(side="left", padx=12)
        ttk.Button(top, text="3D preview...", command=self._open_preview3d).pack(side="left")
        ttk.Label(top, text="Degrees about V's own axes: X bends forward/back, Y turns, Z leans sideways. "
                            "Body position in cm.", style="Dim.TLabel").pack(side="left", padx=8)
        nb = ttk.Notebook(pg)
        nb.pack(fill="both", expand=True, pady=4)
        groups = []
        for g, b in rc.STUDIO_BONES:
            if g not in groups:
                groups.append(g)
        frames = {}
        for g in ["Body position"] + groups:
            fr = ttk.Frame(nb, padding=6)
            nb.add(fr, text=g)
            frames[g] = fr
            for c, ax in enumerate(("X", "Y", "Z")):
                ttk.Label(fr, text=ax, foreground=C["gold"]).grid(row=0, column=1 + 2 * c, columnspan=2)
        rows = [("Body position", rc.STUDIO_MOVE + "@move")] + list(rc.STUDIO_BONES)
        count = {}
        for g, b in rows:
            fr = frames[g]
            r = count.get(g, 0) + 1
            count[g] = r
            move = b.endswith("@move")
            ttk.Label(fr, text="Whole body (cm)" if move else bone_label(b), width=16).grid(row=r, column=0,
                                                                                            sticky="w", pady=2)
            lim, res = (STUDIO_POS, 1) if move else (STUDIO_ROT, 1)
            for c in range(3):
                v = tk.DoubleVar(value=0.0)
                self.studio_vars[(b, c)] = v
                self._slider(fr, v, -lim, lim, res, length=150).grid(row=r, column=1 + 2 * c, padx=(6, 0))
                self._num_box(fr, v, -lim, lim, res, width=5, signed=True).grid(row=r, column=2 + 2 * c,
                                                                                padx=(2, 8))

    # ---------- the people panel and This PC (from AR27) ----------
    def _build_people(self, parent):
        side = ttk.LabelFrame(parent, text="Who to convert", padding=6)
        side.pack(side="right", fill="y", padx=(0, 8), pady=8)
        self.pcanvas = tk.Canvas(side, width=PREV_W, height=PREV_H, bg=C["panel"], highlightthickness=1,
                                 highlightbackground=C["border"], cursor="hand2")
        self.pcanvas.pack()
        self.pcanvas.bind("<Button-1>", self._people_click)
        self.pframe = tk.IntVar(value=0)
        self.pscale = tk.Scale(side, from_=0, to=0, orient="horizontal", variable=self.pframe, length=PREV_W,
                               showvalue=False, width=12, sliderlength=18, bg=C["accent_dark"], troughcolor=C["field"],
                               activebackground=C["accent"], highlightthickness=0, bd=0, sliderrelief="flat",
                               command=lambda _v: self._people_draw())
        self.pscale.pack(fill="x", pady=(6, 0))
        self.ptime = ttk.Label(side, text="", style="Dim.TLabel")
        self.ptime.pack(anchor="w")
        self.pstatus = ttk.Label(side, text="", wraplength=PREV_W, justify="left")
        self.pstatus.pack(anchor="w", fill="x", pady=(4, 4))
        ttk.Button(side, text="Clear choice", command=self._people_clear).pack(anchor="w", pady=(4, 0))
        self._build_sysmon(side)
        self._people_draw()
        self._people_status()

    def _build_sysmon(self, side):
        import sysmon
        box = ttk.LabelFrame(side, text="This PC", padding=4)
        box.pack(side="bottom", fill="x", pady=(6, 0))
        s = ttk.Style(self.root)
        for name, col in (("ok", "#3fb950"), ("high", C["warn"]), ("full", C["bad"])):
            s.configure(f"{name}.Horizontal.TProgressbar", background=col, troughcolor=C["field"],
                        bordercolor=C["border"], lightcolor=col, darkcolor=col)
        self.mon_rows = {}
        for r, (k, lab) in enumerate((("vram", "GPU memory"), ("load", "GPU load"), ("ram", "RAM"))):
            ttk.Label(box, text=lab, width=11).grid(row=r, column=0, sticky="w")
            bar = ttk.Progressbar(box, maximum=100, length=200, style="ok.Horizontal.TProgressbar")
            bar.grid(row=r, column=1, sticky="ew", padx=4, pady=1)
            val = ttk.Label(box, text="-", style="Dim.TLabel", width=16)
            val.grid(row=r, column=2, sticky="w")
            self.mon_rows[k] = (bar, val)
        box.columnconfigure(1, weight=1)
        self.sysmon = sysmon.Monitor(every=1.0)
        self.root.after(1000, self._sysmon_tick)

    def _sysmon_tick(self):
        s = self.sysmon.latest
        g, r = s.get("gpu"), s.get("ram")
        vals = {"vram": (g[1] / g[2] * 100, f"{g[1]:.1f} / {g[2]:.0f} GB") if g else None,
                "load": (g[3], f"{g[3]:.0f}%") if g else None,
                "ram": (r[0] / r[1] * 100, f"{r[0]:.1f} / {r[1]:.0f} GB") if r else None}
        for k, (bar, lab) in self.mon_rows.items():
            v = vals[k]
            if v is None:
                bar["value"] = 0
                lab.config(text="not readable")
                continue
            pct, txt = v
            bar["value"] = pct
            level = "ok" if pct < 80 or k == "load" else ("high" if pct < 95 else "full")
            bar.config(style=f"{level}.Horizontal.TProgressbar")
            lab.config(text=txt)
        self.root.after(1000, self._sysmon_tick)

    def _work(self):
        j = self._form_to_job()
        if not j["video"] or not j["output_dir"]:
            return None
        return cp.job_paths(j)[3]

    def _people_refresh(self):
        """Show the video; with people boxes when this video was tracked in this output folder."""
        import cv2
        self.people = None
        work = self._work()
        clip = self.var["video"].get()
        if work and os.path.exists(os.path.join(work, "people.json")) and os.path.exists(os.path.join(work, "clip.mp4")):
            try:
                with open(os.path.join(work, "source.json"), encoding="utf-8") as f:
                    same = json.load(f) == cp.source_key(self._form_to_job())
            except Exception:  # noqa: BLE001
                same = False
            if same:
                with open(os.path.join(work, "people.json"), encoding="utf-8") as f:
                    self.people = json.load(f)
                clip = os.path.join(work, "clip.mp4")
        if self._pv_cap is not None:
            self._pv_cap.release()
            self._pv_cap = None
        if clip and os.path.exists(clip):
            self._pv_cap = cv2.VideoCapture(clip)
            n = int(self._pv_cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
            self._pv_fps = self._pv_cap.get(cv2.CAP_PROP_FPS) or 30.0
            self.pscale.config(to=max(0, n - 1))
            self.pframe.set(min(self.pframe.get(), n - 1) if self.people else n // 2)
        self._people_draw()
        self._people_status()

    def _people_draw(self):
        cv = self.pcanvas
        cv.delete("all")
        self._pv_geom = None
        if self._pv_cap is None:
            cv.create_text(PREV_W // 2, PREV_H // 2, text="Choose a video", fill=C["dim"], font=("Segoe UI", 11))
            self.ptime.config(text="")
            return
        import cv2
        from PIL import Image, ImageTk
        t = int(self.pframe.get())
        self._pv_cap.set(cv2.CAP_PROP_POS_FRAMES, t)
        ok, img = self._pv_cap.read()
        if not ok:
            return
        h, w = img.shape[:2]
        sc = min(PREV_W / w, PREV_H / h)
        dw, dh = max(1, int(w * sc)), max(1, int(h * sc))
        ox, oy = (PREV_W - dw) // 2, (PREV_H - dh) // 2
        pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).resize((dw, dh), Image.BILINEAR)
        self._pv_img = ImageTk.PhotoImage(pil)
        cv.create_image(ox, oy, anchor="nw", image=self._pv_img)
        self._pv_geom = (sc, ox, oy)
        self.ptime.config(text=f"frame {t}  ({t / (self._pv_fps or 30.0):.1f} s)")
        for p in (self.people or {}).get("people", []):
            b = p["boxes"].get(str(t))
            if not b:
                continue
            x0, y0, x1, y1 = (ox + b[0] * sc, oy + b[1] * sc, ox + b[2] * sc, oy + b[3] * sc)
            sel = p["id"] == self.person
            col = C["gold"] if sel else C["accent"]
            cv.create_rectangle(x0, y0, x1, y1, outline=col, width=4 if sel else 2)
            tag = str(p["label"])
            cv.create_rectangle(x0, y0, x0 + 14 + 13 * len(tag), y0 + 26, fill=col, outline=col)
            cv.create_text(x0 + 7 + 6.5 * len(tag), y0 + 13, text=tag, fill=C["bg"], font=("Segoe UI", 13, "bold"))

    def _people_click(self, e):
        ps = (self.people or {}).get("people") or []
        if not ps or not self._pv_geom:
            self._people_status("Press Process video first: the people in the video are found while the body is "
                                "tracked. If there is more than one, it stops and asks you to click one.")
            return
        sc, ox, oy = self._pv_geom
        x, y = (e.x - ox) / sc, (e.y - oy) / sc
        t = str(int(self.pframe.get()))
        hits = [p for p in ps if t in p["boxes"] and p["boxes"][t][0] <= x <= p["boxes"][t][2]
                and p["boxes"][t][1] <= y <= p["boxes"][t][3]]
        if not hits:
            self._people_status("Click inside a box (scrub to another frame if the person isn't boxed here).")
            return
        self.person = min(hits, key=lambda q: (q["boxes"][t][2] - q["boxes"][t][0]) *
                          (q["boxes"][t][3] - q["boxes"][t][1]))["id"]
        self._people_draw()
        self._people_status()

    def _people_clear(self):
        self.person = None
        self._people_draw()
        self._people_status()

    def _people_status(self, msg=None):
        ps = (self.people or {}).get("people") or []
        if msg is None:
            chosen = next((p for p in ps if p["id"] == self.person), None)
            if not self.people:
                msg = ("People are found while the body is tracked. With more than one person in the video, the "
                       "converter stops and asks you to click the one to convert.")
            elif chosen:
                msg = f"Converting person {chosen['label']} (gold box). Press Process video."
            elif len(ps) > 1:
                msg = f"{len(ps)} people in this video. Click the one to convert."
            else:
                msg = "One person in this video: nothing to choose."
        waiting = len(ps) > 1 and self.person is None
        self.pstatus.config(text=msg, foreground=C["gold"] if waiting else C["text"])

    # ---------- target helpers ----------
    def _target_key(self):
        lab = self.var["target_label"].get()
        return next((k for k in cp.TARGET_ORDER if cp.TARGETS[k]["label"] == lab), "inv_stand")

    def _ticked_bodies(self):
        return [k for k in cp.BODY_ORDER if self.var[f"body_{k}"].get()]

    def _target_changed(self):
        k = self._target_key()
        t = cp.TARGETS[k]
        help_ = t["help"]
        if k != "custom":
            no = [cp.body_label(b) for b in self._ticked_bodies() if not t.get(b)]
            if no:
                help_ += "  (No file for: " + ", ".join(no) + ". Those are skipped.)"
        self.target_help.config(text=help_)
        if k == "custom":
            self.custom.grid()
        else:
            self.custom.grid_remove()
        self._custom_rows(retarget_help=False)

    def _custom_rows(self, retarget_help=True):
        """One '.anims + clips' pair of rows per ticked body type (Other game animation)."""
        for w in self.custom.winfo_children():
            w.destroy()
        bodies = self._ticked_bodies()
        if not bodies:
            ttk.Label(self.custom, text="Tick a body type above.", style="Dim.TLabel").grid(row=0, column=0, padx=6)
        if bodies:
            for c, h in ((1, ".anims file (Find...)"), (3, "clips (List...)")):
                ttk.Label(self.custom, text=h, style="Dim.TLabel").grid(row=0, column=c, sticky="w")
        for i, b in enumerate(bodies, start=1):     # one compact row per body type
            short = {"man_base": "Male V / avg", "woman_base": "Female V / avg"}.get(
                b, cp.body_label(b).split(" (")[0])
            ttk.Label(self.custom, text=short, foreground=C["gold"], width=13).grid(row=i, column=0, sticky="w",
                                                                                   padx=(6, 2))
            ae = ttk.Entry(self.custom, textvariable=self.var[f"c_{b}_anims"], width=22)
            ae.grid(row=i, column=1, sticky="ew", pady=1)
            Tooltip(ae, f"{cp.body_label(b)}: the game's .anims file (its path inside the game).")
            ttk.Button(self.custom, text="Find", width=5, command=lambda x=b: self._find(x)).grid(row=i, column=2,
                                                                                                 padx=2)
            ttk.Entry(self.custom, textvariable=self.var[f"c_{b}_clips"], width=16).grid(row=i, column=3,
                                                                                        sticky="ew", pady=1)
            ttk.Button(self.custom, text="List", width=5, command=lambda x=b: self._list_clips(x)).grid(
                row=i, column=4, padx=2)
        self.custom.columnconfigure(1, weight=3)
        self.custom.columnconfigure(3, weight=2)
        if retarget_help:
            self._target_changed()

    def _bg(self, label, fn, done):
        """Run fn() off the window thread; done(result) back on it (errors shown)."""
        self.step_lbl.config(text=label)

        def work():
            try:
                r = fn()
                self.root.after(0, lambda: (self.step_lbl.config(text="Ready."), done(r)))
            except Exception as e:  # noqa: BLE001
                self.root.after(0, lambda: (self.step_lbl.config(text="Ready."),
                                            messagebox.showerror(APP_NAME, str(e))))
        threading.Thread(target=work, daemon=True).start()

    def _pick_list(self, title, items, multi=False):
        w = tk.Toplevel(self.root)
        w.title(title)
        w.configure(bg=C["bg"])
        w.geometry("640x520")
        lb = tk.Listbox(w, selectmode="extended" if multi else "browse", bg=C["panel"], fg=C["text"],
                        selectbackground=C["accent_dark"], font=("Consolas", 9), relief="flat")
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for it in items:
            lb.insert("end", it)
        out = []

        def ok():
            out.extend(lb.get(i) for i in lb.curselection())
            w.destroy()
        ttk.Button(w, text="OK", command=ok, style="Accent.TButton").pack(pady=(0, 8))
        w.transient(self.root)
        w.grab_set()
        self.root.wait_window(w)
        return out

    def _find(self, body):
        text = simpledialog.askstring(APP_NAME, f"{cp.body_label(body)}: part of the .anims path to look for.\n"
                                                "Each body type's animations are in its own folder (suggested "
                                                "below); add more words to narrow it, e.g. male_big__stand",
                                      parent=self.root, initialvalue=FIND_HINT.get(body, ""))
        if not text:
            return

        def done(hits):
            if not hits:
                messagebox.showinfo(APP_NAME, f"No .anims path contains '{text}'.")
                return
            pick = self._pick_list(f"Game animation files with '{text}'", hits)
            if pick:
                self.var[f"c_{body}_anims"].set(pick[0])
        self._bg("Searching the game's archives (the first search reads every archive: a minute or two)...",
                 lambda: cp.find_anims(text), done)

    def _list_clips(self, body):
        path = self.var[f"c_{body}_anims"].get().strip()
        if not path:
            messagebox.showinfo(APP_NAME, "Choose the .anims file first (Find...).")
            return

        def done(clips):
            pick = self._pick_list(f"Clips in {os.path.basename(path)} (Ctrl-click for several)",
                                   [f"{n}    ({d:.2f} s)" for n, d in clips], multi=True)
            if pick:
                self.var[f"c_{body}_clips"].set(", ".join(p.split("    ")[0] for p in pick))
        self._bg("Reading the clips from your game...", lambda: cp.list_clips(path), done)

    def _game_folder(self):
        cfg = cp.load_config()
        d = filedialog.askdirectory(title="Your Cyberpunk 2077 folder (has bin\\x64\\Cyberpunk2077.exe)",
                                    initialdir=cfg.get("game_dir") or None)
        if not d:
            return
        if not os.path.exists(os.path.join(d, "bin", "x64", "Cyberpunk2077.exe")):
            messagebox.showerror(APP_NAME, "That folder has no bin\\x64\\Cyberpunk2077.exe.")
            return
        cp.save_config_keys(game_dir=os.path.normpath(d))
        messagebox.showinfo(APP_NAME, f"Game folder: {d}\nVersion {cp.game_version(cp.load_config())}")

    # ---------- 3D preview ----------
    def _open_preview3d(self):
        import cp_preview3d
        if self.p3d is not None and self.p3d.alive():
            self.p3d.top.lift()
            return
        work = self._work()
        npz = os.path.join(work, "preview.npz") if work else ""
        if not npz or not os.path.exists(npz):
            messagebox.showinfo(APP_NAME, "Process the video once first (with this video and output folder). The "
                                          "3D preview then shows it, and updates live as you move the Studio "
                                          "sliders.")
            return
        try:
            data, fps = cp.load_preview(npz)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror(APP_NAME, f"Can't read the preview data ({e}). Process the video again.")
            return
        self.p3d = cp_preview3d.PreviewWindow(self.root, data, fps, self._form_to_job())
        try:
            self.p3d.top.iconbitmap(ICON)
        except tk.TclError:
            pass

    def _preview_dirty(self):
        if self.p3d is None or not self.p3d.alive():
            return
        if self._p3d_after:
            self.root.after_cancel(self._p3d_after)

        def go():
            self._p3d_after = None
            if self.p3d is not None and self.p3d.alive():
                try:
                    self.p3d.refresh(self._form_to_job())
                except Exception:  # noqa: BLE001  (a half-typed value: wait for the next change)
                    pass
        self._p3d_after = self.root.after(150, go)

    # ---------- studio ----------
    def _studio_reset(self):
        for v in self.studio_vars.values():
            v.set(0.0)

    def _studio_job(self):
        import retarget_cp77 as rc
        bones = {}
        for _g, b in rc.STUDIO_BONES:
            vals = [float(self.studio_vars[(b, c)].get()) for c in range(3)]
            if any(abs(x) > 1e-6 for x in vals):
                bones[b] = vals
        mv = [float(self.studio_vars[(rc.STUDIO_MOVE + "@move", c)].get()) for c in range(3)]
        return {"on": self.var["studio_on"].get(), "mirror": self.var["studio_mirror"].get(), "bones": bones,
                "move_cm": mv}

    def _on_tab(self, _e=None):
        studio = self.tabs.index(self.tabs.select()) == 1
        self.btn_go.config(text="Make again" if studio else "Process video")

    # ---------- job <-> form ----------
    def _initial_job(self):
        if os.path.exists(LAST_JOB):
            try:
                with open(LAST_JOB, encoding="utf-8") as f:
                    return cp.new_job(**json.load(f))
            except Exception:  # noqa: BLE001
                pass
        return cp.new_job()

    def _load_job_into_form(self, j):
        import retarget_cp77 as rc
        for k in ("video", "output_dir", "mod_name", "anim_name"):
            self.var[k].set(j.get(k) or "")
        for k in ("trim_start", "trim_end"):
            self.var[k].set(str(j.get(k) or 0))
        for k in ("fingers", "hand_orient", "hand_contact", "in_place", "airborne", "preview", "export_glb",
                  "make_zip"):
            self.var[k].set(bool(j.get(k)))
        self.var["loop_blend"].set(float(j.get("loop_blend", 0.5)))
        bodies = {cp.body_key(b) for b in (j.get("bodies") or [])}
        custom = {cp.body_key(k): v for k, v in (j.get("custom") or {}).items()}
        for k in cp.BODY_ORDER:
            self.var[f"body_{k}"].set(k in bodies)
            c = custom.get(k) or {}
            self.var[f"c_{k}_anims"].set(c.get("anims", ""))
            self.var[f"c_{k}_clips"].set(", ".join(c.get("clips", [])))
        for b in ("male", "female"):
            tw = dict(cp.BODY_PRESETS[b], **((j.get("tweaks") or {}).get(b) or {}))
            for k, v in self.tweak_vars[b].items():
                v.set(float(tw[k]))
        self.var["target_label"].set(cp.TARGETS.get(j.get("target"), cp.TARGETS["inv_stand"])["label"])
        self._target_changed()
        st = j.get("studio") or {}
        self.var["studio_on"].set(bool(st.get("on")))
        self.var["studio_mirror"].set(bool(st.get("mirror")))
        self._studio_reset()
        for b, vals in (st.get("bones") or {}).items():
            for c in range(3):
                if (b, c) in self.studio_vars:
                    self.studio_vars[(b, c)].set(float(vals[c]))
        for c, x in enumerate(st.get("move_cm") or [0, 0, 0]):
            self.studio_vars[(rc.STUDIO_MOVE + "@move", c)].set(float(x))
        self.person = j.get("person")
        self._video_changed()

    def _reset_tweaks(self, body):
        for k, v in self.tweak_vars[body].items():
            v.set(cp.BODY_PRESETS[body][k])

    def _form_to_job(self):
        def num(k):
            try:
                return float(self.var[k].get() or 0)
            except ValueError:
                return 0.0
        j = cp.new_job()
        for k in ("video", "output_dir", "mod_name", "anim_name"):
            j[k] = self.var[k].get().strip()
        j["trim_start"], j["trim_end"] = num("trim_start"), num("trim_end")
        for k in ("fingers", "hand_orient", "hand_contact", "in_place", "airborne", "preview", "export_glb",
                  "make_zip"):
            j[k] = bool(self.var[k].get())
        j["loop_blend"] = round(float(self.var["loop_blend"].get()), 2)
        j["bodies"] = self._ticked_bodies()
        j["target"] = self._target_key()
        j["custom"] = {b: {"anims": self.var[f"c_{b}_anims"].get().strip(),
                           "clips": [c.strip() for c in self.var[f"c_{b}_clips"].get().split(",") if c.strip()]}
                       for b in cp.BODY_ORDER if self.var[f"c_{b}_anims"].get().strip()}
        j["tweaks"] = {b: {k: round(float(v.get()), 3) for k, v in self.tweak_vars[b].items()}
                       for b in ("male", "female")}
        j["studio"] = self._studio_job()
        j["person"] = self.person
        return j

    def _browse_video(self):
        p = filedialog.askopenfilename(title="Choose a video", filetypes=VIDEO_TYPES)
        if p:
            self.var["video"].set(p)
            self._video_changed()

    def _on_drop(self, event):
        p = self.root.tk.splitlist(event.data)[0] if event.data else ""
        if p:
            self.var["video"].set(p)
            self._video_changed()

    def _browse_out(self):
        d = filedialog.askdirectory(title="Output folder (short path without spaces is safest, e.g. D:\\CP_mods)")
        if d:
            self.var["output_dir"].set(d)
            self._people_refresh()

    def _video_changed(self):
        p = self.var["video"].get().strip()
        if p and os.path.exists(p):
            try:
                import cv2
                cap = cv2.VideoCapture(p)
                n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS) or 30
                w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                cap.release()
                self.info.config(text=f"{os.path.basename(p)}: {n / fps:.1f} s, {fps:.0f} fps, {w}x{h}")
            except Exception:  # noqa: BLE001
                self.info.config(text=os.path.basename(p))
        else:
            self.info.config(text="No video selected.")
        self._people_refresh()

    def _save_job(self):
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Job", "*.json")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self._form_to_job(), f, indent=2)

    def _load_job(self):
        p = filedialog.askopenfilename(filetypes=[("Job", "*.json")])
        if p:
            with open(p, encoding="utf-8-sig") as f:
                self._load_job_into_form(cp.new_job(**json.load(f)))

    # ---------- run ----------
    def _start(self):
        j = self._form_to_job()
        if not j["video"] or not os.path.exists(j["video"]):
            messagebox.showerror(APP_NAME, "Choose a video file first.")
            return
        if not j["output_dir"]:
            messagebox.showerror(APP_NAME, "Choose an output folder first.")
            return
        if not j["bodies"]:
            messagebox.showerror(APP_NAME, "Tick at least one body type.")
            return
        if not cp.job_targets(j):
            messagebox.showerror(APP_NAME, "Nothing to make: the chosen game animation has no file for the ticked body "
                                           "types. For 'Other game animation', fill in the .anims file and its clips "
                                           "for each ticked body type (Find... and List clips...).")
            return
        skip = cp.skipped_bodies(j)
        if skip and not messagebox.askokcancel(APP_NAME, "No file for: " + ", ".join(cp.body_label(b) for b in skip)
                                               + ".\nThose body types are skipped. Continue?"):
            return
        with open(LAST_JOB, "w", encoding="utf-8") as f:
            json.dump(j, f, indent=2)
        self.logbox.delete("1.0", "end")
        self.prog["value"] = 0
        self.btn_go.config(state="disabled")
        self.btn_cancel.config(state="normal")
        self.job_runner = cp.Job(j, log=lambda m: self.q.put(("log", m)),
                                 progress=lambda i, n, f: self.q.put(("prog", (i, n, f))))

        def work():
            try:
                self.q.put(("done", self.job_runner.run()))
            except cp.Cancelled:
                self.q.put(("cancelled", None))
            except cp.NeedPerson:
                self.q.put(("pick", None))
            except Exception as e:  # noqa: BLE001
                self.q.put(("failed", str(e)))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def _cancel(self):
        if self.job_runner:
            self.job_runner.cancel()
            self.step_lbl.config(text="Cancelling...")

    def _poll(self):
        labels = {"prepare": "Preparing video", "body": "Tracking the body (FAB)... a minute or two",
                  "hands": "Tracking the hands (FAH)", "game": "Reading the game's animation",
                  "retarget": "Fitting to V's skeleton", "checks": "Checking for pops",
                  "import": "Writing the game's animation file (WolvenKit)", "package": "Building the mod",
                  "done": "Done"}
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.logbox.insert("end", data + "\n")
                    self.logbox.see("end")
                elif kind == "prog":
                    i, name, f = data
                    self.prog["value"] = i + f
                    self.step_lbl.config(text=labels.get(name, name))
                else:
                    self.btn_go.config(state="normal")
                    self.btn_cancel.config(state="disabled")
                    if kind == "pick":
                        self.step_lbl.config(text="A choice is needed (panel on the right), then press Process "
                                                  "video again.")
                        self._people_refresh()
                        messagebox.showinfo(APP_NAME, "There is more than one person in this video.\n\nClick the "
                                                      "person to convert in the 'Who to convert' panel on the right, "
                                                      "then press Process video again. The tracking is saved.")
                    elif kind == "done":
                        self.last_result = data
                        self.btn_open.config(state="normal")
                        self.btn_prev.config(state="normal" if data.get("preview") else "disabled")
                        self.step_lbl.config(text=f"Done in {data.get('seconds', '?')} s.")
                        if self.p3d is not None and self.p3d.alive():     # show the new run
                            self.p3d.top.destroy()
                            self.p3d = None
                            self._open_preview3d()
                        self._people_refresh()
                        what = "\n".join(f"  {cp.body_label(b)}: {f} ({', '.join(c)})"
                                         for b, (f, c) in data["targets"].items())
                        messagebox.showinfo(APP_NAME, "Done!\n\nReplaced:\n" + what + "\n\nInstall: copy "
                                            f"{os.path.basename(data['archive'])} into <Cyberpunk 2077>\\archive\\pc\\"
                                            "mod\\ (or install the zip with Vortex / MO2). Delete it to undo.")
                    elif kind == "failed":
                        self.step_lbl.config(text="Failed. See the log.")
                        messagebox.showerror(APP_NAME, data)
                    else:
                        self.step_lbl.config(text="Cancelled.")
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _open_out(self):
        if self.last_result:
            z = self.last_result.get("zip")
            if z and os.path.exists(z):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(z)])
            else:
                os.startfile(self.last_result["mod_dir"])

    def _open_preview(self):
        if self.last_result and self.last_result.get("preview"):
            os.startfile(self.last_result["preview"])


def main():
    initial = sys.argv[1] if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) else None
    root = TkinterDnD.Tk() if HAVE_DND else tk.Tk()
    app = App(root, initial)
    if "--selftest" in sys.argv:
        shot = sys.argv[sys.argv.index("--screenshot") + 1] if "--screenshot" in sys.argv else None
        tab = sys.argv[sys.argv.index("--tab") + 1] if "--tab" in sys.argv else None

        def finish():
            if tab:
                app.tabs.select(int(tab))
                root.update()
            if "--preview3d" in sys.argv:
                app._open_preview3d()
                root.update()
                if app.p3d is not None:
                    app.p3d.goto(int(sys.argv[sys.argv.index("--preview3d") + 1]))
                    app.p3d.top.update()
                    if shot:
                        from PIL import ImageGrab
                        t = app.p3d.top
                        t.lift()
                        t.update()
                        x, y = t.winfo_rootx(), t.winfo_rooty()
                        ImageGrab.grab(bbox=(x, y, x + t.winfo_width(), y + t.winfo_height()),
                                       all_screens=True).save(shot.replace(".png", "_3d.png"))
            if shot:
                try:
                    from PIL import ImageGrab
                    root.lift()
                    root.update()
                    x, y = root.winfo_rootx(), root.winfo_rooty()
                    ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()),
                                   all_screens=True).save(shot)
                except Exception as e:  # noqa: BLE001
                    print("screenshot failed:", e)
            root.destroy()
        root.after(2500, finish)
    root.mainloop()


if __name__ == "__main__":
    main()
