"""Draw the justforuser app icon and write a multi-size Windows .ico.

Usage: python desktop/make_icon.py   (requires Pillow)
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SIZES = (16, 24, 32, 48, 64, 128, 256)
OUTPUT = Path(__file__).resolve().parent / "assets" / "justforuser.ico"

SLATE = (15, 17, 21, 255)
SLATE_BORDER = (48, 54, 67, 255)
NODE_FILL = (21, 24, 30, 255)
EMERALD = (47, 179, 159, 255)
BLUE = (82, 153, 229, 255)

_GRID = 1024  # supersampled drawing canvas


def render(size: int) -> Image.Image:
    """Render one icon frame; small frames use bolder, simpler strokes to stay legible."""
    small = size <= 32
    img = Image.new("RGBA", (_GRID, _GRID), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle(
        (16, 16, _GRID - 16, _GRID - 16),
        radius=220,
        fill=SLATE,
        outline=SLATE_BORDER,
        width=0 if small else 20,
    )

    node = 320 if small else 280
    stroke = 80 if small else 46
    top = 160
    bottom = _GRID - top - node
    left = 140
    right = _GRID - left - node
    mid = (_GRID - node) // 2

    # Edges: two upper modules feeding a shared lower one
    bus_y = (top + node + bottom) // 2
    left_x = left + node // 2
    right_x = right + node // 2
    centre_x = _GRID // 2
    half = stroke // 2
    draw.line((left_x, top + node, left_x, bus_y), fill=BLUE, width=stroke)
    draw.line((right_x, top + node, right_x, bus_y), fill=EMERALD, width=stroke)
    draw.line((left_x - half, bus_y, centre_x, bus_y), fill=BLUE, width=stroke)
    draw.line((centre_x, bus_y, right_x + half, bus_y), fill=EMERALD, width=stroke)
    draw.line((centre_x, bus_y, centre_x, bottom), fill=EMERALD, width=stroke)

    for x, y, colour in ((left, top, BLUE), (right, top, EMERALD), (mid, bottom, EMERALD)):
        draw.rounded_rectangle(
            (x, y, x + node, y + node),
            radius=70,
            fill=colour if small else NODE_FILL,
            outline=colour,
            width=stroke,
        )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def build(output: Path = OUTPUT) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    frames = [render(s) for s in SIZES]
    frames[-1].save(
        output,
        format="ICO",
        sizes=[(s, s) for s in SIZES],
        append_images=frames[:-1],
    )
    return output


if __name__ == "__main__":
    print(build())
