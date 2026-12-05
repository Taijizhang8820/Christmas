# -*- coding: utf-8 -*-
"""程序化渲染 1080x1920 竖版节日祝福视频, 画面 + 已混音音频"""
import json
import math
import os
import random
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

W = os.path.dirname(os.path.abspath(__file__))
SW, SH = 1080, 1920
BW, BH = 1210, 2151
FPS = 30
XF = 0.38

F_BOLD = "C:/Windows/Fonts/msyhbd.ttc"
F_REG = "C:/Windows/Fonts/msyh.ttc"
F_HAND = "C:/Windows/Fonts/STXINGKA.TTF"
F_KAI = "C:/Windows/Fonts/STKAITI.TTF"

GOLD_TOP = (255, 246, 214)
GOLD_MID = (247, 206, 122)
GOLD_BOT = (214, 148, 58)
CREAM = (255, 249, 238)

random.seed(20271225)
np.random.seed(20271225)


# ------------------------------------------------------------------ helpers
def font(path, size):
    return ImageFont.truetype(path, size)


def vgrad(size, stops):
    w, h = size
    ys = np.linspace(0, 1, h)
    pos = np.array([s[0] for s in stops], float)
    cols = np.array([s[1] for s in stops], float)
    arr = np.stack([np.interp(ys, pos, cols[:, i]) for i in range(3)], axis=1)
    arr = np.repeat(arr[:, None, :], w, axis=1)
    return Image.fromarray(arr.astype(np.uint8))


def radial(size, center, radius, inner, outer, power=1.0):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.sqrt((xx - center[0]) ** 2 + (yy - center[1]) ** 2) / radius
    d = np.clip(d, 0, 1) ** power
    inner = np.array(inner, float)
    outer = np.array(outer, float)
    arr = inner[None, None, :] * (1 - d[..., None]) + outer[None, None, :] * d[..., None]
    return Image.fromarray(arr.astype(np.uint8))


def glow_layer(size, draw_fn, blur, gain=1.0):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer))
    b = layer.filter(ImageFilter.GaussianBlur(blur))
    if gain != 1.0:
        a = b.getchannel("A").point(lambda v: min(255, int(v * gain)))
        b.putalpha(a)
    return b


def star_points(cx, cy, r_out, r_in, n=5, rot=-math.pi / 2):
    pts = []
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        a = rot + i * math.pi / n
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def ease_out(p):
    return 1 - (1 - p) ** 3


def ease_back(p):
    c = 1.70158
    return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2


# ------------------------------------------------------------------ text
def _fill_gradient(size, top, bottom):
    w, h = size
    ys = np.linspace(0, 1, max(h, 2))
    t = np.array(top, float)[None, :] * (1 - ys[:, None]) + np.array(bottom, float)[None, :] * ys[:, None]
    arr = np.repeat(t[:, None, :], w, axis=1)
    return Image.fromarray(arr.astype(np.uint8)).convert("RGBA")


def _draw_line_mask(text, fnt, stroke_w, letterspace):
    pad = 12
    if letterspace:
        widths = [fnt.getlength(c) for c in text]
        w = int(sum(widths) + letterspace * (len(text) - 1)) + 2 * pad
        asc, desc = fnt.getmetrics()
        h = asc + desc + 2 * pad
        mask = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(mask)
        x = pad
        for c, cw in zip(text, widths):
            d.text((x, pad), c, font=fnt, fill=255)
            x += cw + letterspace
    else:
        tmp = Image.new("L", (4, 4))
        bbox = ImageDraw.Draw(tmp).textbbox((0, 0), text, font=fnt, stroke_width=stroke_w)
        w = bbox[2] - bbox[0] + 2 * pad
        h = bbox[3] - bbox[1] + 2 * pad
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).text((pad - bbox[0], pad - bbox[1]), text, font=fnt, fill=255,
                                  stroke_width=stroke_w, stroke_fill=255)
    return mask


