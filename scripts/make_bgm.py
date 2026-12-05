# -*- coding: utf-8 -*-
import importlib.util
import os
import subprocess
import wave

import numpy as np

W = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("ab", os.path.join(W, "audio_build.py"))
ab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ab)

SR = ab.SR
DUR = 96.0
N = int(DUR * SR)

np.random.seed(1225)
l, r = ab.synth_jingle(N)
st = np.stack([l, r], axis=1)
st = np.tanh(st * 1.12) / np.tanh(1.12)
st *= 0.90 / (np.max(np.abs(st)) or 1.0)

wav = os.path.join(W, "jingle_bells.wav")
pcm = (np.clip(st, -1, 1) * 32767).astype("<i2")
with wave.open(wav, "wb") as f:
    f.setnchannels(2)
    f.setsampwidth(2)
    f.setframerate(SR)
    f.writeframes(pcm.tobytes())

out = os.path.join(os.path.dirname(W), "Jingle Bells（自制编曲）.mp3")
subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", wav,
                "-c:a", "libmp3lame", "-b:a", "320k", "-ar", "48000", out], check=True)
print("saved", out, round(DUR, 1), "s")
