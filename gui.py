"""GUI-Teil des Strommonitors: GTK 3 / Cairo, eingebunden via ctypes.

Bewusst ohne externe Python-Pakete (kein PyGObject/PyQt), damit das Programm
auf jedem Standard-Linux bzw. Windows (mit GTK-3-DLLs, z. B. MSYS2) läuft.
"""

import ctypes
import math
import os
import sys
import time
from collections import deque

from power_monitor import (PowerMonitor, EuroZaehler, load_preis, save_preis,
                           cpu_model, color_for, IS_WINDOWS,
                           Theme, set_theme, HISTORY, POLL_MS)

# Kandidaten pro Bibliothek: Linux-soname zuerst, dann Windows-DLL-Namen.
# Unter Windows liegen die DLLs je nach Installation in verschiedenen
# MSYS2-Umgebungen — zusätzlich deren Standardpfade absuchen.
_BIN_DIRS = ([os.path.join(os.environ.get("MSYS_PREFIX", "C:/msys64"), d, "bin")
              for d in ("ucrt64", "mingw64", "clang64")] if IS_WINDOWS else [])
# PyInstaller-Onefile-Entpackungsverzeichnis (dort liegen die gebündelten DLLs)
_MEIPASS = getattr(sys, "_MEIPASS", None)
if _MEIPASS:
    _BIN_DIRS.insert(0, _MEIPASS)


def _dll(names):
    for n in names:
        try:
            return ctypes.CDLL(n)
        except OSError:
            continue
    for n in names:
        for d in _BIN_DIRS:
            try:
                return ctypes.CDLL(os.path.join(d, n))
            except OSError:
                continue
    raise OSError("Bibliothek nicht gefunden: " + ", ".join(names))


GLIB = _dll(["libglib-2.0.so.0", "libglib-2.0-0.dll", "libglib-2.0.dll"])
GOBJ = _dll(["libgobject-2.0.so.0", "libgobject-2.0-0.dll", "libgobject-2.0.dll"])
GTK = _dll(["libgtk-3.so.0", "libgtk-3-0.dll", "libgtk-3.dll"])
CAIRO = _dll(["libcairo.so.2", "libcairo-2.dll", "cairo.dll"])

V = ctypes.c_void_p
I = ctypes.c_int

D = ctypes.c_double
# Cairo-Fns: ohne argtypes konvertiert ctypes floats nicht
CAIRO.cairo_set_source_rgba.argtypes = [V, D, D, D, D]
for _fn in ("cairo_set_line_width", "cairo_set_font_size"):
    getattr(CAIRO, _fn).argtypes = [V, D]
for _fn in ("cairo_save", "cairo_restore", "cairo_new_sub_path",
            "cairo_close_path", "cairo_fill", "cairo_fill_preserve",
            "cairo_stroke", "cairo_stroke_preserve"):
    getattr(CAIRO, _fn).argtypes = [V]
CAIRO.cairo_arc.argtypes = [V, D, D, D, D, D]
CAIRO.cairo_move_to.argtypes = [V, D, D]
CAIRO.cairo_line_to.argtypes = [V, D, D]
CAIRO.cairo_rectangle.argtypes = [V, D, D, D, D]
CAIRO.cairo_select_font_face.argtypes = [V, ctypes.c_char_p, I, I]
CAIRO.cairo_show_text.argtypes = [V, ctypes.c_char_p]

# Pointers zurücksetzen/angeben (sonst Trunkierung auf 32 Bit)
for _fn in ("gtk_window_new", "gtk_drawing_area_new"):
    getattr(GTK, _fn).restype = V
GTK.gtk_window_new.argtypes = [I]   # GtkWindowType-Argument sonst Müll
for _fn in ("gtk_window_set_title", "gtk_window_set_default_size",
            "gtk_window_set_position", "gtk_widget_set_hexpand",
            "gtk_widget_set_vexpand",
            "gtk_widget_queue_draw", "gtk_widget_get_allocated_width",
            "gtk_widget_get_allocated_height", "gtk_widget_show_all"):
    getattr(GTK, _fn).argtypes = [V]