def make_text_sprite(lines, gap=22, glow_color=(255, 168, 72), glow_r=26, glow_gain=0.85,
                     shadow=True):
    """lines: list of dict(text, font, size, top, bottom, letterspace, glow, glow_r, stroke)"""
    imgs = []
    for ln in lines:
        fnt = font(ln.get("font", F_BOLD), ln["size"])
        mask = _draw_line_mask(ln["text"], fnt, ln.get("stroke", 0), ln.get("letterspace", 0))
        w, h = mask.size
        col = _fill_gradient((w, h), ln.get("top", GOLD_TOP), ln.get("bottom", GOLD_MID))
        if ln.get("solid"):
            c = ln["solid"]
            col = Image.new("RGBA", (w, h), (c[0], c[1], c[2], 255))
        rgba = col.copy()
        rgba.putalpha(mask)
        pad = int(ln.get("glow_r", glow_r) * 2.2) + 20
        canvas = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
        bm = Image.new("L", canvas.size, 0)
        bm.paste(mask, (pad, pad))
        if ln.get("glow", True):
            gc = ln.get("glow_color", glow_color)
            gm = bm.filter(ImageFilter.GaussianBlur(ln.get("glow_r", glow_r)))
            g = Image.new("RGBA", canvas.size, (gc[0], gc[1], gc[2], 0))
            g.putalpha(gm.point(lambda v: int(min(255, v * ln.get("glow_gain", glow_gain)))))
            canvas.alpha_composite(g)
            canvas.alpha_composite(g)
        if shadow:
            sm = bm.filter(ImageFilter.GaussianBlur(20))
            sh = Image.new("RGBA", canvas.size, (12, 6, 2, 0))
            sh.putalpha(sm.point(lambda v: int(v * 0.32)))
            canvas.alpha_composite(sh, (0, 5))
        canvas.alpha_composite(rgba, (pad, pad))
        imgs.append(canvas)

    maxw = max(i.width for i in imgs)
    totalh = sum(i.height for i in imgs) + gap * (len(imgs) - 1)
    out = Image.new("RGBA", (maxw, totalh), (0, 0, 0, 0))
    y = 0
    for i in imgs:
        out.alpha_composite(i, ((maxw - i.width) // 2, y))
        y += i.height + gap
    return out


# ------------------------------------------------------------------ sprites
def make_burst_sprite(color, size=620):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = cy = size / 2
    rmax = size * 0.47
    hot = (255, 252, 240)
    d.ellipse([cx - 14, cy - 14, cx + 14, cy + 14], fill=hot + (255,))
    for _ in range(170):
        ang = random.uniform(0, math.pi * 2)
        rad = random.uniform(0.16, 1.0) * rmax
        t = rad / rmax
        px = cx + rad * math.cos(ang)
        py = cy + rad * math.sin(ang) * 0.94
        rr = max(1.4, 7.0 * (1 - t) + 1.6)
        a = int(255 * (1 - t * 0.30))
        # 拖尾
        if random.random() < 0.45:
            trail = random.uniform(0.05, 0.15) * rmax
            d.line([px, py, px + trail * math.cos(ang), py + trail * math.sin(ang) * 0.94],
                   fill=color + (int(a * 0.28),), width=max(1, int(rr * 0.8)))
        d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=color + (a,))
        if rr > 3.2:
            d.ellipse([px - rr * 0.45, py - rr * 0.45, px + rr * 0.45, py + rr * 0.45],
                      fill=hot + (int(a * 0.9),))
    img = img.filter(ImageFilter.GaussianBlur(0.9))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(img.filter(ImageFilter.GaussianBlur(13)))
    out.alpha_composite(img)
    return out


def make_flash_sprite(size=700):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size / 2
    for r, a in ((c * 0.22, 130), (c * 0.10, 200), (c * 0.04, 255)):
        d.ellipse([c - r, c - r, c + r, c + r], fill=(255, 248, 230, a))
    return img.filter(ImageFilter.GaussianBlur(26))


def make_star_sprite(color=(255, 236, 190), size=140):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size / 2
    pts = star_points(c, c, size * 0.30, size * 0.12, 5)
    d.polygon(pts, fill=color + (255,))
    small = star_points(c, c, size * 0.46, size * 0.05, 4, rot=0)
    d.polygon(small, fill=color + (110,))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    glow = img.filter(ImageFilter.GaussianBlur(12))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(glow)
    out.alpha_composite(img)
    return out


def make_bell_sprite(w=300, h=360):
    cw, chh = w + 160, h + 180
    img = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = cw / 2
    top = 84
    bot = top + h
    light = (255, 228, 168)
    # 挂环
    d.arc([cx - 34, top - 58, cx + 34, top + 14], 195, 345, fill=light, width=11)
    # 钟体轮廓
    n = 48
    left, right = [], []
    for i in range(n + 1):
        t = i / n
        y = top + h * (0.06 + 0.86 * t)
        hw = w * 0.5 * (0.52 + 0.48 * t ** 2.4)
        left.append((cx - hw, y))
        right.append((cx + hw, y))
    poly = left + right[::-1]
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    # 横向金色渐变, 制造体积感
    grad = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ga = np.zeros((chh, cw, 4), np.uint8)
    xs = np.linspace(0, 1, cw)
    stops_x = np.array([0.0, 0.18, 0.42, 0.62, 0.82, 1.0])
    stops_r = np.array([120, 172, 255, 240, 176, 108], float)
    stops_g = np.array([72, 116, 224, 208, 128, 62], float)
    stops_b = np.array([28, 62, 168, 148, 74, 24], float)
    r = np.interp(xs, stops_x, stops_r)
    g = np.interp(xs, stops_x, stops_g)
    b = np.interp(xs, stops_x, stops_b)
    ga[..., 0] = np.repeat(r[None, :], chh, 0).astype(np.uint8)
    ga[..., 1] = np.repeat(g[None, :], chh, 0).astype(np.uint8)
    ga[..., 2] = np.repeat(b[None, :], chh, 0).astype(np.uint8)
    ga[..., 3] = 255
    grad = Image.fromarray(ga, "RGBA")
    img.paste(grad, (0, 0), mask)
    # 顶盖
    d.ellipse([cx - w * 0.24, top - 8, cx + w * 0.24, top + h * 0.10], fill=(232, 186, 104, 255))
    d.ellipse([cx - w * 0.16, top + 2, cx + w * 0.02, top + h * 0.07], fill=(255, 244, 210, 200))
    # 底沿
    d.rounded_rectangle([cx - w * 0.52, bot - h * 0.075, cx + w * 0.52, bot],
                        radius=h * 0.04, fill=(255, 226, 160, 255))
    d.rounded_rectangle([cx - w * 0.52, bot - h * 0.075, cx + w * 0.52, bot - h * 0.035],
                        radius=h * 0.02, fill=(255, 248, 222, 235))
    # 钟舌
    d.ellipse([cx - w * 0.075, bot + h * 0.01, cx + w * 0.075, bot + h * 0.16], fill=(178, 122, 54, 255))
    d.ellipse([cx - w * 0.035, bot + h * 0.04, cx + w * 0.03, bot + h * 0.12], fill=(240, 196, 124, 255))
    # 装饰纹
    d.arc([cx - w * 0.30, top + h * 0.38, cx + w * 0.30, top + h * 0.60], 200, 340,
          fill=(255, 236, 190, 150), width=5)
    d.arc([cx - w * 0.38, top + h * 0.58, cx + w * 0.38, top + h * 0.82], 200, 340,
          fill=(198, 140, 62, 150), width=4)
    img = img.filter(ImageFilter.GaussianBlur(0.4))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(img.filter(ImageFilter.GaussianBlur(26)))
    out.alpha_composite(img.filter(ImageFilter.GaussianBlur(26)))
    out.alpha_composite(img)
    return out


def make_ring_sprite(size=560, color=(255, 208, 130)):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = 14
    d.ellipse([m, m, size - m, size - m], outline=color + (200,), width=7)
    img = img.filter(ImageFilter.GaussianBlur(1.4))
    glow = img.filter(ImageFilter.GaussianBlur(14))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(img)
    return out


def make_card_sprite(w, h, title, sub, accent=(178, 52, 44)):
    pad = 26
    img = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([pad + 6, pad + 14, pad + w + 8, pad + h + 16],
                                             radius=30, fill=(0, 0, 0, 130))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(16)))
    d.rounded_rectangle([pad, pad, pad + w, pad + h], radius=26, fill=CREAM + (255,))
    d.rounded_rectangle([pad + 11, pad + 11, pad + w - 11, pad + h - 11], radius=18,
                        outline=(212, 176, 120, 180), width=2)
    cx = pad + w / 2
    d.polygon(star_points(cx, pad + 52, 21, 8, 5), fill=accent + (240,))
    f1 = font(F_HAND, 78)
    tw = d.textlength(title, font=f1)
    d.text((cx - tw / 2, pad + 88), title, font=f1, fill=accent + (255,))
    d.line([pad + 64, pad + h - 92, pad + w - 64, pad + h - 92],
           fill=(216, 184, 132, 150), width=2)
    if sub:
        f2 = font(F_REG, 29)
        sw = d.textlength(sub, font=f2)
        d.text((cx - sw / 2, pad + h - 74), sub, font=f2, fill=(128, 102, 80, 255))
    return img


def make_pill(text, w=820, h=118, accent=(255, 214, 140)):
    img = Image.new("RGBA", (w + 60, h + 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([30, 30, 30 + w, 30 + h], radius=h // 2,
                        fill=(255, 236, 200, 38), outline=accent + (230,), width=3)
    f = font(F_BOLD, 46)
    tw = d.textlength(text, font=f)
    d.text((30 + (w - tw) / 2, 30 + h / 2 - 33), text, font=f, fill=(255, 246, 226, 245))
    return img


# ------------------------------------------------------------------ scene bases
def add_bokeh(img, n, box, colors, rmin, rmax, amax, blur=18):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = box
    for _ in range(n):
        r = random.uniform(rmin, rmax)
        x = random.uniform(x0, x1)
        y = random.uniform(y0, y1)
        c = random.choice(colors)
        a = int(random.uniform(amax * 0.35, amax))
        d.ellipse([x - r, y - r, x + r, y + r], fill=c + (a,))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur)))


