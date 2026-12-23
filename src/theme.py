"""主题与渲染：配色、字体、按钮 / 卡片 / 炫彩标题等 Pillow 绘制。"""
from __future__ import annotations

import colorsys
import math
import os
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------- 配色
COL = {
    "bg": "#0E1122",
    "bg_deep": "#0A0D1C",
    "title_bg": "#12162B",
    "status_bg": "#0B0E1D",
    "panel": "#141930",
    "border": "#29314F",
    "divider": "#1E2540",
    "text": "#EEF1FB",
    "muted": "#8E98BA",
    "dim": "#5D6788",
    "accent": "#7C5CFF",
    "accent_2": "#3CC8FF",
    "pink": "#FF6FB5",
    "danger": "#FF5C7A",
    "success": "#3DDC97",
}

TITLE_TEXT = "@copyright 她们叫我涵涵姐"
APP_NAME = "PDF 合并工具"

# ---------------------------------------------------------------- 缩放
_scale = 1.0
_tk_family = "Microsoft YaHei UI"


def set_scale(value: float) -> None:
    global _scale
    old = _scale
    _scale = max(0.75, min(2.5, float(value)))
    if abs(old - _scale) > 1e-6:
        for fn in (
            rounded_mask,
            render_button,
            render_win_button,
            build_rainbow_frames,
            _card_base,
            badge_image,
            check_image,
            _placeholder_bg,
            empty_panel_image,
            empty_canvas_image,
            doc_icon_image,
            logo_image,
            grip_image,
            scrollbar_thumb,
            panel_image,
        ):
            try:
                fn.cache_clear()
            except Exception:
                pass


def get_scale() -> float:
    return _scale


def P(v: float) -> int:
    """逻辑像素 -> 物理像素。"""
    return int(round(v * _scale))


def set_tk_family(name: str) -> None:
    global _tk_family
    if name:
        _tk_family = name


def tk_font(size: float, bold: bool = False):
    return (_tk_family, -P(size), "bold" if bold else "normal")


# ---------------------------------------------------------------- 字体
def _font_dir() -> str:
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


@lru_cache(maxsize=4)
def ui_font_path(bold: bool = False):
    fdir = _font_dir()
    names = (
        ["msyhbd.ttc", "msyh.ttc", "simhei.ttf", "segoeui.ttf"]
        if bold
        else ["msyh.ttc", "msyhbd.ttc", "simhei.ttf", "segoeui.ttf", "arial.ttf"]
    )
    for n in names:
        p = os.path.join(fdir, n)
        if os.path.exists(p):
            return p
    return None


@lru_cache(maxsize=4)
def title_font_path():
    fdir = _font_dir()
    for n in ("STHUPO.TTF", "FZSTK.TTF", "msyhbd.ttc", "simhei.ttf", "msyh.ttc"):
        p = os.path.join(fdir, n)
        if os.path.exists(p):
            return p
    return ui_font_path(True)


@lru_cache(maxsize=256)
def font(px: int, bold: bool = False, path: str | None = None):
    px = max(1, int(px))
    p = path or ui_font_path(bold)
    if p is None:
        try:
            return ImageFont.load_default(size=px)
        except Exception:
            return ImageFont.load_default()
    try:
        return ImageFont.truetype(p, px)
    except Exception:
        try:
            return ImageFont.load_default(size=px)
        except Exception:
            return ImageFont.load_default()


def text_width(text: str, fnt) -> float:
    try:
        return fnt.getlength(text)
    except Exception:
        return len(text) * 10


def truncate_text(text: str, fnt, max_w: float) -> str:
    if not text:
        return ""
    if text_width(text, fnt) <= max_w:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if text_width(text[:mid] + ell, fnt) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ell


# ---------------------------------------------------------------- 颜色工具
def hex_rgb(c) -> tuple[int, int, int]:
    if isinstance(c, tuple):
        return c[:3]
    c = c.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def rgba(c, a: int = 255) -> tuple[int, int, int, int]:
    r, g, b = hex_rgb(c)
    return (r, g, b, a)


