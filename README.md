<div align="center">

# PC-Strommonitor

![Icon](icon.png)

</div>

Live-Stromverbrauchsmessung für Desktop-PCs (Linux & Windows) — eine kleine GTK-3/Cairo-GUI,
die den Verbrauch pro Komponente anzeigt.

## Features

- **CPU** via Intel/AMD RAPL (`/sys/class/powercap/`) — echte Messung, alle Sockets
- **GPUs werden alle erkannt** (NVIDIA via `nvidia-smi`, AMD/Intel via `hwmon` unter Linux) — eigene Zeile pro GPU
- **RAM, SSDs, Mainboard & Lüfter** — anpassbare Schätzwerte
- **SSDs werden dynamisch erkannt** (`/sys/block/`, NVMe vs. SATA)
- Sparklines pro Komponente, Gesamtsparkline, Hochrechnung €/h
- Laufender Euro-Mitzähler für die aktuelle Sitzung
- Arbeitspreis (c/kWh) direkt im Fenster einstellbar, wird in `preis.json` gespeichert
- Dark-/Light-Mode-Umschaltung im Fenster (Catppuccin Mocha / Latte)
- GPU-Messung auch in der Flatpak-Sandbox (via `flatpak-spawn --host nvidia-smi`)

## Voraussetzungen

- Python 3 mit `ctypes` (stdlib)
- GTK 3 + Cairo Systembibliotheken (keine Python-Bindings nötig — ctypes direkt)
  - Linux: im System vorhanden
  - Windows: z. B. via [MSYS2](https://www.msys2.org/) (`pacman -S mingw-w64-ucrt-x86_64-gtk3`) — `gui.py` sucht die DLLs automatisch
- Optional: `nvidia-smi` für GPU-Messung (Linux + Windows)

## Start

```sh
# Linux
python3 gui.py
# Windows (python.exe muss auf dem PATH sein, z. B. MSYS2 ucrt64)
python gui.py
```

oder per Desktop-Datei `strommonitor.desktop`.

## Dateien

| Datei | Zweck |
|---|---|
| `power_monitor.py` | Messlogik: RAPL, nvidia-smi, SSD-Erkennung, Preis, Schätzwerte |
| `gui.py` | GTK-3-ctypes-GUI mit Sparklines |
| `make_icon.py` | Generiert `icon.png` (Cairo, 256×256) |
| `strommonitor.desktop` | Desktop-Verknüpfung |
| `preis.json` | Arbeitspreis (zur Laufzeit erzeugt) |

## Versionierung

Entwickelt in sieben Snapshots, alle als Tags erhalten:

- `v1.0.0` – Grundversion: CPU/GPU/RAM/Mainboard, Sparklines, Euro-Zähler
- `v1.1.0` – Icon, Hardware-Namen, Einzelwerte als Text
- `v1.2.0` – Preis-UI umgebaut (nur Arbeitspreis)
- `v1.3.0` – Feinschliff Layout
- `v1.4.0` – Snapshot-Stand vor SSD-Dynamik
- `v1.5.0` – Dynamische SSD-Erkennung, Fensterhöhe skaliert automatisch
- `v1.6.0` – Windows-Port: CPU-Last via `GetSystemTimes`, CPU-Name via Registry, SSDs via PowerShell CIM, GTK3-DLL-Auflösung
- `v1.7.0` – Dark-/Light-Mode-Toggle (Catppuccin Mocha/Latte), RAPL-Counter-Fix (`energy_uj`), `nvidia-smi` via `flatpak-spawn` in der Flatpak-Sandbox
- `v1.8.0` – Multi-GPU-Erkennung (alle NVIDIA/AMD/Intel-GPUs, eigene Zeile + Modellname pro GPU), Multi-Socket-CPU-Erkennung