def add_stars(img, n, ymax, bright=170):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x = random.uniform(0, BW)
        y = random.uniform(0, ymax)
        r = random.uniform(0.8, 2.6)
        a = int(random.uniform(50, bright))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 252, 240, a))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(0.7)))


def draw_gift(img, cx, base_y, w, box_color, ribbon_color, bow=True, h=None):
    h = h or w * 0.80
    d = ImageDraw.Draw(img, "RGBA")
    x0 = cx - w / 2
    x1 = cx + w / 2
    top = base_y - h
    depth = w * 0.13
    light = tuple(min(255, int(c * 1.12)) for c in box_color)
    dark = tuple(int(c * 0.70) for c in box_color)
    # 叠影
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse([x0 - 20, base_y - h * 0.05, x1 + depth + 30, base_y + h * 0.18],
                                   fill=(0, 0, 0, 110))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)))
    # 顶面
    d.polygon([(x0, top), (x0 + depth, top - depth * 0.8),
               (x1 + depth, top - depth * 0.8), (x1, top)], fill=light + (255,))
    # 正面（带纵向光影）
    d.rectangle([x0, top, x1, base_y], fill=box_color + (255,))
    grad = Image.new("RGBA", (max(1, int(w)), max(1, int(h))), (0, 0, 0, 0))
    gd = np.zeros((max(1, int(h)), max(1, int(w)), 4), np.uint8)
    ys = np.linspace(0, 1, max(1, int(h)))
    gd[..., 3] = np.repeat((46 * ys ** 1.6).astype(np.uint8)[:, None], max(1, int(w)), 1)
    grad = Image.fromarray(gd, "RGBA")
    img.alpha_composite(grad, (int(x0), int(top)))
    # 侧面
    d.polygon([(x1, top), (x1 + depth, top - depth * 0.8),
               (x1 + depth, base_y - depth * 0.8), (x1, base_y)], fill=dark + (255,))
    # 缎带
    bw = w * 0.115
    rib_light = tuple(min(255, int(c * 1.16)) for c in ribbon_color)
    rib_dark = tuple(int(c * 0.78) for c in ribbon_color)
    d.rectangle([cx - bw / 2, top, cx + bw / 2, base_y], fill=ribbon_color + (255,))
    d.rectangle([cx - bw / 2, top, cx - bw / 6, base_y], fill=rib_light + (255,))
    d.polygon([(cx - bw / 2, top), (cx - bw / 2 + depth, top - depth * 0.8),
               (cx + bw / 2 + depth, top - depth * 0.8), (cx + bw / 2, top)],
              fill=rib_light + (255,))
    d.rectangle([x0 + w * 0.04, top + h * 0.46, x1, top + h * 0.46 + bw],
                fill=ribbon_color + (255,))
    d.rectangle([x0 + w * 0.04, top + h * 0.46, x1, top + h * 0.46 + bw * 0.4],
                fill=rib_light + (255,))
    d.polygon([(x1, top + h * 0.46), (x1 + depth, top + h * 0.46 - depth * 0.8),
               (x1 + depth, top + h * 0.46 + bw - depth * 0.8),
               (x1, top + h * 0.46 + bw)], fill=rib_dark + (255,))
    if bow:
        bx, by = cx, top
        rx, ry = w * 0.19, h * 0.10
        d.ellipse([bx - rx, by - ry * 1.7, bx - w * 0.015, by + ry * 0.5],
                  fill=ribbon_color + (255,))
        d.ellipse([bx + w * 0.015, by - ry * 1.7, bx + rx, by + ry * 0.5],
                  fill=ribbon_color + (255,))
        d.ellipse([bx - rx * 0.62, by - ry * 1.35, bx - w * 0.01, by - ry * 0.25],
                  fill=rib_light + (255,))
        d.ellipse([bx - w * 0.055, by - ry * 0.75, bx + w * 0.055, by + ry * 0.35],
                  fill=rib_dark + (255,))
        d.rectangle([bx - w * 0.055, by + ry * 0.2, bx - w * 0.03, by + ry * 2.1],
                    fill=ribbon_color + (255,))
        d.rectangle([bx + w * 0.03, by + ry * 0.2, bx + w * 0.055, by + ry * 2.1],
                    fill=ribbon_color + (255,))


