"""Draw the EFT Idler icon (original artwork) -> assets/icon.ico + assets/icon.png.

A tan hexagon (like a hideout station marker) on gunmetal, holding a tilted dog tag
whose stamped-out pause bars stand for "idling".
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import eft_idler  # noqa: E402,F401  (adds the bundled libs to sys.path)
from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402

S = 1024                      # supersampled canvas
BG_TOP, BG_BOTTOM = (38, 40, 38), (14, 15, 14)
TAN, TAN_DARK = (201, 186, 140), (140, 127, 90)
GREEN = (126, 211, 33)


def hexagon(cx: float, cy: float, r: float, rot: float = 30.0) -> list[tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(rot + 60 * i)), cy + r * math.sin(math.radians(rot + 60 * i)))
            for i in range(6)]


def make() -> Image.Image:
    # Background: rounded square with a vertical gunmetal gradient and a soft vignette.
    grad = Image.new("RGB", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / (S - 1)
        gd.line([(0, y), (S, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    glow = Image.new("L", (S, S), 0)
    ImageDraw.Draw(glow).ellipse([S * 0.12, S * 0.05, S * 0.88, S * 0.80], fill=70)
    glow = glow.filter(ImageFilter.GaussianBlur(S * 0.12))
    grad = ImageChops.add(grad, Image.merge("RGB", (glow, glow, glow)))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([24, 24, S - 24, S - 24], radius=190, fill=255)
    icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    icon.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(icon)
    d.rounded_rectangle([24, 24, S - 24, S - 24], radius=190, outline=(70, 72, 66, 255), width=10)

    # Hexagon ring (flat sides left and right, like the hideout markers).
    cx, cy = S / 2, S / 2
    d.polygon(hexagon(cx, cy, 400), fill=TAN_DARK)
    d.polygon(hexagon(cx, cy, 384), fill=TAN)
    d.polygon(hexagon(cx, cy, 318), fill=(24, 26, 24))
    d.polygon(hexagon(cx, cy, 300), fill=(30, 32, 30))

    # Dog tag, drawn upright on its own layer and then tilted.
    tag = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    td = ImageDraw.Draw(tag)
    w, h = 300, 430
    box = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    td.rounded_rectangle([box[0] + 10, box[1] + 14, box[2] + 10, box[3] + 14], radius=74, fill=(0, 0, 0, 120))
    td.rounded_rectangle(box, radius=74, fill=TAN)
    td.rounded_rectangle([box[0] + 16, box[1] + 16, box[2] - 16, box[3] - 16], radius=60, outline=TAN_DARK, width=8)
    td.ellipse([cx - 30, box[1] + 36, cx + 30, box[1] + 96], fill=(30, 32, 30))      # chain hole
    td.rounded_rectangle([cx - 84, cy - 70, cx - 24, cy + 130], radius=14, fill=(30, 32, 30))  # pause bars
    td.rounded_rectangle([cx + 24, cy - 70, cx + 84, cy + 130], radius=14, fill=(30, 32, 30))
    tag = tag.rotate(-14, resample=Image.BICUBIC, center=(cx, cy))
    icon.alpha_composite(tag)

    # Small green "connected" light, bottom right of the hexagon.
    d = ImageDraw.Draw(icon)
    lx, ly, lr = cx + 232, cy + 232, 62
    d.ellipse([lx - lr - 14, ly - lr - 14, lx + lr + 14, ly + lr + 14], fill=(20, 22, 20))
    d.ellipse([lx - lr, ly - lr, lx + lr, ly + lr], fill=GREEN)
    d.ellipse([lx - lr * 0.55, ly - lr * 0.62, lx - lr * 0.05, ly - lr * 0.12], fill=(200, 240, 150))
    return icon


if __name__ == "__main__":
    out = ROOT / "assets"
    out.mkdir(exist_ok=True)
    big = make()
    big.resize((256, 256), Image.LANCZOS).save(out / "icon.png")
    big.save(out / "icon.ico", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
    # Contact sheet for checking how it reads at each size.
    sheet = Image.new("RGBA", (256 + 64 + 48 + 32 + 16 + 60, 256), (40, 44, 52, 255))
    x = 0
    for size in (256, 64, 48, 32, 16):
        sheet.alpha_composite(big.resize((size, size), Image.LANCZOS), (x, 256 - size))
        x += size + 12
    sheet.save(out / "icon_preview.png")
    print("wrote", out / "icon.ico")
