"""Cyberpunk AR27 3D preview: see the animation with the Studio settings and the loop blend applied live, before
exporting. Modelled on AR27's preview3d.py (OpenGL via PyOpenGL + pyopengltk, already in AR27's Python).

Fed by every run: the pipeline saves the animation as it is before the user's adjustments (<work>/preview.npz,
one entry per body type); this window re-applies them with cp_pipeline.finish_motion(), the same function the
export uses, so what you see is what 'Make again' writes. Skeleton only for now (V's body meshes: later).
glTF frame: Y up, the character faces -Z, metres.
"""
import numpy as np
import tkinter as tk
from tkinter import ttk

import cp_pipeline as cp

COLORS = {"Left": (0.95, 0.55, 0.25), "Right": (0.30, 0.55, 1.0), "": (0.85, 0.88, 0.95)}
SKIP = ("Root", "Trajectory", "reference_joint", "WeaponLeft", "WeaponRight", "LeftEye", "RightEye")


def drawn_bones(names, parents):
    keep = [not any(n.startswith(s) for s in SKIP) and not n.endswith("_JNT") for n in names]
    return [(i, p) for i, p in enumerate(parents) if p >= 0 and keep[i] and keep[p]]


def side_color(name):
    return COLORS["Left"] if name.startswith("Left") else COLORS["Right"] if name.startswith("Right") else COLORS[""]


class _View:
    @staticmethod
    def make(parent, owner):
        from OpenGL import GL, GLU
        from pyopengltk import OpenGLFrame

        class View(OpenGLFrame):
            def initgl(self):
                GL.glClearColor(0.03, 0.035, 0.07, 1.0)
                GL.glEnable(GL.GL_DEPTH_TEST)
                GL.glEnable(GL.GL_LINE_SMOOTH)
                GL.glViewport(0, 0, max(1, self.width), max(1, self.height))

            def redraw(self):
                o = owner
                GL.glViewport(0, 0, max(1, self.width), max(1, self.height))
                GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
                GL.glMatrixMode(GL.GL_PROJECTION)
                GL.glLoadIdentity()
                GLU.gluPerspective(40.0, max(1, self.width) / max(1, self.height), 0.05, 100.0)
                GL.glMatrixMode(GL.GL_MODELVIEW)
                GL.glLoadIdentity()
                cy, sy = np.cos(o.yaw), np.sin(o.yaw)
                cp_, sp = np.cos(o.pitch), np.sin(o.pitch)
                # yaw 0 = in front of the character (it faces -Z, so the camera sits at -Z)
                eye = o.target + o.dist * np.array([sy * cp_, sp, -cy * cp_])
                GLU.gluLookAt(*eye, *o.target, 0, 1, 0)
                GL.glLineWidth(1.0)
                GL.glBegin(GL.GL_LINES)
                g = 3.0
                for k in np.arange(-g, g + 1e-6, 0.25):
                    major = abs(k) < 1e-6
                    GL.glColor3f(*((0.25, 0.27, 0.45) if major else (0.12, 0.13, 0.22)))
                    GL.glVertex3f(k, o.floor, -g)
                    GL.glVertex3f(k, o.floor, g)
                    GL.glVertex3f(-g, o.floor, k)
                    GL.glVertex3f(g, o.floor, k)
                GL.glEnd()
                if o.world is None:
                    return
                P = o.world[min(o.frame, len(o.world) - 1)]
                GL.glLineWidth(4.0)
                GL.glBegin(GL.GL_LINES)
                for i, p in o.pairs:
                    GL.glColor3f(*o.cols[i])
                    GL.glVertex3f(*P[p])
                    GL.glVertex3f(*P[i])
                GL.glEnd()
                GL.glPointSize(6.0)
                GL.glColor3f(1, 1, 1)
                GL.glBegin(GL.GL_POINTS)
                for i, _ in o.pairs:
                    GL.glVertex3f(*P[i])
                GL.glEnd()

        return View(parent, width=880, height=600)