def draw_tree(img, cx, base_y, height, width):
    d = ImageDraw.Draw(img, "RGBA")
    # 树干
    d.rectangle([cx - width * 0.045, base_y - 10, cx + width * 0.045, base_y + height * 0.09],
                fill=(72, 46, 32, 255))
    levels = 5
    pts_r, pts_l = [], []
    for k in range(levels):
        t = k / (levels - 1)
        y = base_y - height * (0.06 + 0.185 * k)
        w = width * (0.5 - 0.36 * t)
        pts_r.append((cx + w, y))
        pts_l.append((cx - w, y))
        if k < levels - 1:
            pts_r.append((cx + w * 0.42, y - height * 0.09))
            pts_l.append((cx - w * 0.42, y - height * 0.09))
    pts_r.append((cx, base_y - height))
    pts_l.append((cx, base_y - height))
    poly = pts_r + pts_l[::-1]
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    grad = vgrad(img.size, [(0, (28, 96, 78)), (0.45, (14, 66, 54)), (1, (7, 38, 32))])
    img.paste(grad, (0, 0), mask)
    # 雪层 + 层次阴影
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ds = ImageDraw.Draw(shade)
    for k in range(levels):
        y = base_y - height * (0.06 + 0.185 * k)
        w = width * (0.5 - 0.36 * (k / (levels - 1)))
        ds.ellipse([cx - w * 0.9, y - height * 0.025, cx + w * 0.9, y + height * 0.02],
                   fill=(6, 26, 22, 110))
    img.alpha_composite(shade.filter(ImageFilter.GaussianBlur(10)))
    snow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dsn = ImageDraw.Draw(snow)
    for k in range(levels):
        y = base_y - height * (0.06 + 0.185 * k)
        w = width * (0.5 - 0.36 * (k / (levels - 1)))
        dsn.arc([cx - w * 0.96, y - height * 0.05, cx + w * 0.96, y + height * 0.03], 200, 340,
                fill=(226, 240, 255, 190), width=max(4, int(7 * height / (BH * 0.55))))
    snow = snow.filter(ImageFilter.GaussianBlur(1.2))
    snow.putalpha(ImageChops.multiply(snow.getchannel("A"), mask))
    img.alpha_composite(snow)
    # 彩灯
    lights = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(lights)
    coords = []
    for k in range(levels):
        y = base_y - height * (0.06 + 0.185 * k) - height * 0.02
        w = width * (0.5 - 0.36 * (k / (levels - 1))) * 0.92
        n = max(4, int((9 - k) * min(1.0, max(0.55, height / (BH * 0.55)) * 1.5)))
        for i in range(n):
            x = cx - w + (2 * w) * (i + 0.5) / n + random.uniform(-8, 8)
            yy = y + random.uniform(-6, 6)
            coords.append((x, yy))
    rr = max(3.4, 6 * min(1.0, height / (BH * 0.55) + 0.25))
    for (x, y) in coords:
        if random.random() < 0.25:
            c = (255, 120, 90)
        else:
            c = random.choice([(255, 206, 120), (255, 232, 170), (255, 186, 96)])
        dl.ellipse([x - rr, y - rr, x + rr, y + rr], fill=c + (255,))
    lights = lights.filter(ImageFilter.GaussianBlur(1.0))
    img.alpha_composite(lights.filter(ImageFilter.GaussianBlur(16)))
    img.alpha_composite(lights)
    # 装饰球
    fs = height / (BH * 0.55)
    balls = Image.new("RGBA", img.size, (0, 0, 0, 0))
    db = ImageDraw.Draw(balls)
    for _ in range(max(6, int(16 * fs))):
        y = base_y - random.uniform(height * 0.12, height * 0.82)
        frac = (base_y - y) / height
        half = width * (0.5 - 0.36 * frac) * 0.85
        x = cx + random.uniform(-half, half)
        r = random.uniform(10, 17) * max(0.55, fs)
        c = random.choice([(206, 52, 46), (232, 172, 74), (240, 236, 226), (156, 44, 40)])
        db.ellipse([x - r, y - r, x + r, y + r], fill=c + (255,))
        db.ellipse([x - r * 0.4, y - r * 0.55, x, y - r * 0.1], fill=(255, 255, 255, 150))
    balls.putalpha(ImageChops.multiply(balls.getchannel("A"), mask))
    img.alpha_composite(balls)
    # 树顶星
    sx, sy = cx, base_y - height - height * 0.03
    star = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ds2 = ImageDraw.Draw(star)
    ds2.polygon(star_points(sx, sy, width * 0.10, width * 0.042, 5), fill=(255, 232, 160, 255))
    star = star.filter(ImageFilter.GaussianBlur(0.8))
    img.alpha_composite(star.filter(ImageFilter.GaussianBlur(30)))
    img.alpha_composite(star.filter(ImageFilter.GaussianBlur(30)))
    img.alpha_composite(star)


def scene1_base():
    img = vgrad((BW, BH), [(0, (8, 15, 33)), (0.34, (13, 36, 60)),
                           (0.62, (11, 30, 48)), (1, (5, 13, 24))]).convert("RGBA")
    # 月亮
    moon = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    dm = ImageDraw.Draw(moon)
    dm.ellipse([BW * 0.74, BH * 0.05, BW * 0.90, BH * 0.05 + BW * 0.16],
               fill=(255, 246, 220, 235))
    moon = moon.filter(ImageFilter.GaussianBlur(2))
    halo = moon.filter(ImageFilter.GaussianBlur(70))
    halo.putalpha(halo.getchannel("A").point(lambda v: int(v * 0.55)))
    img.alpha_composite(halo)
    img.alpha_composite(moon)
    add_stars(img, 260, BH * 0.58, 190)
    add_bokeh(img, 26, (0, BH * 0.45, BW, BH * 0.95),
              [(255, 200, 120), (255, 226, 170), (255, 170, 110)], 20, 80, 26, 22)
    # 雪地
    snow = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    ds = ImageDraw.Draw(snow)
    ds.ellipse([-BW * 0.35, BH * 0.84, BW * 1.35, BH * 1.28], fill=(206, 222, 244, 255))
    ds.ellipse([-BW * 0.1, BH * 0.90, BW * 1.1, BH * 1.24], fill=(228, 238, 252, 255))
    snow = snow.filter(ImageFilter.GaussianBlur(6))
    img.alpha_composite(snow)
    back = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    ImageDraw.Draw(back).ellipse([BW * 0.14, BH * 0.42, BW * 0.86, BH * 0.94],
                                 fill=(255, 186, 116, 30))
    img.alpha_composite(back.filter(ImageFilter.GaussianBlur(90)))
    draw_tree(img, BW * 0.5, BH * 0.93, BH * 0.52, BW * 0.46)
    # 前景雪堆
    front = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    dfr = ImageDraw.Draw(front)
    dfr.ellipse([-BW * 0.3, BH * 0.955, BW * 1.3, BH * 1.24], fill=(226, 238, 252, 255))
    img.alpha_composite(front.filter(ImageFilter.GaussianBlur(10)))
    return img.convert("RGB")


def scene2_base():
    img = vgrad((BW, BH), [(0, (26, 16, 28)), (0.42, (46, 26, 32)),
                           (0.75, (30, 18, 24)), (1, (14, 9, 14))]).convert("RGBA")
    add_bokeh(img, 46, (0, 0, BW, BH * 0.85),
              [(255, 196, 120), (255, 160, 110), (255, 226, 180), (238, 120, 96)],
              16, 74, 30, 20)
    # 光斑星点
    add_stars(img, 120, BH * 0.6, 120)
    # 桌面
    table = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    dt = ImageDraw.Draw(table)
    dt.rectangle([0, BH * 0.80, BW, BH], fill=(40, 24, 24, 255))
    dt.ellipse([-BW * 0.2, BH * 0.76, BW * 1.2, BH * 0.90], fill=(58, 34, 32, 255))
    img.alpha_composite(table.filter(ImageFilter.GaussianBlur(8)))
    # 礼物
    draw_gift(img, BW * 0.24, BH * 0.895, BW * 0.23, (44, 96, 82), (222, 180, 96))
    draw_gift(img, BW * 0.77, BH * 0.905, BW * 0.21, (36, 62, 104), (226, 196, 130))
    draw_gift(img, BW * 0.5, BH * 0.925, BW * 0.38, (156, 34, 40), (238, 202, 128))
    # 地面反光
    refl = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    ImageDraw.Draw(refl).ellipse([BW * 0.12, BH * 0.94, BW * 0.88, BH * 1.02],
                                fill=(255, 186, 120, 46))
    img.alpha_composite(refl.filter(ImageFilter.GaussianBlur(26)))
    return img.convert("RGB")