GTK.gtk_container_add.argtypes = [V, V]
GTK.gtk_window_set_title.argtypes = [V, ctypes.c_char_p]
GTK.gtk_window_set_default_size.argtypes = [V, I, I]
GTK.gtk_window_set_position.argtypes = [V, I]
GTK.gtk_widget_set_hexpand.argtypes = [V, I]
GTK.gtk_widget_set_vexpand.argtypes = [V, I]
for _fn in ("gtk_widget_set_margin_start", "gtk_widget_set_margin_top",
            "gtk_widget_set_margin_end", "gtk_widget_set_margin_bottom"):
    getattr(GTK, _fn).argtypes = [V, I]

# Widgets für die Preis-Zeile (Entries + Button + Labels)
GTK.gtk_box_new.argtypes = [I, I]          # orientation, spacing
GTK.gtk_box_new.restype = V
GTK.gtk_box_pack_start.argtypes = [V, V, I, I, I]
GTK.gtk_entry_new.restype = V
GTK.gtk_entry_get_text.argtypes = [V]
GTK.gtk_entry_get_text.restype = ctypes.c_char_p
GTK.gtk_entry_set_text.argtypes = [V, ctypes.c_char_p]
GTK.gtk_entry_set_width_chars.argtypes = [V, I]
GTK.gtk_button_new_with_label.argtypes = [ctypes.c_char_p]
GTK.gtk_button_new_with_label.restype = V
GTK.gtk_button_set_label.argtypes = [V, ctypes.c_char_p]
GTK.gtk_label_new.argtypes = [ctypes.c_char_p]
GTK.gtk_label_new.restype = V
GTK.gtk_box_pack_end.argtypes = [V, V, I, I, I]

# GTK-Draw-Signal: (widget, cr, data) -> gboolean
DRAW_FUNC = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
TICK_FUNC = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p)
CLICK_FUNC = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)  # "clicked"-Signal

GLIB.g_timeout_add_seconds.argtypes = [I, TICK_FUNC, V]
GOBJ.g_signal_connect_data.argtypes = [V, ctypes.c_char_p, V, V, V, I]  # V: erlaubt DRAW_FUNC + CLICK_FUNC


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


class _TextExtents(ctypes.Structure):
    _fields_ = [("x_advance", ctypes.c_double), ("y_advance", ctypes.c_double),
                ("x_bearing", ctypes.c_double), ("y_bearing", ctypes.c_double),
                ("width", ctypes.c_double), ("height", ctypes.c_double),
                ("x_offset", ctypes.c_double), ("y_offset", ctypes.c_double)]

CAIRO.cairo_text_extents.argtypes = [V, ctypes.c_char_p, ctypes.POINTER(_TextExtents)]


class Cairo:
    """Dünner Wrapper um ein cairo_t — der GTK-Draw-Callback liefert rohe Pointer."""

    def __init__(self, ptr):
        self._p = ctypes.c_void_p(ptr)

    def set_source_rgba(self, r, g, b, a=1.0):
        CAIRO.cairo_set_source_rgba(self._p, r, g, b, a)

    def set_line_width(self, w):
        CAIRO.cairo_set_line_width(self._p, w)

    def save(self):
        CAIRO.cairo_save(self._p)

    def restore(self):
        CAIRO.cairo_restore(self._p)

    def new_sub_path(self):
        CAIRO.cairo_new_sub_path(self._p)

    def close_path(self):
        CAIRO.cairo_close_path(self._p)

    def arc(self, xc, yc, r, a1, a2):
        CAIRO.cairo_arc(self._p, xc, yc, r, a1, a2)

    def move_to(self, x, y):
        CAIRO.cairo_move_to(self._p, x, y)

    def line_to(self, x, y):
        CAIRO.cairo_line_to(self._p, x, y)

    def rectangle(self, x, y, w, h):
        CAIRO.cairo_rectangle(self._p, x, y, w, h)

    def select_font_face(self, face, slant, weight):
        CAIRO.cairo_select_font_face(self._p, face.encode("utf-8"), slant, weight)

    def set_font_size(self, size):
        CAIRO.cairo_set_font_size(self._p, size)

    def show_text(self, text):
        CAIRO.cairo_show_text(self._p, text.encode("utf-8"))

    def text_extents(self, text):
        ext = _TextExtents()
        CAIRO.cairo_text_extents(self._p, text.encode("utf-8"), ctypes.byref(ext))
        return ext

    def fill(self):
        CAIRO.cairo_fill(self._p)

    def fill_preserve(self):
        CAIRO.cairo_fill_preserve(self._p)

    def stroke(self):
        CAIRO.cairo_stroke(self._p)

    def stroke_preserve(self):
        CAIRO.cairo_stroke_preserve(self._p)


