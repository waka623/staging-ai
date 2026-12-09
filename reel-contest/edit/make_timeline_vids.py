"""Google Vids の書き出し（vids_v1.mp4・横長 約30秒）から timeline_vids.json を作る。
カット位置は scdet で検出したシーン切り替え時刻。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
base = json.loads((HERE / "timeline.json").read_text(encoding="utf-8"))
F = "vids_v1.mp4"


def cut(i, t0, t1, **k):
    d = {"id": i, "file": F, "in": round(t0 + 0.03, 3), "dur": round(t1 - t0 - 0.06, 2)}
    d.update(k)
    return d


def B(vals, **k):
    d = {"x": 0.5, "y": 0.13, "size": 72, "values": vals}
    d.update(k)
    return d


capA = {"text": "もしも、\n他人の評価が見えたら。", "y": 0.70, "size": 76}
NOTELOP = {"zoom": 1.25, "crop_y": 0.0}  # 焼き込みテロップ（画面下）を切り落とす

cuts = [
    cut("V01", 0.0, 0.933, **NOTELOP, captions=[dict(capA, t0=0.15, t1=1.0)],
        badges=[B([[0, 0]], alpha=[[0.15, 0], [0.3, 1]], scale=[[0.15, 0.6], [0.35, 1.2], [0.55, 1.0]])]),
    cut("V03", 0.933, 1.967, **NOTELOP, captions=[dict(capA, t0=0, t1=1.0, fade=0)],
        badges=[{"crowd": {"n": 14, "region": [0.08, 0.25, 0.92, 0.60], "min": 3, "max": 30000,
                           "size": 30, "appear": 0, "stagger": 0.6, "seed": 2}}]),
    cut("V04", 1.967, 2.933, captions=[dict(capA, t0=0, t1=0.9, fade=0.25)], badges=[B([[0, 12]])]),
    cut("V05", 20.867, 21.367, badges=[B([[0, 12], [0.1, 12], [0.4, 500]],
                                         scale=[[0.3, 1], [0.4, 1.3], [0.6, 1]])]),
    cut("V06", 9.833, 11.3, badges=[B([[0, 500], [0.2, 500], [1.3, 2000]],
                                      confetti={"t0": 0.2, "dur": 1.2, "n": 14, "seed": 4,
                                                "texts": ["+1", "+3", "+10", "♥"]})]),
    cut("V07", 21.367, 22.333, badges=[B([[0, 2000]])]),
    cut("V08", 11.3, 13.267, badges=[B([[0, 2000], [0.6, 2000], [1.4, 9800]],
                                       scale=[[1.3, 1], [1.5, 1.35], [1.8, 1]],
                                       confetti={"t0": 1.4, "dur": 0.6, "n": 50, "seed": 5})]),
    cut("V09", 13.267, 14.767, badges=[B([[0, 9800]], blink={"t0": 0.3, "t1": 1.5, "hz": 5, "color": "#FF2A2A"},
                                         shake={"t0": 0.3, "t1": 1.5, "px": 6})]),
    cut("V10", 22.333, 23.2, badges=[B([[0, 9800]], blink={"t0": 0, "t1": 0.9, "hz": 5, "color": "#FF2A2A"})]),
    cut("V11", 14.767, 16.3, badges=[B([[0, 9800]], size=60, alpha=[[0, 0.85]])]),
    cut("V12", 23.2, 23.833, badges=[{"crowd": {"n": 6, "region": [0.08, 0.06, 0.92, 0.30],
                                                "min": 2000, "max": 90000, "size": 44, "seed": 12}}]),
    cut("V13", 16.3, 17.8, badges=[{"crowd": {"n": 8, "region": [0.08, 0.06, 0.92, 0.40], "min": 2000,
                                              "max": 90000, "size": 56, "seed": 8},
                                    "center": [0.5, 0.5], "converge": [[0, 0], [1.5, 0.25]],
                                    "scale": [[0, 1.0], [1.5, 1.6]]}]),
    cut("V14", 17.8, 19.867, badges=[B([[0, 9800]], size=80, shake={"t0": 0, "t1": 2.1, "px": 14})]),
    cut("V15", 23.833, 25.333, badges=[B([[0, 9800]], size=80, shake={"t0": 0, "t1": 1.5, "px": 18})]),
    cut("V16", 7.933, 9.0, color_mask={"cx": 0.5, "cy": 0.62, "r": 0.24, "soft": 0.14, "sat": 1.0}),
    cut("V17", 25.333, 27.333, color_mask={"cx": 0.5, "cy": 0.62, "r": 0.26, "soft": 0.14, "sat": 1.0}),
    cut("V18", 27.333, 28.833, color_mask={"cx": 0.5, "cy": 0.55, "r": 0.32, "soft": 0.16, "sat": 1.0},
        badges=[B([[0, 9800]], size=64, alpha=[[0, 0.8], [0.4, 0.8], [1.2, 0]], scale=[[0.4, 1.0], [1.2, 1.5]])]),
    dict(cut("V19", 28.833, 29.9, zoom=1.4, crop_y=0.0), src_dur=1.0, dur=4.0,
         badges=[B([[0, 0], [0.6, 0], [1.4, 1240]], y=0.16, size=96, color="#E0245E",
                   alpha=[[0.2, 0], [0.4, 1]], scale=[[0.2, 0.5], [0.45, 1.2], [0.7, 1.0]])],
         captions=[  # 焼き込みテロップを黒帯で隠し、その上に自前のテロップを出す
             {"text": " ", "t0": 0, "t1": 4.0, "fade": 0, "y": 0.70, "size": 96,
              "band_rgba": [10, 10, 12, 255], "band_h": 0.16},
             {"text": "その数字、\n誰のため？", "t0": 1.6, "t1": 4.0, "y": 0.70, "size": 96}]),
]

s, g = {}, 0.0
for c in cuts:
    s[c["id"]] = round(g, 2)
    g += c["dur"]
total = round(g, 2)

base["cuts"] = cuts
base["color"] = {
    "saturation": [[0, 1.2], [s["V08"], 1.2], [s["V13"], 0.15], [s["V16"], 0.0], [total, 0.0]],
    "brightness": [[0, 1.0], [s["V09"], 1.0], [s["V14"], 0.88], [s["V19"], 0.88],
                   [s["V19"] + 0.01, 0.8], [total, 0.8]],
}
au = [{"file": "vids_v1_audio.wav", "at": 0, "in": 0, "dur": s["V19"], "gain_db": -4,
       "fade_in": 0.1, "fade_out": 0.6},
      {"file": "pico.wav", "at": 0.2, "gain_db": -3},
      {"file": "pico.wav", "at": round(s["V05"] + 0.35, 2), "gain_db": -3}]
au += [{"file": "pico.wav", "at": round(s["V06"] + 0.2 + k * 0.2, 2), "gain_db": -6} for k in range(6)]
au += [{"file": "pico.wav", "at": round(s["V08"] + 1.4, 2), "gain_db": -3},
       {"file": "pico.wav", "at": round(s["V19"] + 1.4, 2), "gain_db": 0}]
base["audio"] = au
(HERE / "timeline_vids.json").write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
print("total", total, s)