def linear_gradient(w: int, h: int, c1, c2, direction: str = "v") -> Image.Image:
    w = max(1, int(w))
    h = max(1, int(h))
    a = hex_rgb(c1)
    b = hex_rgb(c2)
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    if direction == "v":
        for y in range(h):
            t = y / max(1, h - 1)
            d.line([(0, y), (w, y)], fill=tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3)))
    else:
        for x in range(w):
            t = x / max(1, w - 1)
            d.line([(x, 0), (x, h)], fill=tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3)))
    return img


@lru_cache(maxsize=512)
def rounded_mask(w: int, h: int, r: int, ss: int = 4) -> Image.Image:
    """抗锯齿圆角矩形蒙版（L 模式）。"""
    w = max(1, int(w))
    h = max(1, int(h))
    r = int(r)
    if ss > 1:
        big = Image.new("L", (w * ss, h * ss), 0)
        d = ImageDraw.Draw(big)
        rr = min(r * ss, w * ss // 2, h * ss // 2)
        if rr <= 0:
            d.rectangle((0, 0, w * ss - 1, h * ss - 1), fill=255)
        else:
            d.rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=rr, fill=255)
        return big.resize((w, h), Image.LANCZOS)
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    rr = min(r, w // 2, h // 2)
    if rr <= 0:
        d.rectangle((0, 0, w - 1, h - 1), fill=255)
    else:
        d.rounded_rectangle((0, 0, w - 1, h - 1), radius=rr, fill=255)
    return img


# ---------------------------------------------------------------- 按钮
BUTTON_SPEC = {
    "primary": {
        "normal": {"grad": ("#6A5CFA", "#A25CFF"), "fg": "#FFFFFF"},
        "hover": {"grad": ("#8076FF", "#B675FF"), "fg": "#FFFFFF"},
        "pressed": {"grad": ("#584BE0", "#8A4BE8"), "fg": "#F2EEFF"},
        "disabled": {"fill": "#1B2138", "outline": "#242C49", "fg": "#586189"},
    },
    "ghost": {
        "normal": {"fill": "#1A2038", "outline": "#2C3559", "fg": "#D9DFF6"},
        "hover": {"fill": "#252D50", "outline": "#404C80", "fg": "#FFFFFF"},
        "pressed": {"fill": "#1C2342", "outline": "#333E6E", "fg": "#C9D0EC"},
        "disabled": {"fill": "#161B30", "outline": "#1F2640", "fg": "#4F5878"},
    },
    "danger": {
        "normal": {"fill": "#1A2038", "outline": "#2C3559", "fg": "#FF8A9B"},
        "hover": {"fill": "#34212F", "outline": "#5E2D44", "fg": "#FFB6C1"},
        "pressed": {"fill": "#2A1A26", "outline": "#4A2436", "fg": "#FF9AA8"},
        "disabled": {"fill": "#161B30", "outline": "#1F2640", "fg": "#4F5878"},
    },
}


@lru_cache(maxsize=128)
def render_button(
    text: str,
    w: int,
    h: int,
    style: str = "primary",
    state: str = "normal",
    font_size: float = 14.0,
    bold: bool = True,
    radius: float = 10.0,
) -> Image.Image:
    """渲染逻辑尺寸 w x h（经 P() 缩放）的按钮，返回 RGBA 原图。"""
    w_px = max(2, int(w))
    h_px = max(2, int(h))
    ss = 2
    W, H = w_px * ss, h_px * ss
    spec = BUTTON_SPEC.get(style, BUTTON_SPEC["primary"])[state]
    r = P(radius) * ss
    mask = rounded_mask(W, H, r, ss=2)

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if "grad" in spec:
        grad = linear_gradient(W, H, spec["grad"][0], spec["grad"][1], "h").convert("RGBA")
        grad.putalpha(mask)
        img.alpha_composite(grad)
        # 顶部柔光
        sheen = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sheen)
        half = int(H * 0.52)
        for y in range(half):
            a = int(34 * (1 - y / max(1, half - 1)) ** 1.4)
            sd.line([(0, y), (W, y)], fill=(255, 255, 255, a))
        sheen.putalpha(ImageChops.multiply(sheen.getchannel("A"), mask))
        img.alpha_composite(sheen)
        # 细描边提亮
        bd = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(bd).rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=r, outline=(255, 255, 255, 46), width=max(1, ss)
        )
        img.alpha_composite(bd)
    else:
        fill = Image.new("RGBA", (W, H), rgba(spec["fill"]))
        fill.putalpha(mask)
        img.alpha_composite(fill)
        if "outline" in spec:
            bd = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(bd).rounded_rectangle(
                (0, 0, W - 1, H - 1), radius=r, outline=rgba(spec["outline"]), width=max(1, ss)
            )
            img.alpha_composite(bd)

    f = font(int(round(P(font_size) * ss)), bold)
    d = ImageDraw.Draw(img)
    d.text((W // 2, H // 2 - ss), text, font=f, fill=rgba(spec["fg"]), anchor="mm")
    return img.resize((w_px, h_px), Image.LANCZOS)


# ---------------------------------------------------------------- 窗口按钮
@lru_cache(maxsize=32)
def render_win_button(kind: str, state: str = "normal") -> Image.Image:
    w, h = P(42), P(28)
    ss = 3
    W, H = w * ss, h * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if state != "normal":
        if kind == "close":
            fill = rgba("#E5484D" if state == "hover" else "#C93A40")
        else:
            fill = (255, 255, 255, 24 if state == "hover" else 40)
        layer = Image.new("RGBA", (W, H), fill)
        layer.putalpha(rounded_mask(W, H, P(8) * ss, ss=2))
        img.alpha_composite(layer)
    icon_col = "#FFFFFF" if (state != "normal" and kind == "close") else ("#DAE1F8" if state != "normal" else "#C9D1EE")
    d = ImageDraw.Draw(img)
    lw = max(2, int(round(1.7 * _scale * ss)))
    if kind == "min":
        y = H // 2
        x0, x1 = int(14 * _scale * ss), int(28 * _scale * ss)
        d.line([(x0, y), (x1, y)], fill=rgba(icon_col), width=lw)
        r = lw / 2
        for x in (x0, x1):
            d.ellipse((x - r, y - r, x + r, y + r), fill=rgba(icon_col))
    else:
        cx, cy = W / 2, H / 2
        dx, dy = 6.2 * _scale * ss, 6.2 * _scale * ss
        p1, p2 = (cx - dx, cy - dy), (cx + dx, cy + dy)
        p3, p4 = (cx + dx, cy - dy), (cx - dx, cy + dy)
        for a, b in ((p1, p2), (p3, p4)):
            d.line([a, b], fill=rgba(icon_col), width=lw)
            r = lw / 2
            for (x, y) in (a, b):
                d.ellipse((x - r, y - r, x + r, y + r), fill=rgba(icon_col))
    return img.resize((w, h), Image.LANCZOS)


# ---------------------------------------------------------------- 炫彩标题
@lru_cache(maxsize=8)
def build_rainbow_frames(text: str, font_px: int, frames: int = 26) -> list[Image.Image]:
    """生成动态炫彩文字帧：使用界面常规字体（非艺术字），仅颜色做彩虹流光。"""
    ss = 2
    f = font(int(font_px * ss), False, ui_font_path(False))
    # 常规字体：普通字重、不加粗描边、不加辉光
    stroke = 0
    pad = max(2, int(font_px * ss * 0.16))
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    try:
        bbox = probe.textbbox((0, 0), text, font=f)
    except Exception:
        bbox = (0, 0, int(text_width(text, f)), font_px * ss)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    W = max(4, tw + pad * 2)
    H = max(4, th + pad * 2)
    x0 = pad - bbox[0]
    y0 = pad - bbox[1]

    mask_text = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask_text).text((x0, y0), text, font=f, fill=255)

    sw = max(24, W // 5)
    sh = max(2, H)
    out: list[Image.Image] = []
    for k in range(max(1, frames)):
        phase = k / float(frames)
        small = Image.new("RGB", (sw, sh))
        px = small.load()
        for xx in range(sw):
            fx = xx / max(1, sw - 1)
            hue = (fx * 0.85 + phase) % 1.0
            r, g, b = colorsys.hsv_to_rgb(hue, 0.62, 1.0)
            col = (int(r * 255), int(g * 255), int(b * 255))
            for yy in range(sh):
                px[xx, yy] = col
        grad = small.resize((W, H), Image.BICUBIC).convert("RGBA")
        frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        text_layer = grad.copy()
        text_layer.putalpha(mask_text)
        frame.alpha_composite(text_layer)
        out.append(frame.resize((max(1, W // ss), max(1, H // ss)), Image.LANCZOS))
    return out


# ---------------------------------------------------------------- 缩略图卡片
CARD_W, CARD_H = 162, 238
CARD_PAD = 13
THUMB_W, THUMB_H = 136, 176


def card_size():
    return P(CARD_W), P(CARD_H)


def thumb_box_size():
    return P(THUMB_W), P(THUMB_H)


@lru_cache(maxsize=32)
def _card_base(w: int, h: int, state: str) -> Image.Image:
    ss = 2
    W, H = w * ss, h * ss
    if state == "selected":
        c1, c2, outline, bw = "#272F5E", "#1C2348", "#9A7DFF", 2.0
    elif state == "hover":
        c1, c2, outline, bw = "#262E54", "#1C2342", "#48568F", 1.0
    else:
        c1, c2, outline, bw = "#1D2440", "#181D35", "#2A3358", 1.0
    r = P(14) * ss
    grad = linear_gradient(W, H, c1, c2, "v").convert("RGBA")
    grad.putalpha(rounded_mask(W, H, r, ss=2))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.alpha_composite(grad)
    bd = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(bd).rounded_rectangle(
        (0, 0, W - 1, H - 1), radius=r, outline=rgba(outline), width=max(1, int(round(bw * ss * _scale)))
    )
    layer.alpha_composite(bd)
    return layer.resize((w, h), Image.LANCZOS)


def card_base_image(state: str) -> Image.Image:
    w, h = card_size()
    return _card_base(w, h, state)


@lru_cache(maxsize=256)
def badge_image(text: str) -> Image.Image:
    f_px = P(11)
    f = font(f_px, True)
    tw = int(text_width(text, f))
    h = P(20)
    padx = P(7)
    w = max(h, tw + padx * 2)
    ss = 4
    W, H = w * ss, h * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    grad = linear_gradient(W, H, "#7C5CFF", "#B06CFF", "h").convert("RGBA")
    grad.putalpha(rounded_mask(W, H, H // 2, ss=1))
    img.alpha_composite(grad)
    d = ImageDraw.Draw(img)
    d.text((W // 2, H // 2 - ss), text, font=font(f_px * ss, True), fill=(255, 255, 255, 255), anchor="mm")
    return img.resize((w, h), Image.LANCZOS)


@lru_cache(maxsize=8)
def check_image(d: int) -> Image.Image:
    d = max(2, int(d))
    ss = 4
    W = d * ss
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    grad = linear_gradient(W, W, "#7C5CFF", "#3CC8FF", "h").convert("RGBA")
    grad.putalpha(rounded_mask(W, W, W // 2, ss=1))
    img.alpha_composite(grad)
    d2 = ImageDraw.Draw(img)
    pts = [(0.27 * W, 0.52 * W), (0.44 * W, 0.69 * W), (0.74 * W, 0.34 * W)]
    lw = max(2, int(0.13 * W))
    d2.line(pts, fill=(255, 255, 255, 255), width=lw, joint="curve")
    for (x, y) in (pts[0], pts[-1]):
        d2.ellipse((x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2), fill=(255, 255, 255, 255))
    return img.resize((d, d), Image.LANCZOS)


@lru_cache(maxsize=64)
def _placeholder_bg(w: int, h: int) -> Image.Image:
    ss = 2
    W, H = w * ss, h * ss
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fill = Image.new("RGBA", (W, H), rgba("#11162C"))
    fill.putalpha(rounded_mask(W, H, P(8) * ss, ss=2))
    base.alpha_composite(fill)
    bd = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(bd).rounded_rectangle((0, 0, W - 1, H - 1), radius=P(8) * ss, outline=rgba("#2A3358"), width=max(1, ss))
    base.alpha_composite(bd)
    # 中间的文件小图标
    d = ImageDraw.Draw(base)
    icw, ich = int(W * 0.24), int(H * 0.24)
    ix, iy = (W - icw) // 2, int(H * 0.30)
    lw = max(2, int(1.6 * _scale * ss))
    d.rounded_rectangle((ix, iy, ix + icw, iy + ich), radius=int(icw * 0.16), outline=rgba("#3D4A7A"), width=lw)
    for k in range(3):
        yy = iy + int(ich * (0.32 + 0.18 * k))
        d.line([(ix + int(icw * 0.24), yy), (ix + int(icw * (0.76 if k < 2 else 0.58)), yy)], fill=rgba("#3D4A7A"), width=lw)
    return base.resize((w, h), Image.LANCZOS)


def placeholder_image() -> Image.Image:
    tw, th = thumb_box_size()
    return _placeholder_bg(tw, th)


def error_placeholder_image() -> Image.Image:
    tw, th = thumb_box_size()
    return _placeholder_bg(tw, th)


def compose_card(
    thumb,
    order: int,
    file_name: str,
    page_no: int,
    *,
    selected: bool = False,
    hovered: bool = False,
    error: str | None = None,
) -> Image.Image:
    """把整张卡片（底、缩略图、序号、勾选、文字）合成一张图片（用于拖拽浮层）。"""
    w, h = card_size()
    state = "selected" if selected else ("hover" if hovered else "normal")
    img = _card_base(w, h, state).copy()
    tx, ty = P(CARD_PAD), P(CARD_PAD)
    tw, th = thumb_box_size()

    if thumb is not None:
        im = thumb if thumb.mode == "RGBA" else thumb.convert("RGBA")
        if im.width > tw or im.height > th:
            im = im.copy()
            im.thumbnail((tw, th), Image.LANCZOS)
        ix = tx + (tw - im.width) // 2
        iy = ty + (th - im.height) // 2
        mask = rounded_mask(im.width, im.height, P(8), ss=4)
        im = im.copy()
        im.putalpha(ImageChops.multiply(im.getchannel("A"), mask))
        img.alpha_composite(im, dest=(ix, iy))
    else:
        img.alpha_composite(_placeholder_bg(tw, th), dest=(tx, ty))
        msg = "无法预览" if error else "加载中…"
        d = ImageDraw.Draw(img)
        d.text(
            (tx + tw // 2, ty + int(th * 0.70)),
            msg,
            font=font(P(10.5)),
            fill=rgba("#8A94B8" if not error else "#D2778A"),
            anchor="mm",
        )

    badge = badge_image(str(order))
    img.alpha_composite(badge, dest=(tx + P(6), ty + P(6)))
    if selected:
        ck = check_image(P(20))
        img.alpha_composite(ck, dest=(tx + tw - P(6) - ck.width, ty + P(6)))

    d = ImageDraw.Draw(img)
    f_name = font(P(11.5))
    name = truncate_text(file_name, f_name, tw - P(2))
    d.text((tx, ty + th + P(8)), name, font=f_name, fill=rgba("#F0F2FF" if selected else "#C0C8E6"), anchor="la")
    f_page = font(P(10.5))
    d.text((tx, ty + th + P(26)), f"第 {page_no} 页", font=f_page, fill=rgba("#8A94B8"), anchor="la")
    return img


def card_thumb_pos(order: int):
    """卡片内缩略图左上角坐标（相对于卡片左上角）。"""
    return P(CARD_PAD), P(CARD_PAD)


def card_badge_pos():
    return P(CARD_PAD) + P(6), P(CARD_PAD) + P(6)


def card_check_pos():
    w, h = card_size()
    tx, ty = P(CARD_PAD), P(CARD_PAD)
    tw, th = thumb_box_size()
    ck = check_image(P(20))
    return tx + tw - P(6) - ck.width, ty + P(6)


def card_thumb_slot():
    """返回卡片内缩略图槽位 (x, y, w, h) 相对卡片。"""
    tx, ty = P(CARD_PAD), P(CARD_PAD)
    tw, th = thumb_box_size()
    return tx, ty, tw, th


def card_text_pos():
    tx, ty = P(CARD_PAD), P(CARD_PAD)
    tw, th = thumb_box_size()
    return tx, ty + th + P(7), ty + th + P(25), tw


# ---------------------------------------------------------------- 空状态 / 其他图形
@lru_cache(maxsize=16)
def empty_panel_image(w: int, h: int) -> Image.Image:
    ss = 2
    W, H = w * ss, h * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fill = linear_gradient(W, H, "#121933", "#0C1124", "v").convert("RGBA")
    r = P(22) * ss
    fill.putalpha(rounded_mask(W, H, r, ss=2))
    img.alpha_composite(fill)
    bd = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(bd).rounded_rectangle(
        (0, 0, W - 1, H - 1), radius=r, outline=rgba("#2B3559"), width=max(1, int(round(1.2 * ss)))
    )
    img.alpha_composite(bd)
    return img.resize((w, h), Image.LANCZOS)


@lru_cache(maxsize=8)
def empty_canvas_image(w: int, h: int) -> Image.Image:
    """空列表时的引导面板（含图标与文字）。"""
    img = empty_panel_image(w, h).copy()
    icon = doc_icon_image(P(72))
    img.alpha_composite(icon, dest=((w - icon.width) // 2, int(h * 0.12)))
    d = ImageDraw.Draw(img)
    d.text((w // 2, int(h * 0.56)), "把 PDF 拖到这里", font=font(P(17), True), fill=(238, 241, 251, 255), anchor="mm")
    d.text(
        (w // 2, int(h * 0.70)),
        "或点击「添加 PDF」选择文件",
        font=font(P(11.5)),
        fill=(142, 152, 186, 255),
        anchor="mm",
    )
    d.text(
        (w // 2, int(h * 0.82)),
        "支持一次添加多个文件 · 拖拽缩略图即可调整页面顺序",
        font=font(P(10.5)),
        fill=(109, 120, 160, 255),
        anchor="mm",
    )
    return img


@lru_cache(maxsize=8)
def doc_icon_image(size: int) -> Image.Image:
    ss = 4
    W = size * ss
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    dw, dh = int(0.40 * W), int(0.60 * W)
    dx, dy = int(0.20 * W), int(0.08 * W)
    grad = linear_gradient(dw, dh, "#7C5CFF", "#3CC8FF", "v").convert("RGBA")
    grad.putalpha(rounded_mask(dw, dh, int(0.06 * W), ss=2))
    img.alpha_composite(grad, dest=(dx, dy))
    d = ImageDraw.Draw(img)
    fold = int(0.10 * W)
    d.polygon(
        [(dx + dw - fold, dy), (dx + dw, dy + fold), (dx + dw - fold, dy + fold)],
        fill=(255, 255, 255, 86),
    )
    lw = max(2, int(0.034 * W))
    for k in range(3):
        yy = int(dy + dh * (0.34 + 0.17 * k))
        x_end = dx + int(dw * (0.76 if k < 2 else 0.58))
        x_start = dx + int(dw * 0.22)
        d.line([(x_start, yy), (x_end, yy)], fill=(255, 255, 255, 225), width=lw)
        r = lw / 2
        for x in (x_start, x_end):
            d.ellipse((x - r, yy - r, x + r, yy + r), fill=(255, 255, 255, 225))
    cx, cy, r = int(0.64 * W), int(0.65 * W), int(0.18 * W)
    badge = linear_gradient(2 * r, 2 * r, "#FF6FB5", "#FF9A6B", "h").convert("RGBA")
    badge.putalpha(rounded_mask(2 * r, 2 * r, r, ss=2))
    img.alpha_composite(badge, dest=(cx - r, cy - r))
    d = ImageDraw.Draw(img)
    lw = max(2, int(0.052 * W))
    half = int(r * 0.46)
    for (x0, y0, x1, y1) in ((cx - half, cy, cx + half, cy), (cx, cy - half, cx, cy + half)):
        d.line([(x0, y0), (x1, y1)], fill=(255, 255, 255, 255), width=lw)
        rr = lw / 2
        for (x, y) in ((x0, y0), (x1, y1)):
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=(255, 255, 255, 255))
    return img.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=8)
def logo_image(size: int) -> Image.Image:
    """标题栏应用 Logo：圆角渐变方块 + 叠页图案。"""
    ss = 4
    W = size * ss
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    grad = linear_gradient(W, W, "#7C5CFF", "#3CC8FF", "d").convert("RGBA")
    grad.putalpha(rounded_mask(W, W, int(W * 0.28), ss=2))
    img.alpha_composite(grad)
    d = ImageDraw.Draw(img)
    bw, bh = int(W * 0.36), int(W * 0.48)
    cx, cy = W // 2, W // 2
    lw = max(2, int(W * 0.055))
    # 后面的页
    d.rounded_rectangle(
        (cx - bw // 2 + int(W * 0.09), cy - bh // 2 - int(W * 0.06), cx + bw // 2 + int(W * 0.09), cy + bh // 2 - int(W * 0.06)),
        radius=int(W * 0.05),
        outline=(255, 255, 255, 160),
        width=lw,
    )
    # 前面的页
    d.rounded_rectangle(
        (cx - bw // 2 - int(W * 0.08), cy - bh // 2 + int(W * 0.05), cx + bw // 2 - int(W * 0.08), cy + bh // 2 + int(W * 0.05)),
        radius=int(W * 0.05),
        fill=(255, 255, 255, 245),
    )
    for k in range(2):
        yy = cy - int(bh * 0.08) + k * int(bh * 0.22)
        d.line([(cx - bw // 3, yy), (cx + int(bw * 0.08), yy)], fill=(110, 100, 255, 255), width=lw)
    return img.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=16)
def panel_image(w: int, h: int, fill: str, outline: str | None = None, radius: float = 12.0) -> Image.Image:
    """通用圆角面板（带可选描边），返回 RGBA。"""
    ss = 2
    W, H = max(1, int(w)) * ss, max(1, int(h)) * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer = Image.new("RGBA", (W, H), rgba(fill))
    layer.putalpha(rounded_mask(W, H, P(radius) * ss, ss=2))
    img.alpha_composite(layer)
    if outline:
        bd = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(bd).rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=P(radius) * ss, outline=rgba(outline), width=max(1, ss)
        )
        img.alpha_composite(bd)
    return img.resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS)


@lru_cache(maxsize=8)
def grip_image(size: int) -> Image.Image:
    ss = 4
    W = size * ss
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lw = max(2, int(1.4 * _scale * ss))
    for k in range(3):
        off = int(W * (0.22 + 0.2 * k))
        d.line([(W - off, W - int(W * 0.16)), (W - int(W * 0.16), W - off)], fill=rgba("#54608F"), width=lw)
    return img.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=32)
def scrollbar_thumb(w: int, h: int, active: bool = False) -> Image.Image:
    ss = 2
    W, H = max(2, w) * ss, max(2, h) * ss
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    grad = linear_gradient(W, H, "#6A5CFA" if active else "#3A4470", "#9A6CFF" if active else "#4A568C", "v").convert("RGBA")
    grad.putalpha(rounded_mask(W, H, W // 2, ss=2))
    img.alpha_composite(grad)
    return img.resize((max(2, w), max(2, h)), Image.LANCZOS)
