#!/usr/bin/env python3
"""
Strommonitor – zeigt den Stromverbrauch des PCs live an.

Komponenten:
  CPU   : gemessen über RAPL (energy_counter) bzw. Schätzwert aus CPU-Last
  GPU   : gemessen über nvidia-smi (power.draw)
  Rest  : Schätzwerte (RAM, NVMe, Mainboard & Lüfter) – unten anpassbar

Start:   python3 power_monitor.py     (GUI)
         python3 power_monitor.py --cli  (einmaliger Testlauf in der Konsole)

Preise werden im GUI-Fenster eingetragen und in preis.json gespeichert.
"""

import glob
import json
import subprocess
import time
from pathlib import Path

# ---------------------------------------------------------------- Konfiguration

POLL_MS = 1000          # Abfrageintervall in Millisekunden
HISTORY = 120           # Anzahl Punkte im Schaubild (~2 Minuten)

WIDGET_ROWS = ("CPU", "GPU", "RAM", "NVMe", "Mainboard & Lüfter")

# Schätzwerte in Watt – hier anpassen, falls bekannt:
EST_RAM = 3.0
EST_NVME = 4.0
EST_BOARD = 12.0        # Mainboard, Lüfter, Netzwerkverluste etc.
EST_GPU = 15.0          # Fallback, falls nvidia-smi nicht verfügbar

# Fallback-CPU: Lastabhängige Schätzung, falls kein RAPL vorhanden
CPU_IDLE_W = 8.0
CPU_PEAK_W = 95.0

# Standard-Preise, falls noch nichts gespeichert ist
DEFAULT_ARBEITSPREIS = 0.35   # €/kWh
DEFAULT_GRUNDPREIS = 9.0      # €/Monat
PREIS_DATEI = Path(__file__).parent / "preis.json"


def load_preis():
    """Liest (arbeitspreis €/kWh, grundpreis €/Monat) aus preis.json."""
    try:
        d = json.loads(PREIS_DATEI.read_text(encoding="utf-8"))
        return (float(d["arbeitspreis"]), float(d["grundpreis"]))
    except (OSError, KeyError, ValueError, TypeError):
        return DEFAULT_ARBEITSPREIS, DEFAULT_GRUNDPREIS


def save_preis(arbeitspreis, grundpreis):
    PREIS_DATEI.write_text(
        json.dumps({"arbeitspreis": arbeitspreis, "grundpreis": grundpreis}),
        encoding="utf-8",
    )

# Farbpalette (Catppuccin Mocha)
BG = "#1e1e2e"
CARD = "#2a2a3c"
FG = "#cdd6f4"
SUB = "#888aa3"
ACCENT = "#f9e2af"
COLORS = {
    "CPU": "#89b4fa",
    "GPU": "#f38ba8",
    "RAM": "#cba6f7",
    "NVMe": "#94e2d5",
    "Mainboard & Lüfter": "#a6e3a1",
}

# ---------------------------------------------------------------- Messung

def read_file(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def cpu_model():
    """Erkannten CPU-Namen aus /proc/cpuinfo lesen (z. B. 'AMD Ryzen 7 …')."""
    txt = read_file("/proc/cpuinfo")
    if txt:
        for line in txt.splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return None


def gpu_model():
    """Erkannten GPU-Namen via nvidia-smi lesen (z. B. 'NVIDIA GeForce RTX 2080')."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        return out.splitlines()[0].strip() if out else None
    except (FileNotFoundError, IndexError, OSError):
        return None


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


def find_rapl():
    """RAPL-Package- energy_counter (in µJ)."""
    p = "/sys/class/powercap/intel-rapl:0/energy_counter"
    v = read_file(p)
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def cpu_load_percent():
    """CPU-Last in % aus /proc/stat (delta über zwei Aufrufe)."""
    def snapshot():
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
    """Wandelt einen energy_counter (µJ) in Watt um."""

    def __init__(self):
        self.prev_energy = None
        self.prev_t = None

    def read(self):
        e = find_rapl()
        now = time.monotonic()
        w = None
        if e is not None:
            if self.prev_energy is not None and now > self.prev_t:
                w = (e - self.prev_energy) / ((now - self.prev_t) * 1e6)
            self.prev_energy = e
            self.prev_t = now
        return w


class NvidiaGpu:
    def __init__(self):
        try:
            self.available = subprocess.run(
                ["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
            ).returncode == 0
        except FileNotFoundError:
            self.available = False

    def read(self):
        if not self.available:
            return None
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        try:
            return float(out.splitlines()[0])
        except (ValueError, IndexError):
            return None


class CpuLoadEstimate:
    """Fallback: CPU-Watt aus Last-Schätzung."""

    def read(self):
        load = cpu_load_percent() / 100.0
        return CPU_IDLE_W + load * (CPU_PEAK_W - CPU_IDLE_W)


class EuroZaehler:
    """Mittelt den Stromverbrauch seit Programmstart in Euro (inkl. Grundpreis-Anteil)."""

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
        m = self.monitor
        monats_anteil = (time.monotonic() - m.start) / (self.STUNDEN_PRO_MONAT * 3600.0)
        return (self.energy_wh / 1000.0 * m.arbeitspreis
                + m.grundpreis * monats_anteil)


class PowerMonitor:
    def __init__(self):
        self.rapl = Meter()
        self.rapl_w = None
        self.gpu = NvidiaGpu()
        self.cpu_est = CpuLoadEstimate()
        self.start = time.monotonic()
        self.arbeitspreis, self.grundpreis = load_preis()

    def euro_pro_stunde(self, total_w):
        """Hochrechnung: was würde 1 h bei diesem Verbrauch kosten?"""
        return total_w / 1000.0 * self.arbeitspreis \
            + self.grundpreis / EuroZaehler.STUNDEN_PRO_MONAT

    def sample(self):
        """Liefert dict {komponente: watt} inkl. Gesamtsumme."""
        w = self.rapl.read()
        self.rapl_w = w
        cpu = w if w is not None else self.cpu_est.read()
        gpu = self.gpu.read()
        if gpu is None:
            gpu = EST_GPU
        result = {
            "CPU": cpu,
            "GPU": gpu,
            "RAM": EST_RAM,
            "NVMe": EST_NVME,
            "Mainboard & Lüfter": EST_BOARD,
        }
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