class App:
    def __init__(self):
        self.mon = PowerMonitor()
        self.euro_z = EuroZaehler(self.mon)
        rows = self.mon.rows  # dynamisch: CPU/GPU/RAM + erkannte SSDs + Mainboard
        self.samples = {k: deque(maxlen=HISTORY) for k in rows + ["Gesamt"]}
        self.latest = {k: 0.0 for k in rows + ["Gesamt"]}
        self.start = time.monotonic()
        self.sparks = {}   # komponente -> deque von Punkten für Sparkline
        # Erkannte Modellnamen pro Zeile: CPUs (alle Sockets = gleiche CPU)
        cm = cpu_model()
        self._hw = {row: cm for row in self.mon.cpu_rows if cm}
        self._hw.update({label: model for label, _meter, model in self.mon.gpus if model})
        self._build_window()

    # ------------------------------------------------------------ GTK aufbauen

    def _build_window(self):
        self.win = GTK.gtk_window_new(0)  # GTK_WINDOW_TOPLEVEL
        GTK.gtk_window_set_title(self.win, b"Strommonitor")
        import os
        icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
        if os.path.exists(icon):
            GTK.gtk_window_set_icon_from_file.argtypes = [V, ctypes.c_char_p, V]
            GTK.gtk_window_set_icon_from_file(self.win, icon.encode(), None)
        # Höhe passend zur Anzahl erkannten Komponenten
        h = 180 + len(self.mon.rows) * 74 + 40
        GTK.gtk_window_set_default_size(self.win, 640, h)
        GTK.gtk_window_set_position(self.win, 1)  # GTK_WIN_POS_CENTER
        self._connect(self.win, "destroy", lambda *_: GTK.gtk_main_quit())

        # Root: vertikale Box → Preis-Zeile oben, Zeichenfläche darunter
        root = GTK.gtk_box_new(1, 0)
        GTK.gtk_container_add(self.win, root)

        # --- Preis-Zeile: Arbeitspreis + Speichern (direkt daneben)
        arbeits = load_preis()
        row = GTK.gtk_box_new(0, 6)
        GTK.gtk_widget_set_margin_start(row, 14)
        GTK.gtk_widget_set_margin_top(row, 8)
        GTK.gtk_box_pack_start(root, row, False, False, 0)

        lbl1 = GTK.gtk_label_new(b"Arbeitspreis c/kWh:")
        GTK.gtk_box_pack_start(row, lbl1, False, False, 0)
        self.ent_arbeits = GTK.gtk_entry_new()
        GTK.gtk_entry_set_width_chars(self.ent_arbeits, 6)
        GTK.gtk_entry_set_text(self.ent_arbeits, f"{arbeits * 100:.1f}".encode())
        GTK.gtk_box_pack_start(row, self.ent_arbeits, False, False, 0)

        btn = GTK.gtk_button_new_with_label(b"Speichern")
        GTK.gtk_box_pack_start(row, btn, False, False, 0)
        self._save_cb = CLICK_FUNC(lambda w, d=None: self._save_prices())
        GOBJ.g_signal_connect_data(btn, b"clicked", self._save_cb, None, None, 0)

        # --- Dark-/Light-Mode-Toggle
        self._dark = True
        self.theme_btn = GTK.gtk_button_new_with_label("\u2600 Hell".encode())
        GTK.gtk_widget_set_margin_end(self.theme_btn, 14)  # = linker Rand-Abstand
        GTK.gtk_box_pack_end(row, self.theme_btn, False, False, 0)
        self._theme_cb = CLICK_FUNC(lambda w, d=None: self._toggle_theme())
        GOBJ.g_signal_connect_data(self.theme_btn, b"clicked",
                                   self._theme_cb, None, None, 0)

        # Zeichenfläche
        self.area = GTK.gtk_drawing_area_new()
        GTK.gtk_widget_set_hexpand(self.area, True)
        GTK.gtk_widget_set_vexpand(self.area, True)
        self._draw_cb = self._connect(self.area, "draw", self._on_draw)
        GTK.gtk_box_pack_start(root, self.area, True, True, 0)

        # Timer: 1× pro Sekunde messen + neu zeichnen
        self._tick_cb = TICK_FUNC(self._on_tick)
        GLIB.g_timeout_add_seconds(1, self._tick_cb, None)
        self._on_tick()  # sofort erste Messung, damit nicht 1 s lang „0.0 W" steht

    def _toggle_theme(self):
        """Dark-/Light-Mode umschalten: Palette tauschen + neu zeichnen."""
        self._dark = not self._dark
        set_theme(self._dark)
        GTK.gtk_button_set_label(
            self.theme_btn,
            "\u2600 Hell".encode() if self._dark
            else "\U0001f319 Dunkel".encode())
        GTK.gtk_widget_queue_draw(self.area)

    def _save_prices(self):
        """Entries lesen, speichern, live übernehmen + neu zeichnen."""
        try:
            arbeits = float(self._entry_text(self.ent_arbeits).replace(",", ".")) / 100.0
        except ValueError:
            arbeits = self.mon.arbeitspreis
        self.mon.arbeitspreis = arbeits
        save_preis(arbeits)
        GTK.gtk_widget_queue_draw(self.area)

    @staticmethod
    def _entry_text(entry):
        t = GTK.gtk_entry_get_text(entry)
        return t.decode("utf-8") if t else ""

    def _connect(self, widget, signal, cb):
        f = DRAW_FUNC(cb)
        GOBJ.g_signal_connect_data(widget, signal.encode(), f, None, None, 0)
        return f

    # ------------------------------------------------------------ Messung

    def _on_tick(self, _data=None):
        r = self.mon.sample()
        for k, v in r.items():
            self.latest[k] = v
            self.samples[k].append(v)
        self.euro_z.tick(self.latest["Gesamt"])
        GTK.gtk_widget_queue_draw(self.area)
        return True  # Timer weiterlaufen lassen

    # ------------------------------------------------------------ Zeichnen

    def _on_draw(self, widget, cr, data):
        cr = Cairo(cr)
        w = GTK.gtk_widget_get_allocated_width(widget)
        h = GTK.gtk_widget_get_allocated_height(widget)

        self._fill_rect(cr, 0, 0, w, h, Theme.BG)

        pad = 24
        # --- Kopf: Gesamtwert
        total = self.latest["Gesamt"]
        self._text(cr, pad, 34, f"{total:5.1f} W", 30, Theme.FG, bold=True)
        euh = self.mon.euro_pro_stunde(total)
        self._text(cr, pad, 58, f"Gesamtverbrauch  ·  Hochrechnung ~{euh:.3f} €/h", 12, Theme.SUB)
        elapsed = time.monotonic() - self.start
        self._text_right(cr, w - pad, 34, self._fmt_dur(elapsed), 16, Theme.ACCENT)
        self._text_right(cr, w - pad, 54,
                         f"laufende Sitzung  ·  {self.euro_z.euro():.4f} €", 11, Theme.SUB)

        # --- Sparkline für Gesamt
        self._sparkline(cr, pad, 80, w - 2 * pad, 70, "Gesamt", Theme.ACCENT)

        # --- Karten pro Komponente
        y = 180
        row_h = 74
        for name in self.mon.rows:
            self._card(cr, pad, y, w - 2 * pad, row_h - 8, name)
            y += row_h

        # --- Fußnote
        self._text(cr, pad, h - 14,
                   "CPU: RAPL · GPU: nvidia-smi/hwmon · RAM/SSD/Mainboard: Schätzwerte (anpassbar in power_monitor.py)",
                   10, Theme.SUB)
        return 0

    def _card(self, cr, x, y, w, h, name):
        self._rounded_rect(cr, x, y, w, h, 10)
        self._fill_current(cr, Theme.CARD)
        cr.fill_preserve()
        self._stroke_current(cr, 0.0, 0.0, 0.0, 0.15)
        cr.set_line_width(1)
        cr.stroke()

        col = color_for(name, self.mon.rows)
        self._circle(cr, x + 20, y + h / 2, 6, col)
        self._text(cr, x + 40, y + h / 2 - 6, name, 15, Theme.FG, bold=True)

        val = self.latest.get(name, 0.0)
        sub = self._share_text(val, self.latest["Gesamt"])
        hw = self._hw.get(name)
        if hw:
            sub = f"{sub}  ·  {hw}"
        self._text(cr, x + 40, y + h / 2 + 14, sub, 11, Theme.SUB)

        # Wert als Text links neben der Sparkline
        self._text_right(cr, x + w - 175, y + h / 2 + 5, f"{val:5.1f} W", 18, col, bold=True)

        # Mini-Sparkline ganz rechts
        self._sparkline(cr, x + w - 160, y + h / 2 - 20, 150, 40, name, col)

    def _share_text(self, val, total):
        if total <= 0:
            return "–"
        return f"{100.0 * val / total:4.1f} % der Leistung"

    def _sparkline(self, cr, x, y, w, h, key, color):
        pts = self.samples.get(key)
        if pts is not None:
            pts = list(pts)  # deque unterstützt kein Slicing
        if not pts or len(pts) < 2:
            return
        mx = max(max(pts), 1.0)
        n = len(pts)
        cr.save()
        cr.move_to(x, y + h - (pts[0] / mx) * h)
        for i, v in enumerate(pts[1:], 1):
            cr.line_to(x + w * i / (n - 1), y + h - (v / mx) * h)
        self._stroke_current(cr, *hex_rgb(color))
        cr.set_line_width(2)
        cr.stroke_preserve()
        cr.line_to(x + w, y + h)
        cr.line_to(x, y + h)
        cr.close_path()
        self._fill_current(cr, color, alpha=0.15)
        cr.fill()
        cr.restore()

    # ------------------------------------------------------------ Cairo-Helfer

    def _fill_rect(self, cr, x, y, w, h, color):
        cr.rectangle(x, y, w, h)
        self._fill_current(cr, color)
        cr.fill()

    def _fill_current(self, cr, color, alpha=1.0):
        r, g, b = hex_rgb(color)
        cr.set_source_rgba(r, g, b, alpha)

    def _stroke_current(self, cr, r, g, b, a=1.0):
        cr.set_source_rgba(r, g, b, a)

    def _rounded_rect(self, cr, x, y, w, h, r):
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _circle(self, cr, x, y, r, color):
        cr.arc(x, y, r, 0, 2 * math.pi)
        self._fill_current(cr, color)
        cr.fill()

    def _text(self, cr, x, y, text, size, color, bold=False):
        cr.select_font_face("Sans", 0, 1 if bold else 0)
        cr.set_font_size(size)
        self._fill_current(cr, color)
        cr.move_to(x, y)
        cr.show_text(text)

    def _text_right(self, cr, x_right, y, text, size, color, bold=False):
        """Text dessen rechte Kante an x_right bündig ist."""
        cr.select_font_face("Sans", 0, 1 if bold else 0)
        cr.set_font_size(size)
        ext = cr.text_extents(text)
        self._text(cr, x_right - ext.width, y, text, size, color, bold)

    @staticmethod
    def _fmt_dur(seconds):
        m, s = divmod(int(seconds), 60)
        h, m = divmod(m, 60)
        return (f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:d}:{s:02d}")


def main():
    GTK.gtk_init(None, None)
    app = App()
    GTK.gtk_widget_show_all(app.win)
    GTK.gtk_main()


if __name__ == "__main__":
    main()