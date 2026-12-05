# -*- coding: utf-8 -*-
"""生成配音(edge-tts) + 背景音乐 + 音效, 并混音输出 master.wav + timeline.json"""
import asyncio
import json
import os
import subprocess

import edge_tts
import numpy as np

W = os.path.dirname(os.path.abspath(__file__))
SR = 48000
VOICE = "zh-CN-XiaoxiaoNeural"
FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"

LINES = [
    ("s1", "圣诞快乐！窗外的雪落下来了，街灯一盏一盏亮起来，愿望也正在赶来的路上。", "-8%", "-2Hz"),
    ("s2", "这一年，谢谢你没有放弃，辛苦了。这份祝福，请接力给下一个人。", "-6%", "-2Hz"),
    ("s3", "新年钟声敲响的那一刻，好运加一，财源滚滚。愿你所求皆如愿，所行皆坦途。", "-6%", "-1Hz"),
    ("s4", "把这条视频，转发给你最想祝福的人。愿家人平安，朋友顺遂，日子滚烫，万事胜意。", "-6%", "-2Hz"),
    ("s5", "二零二七，好事连连，喜乐常在，钱包鼓鼓，笑口常开。", "-4%", "-1Hz"),
    ("s6", "你接给谁？在评论区艾特他，或者转发到家族群。祝福接得住，福气翻倍。", "-6%", "-1Hz"),
]

LEAD = [2.2, 1.9, 2.2, 1.9, 2.0, 2.1]
TAIL = [2.0, 2.0, 2.3, 2.1, 2.1, 3.4]
XF = 0.7


# ---------------------------------------------------------------- utilities
def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def dur_of(path):
    out = subprocess.check_output(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of",
         "default=nw=1:nk=1", path])
    return float(out.decode().strip())


