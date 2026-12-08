"""アニメ素材（vids_anime_v1.mp4、使える映像は約10秒）から、カメラワーク付きの切り出しを重ねて
60秒の timeline_anime60.json を作る。kb の c は元映像（横長）上の中心位置（0〜1）、z は寄り具合。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
base = json.loads((HERE / "timeline.json").read_text(encoding="utf-8"))
F = "vids_anime_v1_clean.mp4"


def cut(i, s0, s1, dur, z=(1.0, 1.1), c0=(0.5, 0.5), c1=None, **k):
    src = round(s1 - s0, 3)
    d = {"id": i, "file": F, "in": s0, "src_dur": src, "speed": round(src / dur, 4), "dur": dur,
         "kb": {"z": list(z), "c": [list(c0), list(c1 or c0)]}}
    d.update(k)
    return d


def B(vals, **k):
    d = {"x": 0.5, "y": 0.13, "size": 108, "values": vals}
    d.update(k)
    return d


def S(text, dur, t0=0.1):
    return {"text": text, "t0": t0, "t1": dur, "fade": 0.15, "y": 0.82, "size": 66}


def crowd(n, region, seed, size=60, lo=2000, hi=90000, **k):
    return dict({"crowd": {"n": n, "region": region, "min": lo, "max": hi, "size": size, "seed": seed}}, **k)


TITLE = {"text": "もしも、他人の評価が\n頭の上に見えたら？", "y": 0.11, "size": 84, "t0": 0.0, "fade": 0.3}
MASK = {"cx": 0.5, "cy": 0.55, "r": 0.30, "soft": 0.16, "sat": 1.0}

cuts = [
    # 1 歩く（0-5秒）
    cut("N01", 5.03, 5.90, 3.0, (1.0, 1.15), (0.5, 0.5), (0.42, 0.45),
        captions=[dict(TITLE, t1=3.0), S("え…なにこれ。", 3.0, 1.0)],
        badges=[B([[0, 0]], x=0.47, y=0.215, size=90, alpha=[[0.4, 0], [0.55, 1]],
                  scale=[[0.4, 0.6], [0.6, 1.2], [0.8, 1.0]])]),
    cut("N02", 5.03, 5.90, 2.0, (1.15, 1.15), (0.82, 0.45), (0.77, 0.45),
        captions=[S("みんなの頭に、数字…？", 2.0)],
        badges=[crowd(9, [0.1, 0.35, 0.9, 0.55], 2, size=40, lo=3, hi=30000)]),
    # 2 鏡で着替え（5-10秒）
    cut("N03", 5.96, 6.50, 2.5, (1.0, 1.1), (0.6, 0.5), captions=[S("俺は…12。", 2.5)],
        badges=[B([[0, 12]])]),
    cut("N04", 6.50, 6.97, 2.5, (1.5, 1.8), (0.6, 0.38), (0.6, 0.33), captions=[S("服を変えたら、500！？", 2.5)],
        badges=[B([[0, 12], [0.8, 12], [1.4, 500]], scale=[[1.3, 1], [1.45, 1.35], [1.7, 1]])]),
    # 3 友だちの輪（10-15秒）
    cut("N05", 7.03, 7.50, 1.7, (1.0, 1.05), (0.2, 0.5), (0.27, 0.5),
        badges=[crowd(3, [0.15, 0.10, 0.85, 0.22], 31, size=56, lo=800, hi=6000)]),
    cut("N06", 7.03, 7.94, 1.8, (1.0, 1.1), (0.6, 0.5), captions=[S("話しかけられるたびに、\n増えていく。", 1.8)],
        badges=[B([[0, 500], [0.2, 500], [1.6, 2000]],
                  confetti={"t0": 0.2, "dur": 1.5, "n": 16, "seed": 4, "texts": ["+1", "+3", "+10", "♥"]})]),
    cut("N07", 7.50, 7.94, 1.5, (1.8, 2.0), (0.6, 0.3), captions=[S("…合わせて、笑う。", 1.5)],
        badges=[B([[0, 2000]])]),
    # 4 カフェ（15-20秒）
    cut("N08", 8.00, 8.50, 2.5, (1.0, 1.2), (0.42, 0.5), captions=[S("映える写真を撮れば、\nもっと。", 2.5)],
        badges=[B([[0, 2000]])]),
    cut("N09", 8.50, 8.97, 2.5, (1.3, 1.4), (0.8, 0.45), (0.78, 0.4),
        badges=[B([[0, 2000], [0.6, 2000], [1.6, 9800]], scale=[[1.5, 1], [1.7, 1.35], [2.0, 1]],
                  confetti={"t0": 1.6, "dur": 0.8, "n": 60, "seed": 5})]),
    # 5 ベンチでダンス動画を消す（20-25秒）
    cut("N10", 9.03, 9.60, 2.5, (1.0, 1.15), (0.35, 0.5), captions=[S("このダンス動画…\nウケなさそう。", 2.5)],
        badges=[B([[0, 9800]], blink={"t0": 0.8, "t1": 2.5, "hz": 5, "color": "#FF2A2A"})]),
    cut("N11", 9.03, 9.97, 1.2, (1.12, 1.12), (0.8, 0.44), (0.75, 0.44), captions=[S("見られてる。", 1.2)],
        badges=[crowd(3, [0.15, 0.12, 0.85, 0.25], 11, size=56)]),
    cut("N12", 9.60, 9.97, 1.3, (2.0, 2.2), (0.38, 0.55), captions=[S("…消そう。", 1.3)],
        badges=[B([[0, 9800]], color="#FF2A2A", shake={"t0": 0, "t1": 1.3, "px": 6})]),
    # 6 トイレの鏡（25-30秒）
    cut("N13", 10.03, 10.60, 2.7, (1.0, 1.1), (0.3, 0.5), captions=[S("次は、何をすれば増える？", 2.7)],
        badges=[B([[0, 9800]], alpha=[[0, 0.85]])]),
    cut("N14", 10.30, 10.70, 2.3, (1.6, 1.9), (0.3, 0.4), (0.3, 0.36), captions=[S("これって、\n本当に俺？", 2.3)],
        badges=[B([[0, 9800]], size=90, alpha=[[0, 0.7]])]),
    # 7 見下ろされる・振り払う（30-40秒）
    cut("N15", 11.13, 11.60, 3.0, (1.0, 1.25), (0.5, 0.5), captions=[S("数字、数字、数字。", 3.0)],
        badges=[crowd(8, [0.08, 0.06, 0.92, 0.40], 8, size=72, center=[0.5, 0.5],
                      converge=[[0, 0], [3.0, 0.25]], scale=[[0, 1.0], [3.0, 1.6]])]),
    cut("N16", 11.40, 11.97, 2.0, (1.3, 1.3), (0.5, 0.3), (0.5, 0.36),
        badges=[crowd(6, [0.08, 0.05, 0.92, 0.45], 16, size=80)]),
    cut("N17", 11.50, 11.97, 2.5, (1.6, 1.7), (0.5, 0.45), captions=[S("うるさい…！", 2.5)],
        badges=[B([[0, 9800]], size=120, shake={"t0": 0, "t1": 2.5, "px": 18})]),
    cut("N18", 10.60, 11.07, 2.5, (1.4, 1.5), (0.3, 0.45), captions=[S("もう、わからない。", 2.5)],
        badges=[B([[0, 9800]], size=120, shake={"t0": 0, "t1": 2.5, "px": 24})]),
    # 8 子ども・ボール（40-55秒）
    cut("N19", 12.03, 12.50, 2.5, (1.0, 1.1), (0.35, 0.55), captions=[S("あの子には、数字がない。", 2.5)],
        color_mask=MASK),
    cut("N20", 12.40, 12.87, 2.5, (1.7, 1.9), (0.33, 0.42), color_mask=dict(MASK, r=0.4)),
    cut("N21", 12.93, 13.50, 2.5, (1.0, 1.2), (0.5, 0.6), color_mask=dict(MASK, cy=0.62, r=0.36)),
    cut("N22", 13.50, 14.14, 2.5, (1.0, 1.05), (0.55, 0.5), captions=[S("…楽しそうだな。", 2.5)],
        color_mask=dict(MASK, r=0.4),
        badges=[B([[0, 9800]], alpha=[[0, 0.8], [0.8, 0.8], [2.2, 0]], scale=[[0.8, 1.0], [2.2, 1.5]])]),
    cut("N23", 13.95, 14.14, 5.0, (1.4, 1.7), (0.6, 0.32), (0.6, 0.28),
        captions=[S("数字のこと、\n忘れてた。", 5.0, 1.5)], color_mask=dict(MASK, cy=0.45, r=0.5)),
    # 9 画面のこちら側へ（55-60秒）
    cut("N24", 14.20, 15.04, 5.0, (1.0, 1.15), (0.5, 0.5),
        badges=[B([[0, 0], [0.8, 0], [1.8, 1240]], y=0.16, size=120, color="#E0245E",
                  alpha=[[0.3, 0], [0.5, 1]], scale=[[0.3, 0.5], [0.55, 1.2], [0.8, 1.0]])],
        captions=[{"text": "その数字、\n誰のため？", "t0": 2.0, "t1": 5.0, "y": 0.72, "size": 96}]),
]

st, g = {}, 0.0
for x in cuts:
    st[x["id"]] = round(g, 2)
    g += x["dur"]
total = round(g, 2)

base["cuts"] = cuts
base["color"] = {
    "saturation": [[0, 1.15], [20, 1.15], [33, 0.1], [40, 0.0], [60, 0.0]],
    "brightness": [[0, 1.0], [20, 1.0], [40, 0.88], [55, 0.88], [55.01, 0.8], [60, 0.8]],
}
base["audio"] = [
    {"file": "bgm60.wav", "at": 0, "in": 0, "dur": 35, "gain_db": -4, "fade_in": 0.2},
    {"file": "bgm60.wav", "at": 35, "in": 35, "dur": 5, "gain_db": -4, "fade_out": 0.4,
     "af": "acrusher=bits=6:samples=4:mix=0.7,vibrato=f=5:d=0.7"},
    {"file": "bgm60.wav", "at": 40.3, "in": 40.3, "dur": 14.5, "gain_db": -6, "fade_in": 1.0, "fade_out": 1.5},
    {"file": "pico.wav", "at": 0.45, "gain_db": -3},
    {"file": "pico.wav", "at": round(st["N04"] + 1.4, 2), "gain_db": -3},
    *[{"file": "pico.wav", "at": round(st["N06"] + 0.2 + k * 0.25, 2), "gain_db": -6} for k in range(6)],
    {"file": "pico.wav", "at": round(st["N09"] + 1.6, 2), "gain_db": -3},
    {"file": "pico.wav", "at": round(st["N24"] + 1.8, 2), "gain_db": 0},
]
(HERE / "timeline_anime60.json").write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
print("total", total)
