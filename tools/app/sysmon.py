"""Light system monitor for the window and the job log: GPU memory and load (nvidia-smi, which every NVIDIA driver
installs) and system RAM (Windows GlobalMemoryStatusEx). No extra packages. Numbers are for the whole PC, not just
AR27 (other programs count too). Anything that can't be read is None (no NVIDIA driver, not Windows)."""
import ctypes
import shutil
import subprocess
import threading
import time


class _MemStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def ram():
    """(used GB, total GB) of system RAM, or None."""
    try:
        m = _MemStatus()
        m.dwLength = ctypes.sizeof(_MemStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return None
        return (m.ullTotalPhys - m.ullAvailPhys) / 2 ** 30, m.ullTotalPhys / 2 ** 30
    except Exception:  # noqa: BLE001
        return None


_SMI = shutil.which("nvidia-smi")


def gpu():
    """(name, memory used GB, memory total GB, load %) of the first NVIDIA GPU, or None."""
    if not _SMI:
        return None
    try:
        out = subprocess.run([_SMI, "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        name, used, total, load = [x.strip() for x in out.strip().splitlines()[0].split(",")]
        return name, float(used) / 1024, float(total) / 1024, float(load)
    except Exception:  # noqa: BLE001
        return None


class Monitor:
    """Samples every `every` seconds in a background thread. latest: the last sample; peaks since reset_peaks()."""

    def __init__(self, every=2.0):
        self.every = every
        self.latest = {}
        self._stop = threading.Event()
        self.reset_peaks()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def reset_peaks(self):
        self.peak = {"vram": 0.0, "ram": 0.0, "load": 0.0}

    def _loop(self):
        while not self._stop.is_set():
            s = {"gpu": gpu(), "ram": ram(), "time": time.time()}
            self.latest = s
            if s["gpu"]:
                self.peak["vram"] = max(self.peak["vram"], s["gpu"][1])
                self.peak["load"] = max(self.peak["load"], s["gpu"][3])
            if s["ram"]:
                self.peak["ram"] = max(self.peak["ram"], s["ram"][0])
            self._stop.wait(self.every)

    def stop(self):
        self._stop.set()

    def peak_line(self):
        """'peak use: GPU memory 12.3 of 32.0 GB, GPU load 98%, RAM 20.1 of 64.0 GB' (whole PC), or ''."""
        s = self.latest
        parts = []
        if s.get("gpu"):
            parts += [f"GPU memory {self.peak['vram']:.1f} of {s['gpu'][2]:.1f} GB", f"GPU load {self.peak['load']:.0f}%"]
        if s.get("ram"):
            parts.append(f"RAM {self.peak['ram']:.1f} of {s['ram'][1]:.1f} GB")
        return ("peak use (whole PC): " + ", ".join(parts)) if parts else ""
