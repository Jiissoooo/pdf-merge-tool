"""生成应用图标 assets/app.ico（多尺寸）。"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "src")
sys.path.insert(0, SRC)

import theme  # noqa: E402


def make_icon(size: int = 256) -> Image.Image:
    S = size * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 圆角渐变底板
    grad = theme.linear_gradient(S, S, "#7C5CFF", "#3CC8FF", "d").convert("RGBA")
    grad.putalpha(theme.rounded_mask(S, S, int(S * 0.24), ss=2))
    img.alpha_composite(grad)

    # 柔和内高光
    gloss = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(gloss)
    gd.ellipse((-S * 0.2, -S * 0.75, S * 1.2, S * 0.42), fill=(255, 255, 255, 42))
    gloss.putalpha(Image.composite(gloss.getchannel("A"), Image.new("L", (S, S), 0), theme.rounded_mask(S, S, int(S * 0.24), ss=2)))
    img.alpha_composite(gloss)

    d = ImageDraw.Draw(img)
    lw = max(2, int(S * 0.045))
    # 后页（描边）
    bw, bh = int(S * 0.36), int(S * 0.48)
    cx, cy = int(S * 0.5), int(S * 0.5)
    d.rounded_rectangle(
        (cx - bw // 2 + int(S * 0.10), cy - bh // 2 - int(S * 0.08), cx + bw // 2 + int(S * 0.10), cy + bh // 2 - int(S * 0.08)),
        radius=int(S * 0.055),
        outline=(255, 255, 255, 175),
        width=lw,
    )
    # 前页（白底）
    fx0, fy0 = cx - bw // 2 - int(S * 0.09), cy - bh // 2 + int(S * 0.06)
    d.rounded_rectangle(
        (fx0, fy0, fx0 + bw, fy0 + bh),
        radius=int(S * 0.055),
        fill=(255, 255, 255, 250),
    )
    # 折角
    fold = int(bw * 0.30)
    d.polygon(
        [(fx0 + bw - fold, fy0), (fx0 + bw, fy0 + fold), (fx0 + bw - fold, fy0 + fold)],
        fill=(214, 220, 255, 255),
    )
    # 文字线
    for k in range(3):
        yy = fy0 + int(bh * (0.40 + 0.16 * k))
        d.line(
            [(fx0 + int(bw * 0.20), yy), (fx0 + int(bw * (0.78 if k < 2 else 0.58)), yy)],
            fill=(112, 96, 255, 255),
            width=lw,
        )

    # 合并箭头徽章（右下）
    r = int(S * 0.17)
    bx, by = int(S * 0.71), int(S * 0.72)
    badge = theme.linear_gradient(2 * r, 2 * r, "#FF6FB5", "#FF9A6B", "h").convert("RGBA")
    badge.putalpha(theme.rounded_mask(2 * r, 2 * r, r, ss=2))
    img.alpha_composite(badge, dest=(bx - r, by - r))
    d = ImageDraw.Draw(img)
    # 合并对勾
    pts = [(bx - r * 0.44, by + r * 0.02), (bx - r * 0.10, by + r * 0.36), (bx + r * 0.50, by - r * 0.32)]
    w2 = max(3, int(S * 0.030))
    d.line(pts, fill=(255, 255, 255, 255), width=w2, joint="curve")
    for (x, y) in (pts[0], pts[-1]):
        d.ellipse((x - w2 / 2, y - w2 / 2, x + w2 / 2, y + w2 / 2), fill=(255, 255, 255, 255))

    # 外描边
    bd = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(bd).rounded_rectangle(
        (0, 0, S - 1, S - 1), radius=int(S * 0.24), outline=(255, 255, 255, 52), width=max(2, int(S * 0.014))
    )
    img.alpha_composite(bd)
    return img.resize((size, size), Image.LANCZOS)


def main():
    out_dir = os.path.join(os.path.dirname(HERE), "assets")
    os.makedirs(out_dir, exist_ok=True)
    big = make_icon(256)
    big.save(os.path.join(out_dir, "app_256.png"))
    sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    big.save(os.path.join(out_dir, "app.ico"), format="ICO", sizes=sizes)
    print("icon written:", os.path.join(out_dir, "app.ico"))


if __name__ == "__main__":
    main()
