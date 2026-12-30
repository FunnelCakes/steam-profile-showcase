"""Create an offline geometry sample and render it through the normal review pipeline."""
import argparse
import json
import math
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from render import build


def sky():
    """An artificial background for checking registration. No Steam assets."""
    w, h = 1920, 1080
    y, x = np.ogrid[:h, :w]
    rng = np.random.default_rng(77)
    rgb = np.zeros((h, w, 3), dtype=np.float32) + [6, 13, 29]
    for cx, cy, sx, sy, color in [
        (360, 475, 470, 410, [5, 55, 76]),
        (1320, 260, 860, 480, [21, 12, 44]),
        (1630, 745, 400, 480, [106, 38, 29]),
        (782, 592, 475, 275, [30, 19, 35]),
    ]:
        a = np.exp(-((x-cx)/sx)**2 - ((y-cy)/sy)**2)
        rgb += a[..., None]*color
    rgb *= np.clip((h-y)/160, 0, 1)[..., None]
    bg = Image.fromarray(rgb.astype("uint8"))
    pen = ImageDraw.Draw(bg, "RGBA")
    for _ in range(1200):
        px, py = rng.integers([0, 0], [w, h-70])
        size = int(rng.choice([0, 1, 2], p=[0.4, 0.55, 0.05]))
        pen.rectangle((px, py, px+size, py+size), (235, 237, 255, int(rng.integers(42, 210))))
    # Sweep across both sides of the artwork to make a one-pixel offset visible.
    for r in range(0, 432, 36):
        pen.arc((-610-r, 400-r//3, 2180+r, 2040+r), 175, 355, (251, 203, 144, 52), 1)
    return bg


def foreground(w, h):
    scale = 3
    cx, cy = w//2, h//2
    canvas = Image.new("RGBA", (w*scale, h*scale))
    pen = ImageDraw.Draw(canvas)
    cream, copper = "#ffedcc", "#ff9963"

    def disc(x, y, r, fill, outline=None, line=1):
        box = tuple(i*scale for i in (x-r, y-r, x+r, y+r))
        pen.ellipse(box, fill=fill, outline=outline, width=round(line*scale))

    def label(text, y, size):
        pen.text((cx*scale, y*scale), text, font=ImageFont.load_default(size*scale),
                 anchor="mm", fill=cream)

    label("O   R   B   I   T", 65, 40)
    label("01    /    L U N A R    E C L I P S E", 117, 13)
    for r in [175, 204, 253, 264]:
        disc(cx, cy, r, None, "#efc18c99", 0.6)
    for angle in range(0, 360, 3):
        rad = math.radians(angle)
        d = 12 if angle % 30 == 0 else 4
        points = [((cx+r*math.cos(rad))*scale, (cy+r*math.sin(rad))*scale)
                  for r in (253, 253+d)]
        pen.line(points, fill=cream, width=scale)
    for r in range(154, 0, -1):
        t = r/154
        disc(cx, cy, r, (255, round(230-105*t*t), round(180-115*t*t), 255))
    disc(cx+25, cy-19, 147, "#0c1629", cream, 1)
    # Inclined narrow orbit and small satellites.
    for shift in [-5, 0, 5]:
        pts = []
        for a in np.linspace(0, math.tau, 361):
            u, v = 290*math.cos(a), (60+shift)*math.sin(a)
            pts.append(((cx+u*.91+v*.415)*scale, (cy-u*.415+v*.91)*scale))
        pen.line(pts, fill=cream if shift == 0 else "#ff996370", width=scale)
    for x, y, r in [(cx-206, cy+45, 10), (cx+205, cy-136, 12), (cx, cy+253, 5)]:
        disc(x, y, r+5, "#101c31", cream)
        disc(x, y, r, copper)
    label("S T E A M    /    S H O W C A S E", h-73, 16)
    return canvas.resize((w, h), Image.Resampling.LANCZOS)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New project directory")
    parser.add_argument("--split", action="store_true", help="Export a 506 + 9 + 100 layout")
    parser.add_argument("--animated", action="store_true", help="Animate two points of light")
    args = parser.parse_args()
    job = args.out.resolve()
    job.mkdir(parents=True, exist_ok=False)
    w, h = (615 if args.split else 630), 816
    sky().save(job / "sky.png", optimize=True)
    foreground(w, h).save(job / "orbit.png", optimize=True)
    cfg = dict(image="orbit.png", background="sky.png", name="ORBIT",
               layout="split" if args.split else "featured", origin=[495, 256],
               height=h, layers=[dict(feather=0)], panel_opacity=0.38,
               background_name="Orbit", availability="离线示例 · 合成测试背景")
    if args.animated:
        cfg.update(mode="animated", seconds=3, fps=20, lights=[
            dict(at=[(w//2-206)/w, (h//2+45)/h], power=.85, radius=42,
                 color="#ffdba5", cycles=1),
            dict(at=[(w//2+205)/w, (h//2-136)/h], power=.8, radius=38,
                 color="#ffc474", cycles=1, phase=.5)
        ])
    recipe = job / "recipe.json"
    recipe.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    build(recipe, job / "review")


if __name__ == "__main__":
    main()