def scene3_base():
    img = radial((BW, BH), (BW * 0.5, BH * 0.36), BW * 0.95,
                 (146, 26, 28), (34, 8, 12), 1.35).convert("RGBA")
    # 光芒
    rays = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    dr = ImageDraw.Draw(rays)
    cx, cy = BW * 0.5, BH * 0.36
    for i in range(44):
        a0 = i * (2 * math.pi / 44) + random.uniform(-0.02, 0.02)
        a1 = a0 + 0.035
        r = BW * 1.4
        dr.polygon([(cx, cy), (cx + r * math.cos(a0), cy + r * math.sin(a0)),
                    (cx + r * math.cos(a1), cy + r * math.sin(a1))],
                   fill=(255, 208, 130, random.randint(8, 22)))
    img.alpha_composite(rays.filter(ImageFilter.GaussianBlur(9)))
    add_bokeh(img, 30, (0, 0, BW, BH), [(255, 214, 150), (255, 176, 100)], 12, 60, 34, 16)
    # 金色飘屑
    dust = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dust)
    for _ in range(320):
        x, y = random.uniform(0, BW), random.uniform(0, BH)
        r = random.uniform(1.0, 3.4)
        dd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 226, 168, random.randint(40, 170)))
    img.alpha_composite(dust.filter(ImageFilter.GaussianBlur(0.8)))
    # 底部金带
    band = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    db = ImageDraw.Draw(band)
    for i, y in enumerate([0.90, 0.945, 0.985]):
        db.arc([-BW * 0.2, BH * (y - 0.06), BW * 1.2, BH * (y + 0.10)], 200, 340,
               fill=(255, 206, 132, 90 - i * 22), width=10 - i * 2)
    img.alpha_composite(band.filter(ImageFilter.GaussianBlur(3)))
    # 左右挂饰
    for side in (-1, 1):
        ox = BW * 0.5 + side * BW * 0.40
        oy = BH * 0.20
        d2 = ImageDraw.Draw(img, "RGBA")
        d2.line([ox, 0, ox, oy - BH * 0.05], fill=(255, 214, 150, 110), width=3)
        d2.ellipse([ox - 30, oy - BH * 0.05, ox + 30, oy + 46], fill=(196, 44, 44, 245))
        d2.ellipse([ox - 23, oy - BH * 0.045, ox - 6, oy + 6], fill=(255, 220, 200, 80))
        d2.rectangle([ox - 27, oy - BH * 0.068, ox + 27, oy - BH * 0.048], fill=(236, 190, 110, 255))
        for k in range(5):
            d2.line([ox - 24 + k * 12, oy + 46, ox - 24 + k * 12, oy + 84],
                    fill=(236, 190, 110, 190), width=3)
    return img.convert("RGB")


def scene4_base():
    img = vgrad((BW, BH), [(0, (8, 30, 28)), (0.35, (10, 44, 38)),
                           (0.72, (16, 46, 38)), (1, (6, 20, 18))]).convert("RGBA")
    add_bokeh(img, 34, (0, 0, BW, BH * 0.7),
              [(255, 206, 130), (255, 232, 180), (200, 240, 190)], 14, 62, 30, 18)
    # 顶部串灯
    bulbs = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    db = ImageDraw.Draw(bulbs)
    for row, (y, amp) in enumerate([(0.055, 0.022), (0.115, 0.03)]):
        prev = None
        for i in range(46):
            t = i / 45
            x = -20 + t * (BW + 40)
            yy = BH * y + math.sin(t * math.pi * 3.2 + row) * BH * amp
            if prev:
                db.line([prev, (x, yy)], fill=(120, 96, 60, 110), width=2)
            prev = (x, yy)
            if i % 2 == 0:
                c = random.choice([(255, 214, 140), (255, 176, 120), (255, 240, 200)])
                r = random.uniform(5, 8)
                db.ellipse([x - r, yy - r, x + r, yy + r], fill=c + (255,))
    img.alpha_composite(bulbs.filter(ImageFilter.GaussianBlur(18)))
    img.alpha_composite(bulbs)
    # 底部桌面暖光
    warm = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    ImageDraw.Draw(warm).ellipse([BW * 0.05, BH * 0.62, BW * 0.95, BH * 1.0],
                                 fill=(255, 190, 110, 26))
    img.alpha_composite(warm.filter(ImageFilter.GaussianBlur(40)))
    return img.convert("RGB")


def scene5_base():
    img = vgrad((BW, BH), [(0, (5, 8, 22)), (0.34, (14, 12, 38)),
                           (0.62, (34, 14, 44)), (1, (12, 8, 20))]).convert("RGBA")
    add_stars(img, 300, BH * 0.62, 200)
    # 城市剪影
    city = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    dc = ImageDraw.Draw(city)
    x = -30
    rnd = random.Random(7)
    while x < BW + 40:
        bw_ = rnd.uniform(50, 110)
        bh_ = rnd.uniform(BH * 0.08, BH * 0.24)
        top = BH * 0.86 - bh_
        dc.rectangle([x, top, x + bw_, BH], fill=(10, 10, 24, 255))
        for wy in np.arange(top + 16, BH * 0.86, 26):
            for wx in np.arange(x + 10, x + bw_ - 12, 18):
                if rnd.random() < 0.45:
                    dc.rectangle([wx, wy, wx + 6, wy + 8],
                                 fill=(255, 206, 130, rnd.randint(90, 210)))
        x += bw_ + rnd.uniform(6, 18)
    img.alpha_composite(city)
    glow = city.filter(ImageFilter.GaussianBlur(22))
    img.alpha_composite(glow)
    # 地平线雾气
    haze = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    ImageDraw.Draw(haze).rectangle([0, BH * 0.80, BW, BH * 0.9], fill=(120, 60, 90, 40))
    img.alpha_composite(haze.filter(ImageFilter.GaussianBlur(40)))
    return img.convert("RGB")


def scene6_base():
    img = vgrad((BW, BH), [(0, (12, 9, 20)), (0.42, (34, 14, 24)),
                           (0.75, (24, 12, 18)), (1, (8, 6, 10))]).convert("RGBA")
    add_bokeh(img, 28, (0, 0, BW, BH * 0.8),
              [(255, 190, 120), (255, 220, 170)], 12, 56, 22, 20)
    # 小树
    draw_tree(img, BW * 0.80, BH * 0.855, BH * 0.26, BW * 0.24)
    draw_gift(img, BW * 0.20, BH * 0.905, BW * 0.15, (150, 34, 40), (232, 196, 128))
    draw_gift(img, BW * 0.315, BH * 0.912, BW * 0.12, (40, 82, 72), (226, 190, 130))
    # 底部雪地
    snow = Image.new("RGBA", (BW, BH), (0, 0, 0, 0))
    ImageDraw.Draw(snow).ellipse([-BW * 0.3, BH * 0.93, BW * 1.3, BH * 1.3],
                                 fill=(210, 224, 244, 235))
    img.alpha_composite(snow.filter(ImageFilter.GaussianBlur(10)))
    return img.convert("RGB")


