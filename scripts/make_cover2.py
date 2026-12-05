# -*- coding: utf-8 -*-
"""视频号竖版封面: 实景圣诞树照片 + 金色标题"""
import os

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import render_video as rv

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = Image.open(os.path.join(PROJ, "1.jpg")).convert("RGB")


def cover(w, h, crop_y=0.42, out_name="封面_视频号_1080x1440.png", lay=None):
    lay = lay or (0.19, 0.335, 0.382)
    tr = w / float(h)
    sw, sh = src.size
    if sw / float(sh) > tr:
        nw = int(sh * tr)
        im = src.crop(((sw - nw) // 2, 0, (sw + nw) // 2, sh))
    else:
        nh = int(sw / tr)
        top = int((sh - nh) * crop_y)
        im = src.crop((0, top, sw, top + nh))
    im = im.resize((w, h), Image.LANCZOS).convert("RGBA")

    # 压暗 + 顶部加重
    yd = np.linspace(0, 1, h)
    dark = np.clip((0.72 - yd) / 0.72, 0, 1) ** 1.25 * 225 + 60
    dark = np.clip(dark, 60, 240)
    mask = np.repeat(dark[:, None], w, 1).astype(np.uint8)
    black = Image.new("RGBA", (w, h), (6, 8, 16, 255))
    black.putalpha(Image.fromarray(mask, "L"))
    im.alpha_composite(black)

    # 暖色氛围光
    warm = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(warm).ellipse([-w * 0.3, h * 0.55, w * 1.3, h * 1.1],
                                 fill=(255, 168, 84, 52))
    im.alpha_composite(warm.filter(ImageFilter.GaussianBlur(90)))

    # 暗角
    vig = Image.new("L", (w, h), 0)
    ImageDraw.Draw(vig).ellipse([-w * 0.25, -h * 0.15, w * 1.25, h * 1.15], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(w * 0.09))
    black2 = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    black2.putalpha(vig.point(lambda v: int((255 - v) * 0.55)))
    im.alpha_composite(black2)

    def put(spr, cy):
        im.alpha_composite(spr, (int(w / 2 - spr.width / 2), int(h * cy - spr.height / 2)))

    t = rv.make_text_sprite([
        dict(text="接力祝福", size=106, top=(255, 250, 232), bottom=(246, 198, 108), glow_r=30),
        dict(text="好运 +1", size=136, top=(255, 238, 188), bottom=(228, 152, 62), glow_r=36),
    ], gap=8)
    put(t, lay[0])
    put(rv.make_text_sprite([
        dict(text="圣诞快乐 · 新年快乐 · 2027", size=32, font=rv.F_REG, letterspace=2,
             top=(255, 244, 222), bottom=(226, 212, 194), glow_r=12, glow_gain=0.4),
    ], shadow=False), lay[1])
    put(rv.make_pill("评论区 @TA  ·  转发到家族群", int(w * 0.66), 88), lay[2])

    rv.Snow(int(40 * w / 1080.0)).draw(im.convert("RGB"), 0.0)
    out = os.path.join(PROJ, out_name)
    im.convert("RGB").save(out)
    im.convert("RGB").save(out.replace(".png", ".jpg"), quality=94)
    print("saved", out)


cover(1080, 1440, 0.40, "封面_视频号_1080x1440.png", (0.186, 0.374, 0.421))
cover(1080, 1920, 0.30, "封面_视频号_1080x1920.png", (0.178, 0.328, 0.372))
