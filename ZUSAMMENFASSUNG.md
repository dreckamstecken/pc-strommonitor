# Projektzusammenfassung: PC-Strommonitor

Stand: 24.12.2026 · Repo: https://github.com/dreckamstecken/pc-strommonitor · aktueller Stand: Tag `v1.8.0`

## Was ist das?

Ein schlanker Live-Strommonitor für Desktop-PCs (Linux & Windows) mit GTK-3/Cairo-GUI.
Zeigt den Stromverbrauch pro Komponente (CPU, GPUs, RAM, SSDs, Mainboard),
Sparklines pro Komponente, Gesamtsparkline und einen laufenden Euro-Mitzähler.

## Technik

- **Sprache/Stack:** Python 3 (stdlib only), GTK 3 + Cairo via ctypes (keine Bindings), `subprocess` für Hardware-Zugriffe
- **Dateien:**
  - `power_monitor.py` – Messlogik (RAPL, nvidia-smi, hwmon, SSD-Erkennung, Preis, Schätzwerte)
  - `gui.py` – GTK-3-ctypes-GUI; sucht GTK/Cairo-DLLs plattformabhängig (`_BIN_DIRS`, `_MEIPASS` für PyInstaller)
  - `make_icon.py` – generiert `icon.png` (256×256)
- **Windows-Port:** CPU-Last via `GetSystemTimes`, CPU-Name via Registry, SSDs via PowerShell CIM, GPU-Namen via CIM (`gpu_models_windows()`), GTK-DLLs via MSYS2

## Messansätze pro Komponente

| Komponente | Methode | Fallback |
|---|---|---|
| CPU | Intel/AMD RAPL (`/sys/class/powercap/`, `energy_uj`-Counter) | Schätzwert (Idle 8 W / Peak 95 W) |
| GPUs (alle!) | NVIDIA: `nvidia-smi` (alle Indizes via `index,power.draw`-CSV); AMD/Intel: sysfs `hwmon` `power1_average` | `EstGpu(15 W)`; in der Flatpak-Sandbox via `flatpak-spawn --host /usr/bin/nvidia-smi` |
| RAM | Schätzwert `EST_RAM=3` W | – |
| SSDs | dynamisch via `/sys/block/` (NVMe `EST_NVME=4` W / SATA `EST_SATA=2` W) | – |
| Mainboard & Lüfter | Schätzwert `EST_BOARD=12` W | – |

Erkennung: `find_gpus()` liefert `[(Label, Meter, Modell), …]` mit dynamischen Zeilennamen („GPU 1", „GPU 2", …); `cpu_socket_count()` erkennt Multi-Socket-Systeme → eigene Zeile pro Socket. Farbzuordnung via `color_for(name, rows)` + `FALLBACK_COLORS` für beliebig viele Zeilen.

## Versionierung (alle als Git-Tags)

| Tag | Inhalt |
|---|---|
| `v1.0.0` | Grundversion: CPU/GPU/RAM/Mainboard, Sparklines, Euro-Zähler |
| `v1.1.0` | Icon, Hardware-Namen, Einzelwerte als Text |
| `v1.2.0` | Preis-UI umgebaut (nur Arbeitspreis) |
| `v1.3.0` | Feinschliff Layout |
| `v1.4.0` | Snapshot-Stand vor SSD-Dynamik |
| `v1.5.0` | Dynamische SSD-Erkennung, Fensterhöhe skaliert automatisch |
| `v1.6.0` | Windows-Port (GetSystemTimes, Registry, PowerShell CIM, GTK-DLL-Auflösung) |
| `v1.7.0` | Dark-/Light-Mode-Toggle (Catppuccin Mocha/Latte), RAPL-Counter-Fix (`energy_uj`), `nvidia-smi` via `flatpak-spawn` |
| `v1.8.0` | Multi-GPU-Erkennung (NVIDIA/AMD/Intel, Zeile + Modellname pro GPU), Multi-Socket-CPU |

## Build & Release

- **GitHub Actions:** `.github/workflows/build-windows.yml` — PyInstaller-Build bei Tag-Push → `Strommonitor.exe` (~30 MB) als Release-Asset
- **Commit-Autor:** `dreckamstecken` / `dreckamstecken@users.noreply.github.com`
- **Tags neu setzen:** `git tag -f vX.Y.Z` + `git push -f --tags`
- Push per HTTPS mit fine-grained PAT (SSH-Key ohne Zugriff)

## Aktiver Rechner (testspez)

- 2 NVIDIA-GPUs: TU116 (GTX 1660 Ti) + TU104 (RTX 2080) — keine AMD/Intel-GPUs, keine GPU-hwmon-Views
- 1 Socket, 16 CPUs, 1 NUMA-Knoten; RAPL nur `intel-rapl:0`
- Im Flatpak-Sandbox nur `flatpak-spawn --host /usr/bin/nvidia-smi` möglich (Fallback eingebaut)
- Smoketest v1.8.0: GPU 1 ~31–41 W, GPU 2 ~59–60 W, GUI startet fehlerfrei

## Offene Punkte

- keine — v1.8.0 vollständig committed, gepusht, Release-Asset gebaut