# ------------------------------------------------------------------ overlays
class Overlay:
    def __init__(self, img, cx, cy, t_in=0.0, t_out=None, rise=26, pop=False,
                 fade=0.55, alpha=1.0, rise_dir=(0, 1)):
        self.img = img
        self.cx, self.cy = cx, cy
        self.t_in = t_in
        self.t_out = t_out
        self.rise = rise
        self.pop = pop
        self.fade = fade
        self.alpha = alpha
        self.rise_dir = rise_dir
        self.cache = {}

    def sample(self, tl):
        if tl < self.t_in:
            return None
        p = (tl - self.t_in) / self.fade
        a = smoothstep(p) * self.alpha
        if self.t_out is not None:
            a *= smoothstep((self.t_out - tl) / self.fade)
        if a <= 0.005:
            return None
        dy = self.rise * (1 - ease_out(min(1.0, p)))
        s = 1.0
        if self.pop:
            s = 0.88 + 0.12 * ease_back(min(1.0, (tl - self.t_in) / max(self.fade, 0.5)))
        return a, dy, s

    def get(self, a, s):
        ka = int(round(a * 24))
        ks = int(round(s * 60))
        key = (ka, ks)
        if key not in self.cache:
            im = self.img
            if ks != 60:
                nw, nh = max(1, int(im.width * s)), max(1, int(im.height * s))
                im = im.resize((nw, nh), Image.LANCZOS)
            if ka != 24:
                al = a
                im = im.copy()
                im.putalpha(im.getchannel("A").point(lambda v: int(v * al)))
            self.cache[key] = im
        return self.cache[key]

    def paste(self, frame, tl):
        r = self.sample(tl)
        if not r:
            return
        a, dy, s = r
        im = self.get(a, s)
        x = int(self.cx - im.width / 2)
        y = int(self.cy + dy - im.height / 2)
        frame.paste(im, (x, y), im)


# ------------------------------------------------------------------ snow
class Snow:
    def __init__(self, n=150):
        self.flakes = []
        self.sprites = {}
        for i in range(n):
            depth = random.random()
            r = 1.6 + depth * 4.6
            self.flakes.append(dict(x=random.uniform(-40, SW + 40), y=random.uniform(0, SH),
                                    r=r, sp=24 + depth * 95, amp=5 + depth * 22,
                                    ph=random.uniform(0, 6.28), sw=random.uniform(0.3, 0.9),
                                    a=0.14 + depth * 0.42))
            self.sprites[round(r, 1)] = None

    def sprite(self, r, a):
        key = (round(r), int(a * 8))
        if key not in self.sprites or not isinstance(self.sprites.get(key), Image.Image):
            rr = max(1, int(r * 2))
            img = Image.new("RGBA", (rr * 4, rr * 4), (0, 0, 0, 0))
            ImageDraw.Draw(img).ellipse([rr, rr, rr * 3, rr * 3], fill=(255, 255, 255, 255))
            img = img.filter(ImageFilter.GaussianBlur(max(0.5, rr * 0.35)))
            img.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
            self.sprites[key] = img
        return self.sprites[key]

    def draw(self, frame, t):
        for f in self.flakes:
            y = (f["y"] + f["sp"] * t) % (SH + 120) - 60
            x = f["x"] + math.sin(f["ph"] + t * f["sw"]) * f["amp"]
            spr = self.sprite(f["r"], f["a"])
            hs = spr.width // 2
            frame.paste(spr, (int(x) - hs, int(y) - hs), spr)


