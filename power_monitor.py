#!/usr/bin/env python3
"""
Strommonitor – zeigt den Stromverbrauch des PCs live an.

Komponenten:
  CPU   : gemessen über RAPL (energy_uj) bzw. Schätzwert aus CPU-Last;
          bei mehreren Sockets eine Zeile pro CPU-Modell
  GPU   : gemessen über nvidia-smi (power.draw); AMD/Intel-GPUs via
          sysfs-Histogramme (Linux) bzw. WMI/CIM (Windows);
          eine Zeile pro erkannte GPU (GPU 1, GPU 2, …)
  Rest  : Schätzwerte (RAM, SSDs, Mainboard & Lüfter) – unten anpassbar

Start:   python3 power_monitor.py     (GUI)
         python3 power_monitor.py --cli  (einmaliger Testlauf in der Konsole)

Preise werden im GUI-Fenster eingetragen und in preis.json gespeichert.
"""

import glob
import json
import subprocess
import sys
import time
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"

# ---------------------------------------------------------------- Konfiguration

POLL_MS = 1000          # Abfrageintervall in Millisekunden
HISTORY = 120           # Anzahl Punkte im Schaubild (~2 Minuten)

# Schätzwerte in Watt – hier anpassen, falls bekannt:
EST_RAM = 3.0
EST_NVME = 4.0          # NVMe-SSD
EST_SATA = 2.0          # SATA-SSD (2,5"-Platte)
EST_BOARD = 12.0        # Mainboard, Lüfter, Netzwerkverluste etc.
EST_GPU = 15.0          # Fallback, falls nvidia-smi nicht verfügbar

# Fallback-CPU: Lastabhängige Schätzung, falls kein RAPL vorhanden
CPU_IDLE_W = 8.0
CPU_PEAK_W = 95.0

# Standard-Preise, falls noch nichts gespeichert ist
DEFAULT_ARBEITSPREIS = 0.35   # €/kWh
PREIS_DATEI = Path(__file__).parent / "preis.json"


def load_preis():
    """Liest den Arbeitspreis (€/kWh) aus preis.json."""
    try:
        d = json.loads(PREIS_DATEI.read_text(encoding="utf-8"))
        return float(d["arbeitspreis"])
    except (OSError, KeyError, ValueError, TypeError):
        return DEFAULT_ARBEITSPREIS


def save_preis(arbeitspreis):
    PREIS_DATEI.write_text(
        json.dumps({"arbeitspreis": arbeitspreis}),
        encoding="utf-8",
    )

# Farbpaletten – dunkel: Catppuccin Mocha, hell: Catppuccin Latte
_DARK = {"BG": "#1e1e2e", "CARD": "#2a2a3c", "FG": "#cdd6f4",
         "SUB": "#888aa3", "ACCENT": "#f9e2af"}
_LIGHT = {"BG": "#eff1f5", "CARD": "#e6e9ef", "FG": "#4c4f69",
          "SUB": "#7c7f93", "ACCENT": "#df8e1d"}

def set_theme(dark=True):
    """Aktive Palette umschalten (gui.py nutzt sie über Theme.bg etc.)."""
    Theme.update(_DARK if dark else _LIGHT)

class Theme:
    """Mutable Palette: auf dunkel/hell umschaltbar."""
    BG = _DARK["BG"]
    CARD = _DARK["CARD"]
    FG = _DARK["FG"]
    SUB = _DARK["SUB"]
    ACCENT = _DARK["ACCENT"]

    @classmethod
    def update(cls, palette):
        cls.BG = palette["BG"]
        cls.CARD = palette["CARD"]
        cls.FG = palette["FG"]
        cls.SUB = palette["SUB"]
        cls.ACCENT = palette["ACCENT"]
COLORS = {
    "CPU": "#89b4fa",
    "GPU": "#f38ba8",
    "RAM": "#cba6f7",
    "Mainboard & Lüfter": "#a6e3a1",
}
# Ersatzfarben für dynamisch erkannte Komponenten (z. B. einzelne SSDs)
FALLBACK_COLORS = ["#94e2d5", "#f5c2e7", "#fab387", "#b4befe", "#eba0ac"]