def load_mono(path):
    raw = os.path.join(W, path + ".f32")
    run([FFMPEG, "-y", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", raw])
    x = np.fromfile(raw, dtype=np.float32).astype(np.float64)
    os.remove(raw)
    return x


def fft_filter(x, lo=None, hi=None, slope=0.35):
    n = len(x)
    if n == 0:
        return x
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / SR)
    g = np.ones_like(f)
    if hi is not None:
        g *= 1.0 / (1.0 + (f / hi) ** (2 * slope * 2))
    if lo is not None:
        g *= 1.0 / (1.0 + (lo / np.maximum(f, 1e-3)) ** (2 * slope * 2))
    return np.fft.irfft(X * g, n)


def smooth(x, cutoff):
    return fft_filter(x, hi=cutoff, slope=0.9)


def fade_edges(x, ms=12):
    n = int(SR * ms / 1000.0)
    if len(x) > 2 * n:
        x[:n] *= np.linspace(0, 1, n)
        x[-n:] *= np.linspace(1, 0, n)
    return x


def add_at(track, sig, t0, gain=1.0):
    i0 = int(round(t0 * SR))
    if i0 >= len(track):
        return
    if i0 < 0:
        sig = sig[-i0:]
        i0 = 0
    n = min(len(sig), len(track) - i0)
    if n > 0:
        track[i0:i0 + n] += sig[:n] * gain


def place_stereo(left, right, sig, t0, gain=1.0, pan=0.0):
    add_at(left, sig, t0, gain * (1 - max(pan, 0) * 0.55))
    add_at(right, sig, t0, gain * (1 + min(pan, 0) * 0.55))


def find_bgm():
    """在工作区/构建目录查找用户提供的背景音乐文件"""
    import glob
    roots = [W, os.path.dirname(W)]
    pats = ["bgm.*", "BGM.*", "*jingle*.*", "*Jingle*.*", "*铃声*.*"]
    hits = []
    for r in roots:
        for p in pats:
            hits += [f for f in glob.glob(os.path.join(r, p))
                     if f.lower().endswith((".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg"))]
    hits = sorted(set(hits))
    return hits[0] if hits else None


def load_ext_bgm(path, N):
    """解码用户音乐 -> 48k 立体声, 循环铺满全片, 做淡入淡出"""
    raw = os.path.join(W, "bgm_src.f32")
    run([FFMPEG, "-y", "-i", path, "-ac", "2", "-ar", str(SR), "-f", "f32le", raw])
    x = np.fromfile(raw, dtype="<f4").astype(np.float64).reshape(-1, 2)
    os.remove(raw)
    x -= x.mean(axis=0)
    for i in range(2):
        x[:, i] = fft_filter(x[:, i], lo=45, hi=18000)
    peak = np.max(np.abs(x)) or 1.0
    x /= peak
    rms = np.sqrt(np.mean(x ** 2)) or 1e-6
    x *= 0.16 / rms
    if len(x) < N:
        loop = x.copy()
        xf = int(0.5 * SR)
        ramp = np.linspace(0, 1, xf)[:, None]
        guard = 0
        while len(loop) < N and guard < 200:
            blend = loop[-xf:] * (1 - ramp) + x[:xf] * ramp
            loop = np.concatenate([loop[:-xf], blend, x[xf:]])
            guard += 1
        x = loop
    x = x[:N]
    return x[:, 0].copy(), x[:, 1].copy()



# ---------------------------------------------------------------- synth
def pluck(freq, dur, amp=1.0, decay=7.0, harm=(1.0, 0.45, 0.22, 0.12, 0.06), detune=0.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    env = np.exp(-decay * t) * np.minimum(1.0, t / 0.004)
    s = np.zeros(n)
    for i, h in enumerate(harm, 1):
        s += h * np.sin(2 * np.pi * freq * i * t * (1 + detune * i))
    return amp * env * s / sum(harm)


def bell(freq, dur, amp=1.0, decay=1.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    partials = [(1.0, 1.0, 1.0), (2.0, 0.55, 1.4), (2.76, 0.38, 2.0),
                (4.07, 0.22, 2.6), (5.43, 0.14, 3.2), (6.79, 0.08, 3.8)]
    s = np.zeros(n)
    for r, a, d in partials:
        s += a * np.sin(2 * np.pi * freq * r * t) * np.exp(-decay * d * t)
    env = np.minimum(1.0, t / 0.003)
    return amp * s * env


def noise(dur):
    return np.random.randn(int(dur * SR)) * 0.5


def whoosh(dur=1.6):
    n = int(dur * SR)
    x = np.random.randn(n)
    t = np.linspace(0, 1, n)
    # 用两段滤波噪声交叉淡化模拟气流扫过
    a = fft_filter(x, lo=1800, hi=8000)
    b = fft_filter(x, lo=250, hi=1800)
    y = a * t ** 1.4 + b * (1 - t) ** 1.2
    env = np.sin(np.pi * t) ** 1.6 * 0.5
    return y * env


def boom():
    n = int(1.8 * SR)
    t = np.arange(n) / SR
    low = np.sin(2 * np.pi * (58 * np.exp(-t * 1.6) + 34) * t) * np.exp(-t * 3.2)
    body = fft_filter(np.random.randn(n), hi=180) * np.exp(-t * 5.0) * 1.6
    return low + body


def crackle(dur=1.4):
    n = int(dur * SR)
    y = np.zeros(n)
    for _ in range(int(dur * 85)):
        p = int(np.random.rand() ** 1.7 * n)
        ln = int(0.012 * SR)
        if p + ln < n:
            seg = np.random.randn(ln) * np.exp(-np.arange(ln) / (0.003 * SR))
            y[p:p + ln] += fft_filter(seg, lo=2500, hi=9000) * np.random.uniform(0.15, 0.7)
    return y * 0.8


def firework():
    whistle_n = int(0.75 * SR)
    tw = np.arange(whistle_n) / SR
    f = 700 + 1500 * (tw / 0.75) ** 2
    whistle = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.linspace(0.05, 0.35, whistle_n)
    out = np.concatenate([whistle, np.zeros(int(0.35 * SR))])
    add_at(out, boom(), 0.72, 0.85)
    add_at(out, crackle(), 0.78, 0.65)
    return out


def card_pop():
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * 980 * t) * np.exp(-t * 42) * 0.5
    s += fft_filter(np.random.randn(n), lo=2000, hi=7000) * np.exp(-t * 70) * 0.25
    return s


def shimmer(dur=2.2, base=880.0):
    steps = [0, 4, 7, 11, 14]
    out = np.zeros(int(dur * SR))
    for i, st in enumerate(steps):
        add_at(out, pluck(base * 2 ** (st / 12.0), 1.6, 0.16, 3.0), i * 0.11)
    return out


# ---------------------------------------------------------------- voice
async def tts(text, name, rate, pitch):
    out = os.path.join(W, name + ".mp3")
    c = edge_tts.Communicate(text, VOICE, rate=rate, pitch=pitch)
    await c.save(out)
    return out


async def gen_voices():
    paths = []
    for name, text, rate, pitch in LINES:
        paths.append(await tts(text, name, rate, pitch))
    return paths


def synth_jingle(N):
    """Jingle Bells 编曲(公有领域旋律): 钟琴主旋律 + 雪橇铃 + 弦垫 + 低音"""
    bpm = 126.0
    beat = 60.0 / bpm
    loop_n = int(round(64 * beat * SR))
    nm = {'C3': 130.81, 'D3': 146.83, 'E3': 164.81, 'F3': 174.61, 'G3': 196.00,
          'A3': 220.00, 'B3': 246.94, 'C4': 261.63, 'D4': 293.66, 'E4': 329.63,
          'F4': 349.23, 'G4': 392.00, 'A4': 440.00, 'B4': 493.88, 'C5': 523.25,
          'D5': 587.33, 'E5': 659.26, 'G5': 783.99}
    mel = []
    for t in (0, 1, 2, 4, 5, 6):
        mel.append(('E4', t, 1))
    for t, n in ((8, 'E4'), (9, 'G4'), (10, 'C4'), (11, 'D4')):
        mel.append((n, t, 1))
    mel.append(('E4', 12, 4))
    for t in range(16, 20):
        mel.append(('F4', t, 1))
    for t in range(20, 24):
        mel.append(('E4', t, 1))
    for n, t, d in (('E4', 24, 1), ('D4', 25, 1), ('D4', 26, 1), ('E4', 27, 1),
                    ('D4', 28, 2), ('G4', 30, 2)):
        mel.append((n, t, d))
    for t in (32, 33, 34, 36, 37, 38):
        mel.append(('E4', t, 1))
    for t, n in ((40, 'E4'), (41, 'G4'), (42, 'C4'), (43, 'D4')):
        mel.append((n, t, 1))
    mel.append(('E4', 44, 4))
    for t in range(48, 52):
        mel.append(('F4', t, 1))
    for t in range(52, 56):
        mel.append(('E4', t, 1))
    for n, t, d in (('G4', 56, 1), ('G4', 57, 1), ('F4', 58, 1), ('D4', 59, 1),
                    ('C4', 60, 4)):
        mel.append((n, t, d))

    chords = ['C', 'C', 'C', 'C', 'F', 'C', 'G', 'G',
              'C', 'C', 'C', 'C', 'F', 'C', 'G', 'C']
    cmap = {'C': ['C4', 'E4', 'G4'], 'F': ['F4', 'A4', 'C5'], 'G': ['G4', 'B4', 'D5']}
    bmap = {'C': 'C3', 'F': 'F3', 'G': 'G3'}

    L = np.zeros(N)
    R = np.zeros(N)
    reps = int(np.ceil(N / float(loop_n)))
    for rep in range(reps):
        base = rep * loop_n
        if base >= N:
            break
        comp = 1.0 if rep < 2 else 0.85
        for b in range(16):
            t0 = base + b * 4 * beat
            ch = chords[b]
            # 弦垫
            for name in cmap[ch]:
                f = nm[name]
                for pan, det in ((-0.28, 0.0012), (0.28, -0.0012)):
                    p = pluck(f / 2, 4 * beat * 1.04, 0.070 * comp, 0.85,
                              harm=(1.0, 0.18, 0.06), detune=det)
                    place_stereo(L, R, p, t0, 1.0, pan)
            # 低音
            add_at(L, pluck(nm[bmap[ch]], 2 * beat, 0.17 * comp, 1.1, harm=(1.0, 0.16)),
                   t0, 1.0)
            add_at(R, pluck(nm[bmap[ch]], 2 * beat, 0.17 * comp, 1.1, harm=(1.0, 0.16)),
                   t0, 1.0)
        # 旋律
        for name, bt, dur in mel:
            t0 = base + bt * beat
            f = nm[name]
            note = pluck(f, dur * beat * 0.96 + 0.45, 0.21 * comp, 3.1,
                         harm=(1.0, 0.38, 0.16, 0.07))
            place_stereo(L, R, note, t0, 1.0, 0.12)
            place_stereo(L, R, pluck(f * 2, dur * beat * 0.8 + 0.3, 0.055 * comp, 4.6,
                                     harm=(1.0, 0.2)), t0, 1.0, -0.12)
        # 雪橇铃
        for k in range(64):
            t0 = base + k * beat
            for sub, g in ((0.0, 0.042), (0.5, 0.030)):
                if t0 + sub * beat >= N:
                    continue
                nb = fft_filter(np.random.randn(int(0.085 * SR)), lo=4200, hi=12000)
                nb = nb * np.exp(-np.arange(len(nb)) / (0.016 * SR))
                place_stereo(L, R, nb, t0 + sub * beat, g * comp,
                             0.35 if k % 2 else -0.35)

    # 段落音量 + 首尾
    t = np.arange(N) / SR
    total = N / float(SR)
    env = np.interp(t, [0, 1.5, total - 3.4, total - 0.3], [0.0, 1.0, 1.0, 0.0])
    return L * env, R * env


def main():
    np.random.seed(20271225)
    voice_files = asyncio.get_event_loop().run_until_complete(gen_voices()) \
        if not all(os.path.exists(os.path.join(W, L[0] + ".mp3")) for L in LINES) \
        else [os.path.join(W, L[0] + ".mp3") for L in LINES]

    voices = []
    for p in voice_files:
        x = load_mono(p)
        x = x - np.mean(x)
        x = fft_filter(x, lo=95, hi=15500)
        peak = np.max(np.abs(x)) or 1.0
        x = x / peak
        # 轻微暖化 + 空间感
        room = np.zeros_like(x)
        for tap, g in ((0.019, 0.20), (0.037, 0.13), (0.061, 0.08)):
            add_at(room, x, tap, g)
        room = fft_filter(room, hi=3800)
        voices.append(fade_edges(x * 0.92 + room * 0.5, 15))

    durs = [len(v) / SR for v in voices]

    # ---------------- timeline
    scenes = []
    t = 0.0
    for i, d in enumerate(durs):
        start = t if i == 0 else t - XF
        scenes.append({
            "index": i,
            "start": round(start, 3),
            "voice_in": round(start + LEAD[i], 3),
            "voice_dur": round(d, 3),
            "end": round(start + LEAD[i] + d + TAIL[i], 3),
        })
        t = scenes[-1]["end"]
    total = scenes[-1]["end"]

    N = int(total * SR)
    left = np.zeros(N)
    right = np.zeros(N)
    voice_mono = np.zeros(N)

    for i, v in enumerate(voices):
        s0 = scenes[i]["voice_in"]
        add_at(voice_mono, v, s0, 1.0)
        place_stereo(left, right, v, s0, 0.95, 0.0)

    # ---------------- background music: Jingle Bells 编曲
    bgm_l, bgm_r = synth_jingle(N)

    # 若用户提供了背景音乐, 替换合成配乐
    ext = find_bgm()
    if ext:
        bgm_l, bgm_r = load_ext_bgm(ext, N)
        ge = np.ones(N)
        fi = int(1.5 * SR)
        ge[:fi] = np.linspace(0, 1, fi) ** 1.2
        fo = int(3.2 * SR)
        ge[-fo:] *= np.linspace(1, 0, fo) ** 1.3
        bgm_l *= ge
        bgm_r *= ge
        print("bgm source:", ext)

    # ---------------- sound effects
    sfx_l = np.zeros(N)
    sfx_r = np.zeros(N)

    def sfx(sig, t0, gain=1.0, pan=0.0):
        place_stereo(sfx_l, sfx_r, sig, t0, gain, pan)

    sfx(whoosh(), 0.12, 0.55, -0.2)
    sfx(shimmer(2.0, 1046.5), scenes[0]["start"] + 1.0, 0.35, 0.2)
    # 礼物/魔法爆发
    gift_t = scenes[1]["start"] + LEAD[1] + 0.15
    burst = np.zeros(int(1.8 * SR))
    add_at(burst, whoosh(1.2), 0.0, 0.5)
    add_at(burst, bell(1568.0, 1.5, 0.25, 2.2), 0.25)
    add_at(burst, shimmer(1.4, 1318.5), 0.3, 0.6)
    sfx(burst, gift_t, 0.7, 0.0)
    # 烟花
    fw_times = [gift_t + 1.4, gift_t + 2.5, scenes[2]["start"] + 0.6]
    for i, ft in enumerate(fw_times):
        sfx(firework(), ft, [0.55, 0.45, 0.5][i], [-0.3, 0.35, 0.0][i])
    # 新年钟声
    bell_t = scenes[2]["start"] + LEAD[2] + 0.05
    for k in range(3):
        sfx(bell(146.83, 5.0, 0.55, 0.75), bell_t + k * 1.55, 0.85, 0.0)
        sfx(bell(293.66, 4.0, 0.16, 1.2), bell_t + k * 1.55, 0.5, 0.3)
    # 卡片
    for k in range(4):
        sfx(card_pop(), scenes[3]["start"] + 1.25 + k * 1.05, 0.5, -0.4 + 0.25 * k)
    # 烟花大段
    for k, ft in enumerate([scenes[4]["start"] + 0.9, scenes[4]["start"] + 2.2,
                            scenes[4]["start"] + 3.4, scenes[4]["start"] + 4.6]):
        sfx(firework(), ft, 0.6, [-0.35, 0.3, -0.15, 0.4][k])
    # 结尾提示音
    cta_t = scenes[5]["start"] + LEAD[5] + 0.1
    sfx(card_pop(), cta_t, 0.55, 0.0)
    sfx(shimmer(1.8, 1174.7), cta_t + 0.15, 0.3, 0.0)

    # ---------------- ducking + mix
    va = np.abs(voice_mono)
    va = smooth(va, 6.0)
    va = va / (np.max(va) or 1.0)
    duck = 1.0 - 0.62 * np.clip(va * 4.5, 0, 1)

    mix_l = bgm_l * 0.62 * duck + sfx_l * 0.85 * (0.45 + 0.55 * duck) + left
    mix_r = bgm_r * 0.62 * duck + sfx_r * 0.85 * (0.45 + 0.55 * duck) + right

    # 母带
    st = np.stack([mix_l, mix_r], axis=1)
    st = np.tanh(st * 1.15) / np.tanh(1.15)
    st *= 0.90 / (np.max(np.abs(st)) or 1.0)
    # 首尾淡入淡出
    fi = int(0.5 * SR)
    st[:fi] *= np.linspace(0, 1, fi)[:, None]
    fo = int(1.4 * SR)
    st[-fo:] *= np.linspace(1, 0, fo)[:, None] ** 1.5

    pcm = (np.clip(st, -1, 1) * 32767).astype("<i2")
    out = os.path.join(W, "master.wav")
    import wave
    with wave.open(out, "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())

    cues = {
        "total": round(total, 3),
        "scenes": scenes,
        "gift_burst": round(gift_t, 3),
        "fireworks_1": [round(x, 3) for x in fw_times],
        "bell": round(bell_t, 3),
        "cards": [round(scenes[3]["start"] + 1.25 + k * 1.05, 3) for k in range(4)],
        "fireworks_2": [round(x, 3) for x in
                        [scenes[4]["start"] + 0.9, scenes[4]["start"] + 2.2,
                         scenes[4]["start"] + 3.4, scenes[4]["start"] + 4.6]],
        "cta": round(cta_t, 3),
        "duck": [round(float(x), 3) for x in duck[::SR // 4]],
    }
    with open(os.path.join(W, "timeline.json"), "w", encoding="utf-8") as f:
        json.dump(cues, f, ensure_ascii=False, indent=1)

    print("durations", [round(d, 2) for d in durs])
    print("scene starts", [s["start"] for s in scenes])
    print("total", round(total, 2))
    print("peak", float(np.max(np.abs(st))))


if __name__ == "__main__":
    main()
