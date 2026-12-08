"""「ハッ」と気づく瞬間の効果音（キラッとした上昇音＋短い衝撃音）を作る → audio/hah.wav"""
import wave
from pathlib import Path
import numpy as np

sr = 48000
t = np.arange(int(sr * 1.2)) / sr
# 高音のきらめき：周波数が一気に上がって余韻が残る
f = 900 + 2600 * (1 - np.exp(-t * 18))
sh = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 3.2) * 0.35
sh += np.sin(2 * np.pi * np.cumsum(f * 1.5) / sr) * np.exp(-t * 4.5) * 0.18
# 低い衝撃音
thump = np.sin(2 * np.pi * (70 + 60 * np.exp(-t * 25)) * t) * np.exp(-t * 14) * 0.6
# 空気を切る「シュッ」
rng = np.random.default_rng(3)
noise = rng.standard_normal(len(t)) * np.exp(-t * 22) * 0.12
x = sh + thump + noise
x[: int(sr * 0.004)] *= np.linspace(0, 1, int(sr * 0.004))
x = x / np.max(np.abs(x)) * 0.8
y = (np.stack([x, x], 1) * 32767).astype(np.int16)
out = Path(__file__).resolve().parent / "audio" / "hah.wav"
with wave.open(str(out), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); w.writeframes(y.tobytes())
print(out)