def color_for(name, rows):
    """Farbe für eine Komponente – bekannt aus COLORS, sonst Ersatzpalette."""
    if name in COLORS:
        return COLORS[name]
    i = rows.index(name) if name in rows else 0
    return FALLBACK_COLORS[i % len(FALLBACK_COLORS)]

# ---------------------------------------------------------------- Messung

def read_file(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def cpu_model():
    """Erkannten CPU-Namen lesen (Linux: /proc/cpuinfo, Windows: Registry)."""
    if IS_WINDOWS:
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            name = winreg.QueryValueEx(k, "ProcessorNameString")[0]
            winreg.CloseKey(k)
            return name.strip()
        except OSError:
            return None
    txt = read_file("/proc/cpuinfo")
    if txt:
        for line in txt.splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return None


def _nvidia_smi(args):
    """nvidia-smi ausführen – auch aus der Flatpak-Sandbox heraus
    (dann via flatpak-spawn --host auf den Host-Durchreichung)."""
    if IS_WINDOWS:
        cmd = ["nvidia-smi"] + args
    else:
        cmd = ["nvidia-smi"] + args
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
            if out.strip():
                return out
        except (FileNotFoundError, OSError):
            pass
        cmd = ["flatpak-spawn", "--host", "/usr/bin/nvidia-smi"] + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout


def gpu_models():
    """Erkannte GPU-Namen via nvidia-smi lesen (Liste, z. B.
    ['NVIDIA GeForce GTX 1660 Ti', 'NVIDIA GeForce RTX 2080'])."""
    try:
        out = _nvidia_smi(["--query-gpu=name", "--format=csv,noheader"]).strip()
        return [line.strip() for line in out.splitlines() if line.strip()]
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return []


def cpu_socket_count():
    """Anzahl verbauter CPU-Sockets (Linux: /sys/devices/system/cpu;
    Windows: Registry). 1 = Single-Socket."""
    if IS_WINDOWS:
        return 1
    n = len(glob.glob("/sys/devices/system/node/node*"))
    return max(1, n)


def gpu_models_windows():
    """Alle GPU-Namen via PowerShell CIM abfragen (Windows, einmalig)."""
    ps = "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                             capture_output=True, text=True, timeout=15).stdout
        return [line.strip() for line in out.splitlines() if line.strip()]
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        return []


def find_ssd():
    """Findet nicht-flüchtige Laufwerke und liefert
    [(Anzeigename, Schätzwert_W), …] – z. B. [('Samsung SSD 970 EVO Plus 2TB', 4.0)].
    Linux: /sys/block · Windows: PowerShell CIM."""
    if IS_WINDOWS:
        return _find_ssd_windows()
    out = []
    seen = {}
    for pattern in ("/sys/block/nvme*", "/sys/block/sd*"):
        for dev in sorted(glob.glob(pattern)):
            name = Path(dev).name
            if read_file(dev + "/queue/rotational") != "0":
                continue  # HDD überspringen
            model = (read_file(dev + "/device/model")
                     or read_file(dev + "/device/product_name") or name).strip()
            if model in seen:  # doppelte Modellnamen eindeutig machen
                seen[model] += 1
                model = f"{model} ({name})"
            else:
                seen[model] = 1
            est = EST_NVME if name.startswith("nvme") else EST_SATA
            out.append((model, est))
    return out


def _find_ssd_windows():
    """SSDs via PowerShell CIM abfragen (einmalig beim Start)."""
    ps = ("Get-PhysicalDisk | Where-Object { $_.MediaType -eq 'SSD' -or "
          "$_.BusType -eq 'NVMe' } | "
          "Select-Object FriendlyName, BusType | ConvertTo-Csv -NoTypeInformation")
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []
    out = []
    seen = {}
    for line in out.splitlines()[1:]:  # Header überspringen
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) < 1 or not parts[0]:
            continue
        model = parts[0]
        if model in seen:  # doppelte Modellnamen eindeutig machen
            seen[model] += 1
            model = f"{model} ({len(seen)})"
        else:
            seen[model] = 1
        est = EST_NVME if (len(parts) > 1 and parts[1] == "NVMe") else EST_SATA
        out.append((model, est))
    return out


