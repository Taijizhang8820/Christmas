# -*- coding: utf-8 -*-
"""照片主导版: 5 张实拍照片 + MD 方案A 文案, 复用已混音音频"""
import json
import math
import os
import random
import subprocess
import sys

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

import render_video as rv

SW, SH, FPS = rv.SW, rv.SH, rv.FPS
W = rv.W
PROJ = os.path.dirname(W)
XF = 0.45

with open(os.path.join(W, "timeline.json"), encoding="utf-8") as f:
    cues = json.load(f)
scenes = cues["scenes"]
TOTAL = cues["total"]


def load_bg(name, grab=0.34):
    im = Image.open(os.path.join(PROJ, name)).convert("RGB")
    tw, th = 1300, 2311
    tr = tw / float(th)
    sw, sh = im.size
    if sw / float(sh) > tr:
        nw = int(sh * tr)
        im = im.crop(((sw - nw) // 2, 0, (sw + nw) // 2, sh))
    else:
        nh = int(sw / tr)
        top = int((sh - nh) * grab)
        im = im.crop((0, top, sw, top + nh))
    return im.resize((tw, th), Image.LANCZOS)


def radial_glow(color, cx, cy, rx, ry, peak=150):
    import numpy as np
    ys = np.linspace(0, 1, SH)[:, None]
    xs = np.linspace(0, 1, SW)[None, :]
    d = np.sqrt(((xs - cx) / rx) ** 2 + ((ys - cy) / ry) ** 2)
    a = np.clip(1 - d, 0, 1) ** 1.7 * peak
    img = Image.new("RGBA", (SW, SH), color + (255,))
    img.putalpha(Image.fromarray(a.astype("uint8"), "L").filter(ImageFilter.GaussianBlur(40)))
    return img


def vignette(strength=0.62):
    m = Image.new("L", (SW, SH), 0)
    ImageDraw.Draw(m).ellipse([-SW * 0.22, -SH * 0.12, SW * 1.22, SH * 1.12], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(SW * 0.10))
    black = Image.new("RGBA", (SW, SH), (0, 0, 0, 255))
    black.putalpha(m.point(lambda v: int((255 - v) * strength)))
    return black


def bokeh_layer(seed=7, n=16):
    random.seed(seed)
    layer = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x, y = random.uniform(0, SW), random.uniform(0, SH * 0.9)
        r = random.uniform(18, 70)
        c = random.choice([(255, 200, 130), (255, 170, 110), (255, 230, 180)])
        d.ellipse([x - r, y - r, x + r, y + r], fill=c + (random.randint(14, 34),))
    return layer.filter(ImageFilter.GaussianBlur(20))


bgs = [load_bg("1.jpg", 0.36), load_bg("2.jpg", 0.30),
       load_bg("3.jpg", 0.42), load_bg("4.jpg", 0.30),
       load_bg("1.jpg", 0.36), load_bg("5.jpg", 0.30)]

SCENE_PHOTO = [0, 1, 2, 3, 0, 4]
TINTS = [(9, 16, 40, 0.50), (28, 14, 26, 0.52), (58, 10, 12, 0.34),
         (7, 26, 24, 0.50), (8, 10, 36, 0.50), (10, 10, 26, 0.46)]
bgs = [ImageEnhance.Color(ImageEnhance.Brightness(b).enhance(0.56)).enhance(0.60)
       for b in bgs]
bgs = [Image.blend(bgs[i], Image.new("RGB", bgs[i].size, TINTS[i][:3]), TINTS[i][3])
       for i in range(6)]
GLOWS = [((255, 172, 96), 0.50, 1.00, 0.95, 0.50, 0.50),
         ((255, 150, 90), 0.52, 0.98, 0.92, 0.48, 0.46),
         ((255, 170, 96), 0.50, 0.30, 0.90, 0.50, 0.55),
         ((255, 190, 120), 0.50, 1.02, 0.92, 0.50, 0.48),
         ((255, 166, 92), 0.50, 1.04, 0.95, 0.48, 0.48),
         ((255, 176, 104), 0.50, 1.02, 0.92, 0.48, 0.50)]
tint_imgs = [Image.new("RGB", (SW, SH), t[:3]) for t in TINTS]
vign = vignette(0.66)
glow_imgs = [radial_glow(c, cx, cy, rx, ry, int(255 * peak))
             for (c, cx, cy, rx, ry, peak) in GLOWS]
bokehs = [bokeh_layer(7 + i, 14) for i in range(6)]
snows = [rv.Snow(95), rv.Snow(70), rv.Snow(50), rv.Snow(55), rv.Snow(65), rv.Snow(75)]

# ---------------- 文字
ov = [[] for _ in range(6)]
s = scenes

t1 = rv.make_text_sprite([
    dict(text="圣诞快乐", size=164, top=(255, 250, 232), bottom=(246, 198, 108), glow_r=34),
    dict(text="MERRY CHRISTMAS", size=44, font=rv.F_REG, letterspace=9,
         top=(255, 238, 210), bottom=(255, 214, 160), glow_r=16, glow_gain=0.5),
    dict(text="雪落下来，愿望正在路上", size=42, font=rv.F_REG,
         top=(236, 232, 226), bottom=(206, 214, 228), glow_r=12, glow_gain=0.35),
], gap=12)
ov[0].append(rv.Overlay(t1, SW / 2, SH * 0.215, 0.7, rise=40, fade=1.0))

t2 = rv.make_text_sprite([
    dict(text="这份祝福", size=112, top=(255, 246, 226), bottom=(243, 198, 126), glow_r=28),
    dict(text="请接力给下一个人", size=108, top=(255, 228, 168), bottom=(232, 158, 78), glow_r=30),
], gap=18)
ov[1].append(rv.Overlay(t2, SW / 2, SH * 0.255, 0.55, rise=36, fade=0.9))
ov[1].append(rv.Overlay(
    rv.make_text_sprite([dict(text="接力成功，好运 +1", size=58, top=(255, 240, 200),
                              bottom=(255, 200, 120), glow_r=18, glow_gain=0.5)],
                        shadow=False),
    SW / 2, SH * 0.405, cues["gift_burst"] - s[1]["start"], rise=24))

t3 = rv.make_text_sprite([
    dict(text="2027", size=250, top=(255, 250, 230), bottom=(226, 152, 62), glow_r=40),
    dict(text="新年好运 +1", size=104, top=(255, 244, 214), bottom=(255, 198, 116), glow_r=30),
    dict(text="时间翻页，福气翻倍", size=54, font=rv.F_REG,
         top=(255, 236, 200), bottom=(240, 200, 150), glow_r=16, glow_gain=0.45),
], gap=10)
ov[2].append(rv.Overlay(t3, SW / 2, SH * 0.235, 0.65, rise=34, fade=0.9))

t4 = rv.make_text_sprite([
    dict(text="把祝福，送给你最想祝福的人", size=58, top=(255, 248, 226),
         bottom=(244, 214, 156), glow_r=22),
])
ov[3].append(rv.Overlay(t4, SW / 2, SH * 0.165, 0.6, rise=30))
card_defs = [("家人平安", "岁岁安康", (168, 46, 40)), ("朋友顺遂", "事事如意", (36, 96, 78)),
             ("日子滚烫", "热气腾腾", (176, 96, 32)), ("万事胜意", "心想事成", (96, 52, 110))]
pos = [(0.27, 0.375), (0.73, 0.375), (0.27, 0.585), (0.73, 0.585)]
for k, ((tt, ss, ac), (px, py)) in enumerate(zip(card_defs, pos)):
    ov[3].append(rv.Overlay(rv.make_card_sprite(400, 300, tt, ss, ac), SW * px, SH * py,
                            cues["cards"][k] - s[3]["start"], rise=46, fade=0.45, pop=True))
ov[3].append(rv.Overlay(rv.make_text_sprite([
    dict(text="截图保存，转发给 TA", size=44, font=rv.F_REG, top=(255, 236, 206),
         bottom=(240, 210, 170), glow_r=14, glow_gain=0.4)], shadow=False),
    SW / 2, SH * 0.715, cues["cards"][3] - s[3]["start"] + 0.6, rise=20))

t5 = rv.make_text_sprite([
    dict(text="2027", size=260, top=(255, 252, 236), bottom=(224, 148, 58), glow_r=44),
    dict(text="好事连连", size=118, top=(255, 242, 212), bottom=(255, 192, 108), glow_r=30),
    dict(text="喜乐常在 · 笑口常开", size=52, font=rv.F_REG, top=(255, 232, 196),
         bottom=(238, 200, 150), glow_r=16, glow_gain=0.4),
], gap=12)
ov[4].append(rv.Overlay(t5, SW / 2, SH * 0.245, 0.55, rise=32, fade=0.9))

t6 = rv.make_text_sprite([
    dict(text="接力祝福", size=132, top=(255, 248, 228), bottom=(244, 200, 128), glow_r=32),
    dict(text="好运 +1", size=146, top=(255, 232, 176), bottom=(230, 156, 68), glow_r=34),
], gap=6)
ov[5].append(rv.Overlay(t6, SW / 2, SH * 0.245, 0.55, rise=36, fade=0.9))
cta_t = cues["cta"] - s[5]["start"]
ov[5].append(rv.Overlay(rv.make_pill("评论区 @TA  ·  转发到家族群", 800, 118),
                        SW / 2, SH * 0.445, cta_t, rise=26, pop=True))
ov[5].append(rv.Overlay(rv.make_text_sprite([
    dict(text="祝福接得住，福气翻倍", size=48, font=rv.F_REG, top=(255, 236, 206),
         bottom=(238, 206, 168), glow_r=12, glow_gain=0.35)], shadow=False),
    SW / 2, SH * 0.550, cta_t + 0.5, rise=18))
ov[5].append(rv.Overlay(rv.make_text_sprite([
    dict(text="圣诞快乐 · 新年快乐 · 2027", size=38, font=rv.F_REG, letterspace=3,
         top=(226, 220, 214), bottom=(196, 198, 208), glow_r=10, glow_gain=0.3)],
    shadow=False), SW / 2, SH * 0.640, cta_t + 1.0, rise=14))

# ---------------- 烟花
burst_gold = rv.make_burst_sprite((255, 202, 118))
burst_red = rv.make_burst_sprite((255, 118, 96))
burst_white = rv.make_burst_sprite((255, 242, 214))
burst_mint = rv.make_burst_sprite((140, 238, 190))
flash = rv.make_flash_sprite()
rng = random.Random(11)
fw = []
pal5 = [burst_gold, burst_red, burst_mint, burst_white, burst_gold, burst_red]
for i, ft in enumerate(cues["fireworks_2"]):
    fw.append((ft - s[4]["start"], [0.24, 0.76, 0.30, 0.64][i % 4],
               [0.12, 0.08, 0.50, 0.10][i % 4], pal5[i % len(pal5)],
               [0.88, 0.74, 0.95, 0.68][i % 4]))
tt = 0.5
k = 0
while tt < 8.6:
    fw.append((tt, rng.uniform(0.14, 0.86), rng.uniform(0.08, 0.20),
               pal5[k % len(pal5)], rng.uniform(0.5, 0.8)))
    tt += rng.uniform(1.0, 1.45)
    k += 1

from PIL import Image as _I


def draw_bursts(frame, tl):
    for (t0, fx, fy, spr, sc) in fw:
        pp = (tl - t0) / 2.6
        if not (0 <= pp <= 1):
            continue
        ssc = sc * (0.22 + 1.0 * rv.ease_out(min(1.0, pp * 1.7)))
        a = 255 if pp < 0.12 else int(255 * max(0.0, 1 - (pp - 0.12) / 0.88) ** 1.1)
        im = spr.resize((int(spr.width * ssc), int(spr.height * ssc)), _I.BILINEAR)
        im.putalpha(im.getchannel("A").point(lambda v: int(v * a / 255)))
        p = (int(SW * fx - im.width / 2), int(SH * fy - im.height / 2))
        frame.paste(im, p, im)
        frame.paste(im, p, im)


def crop_bg(i, tl):
    bg = bgs[i]
    dur = s[i]["end"] - s[i]["start"]
    p = min(1.0, max(0.0, tl / max(dur, 0.01)))
    z = 1.055 + (0.06 * p if i < 5 else -0.05 * p)
    cw, ch = bg.width / z, bg.height / z
    cx = bg.width / 2 + math.sin(tl * 0.18 + i) * bg.width * 0.018
    cy = bg.height * 0.5 + math.cos(tl * 0.15 + i) * bg.height * 0.012
    left = min(max(0, cx - cw / 2), bg.width - cw)
    top = min(max(0, cy - ch / 2), bg.height - ch)
    crop = bg.crop((int(left), int(top), int(left + cw), int(top + ch)))
    return crop.resize((SW, SH), _I.BICUBIC)


def render_scene(i, tl, frame):
    frame.paste(crop_bg(i, tl), (0, 0))
    frame.paste(glow_imgs[i], (0, 0), glow_imgs[i])
    frame.paste(bokehs[i], (0, 0), bokehs[i])
    frame.paste(vign, (0, 0), vign)
    if i == 4:
        draw_bursts(frame, tl)
    snows[i].draw(frame, tl + i * 3.1)
    for o in ov[i]:
        o.paste(frame, tl)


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
        k = rv.smoothstep((t - scenes[i]["start"]) / XF)
        pf = Image.new("RGB", (SW, SH), (0, 0, 0))
        render_scene(i - 1, t - scenes[i - 1]["start"], pf)
        frame = Image.blend(pf, frame, k)
        flare = 0.16 * math.sin(math.pi * k) ** 1.5
        if flare > 0.005:
            frame = Image.blend(frame, Image.new("RGB", (SW, SH), (255, 236, 206)), flare)
    if t < 0.8:
        frame = Image.blend(Image.new("RGB", (SW, SH), (0, 0, 0)), frame,
                            rv.smoothstep(t / 0.8))
    if t > TOTAL - 1.6:
        frame = Image.blend(Image.new("RGB", (SW, SH), (0, 0, 0)), frame,
                            rv.smoothstep((TOTAL - t) / 1.6))
    return frame


prev = os.environ.get("PREVIEW")
if prev:
    for t in [float(x) for x in prev.split(",")]:
        img = render_frame(t)
        p = os.path.join(W, f"pg_{t:05.1f}.png")
        img.save(p)
        print("saved", p)
    sys.exit(0)

out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(PROJ, "圣诞新年祝福视频_照片版.mp4")
master = os.path.join(W, "master.wav")
cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SW}x{SH}",
       "-r", str(FPS), "-i", "-", "-i", master,
       "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
       "-profile:v", "high", "-c:a", "aac", "-b:a", "192k",
       "-shortest", "-movflags", "+faststart", out]
proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
n = int(TOTAL * FPS)
for f in range(n):
    t = f / FPS
    proc.stdin.write(render_frame(t).tobytes())
    if f % 150 == 0:
        print(f"frame {f}/{n}  t={t:.1f}s", flush=True)
proc.stdin.close()
proc.wait()
print("done", out)
