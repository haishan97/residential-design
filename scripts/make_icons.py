"""Generate PWA icons for the Residential Design workbench.

Run from the repository root: python scripts/make_icons.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "residential_design" / "web" / "icons"
BG = "#0e1113"
GRID = "#1b2226"
CYAN = "#68cedc"
CYAN_DIM = "#2e6a73"
PAPER = "#f5f4ef"

SCALE = 4


def draw_icon(size: int, maskable: bool = False) -> Image.Image:
    canvas = size * SCALE
    image = Image.new("RGB", (canvas, canvas), BG)
    draw = ImageDraw.Draw(image)

    step = canvas // 8
    for index in range(1, 8):
        x = index * step
        draw.line([(x, 0), (x, canvas)], fill=GRID, width=max(1, SCALE))
        draw.line([(0, x), (canvas, x)], fill=GRID, width=max(1, SCALE))

    if maskable:
        left, top, right, bottom = int(canvas * 0.22), int(canvas * 0.22), int(canvas * 0.78), int(canvas * 0.78)
    else:
        left, top, right, bottom = int(canvas * 0.18), int(canvas * 0.18), int(canvas * 0.82), int(canvas * 0.82)
    wall = max(2, int(canvas * 0.026))
    thin = max(1, int(canvas * 0.012))

    # Outer wall with a door gap on the south edge.
    door_left = left + (right - left) * 0.62
    door_right = door_left + (right - left) * 0.12
    draw.rectangle([left, top, right, bottom], outline=CYAN, width=wall)
    draw.rectangle([door_left, bottom - wall, door_right, bottom + wall], fill=BG)

    # Interior partitions: one vertical, one horizontal, both with openings.
    mid_x = left + (right - left) * 0.58
    mid_y = top + (bottom - top) * 0.46
    draw.line([(mid_x, top), (mid_x, top + (bottom - top) * 0.26)], fill=CYAN_DIM, width=thin)
    draw.line([(mid_x, top + (bottom - top) * 0.38), (mid_x, bottom)], fill=CYAN_DIM, width=thin)
    draw.line([(left, mid_y), (left + (right - left) * 0.24, mid_y)], fill=CYAN_DIM, width=thin)
    draw.line([(left + (right - left) * 0.34, mid_y), (right, mid_y)], fill=CYAN_DIM, width=thin)

    # Window ticks on the north wall.
    for ratio in (0.18, 0.32, 0.46):
        x = left + (right - left) * ratio
        draw.line([(x, top - wall), (x, top + wall)], fill=PAPER, width=thin)
        draw.line([(x + (right - left) * 0.06, top - wall), (x + (right - left) * 0.06, top + wall)], fill=PAPER, width=thin)

    # A small filled room marker (the "next action" accent).
    marker = int(canvas * 0.05)
    mx = left + (right - left) * 0.76
    my = top + (bottom - top) * 0.74
    draw.rectangle([mx - marker, my - marker, mx + marker, my + marker], fill=CYAN)

    # Corner registration marks.
    tick = int(canvas * 0.035)
    for x, y, dx, dy in (
        (left - tick, top, -1, 0),
        (left, top - tick, 0, -1),
        (right + tick, bottom, 1, 0),
        (right, bottom + tick, 0, 1),
    ):
        draw.line([(x, y), (x + dx * tick * 1.6, y + dy * tick * 1.6)], fill=CYAN, width=thin)

    return image.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    draw_icon(192).save(OUT / "icon-192.png", optimize=True)
    draw_icon(512).save(OUT / "icon-512.png", optimize=True)
    draw_icon(512, maskable=True).save(OUT / "icon-maskable-512.png", optimize=True)
    draw_icon(180).save(OUT / "apple-touch-icon.png", optimize=True)
    print(f"icons written to {OUT}")


if __name__ == "__main__":
    main()