def find_hwmon():
    """Gibt (hwmon_dir, typ) für k10temp/zenpower und asus-board zurück."""
    cpu = board = None
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        name = read_file(d + "/name")
        if name in ("k10temp", "zenpower", "coretemp"):
            cpu = d
        elif name == "asus_ec" or name == "nct6779" or name == "asus":
            board = d
    return cpu, board


def find_rapl(index=0):
    """RAPL-Package- energy_uj eines Sockets (in µJ);
    Windows: None → CPU-Fallback."""
    if IS_WINDOWS:
        return None
    p = f"/sys/class/powercap/intel-rapl:{index}/energy_uj"
    v = read_file(p)
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def cpu_load_percent():
    """CPU-Last in % aus zwei Aufrufen (Delta).
    Linux: /proc/stat · Windows: kernel32.GetSystemTimes."""
    def snapshot():
        if IS_WINDOWS:
            import ctypes
            from ctypes import Structure, byref, c_ulong

            class FileTime(Structure):
                _fields_ = [("lo", c_ulong), ("hi", c_ulong)]

            idle, kern, user = FileTime(), FileTime(), FileTime()
            ctypes.windll.kernel32.GetSystemTimes(byref(idle), byref(kern), byref(user))
            # kernelzeit enthält die idle-Zeit → idle gesondert abziehen
            return ((idle.hi << 32) | idle.lo,
                    ((kern.hi << 32) | kern.lo) + ((user.hi << 32) | user.lo))
        with open("/proc/stat") as f:
            parts = f.readline().split()[1:]
        vals = list(map(int, parts))
        idle = vals[3] + vals[4]  # idle + iowait
        return idle, sum(vals)
    idle1, total1 = snapshot()
    time.sleep(0.05)
    idle2, total2 = snapshot()
    dt = total2 - total1
    if dt <= 0:
        return 0.0
    return max(0.0, min(100.0, 100.0 * (1 - (idle2 - idle1) / dt)))


class Meter:
    """Wandelt einen energy_uj-Zählerstand (µJ) in Watt um."""

    def __init__(self, index=0):
        self.index = index
        self.prev_energy = None
        self.prev_t = None

    def read(self):
        e = find_rapl(self.index)
        now = time.monotonic()
        w = None
        if e is not None:
            if self.prev_energy is not None and now > self.prev_t:
                w = (e - self.prev_energy) / ((now - self.prev_t) * 1e6)
            self.prev_energy = e
            self.prev_t = now
        return w


class NvidiaGpu:
    """Eine NVIDIA-GPU: liest power.draw für ihren eigenen Index."""

    def __init__(self, index=0):
        self.index = index

    def read(self):
        try:
            out = _nvidia_smi(["--query-gpu=index,power.draw",
                               "--format=csv,noheader,nounits"])
        except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
            return None
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 2 and parts[0] == str(self.index):
                try:
                    return float(parts[1])
                except ValueError:
                    return None
        return None


class HwmonGpu:
    """AMD/Intel-GPU via sysfs power1_average (µW → W)."""

    def __init__(self, hwmon_dir):
        self.path = hwmon_dir + "/power1_average"

    def read(self):
        try:
            return int(read_file(self.path)) / 1e6
        except (TypeError, ValueError):
            return None


class EstGpu:
    """Fallback-GPU: konstanter Schätzwert, wenn nichts erkannt wird."""

    def read(self):
        return EST_GPU


