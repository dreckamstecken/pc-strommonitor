#!/usr/bin/env python3
"""Erzeugt icon.png (256x256) im Catppuccin-Mocha-Stil: Blitz im Messring."""
import ctypes, os
from ctypes import CDLL, c_void_p, c_char_p, c_int, c_double

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "icon.png")
LIB = "/usr/lib/x86_64-linux-gnu"
V, I, D = c_void_p, c_int, c_double

def load(name):
    return CDLL(os.path.join(LIB, name))

cairo = load("libcairo.so.2")
V_p = V
cairo.cairo_image_surface_create_for_data.restype = V_p
cairo.cairo_image_surface_create_for_data.argtypes = [ctypes.c_void_p, I, I, I, I]
cairo.cairo_create.argtypes = [V_p]
cairo.cairo_create.restype = V_p
cairo.cairo_set_source_rgba.argtypes = [V_p, D, D, D, D]
cairo.cairo_set_line_width.argtypes = [V_p, D]
cairo.cairo_set_line_cap.argtypes = [V_p, I]
cairo.cairo_set_line_join.argtypes = [V_p, I]
cairo.cairo_arc.argtypes = [V_p, D, D, D, D, D]
cairo.cairo_move_to.argtypes = [V_p, D, D]
cairo.cairo_line_to.argtypes = [V_p, D, D]
cairo.cairo_rectangle.argtypes = [V_p, D, D, D, D]
cairo.cairo_close_path.argtypes = [V_p]
cairo.cairo_fill.argtypes = [V_p]
cairo.cairo_stroke.argtypes = [V_p]
cairo.cairo_surface_write_to_png.argtypes = [V_p, c_char_p]
cairo.cairo_destroy.argtypes = [V_p]

S = 256  # Größe

cairo.cairo_image_surface_create.restype = V_p
cairo.cairo_image_surface_create.argtypes = [I, I, I]

# Hintergrund: abgerundetes Quadrat, Catppuccin Base #1e1e2e
bg = (0x1e / 255, 0x1e / 255, 0x2e / 255, 1.0)
R = 48  # Eckenradius
surface = cairo.cairo_image_surface_create(0, S, S)  # 0 = CAIRO_FORMAT_ARGB32

cr = cairo.cairo_create(surface)

# Hintergrund-Fläche malen: rundes Rechteck via Clip + fill
cairo.cairo_arc(cr, S - R, R, R, -0.5 * 3.14159265, 0)          # rechts-oben
cairo.cairo_arc(cr, S - R, S - R, R, 0, 0.5 * 3.14159265)       # rechts-unten
cairo.cairo_arc(cr, R, S - R, R, 0.5 * 3.14159265, 3.14159265)  # links-unten
cairo.cairo_arc(cr, R, R, R, 3.14159265, 1.5 * 3.14159265)      # links-oben
cairo.cairo_close_path(cr)
cairo.cairo_set_source_rgba(cr, *bg)
cairo.cairo_fill(cr)

# Messring (Gauge): Mauve #cba6f7, Arc mit Lücke unten wie ein Ampère-Meter
mauve = (0xcb / 255, 0xa6 / 255, 0xf7 / 255, 1.0)
cairo.cairo_set_source_rgba(cr, *mauve)
cairo.cairo_set_line_width(cr, 14)
cairo.cairo_arc(cr, S / 2, S / 2, 92, 0.75 * 3.14159265, 0.25 * 3.14159265)  # ~270° Bogen
cairo.cairo_stroke(cr)

# Skalen-Markierungen (dezent, Surface0 #313244 → hier hellgrau)
mark = (0.65, 0.66, 0.75, 0.9)
cairo.cairo_set_source_rgba(cr, *mark)
cairo.cairo_set_line_width(cr, 6)
cairo.cairo_set_line_cap(cr, 1)  # ROUND
for i in range(7):
    a = 0.75 * 3.14159265 + i * (1.5 * 3.14159265) / 6.0
    x1 = S / 2 + 72 * (2/3) * __import__("math").cos(a)
    y1 = S / 2 + 72 * (2/3) * __import__("math").sin(a)
    x2 = S / 2 + 82 * (2/3) * __import__("math").cos(a)
    y2 = S / 2 + 82 * (2/3) * __import__("math").sin(a)
    cairo.cairo_move_to(cr, x1, y1)
    cairo.cairo_line_to(cr, x2, y2)
    cairo.cairo_stroke(cr)

# Blitz: Gelb #f9e2af, gefüllt
yellow = (0xf9 / 255, 0xe2 / 255, 0xaf / 255, 1.0)
cx, cy = S / 2, S / 2 + 8
pts = [
    (cx + 16, cy - 62), (cx - 30, cy + 10), (cx + 2, cy + 10),
    (cx - 16, cy + 62), (cx + 30, cy - 8), (cx - 2, cy - 8),
]
cairo.cairo_move_to(cr, *pts[0])
for p in pts[1:]:
    cairo.cairo_line_to(cr, *p)
cairo.cairo_close_path(cr)
cairo.cairo_set_source_rgba(cr, *yellow)
cairo.cairo_fill(cr)

cairo.cairo_destroy(cr)
cairo.cairo_surface_write_to_png(surface, OUT.encode())
cairo.cairo_destroy(surface)

# buf -> PNG ist über surface_data-Pointer gelaufen; hier sicherheitshalber prüfen
print("OK", OUT, os.path.getsize(OUT), "Bytes")