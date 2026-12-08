"""仮のBGM（60秒）を合成して audio/bgm60.wav に書き出す。著作権の心配がない自作音源。
0-20秒：明るい（10秒からハイハットでテンポ感アップ） / 20-40秒：暗くなる / 40-55秒：やわらかいパッドだけ / 55-60秒：無音
35-40秒の歪みはタイムライン側の音声フィルターで付ける。"""
import wave
from pathlib import Path

import numpy as np

SR = 48000
T = 60.0
HERE = Path(__file__).resolve().parent
out = np.zeros(int(SR * T))
rng = np.random.default_rng(1)


def note(f):
    return 440.0 * 2 ** ((f - 69) / 12)


def tone(freq, dur, amp, attack=0.01, release=0.3, bright=0.3):
    n = int(SR * dur)
    t = np.arange(n) / SR
    w = np.sin(2 * np.pi * freq * t) + bright * np.sin(4 * np.pi * freq * t) + bright * 0.4 * np.sin(6 * np.pi * freq * t)
    env = np.minimum(1, t / attack) * np.exp(-t / max(release, 1e-3))
    return amp * w * env


def pad(freqs, dur, amp):
    n = int(SR * dur)
    t = np.arange(n) / SR
    w = sum(np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.003 * t) for f in freqs) / len(freqs)
    env = np.minimum(1, t / 0.4) * np.minimum(1, (dur - t) / 0.4)
    return amp * w * env


def put(sig, at):
    i = int(SR * at)
    j = min(len(out), i + len(sig))
    out[i:j] += sig[: j - i]


beat = 0.6
bar = beat * 4
bright = [[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]]   # C G Am F
dark = [[57, 60, 64], [52, 55, 59], [53, 57, 60], [50, 53, 57]]     # Am Em F Dm

t = 0.0
k = 0
while t < 20 - 1e-6:
    ch = bright[k % 4]
    put(pad([note(m) for m in ch], bar, 0.10), t)
    put(tone(note(ch[0] - 24), bar, 0.18, release=1.0, bright=0.1), t)
    for i in range(8):  # 8分音符のアルペジオ
        m = ch[i % 3] + (12 if i >= 4 else 0)
        put(tone(note(m), 0.5, 0.07, release=0.18), t + i * beat / 2)
    if t >= 10:
        for i in range(16):  # ハイハット
            n = int(SR * 0.05)
            put(rng.standard_normal(n) * np.exp(-np.arange(n) / (SR * 0.01)) * 0.035, t + i * beat / 4)
    t += bar
    k += 1

k = 0
while t < 40 - 1e-6:
    ch = dark[k % 4]
    fade = 1 - (t - 20) / 30
    put(pad([note(m - 12) for m in ch], bar, 0.12), t)
    put(tone(note(ch[0] - 24), bar, 0.16, release=1.5, bright=0.05), t)
    if t < 30:
        for i in range(4):
            put(tone(note(ch[i % 3]), 0.8, 0.05 * fade, release=0.3, bright=0.1), t + i * beat)
    t += bar
    k += 1

put(pad([note(60), note(64), note(67), note(72)], 15.0, 0.07), 40.0)

# 簡易ローパスでまるくする
kern = np.ones(6) / 6
out = np.convolve(out, kern, mode="same")
out /= max(1e-6, np.abs(out).max()) / 0.8
pcm = (np.stack([out, out], 1) * 32767).astype(np.int16)
p = HERE / "audio" / "bgm60.wav"
with wave.open(str(p), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print(p)