def find_gpus():
    """Erkennt alle GPUs → [(Label, Meter, Modell), …].
    NVIDIA via nvidia-smi (alle Indizes), AMD/Intel via hwmon
    power1_average (Linux); Windows: CIM für Namen, nvidia-smi bzw.
    Schätzwert für Leistung."""
    if IS_WINDOWS:
        out = []
        for i, model in enumerate(gpu_models_windows()):
            meter = NvidiaGpu(i) if "nvidia" in model.lower() else EstGpu()
            out.append((f"GPU {i + 1}", meter, model))
        return out
    out = []
    for i, model in enumerate(gpu_models()):
        out.append((f"GPU {i + 1}", NvidiaGpu(i), model))
    for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        name = read_file(d + "/name")
        if name in ("amdgpu", "intel-gpu") and read_file(d + "/power1_average"):
            out.append((f"GPU {len(out) + 1}", HwmonGpu(d), None))
    return out


class CpuLoadEstimate:
    """Fallback: CPU-Watt aus Last-Schätzung."""

    def read(self):
        load = cpu_load_percent() / 100.0
        return CPU_IDLE_W + load * (CPU_PEAK_W - CPU_IDLE_W)


class EuroZaehler:
    """Mittelt den Stromverbrauch seit Programmstart in Euro."""

    STUNDEN_PRO_MONAT = 30.44 * 24.0  # ≈ 730 h

    def __init__(self, monitor):
        self.monitor = monitor
        self.energy_wh = 0.0
        self._t = time.monotonic()

    def tick(self, total_w):
        """Energy-Zähler fortsetzen (bei jedem GUI-Tick aufrufen)."""
        now = time.monotonic()
        self.energy_wh += max(0.0, now - self._t) * total_w / 3600.0
        self._t = now

    def euro(self):
        return self.energy_wh / 1000.0 * self.monitor.arbeitspreis


class PowerMonitor:
    def __init__(self):
        self.cpu_est = CpuLoadEstimate()
        self.start = time.monotonic()
        self.arbeitspreis = load_preis()
        # CPUs: eine Zeile pro Socket ( RAPL pro Socket, sonst Schätzwert)
        n_cpu = cpu_socket_count()
        self.cpu_rows = ["CPU"] if n_cpu == 1 else [f"CPU {i + 1}" for i in range(n_cpu)]
        self.cpu_meters = [Meter(i) for i in range(n_cpu)]
        # GPUs: eine Zeile pro erkannter GPU (NVIDIA/AMD/Intel), sonst Fallback
        self.gpus = find_gpus() or [("GPU 1", EstGpu(), None)]
        # SSDs dynamisch erkennen: jede erkannte SSD bekommt eine eigene Zeile
        self.ssds = find_ssd()
        self.rows = (self.cpu_rows
                     + [label for label, _, _ in self.gpus]
                     + ["RAM"]
                     + [name for name, _ in self.ssds]
                     + ["Mainboard & Lüfter"])

    def euro_pro_stunde(self, total_w):
        """Hochrechnung: was würde 1 h bei diesem Verbrauch kosten?"""
        return total_w / 1000.0 * self.arbeitspreis

    def sample(self):
        """Liefert dict {komponente: watt} inkl. Gesamtsumme."""
        result = {}
        for row, meter in zip(self.cpu_rows, self.cpu_meters):
            w = meter.read()
            result[row] = w if w is not None else self.cpu_est.read()
        for label, meter, _model in self.gpus:
            g = meter.read()
            result[label] = g if g is not None else EST_GPU
        result["RAM"] = EST_RAM
        for name, est in self.ssds:
            result[name] = est
        result["Mainboard & Lüfter"] = EST_BOARD
        result["Gesamt"] = sum(result.values())
        return result


# ---------------------------------------------------------------- Konsole (--cli)

def cli_demo():
    mon = PowerMonitor()
    print("Messung (5 Samples à 1 s) …")
    for _ in range(5):
        r = mon.sample()
        print("  ".join(f"{k}: {v:5.1f} W" for k, v in r.items()))
        time.sleep(1)


if __name__ == "__main__":
    import sys
    if "--cli" in sys.argv:
        cli_demo()
    else:
        from gui import main  # GUI-Teil (Gtk via ctypes)
        main()