def make_photo_frame(path, width, tilt=0.0):
    """照片做成拍立得相框: 4:5 居中裁切 + 白边 + 投影 + 轻微旋转"""
    im = Image.open(path).convert("RGB")
    pw, ph = int(width), int(width * 1.25)
    tr = pw / float(ph)
    sw, sh = im.size
    if sw / float(sh) > tr:
        nw = int(sh * tr)
        im = im.crop(((sw - nw) // 2, 0, (sw + nw) // 2, sh))
    else:
        nh = int(sw / tr)
        im = im.crop((0, (sh - nh) // 2, sw, (sh + nh) // 2))
    im = im.resize((pw, ph), Image.LANCZOS)
    pad = max(10, int(width * 0.05))
    cw, ch = pw + pad * 2, ph + pad * 2 + int(pad * 0.9)
    m = 24
    card = Image.new("RGBA", (cw + m * 2, ch + m * 2 + 10), (0, 0, 0, 0))
    shd = Image.new("RGBA", card.size, (0, 0, 0, 0))
    ImageDraw.Draw(shd).rounded_rectangle([m + 2, m + 10, m + cw + 3, m + ch + 12],
                                          radius=12, fill=(0, 0, 0, 145))
    card.alpha_composite(shd.filter(ImageFilter.GaussianBlur(11)))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([m, m, m + cw, m + ch], radius=9, fill=(253, 251, 246, 255))
    d.rounded_rectangle([m + 5, m + 5, m + cw - 5, m + ch - 5], radius=6,
                        outline=(226, 210, 184, 255), width=1)
    card.paste(im, (m + pad, m + pad))
    if abs(tilt) > 0.01:
        card = card.rotate(tilt, resample=Image.BICUBIC, expand=True)
    return card


# ------------------------------------------------------------------ build
def build():
    with open(os.path.join(W, "timeline.json"), encoding="utf-8") as f:
        cues = json.load(f)
    scenes = cues["scenes"]
    total = cues["total"]

    bases = [scene1_base(), scene2_base(), scene3_base(),
             scene4_base(), scene5_base(), scene6_base()]

    snows = [Snow(95), Snow(70), Snow(45), Snow(38), Snow(60), Snow(70)]
    burst_gold = make_burst_sprite((255, 202, 118))
    burst_red = make_burst_sprite((255, 118, 96))
    burst_white = make_burst_sprite((255, 242, 214))
    burst_mint = make_burst_sprite((140, 238, 190))
    flash = make_flash_sprite()
    bell = make_bell_sprite(260, 320)
    ring = make_ring_sprite(620)

    # ---- 用户照片(不同场景不同位置), 图5 放在结尾
    PROJ = os.path.dirname(W)
    photo_specs = [
        ("1.jpg", 0.255, -7.0, 0, 2.2, 0.175, 0.735),
        ("2.jpg", 0.245, 6.0, 1, 1.6, 0.805, 0.625),
        ("3.jpg", 0.235, -6.0, 2, 2.6, 0.175, 0.795),
        ("4.jpg", 0.245, 7.0, 4, 1.8, 0.805, 0.790),
        ("5.jpg", 0.330, -2.5, 5, 1.2, 0.500, 0.822),
    ]
    photos = []
    for name, wf, tilt, si, t0, fx, fy in photo_specs:
        spr = make_photo_frame(os.path.join(PROJ, name), int(SW * wf), tilt)
        photos.append((si, t0, spr, SW * fx, SH * fy))

    # ---- scene overlays
    ov = [[] for _ in range(6)]
    s = scenes

    # S1 圣诞快乐
    t1 = make_text_sprite([
        dict(text="圣诞快乐", size=164, top=(255, 250, 232), bottom=(246, 198, 108), glow_r=34),
        dict(text="MERRY CHRISTMAS", size=44, font=F_REG, letterspace=9,
             top=(255, 238, 210), bottom=(255, 214, 160), glow_r=16, glow_gain=0.5),
        dict(text="雪落下来，愿望正在路上", size=42, font=F_REG,
             top=(236, 232, 226), bottom=(206, 214, 228), glow_r=12, glow_gain=0.35),
    ], gap=12)
    ov[0].append(Overlay(t1, SW / 2, SH * 0.185, 0.7, rise=40, fade=1.0))

    # S2 接力
    t2 = make_text_sprite([
        dict(text="这份祝福", size=112, top=(255, 246, 226), bottom=(243, 198, 126), glow_r=28),
        dict(text="请接力给下一个人", size=108, top=(255, 228, 168), bottom=(232, 158, 78), glow_r=30),
    ], gap=18)
    ov[1].append(Overlay(t2, SW / 2, SH * 0.245, 0.55, rise=36, fade=0.9))
    gift_t = cues["gift_burst"]
    ov[1].append(Overlay(
        make_text_sprite([dict(text="接力成功，好运 +1", size=58, top=(255, 240, 200),
                               bottom=(255, 200, 120), glow_r=18, glow_gain=0.5)],
                         shadow=False),
        SW / 2, SH * 0.40, gift_t - s[1]["start"], rise=24))

    # S3 新年
    t3 = make_text_sprite([
        dict(text="2027", size=250, top=(255, 250, 230), bottom=(226, 152, 62), glow_r=40),
        dict(text="新年好运 +1", size=104, top=(255, 244, 214), bottom=(255, 198, 116), glow_r=30),
        dict(text="财源滚滚 · 万事顺遂", size=54, font=F_REG,
             top=(255, 236, 200), bottom=(240, 200, 150), glow_r=16, glow_gain=0.45),
    ], gap=10)
    ov[2].append(Overlay(t3, SW / 2, SH * 0.235, 0.65, rise=34, fade=0.9))
    bell_t = cues["bell"] - s[2]["start"]
    bell_angles = {}
    for ang in range(-6, 7):
        bell_angles[ang] = bell.resize((int(bell.width * 1.25), int(bell.height * 1.25)),
                                       Image.LANCZOS).rotate(ang, resample=Image.BICUBIC,
                                                             expand=False)

    # S4 卡片
    t4 = make_text_sprite([
        dict(text="把祝福，送给你最想祝福的人", size=58, top=(255, 248, 226),
             bottom=(244, 214, 156), glow_r=22),
    ], shadow=True)
    ov[3].append(Overlay(t4, SW / 2, SH * 0.175, 0.6, rise=30))
    card_defs = [("家人平安", "岁岁安康", (168, 46, 40)), ("朋友顺遂", "事事如意", (36, 96, 78)),
                 ("日子滚烫", "热气腾腾", (176, 96, 32)), ("万事胜意", "心想事成", (96, 52, 110))]
    pos = [(0.27, 0.375), (0.73, 0.375), (0.27, 0.585), (0.73, 0.585)]
    for k, ((tt, ss, ac), (px, py)) in enumerate(zip(card_defs, pos)):
        card = make_card_sprite(400, 300, tt, ss, ac)
        ct = cues["cards"][k] - s[3]["start"]
        ov[3].append(Overlay(card, SW * px, SH * py, ct, rise=46, fade=0.45, pop=True))
    t4b = make_text_sprite([
        dict(text="截图保存，转发给 TA", size=44, font=F_REG, top=(255, 236, 206),
             bottom=(240, 210, 170), glow_r=14, glow_gain=0.4),
    ], shadow=False)
    ov[3].append(Overlay(t4b, SW / 2, SH * 0.715, cues["cards"][3] - s[3]["start"] + 0.6, rise=20))

    # S5 烟花
    t5 = make_text_sprite([
        dict(text="2027", size=260, top=(255, 252, 236), bottom=(224, 148, 58), glow_r=44),
        dict(text="好事连连", size=118, top=(255, 242, 212), bottom=(255, 192, 108), glow_r=30),
        dict(text="喜乐常在 · 笑口常开", size=52, font=F_REG, top=(255, 232, 196),
             bottom=(238, 200, 150), glow_r=16, glow_gain=0.4),
    ], gap=12)
    ov[5 - 1].append(Overlay(t5, SW / 2, SH * 0.245, 0.55, rise=32, fade=0.9))

    # S6 结尾
    t6 = make_text_sprite([
        dict(text="接力祝福", size=132, top=(255, 248, 228), bottom=(244, 200, 128), glow_r=32),
        dict(text="好运 +1", size=146, top=(255, 232, 176), bottom=(230, 156, 68), glow_r=34),
    ], gap=6)
    ov[5].append(Overlay(t6, SW / 2, SH * 0.245, 0.55, rise=36, fade=0.9))
    cta_t = cues["cta"] - s[5]["start"]
    ov[5].append(Overlay(make_pill("评论区 @TA  ·  转发到家族群", 800, 118),
                         SW / 2, SH * 0.445, cta_t, rise=26, pop=True))
    t6b = make_text_sprite([
        dict(text="祝福接得住，福气翻倍", size=48, font=F_REG, top=(255, 236, 206),
             bottom=(238, 206, 168), glow_r=12, glow_gain=0.35),
    ], shadow=False)
    ov[5].append(Overlay(t6b, SW / 2, SH * 0.545, cta_t + 0.5, rise=18))
    t6c = make_text_sprite([
        dict(text="圣诞快乐 · 新年快乐 · 2027", size=38, font=F_REG, letterspace=3,
             top=(226, 220, 214), bottom=(196, 198, 208), glow_r=10, glow_gain=0.3),
    ], shadow=False)
    ov[5].append(Overlay(t6c, SW / 2, SH * 0.635, cta_t + 1.0, rise=14))

    # 烟花事件: (scene, 相对时间, x, y, 精灵, 归一化尺寸)
    rng = random.Random(11)
    fw = []
    pal2 = [burst_gold, burst_red, burst_white, burst_gold, burst_red, burst_white]
    s2_bursts = list(cues["fireworks_1"]) + [s[1]["start"] + 5.6, s[1]["start"] + 7.4]
    for i, ft in enumerate(s2_bursts):
        fw.append((1, ft - s[1]["start"], rng.uniform(0.16, 0.84), rng.uniform(0.10, 0.24),
                   pal2[i % len(pal2)], rng.uniform(0.55, 0.82)))
    pal5 = [burst_gold, burst_red, burst_mint, burst_white, burst_gold, burst_red]
    for i, ft in enumerate(cues["fireworks_2"]):
        fw.append((4, ft - s[4]["start"], [0.24, 0.76, 0.30, 0.64][i % 4],
                   [0.10, 0.06, 0.52, 0.08][i % 4], pal5[i % len(pal5)],
                   [0.88, 0.74, 0.95, 0.68][i % 4]))
    tt = 0.35
    k = 0
    while tt < 8.8:
        band = (0.04, 0.12) if k % 2 == 0 else (0.54, 0.63)
        fw.append((4, tt, rng.uniform(0.14, 0.86), rng.uniform(*band),
                   pal5[k % len(pal5)], rng.uniform(0.5, 0.82)))
        tt += rng.uniform(1.0, 1.45)
        k += 1

    def draw_bursts(frame, tl, scene_i):
        for (si, t0, fx, fy, spr, sc) in fw:
            if si != scene_i:
                continue
            pp = (tl - t0) / 2.6
            if not (0 <= pp <= 1):
                continue
            ssc = sc * (0.22 + 1.0 * ease_out(min(1.0, pp * 1.7)))
            a = 255 if pp < 0.12 else int(255 * max(0.0, 1 - (pp - 0.12) / 0.88) ** 1.1)
            im = spr.resize((int(spr.width * ssc), int(spr.height * ssc)), Image.BILINEAR)
            im.putalpha(im.getchannel("A").point(lambda v: int(v * a / 255)))
            pos = (int(SW * fx - im.width / 2), int(SH * fy - im.height / 2))
            frame.paste(im, pos, im)
            frame.paste(im, pos, im)
            if pp < 0.30:
                fa = int(220 * (1 - pp / 0.30))
                fs = max(60, int(flash.width * sc * 0.75))
                fi = flash.resize((fs, fs), Image.BILINEAR)
                fi.putalpha(fi.getchannel("A").point(lambda v: int(v * fa / 255)))
                frame.paste(fi, (int(SW * fx - fi.width / 2), int(SH * fy - fi.height / 2)), fi)

    def render_scene(i, tl, frame):
        base = bases[i]
        dur = s[i]["end"] - s[i]["start"]
        p = min(1.0, max(0.0, tl / max(dur, 0.01)))
        if i == 5:
            z = 1.055 - 0.05 * p
        else:
            z = 1.0 + 0.055 * p
        cw, ch = SW / z, SH / z
        drift = math.sin(tl * 0.25) * 12
        left = (BW - cw) / 2 + drift
        top = (BH - ch) * 0.42
        crop = base.crop((int(left), int(top), int(left + cw), int(top + ch)))
        crop = crop.resize((SW, SH), Image.LANCZOS)
        frame.paste(crop, (0, 0))

        # 场景内特效
        if i in (1, 4):
            draw_bursts(frame, tl, i)
        if i == 2:
            # 钟声扩散圈
            for k in range(3):
                rt = bell_t + k * 1.55
                pp = (tl - rt) / 1.6
                if 0 <= pp <= 1:
                    sc_ = 0.22 + 1.0 * ease_out(pp)
                    a_ = int(150 * (1 - pp) ** 1.6)
                    im = ring.resize((int(ring.width * sc_), int(ring.height * sc_)),
                                     Image.BILINEAR)
                    im.putalpha(im.getchannel("A").point(lambda v: int(v * a_ / 255)))
                    frame.paste(im, (int(SW * 0.5 - im.width / 2),
                                     int(SH * 0.635 - im.height / 2)), im)
            # 摇摆的金铃
            if tl > 0.35:
                fade_a = smoothstep((tl - 0.35) / 0.8)
                ang = int(round(5 * math.sin((tl - 0.35) * 2.4)))
                b = bell_angles[max(-6, min(6, ang))]
                if fade_a < 0.999:
                    b = b.copy()
                    b.putalpha(b.getchannel("A").point(lambda v: int(v * fade_a)))
                frame.paste(b, (int(SW * 0.5 - b.width / 2),
                                int(SH * 0.635 - b.height / 2)), b)
        snows[i].draw(frame, tl + i * 3.1)
        for o in ov[i]:
            o.paste(frame, tl)
        for (si, t0, spr, px, py) in photos:
            if si != i:
                continue
            pp = (tl - t0) / 0.8
            if pp <= 0:
                continue
            pp = min(1.0, pp)
            e = ease_back(pp)
            a = smoothstep(min(1.0, pp * 1.7))
            sc = 0.90 + 0.10 * e
            im = spr.resize((max(1, int(spr.width * sc)), max(1, int(spr.height * sc))),
                            Image.BICUBIC) if sc < 0.999 else spr
            if a < 0.995:
                im = im.copy()
                im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
            dy = (1 - e) * 52 + math.sin(tl * 1.1 + px * 0.01) * 2.5
            frame.paste(im, (int(px - im.width / 2), int(py - im.height / 2 + dy)), im)

    def active_scene(t):
        idx = 0
        for i, sc in enumerate(scenes):
            if t >= sc["start"]:
                idx = i
        return idx

    def render_frame(t):
        i = active_scene(t)
        frame = Image.new("RGB", (SW, SH), (0, 0, 0))
        render_scene(i, t - scenes[i]["start"], frame)
        if i > 0 and t < scenes[i]["start"] + XF:
            k = smoothstep((t - scenes[i]["start"]) / XF)
            pf = Image.new("RGB", (SW, SH), (0, 0, 0))
            render_scene(i - 1, t - scenes[i - 1]["start"], pf)
            frame = Image.blend(pf, frame, k)
            flare = 0.14 * math.sin(math.pi * k) ** 1.5
            if flare > 0.005:
                frame = Image.blend(frame, Image.new("RGB", (SW, SH), (255, 236, 206)), flare)
        if t < 0.6:
            frame = Image.blend(Image.new("RGB", (SW, SH), (0, 0, 0)), frame,
                                smoothstep(t / 0.6))
        if t > total - 1.5:
            frame = Image.blend(Image.new("RGB", (SW, SH), (0, 0, 0)), frame,
                                smoothstep((total - t) / 1.5))
        return frame

    # ---- 预览模式
    prev = os.environ.get("PREVIEW")
    if prev:
        for t in [float(x) for x in prev.split(",")]:
            img = render_frame(t)
            p = os.path.join(W, f"prev_{t:05.1f}.png")
            img.save(p)
            print("saved", p)
        return

    # ---- ffmpeg
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(W, "out.mp4")
    master = os.path.join(W, "master.wav")
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SW}x{SH}",
           "-r", str(FPS), "-i", "-", "-i", master,
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-c:a", "aac", "-b:a", "192k",
           "-shortest", "-movflags", "+faststart", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)

    nframes = int(total * FPS)
    for f in range(nframes):
        t = f / FPS
        proc.stdin.write(render_frame(t).tobytes())
        if f % 150 == 0:
            print(f"frame {f}/{nframes}  t={t:.1f}s", flush=True)

    proc.stdin.close()
    proc.wait()
    print("done", out)


if __name__ == "__main__":
    build()