class PreviewWindow:
    """Toplevel: 3D view, timeline, play, body type; refresh(job) re-applies the Studio / loop blend."""

    def __init__(self, root, data, fps, job, title="Cyberpunk AR27: 3D preview"):
        self.data, self.fps = data, fps
        self.top = tk.Toplevel(root)
        self.top.title(title)
        self.top.geometry("920x780")
        self.top.configure(bg="#07080f")
        self.world, self.frame, self.playing = None, 0, False
        self.yaw, self.pitch, self.dist = 0.0, 0.15, 3.6
        self.target, self.floor = np.array([0.0, 0.9, 0.0]), 0.0
        self.body = tk.StringVar(value=next(iter(data)))
        self.job = job
        try:
            self.view = _View.make(self.top, self)
            self.view.pack(fill="both", expand=True)
        except Exception as e:  # noqa: BLE001
            self.view = None
            tk.Label(self.top, text=f"The 3D preview needs PyOpenGL + pyopengltk (AR27's installer adds them).\n{e}",
                     bg="#07080f", fg="#e5534b").pack(fill="both", expand=True)
        bar = ttk.Frame(self.top)
        bar.pack(fill="x", padx=8, pady=6)
        self.btn = ttk.Button(bar, text="Play", width=7, command=self.toggle)
        self.btn.pack(side="left")
        T = len(next(iter(data.values()))[2])
        self.scale = ttk.Scale(bar, from_=0, to=max(1, T - 1), orient="horizontal",
                               command=lambda v: self.goto(int(float(v))))
        self.scale.pack(side="left", fill="x", expand=True, padx=8)
        self.lbl = ttk.Label(bar, text="", width=24)
        self.lbl.pack(side="left")
        bar2 = ttk.Frame(self.top)
        bar2.pack(fill="x", padx=8, pady=(0, 4))
        ttk.Label(bar2, text="Body type:").pack(side="left")
        for b in data:
            ttk.Radiobutton(bar2, text=cp.body_label(b), value=b, variable=self.body,
                            command=lambda: self.refresh(self.job, recenter=True)).pack(side="left", padx=4)
        ttk.Label(bar2, text="  View:").pack(side="left", padx=(12, 2))
        for text, yaw in (("Front", 0.0), ("Side", np.pi / 2), ("Back", np.pi), ("Other side", -np.pi / 2)):
            ttk.Button(bar2, text=text, command=lambda y=yaw: self._view_preset(y)).pack(side="left", padx=2)
        ttk.Label(self.top, text="Drag: turn  |  right-drag: move  |  wheel: zoom  |  orange = V's left, blue = "
                                 "V's right  |  Studio sliders and Loop blend update this view",
                  foreground="#8d91aa", background="#07080f").pack(anchor="w", padx=8, pady=(0, 6))
        if self.view is not None:
            v = self.view
            v.bind("<ButtonPress-1>", self._press)
            v.bind("<B1-Motion>", self._orbit)
            v.bind("<ButtonPress-3>", self._press)
            v.bind("<B3-Motion>", self._pan)
            v.bind("<MouseWheel>", self._zoom)
        self.refresh(job, recenter=True)

    def refresh(self, job, recenter=False):
        self.job = job
        names, parents, t, q = self.data[self.body.get()]
        out_t, out_q, _ = cp.finish_motion(names, parents, t, q, job)
        import retarget_cp77 as rc
        wp, _ = rc.fk_world(parents, out_t, out_q)
        self.world = wp
        self.pairs = drawn_bones(names, parents)
        self.cols = {i: side_color(names[i]) for i, _ in self.pairs}
        if recenter:
            hips = names.index("Hips") if "Hips" in names else 0
            c = wp[:, hips].mean(0)
            self.target = np.array([c[0], c[1], c[2]])
            self.floor = float(wp[..., 1].min())
        self.redraw()

    def alive(self):
        try:
            return bool(self.top.winfo_exists())
        except tk.TclError:
            return False

    def redraw(self):
        T = len(self.world) if self.world is not None else 1
        self.lbl.config(text=f"frame {self.frame} / {T - 1}  ({self.frame / self.fps:.1f} s)")
        if self.view is not None and self.view.winfo_ismapped():
            self.view._display()

    def goto(self, f):
        self.frame = int(f)
        self.redraw()

    def toggle(self):
        self.playing = not self.playing
        self.btn.config(text="Pause" if self.playing else "Play")
        if self.playing:
            self._tick()

    def _tick(self):
        if not self.playing or not self.alive():
            return
        self.frame = (self.frame + 1) % len(self.world)
        self.scale.set(self.frame)
        self.redraw()
        self.top.after(int(1000 / self.fps), self._tick)

    def _view_preset(self, yaw):
        self.yaw, self.pitch = yaw, 0.15
        self.redraw()

    def _press(self, e):
        self._last = (e.x, e.y)

    def _orbit(self, e):
        dx, dy = e.x - self._last[0], e.y - self._last[1]
        self._last = (e.x, e.y)
        self.yaw += dx * 0.01
        self.pitch = float(np.clip(self.pitch + dy * 0.01, -1.3, 1.4))
        self.redraw()

    def _pan(self, e):
        dx, dy = e.x - self._last[0], e.y - self._last[1]
        self._last = (e.x, e.y)
        right = np.array([np.cos(self.yaw), 0.0, np.sin(self.yaw)])
        self.target = self.target - right * dx * 0.004 * self.dist / 3 + np.array([0, 1.0, 0]) * dy * 0.004 * self.dist / 3
        self.redraw()

    def _zoom(self, e):
        self.dist = float(np.clip(self.dist * (0.9 if e.delta > 0 else 1.1), 0.8, 15.0))
        self.redraw()
