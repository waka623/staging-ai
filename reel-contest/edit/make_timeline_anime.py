"""Google Vids のアニメ風書き出し（vids_anime_v1.mp4・横長 15秒、うち 0〜5秒は白画面）から
timeline_anime.json を作る。素材が約10秒しかないため 0.7倍速で再生して尺をかせぐ。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
base = json.loads((HERE / "timeline.json").read_text(encoding="utf-8"))
F = "vids_anime_v1.mp4"
SP = 0.7
SRC_W = 1920 * 1920 / 1080  # 縦1920に合わせたときの横幅


def cx(center):
    """被写体の横位置（0〜1）から crop_x を求める"""
    return round(min(1, max(0, (center * SRC_W - 540) / (SRC_W - 1080))), 3)


def cut(i, t0, t1, center=0.5, **k):
    src = round(t1 - t0 - 0.06, 3)
    d = {"id": i, "file": F, "in": round(t0 + 0.03, 3), "src_dur": src, "speed": SP,
         "dur": round(src / SP, 2), "crop_x": cx(center)}
    d.update(k)
    return d


def B(vals, **k):
    d = {"x": 0.5, "y": 0.13, "size": 108, "values": vals}
    d.update(k)
    return d


def sub(text, dur):
    return {"text": text, "t0": 0.05, "t1": dur, "fade": 0.12, "y": 0.82, "size": 66}


TITLE = {"text": "もしも、他人の評価が\n頭の上に見えたら？", "y": 0.11, "size": 84}

cuts = [
    cut("A01", 5.0, 5.933, 0.55),
    cut("A02", 5.933, 7.0, 0.6),
    cut("A03", 7.0, 7.967, 0.6),
    cut("A04", 7.967, 9.0, 0.45),
    cut("A05", 9.0, 10.0, 0.35),
    cut("A06", 10.0, 11.1, 0.3),
    cut("A07", 11.1, 12.0, 0.5),
    cut("A08", 12.0, 12.9, 0.35),
    cut("A09", 12.9, 14.167, 0.55),
    cut("A10", 14.167, 15.05, 0.5),
]
c = {x["id"]: x for x in cuts}

c["A01"].update(captions=[dict(TITLE, t0=0, t1=c["A01"]["dur"], fade=0), sub("え…なにこれ。", c["A01"]["dur"])],
                badges=[B([[0, 0]], x=0.42, y=0.205, size=90, alpha=[[0.15, 0], [0.3, 1]], scale=[[0.15, 0.6], [0.35, 1.2], [0.55, 1.0]])])
c["A02"].update(captions=[dict(TITLE, t0=0, t1=c["A02"]["dur"], fade=0.15), sub("服を変えたら、500！？", c["A02"]["dur"])],
                badges=[B([[0, 12], [0.5, 12], [0.9, 500]], y=0.30, scale=[[0.8, 1], [0.9, 1.3], [1.1, 1]])])
c["A03"].update(captions=[sub("話しかけられるたびに、\n増えていく。", c["A03"]["dur"])],
                badges=[B([[0, 500], [0.2, 500], [1.2, 2000]],
                          confetti={"t0": 0.2, "dur": 1.1, "n": 16, "seed": 4, "texts": ["+1", "+3", "+10", "♥"]})])
c["A04"].update(captions=[sub("映える写真を撮れば、\nもっと。", c["A04"]["dur"])],
                badges=[B([[0, 2000], [0.4, 2000], [1.1, 9800]], scale=[[1.0, 1], [1.15, 1.35], [1.4, 1]],
                          confetti={"t0": 1.1, "dur": 0.4, "n": 50, "seed": 5})])
c["A05"].update(captions=[sub("このダンス動画…\nウケなさそう。", c["A05"]["dur"])],
                badges=[B([[0, 9800]], blink={"t0": 0.2, "t1": 1.4, "hz": 5, "color": "#FF2A2A"},
                          shake={"t0": 0.2, "t1": 1.4, "px": 6})])
c["A06"].update(captions=[sub("次は、何をすれば増える？", c["A06"]["dur"])],
                badges=[B([[0, 9800]], size=90, alpha=[[0, 0.85]])])
c["A07"].update(captions=[sub("うるさい…！", c["A07"]["dur"])],
                badges=[{"crowd": {"n": 8, "region": [0.08, 0.06, 0.92, 0.40], "min": 2000, "max": 90000,
                                   "size": 72, "seed": 8},
                         "center": [0.5, 0.5], "converge": [[0, 0], [1.3, 0.25]], "scale": [[0, 1.0], [1.3, 1.6]]},
                        B([[0, 9800]], y=0.55, size=96, shake={"t0": 0, "t1": 1.3, "px": 18})])
c["A08"].update(captions=[sub("あの子には、数字がない。", c["A08"]["dur"])],
                color_mask={"cx": 0.5, "cy": 0.55, "r": 0.28, "soft": 0.14, "sat": 1.0})
c["A09"].update(captions=[sub("…楽しそうだな。", c["A09"]["dur"])],
                color_mask={"cx": 0.5, "cy": 0.6, "r": 0.34, "soft": 0.16, "sat": 1.0},
                badges=[B([[0, 9800]], size=96, alpha=[[0, 0.8], [0.4, 0.8], [1.3, 0]], scale=[[0.4, 1.0], [1.3, 1.5]])])
c["A10"].update(dur=4.0,
                badges=[B([[0, 0], [0.6, 0], [1.4, 1240]], y=0.16, size=120, color="#E0245E",
                          alpha=[[0.2, 0], [0.4, 1]], scale=[[0.2, 0.5], [0.45, 1.2], [0.7, 1.0]])],
                captions=[{"text": "その数字、\n誰のため？", "t0": 1.6, "t1": 4.0, "y": 0.72, "size": 96}])

s, g = {}, 0.0
for x in cuts:
    s[x["id"]] = round(g, 2)
    g += x["dur"]
total = round(g, 2)

base["cuts"] = cuts
base["color"] = {
    "saturation": [[0, 1.15], [s["A04"] + 1.0, 1.15], [s["A07"], 0.1], [s["A08"], 0.0], [total, 0.0]],
    "brightness": [[0, 1.0], [s["A05"], 1.0], [s["A07"], 0.88], [s["A10"], 0.88],
                   [s["A10"] + 0.01, 0.8], [total, 0.8]],
}
base["audio"] = [
    {"file": "vids_anime_audio.wav", "at": 0, "in": 0, "dur": s["A10"], "gain_db": -4,
     "fade_in": 0.1, "fade_out": 0.8},
    {"file": "pico.wav", "at": 0.2, "gain_db": -3},
    {"file": "pico.wav", "at": round(s["A02"] + 0.9, 2), "gain_db": -3},
    *[{"file": "pico.wav", "at": round(s["A03"] + 0.2 + k * 0.2, 2), "gain_db": -6} for k in range(5)],
    {"file": "pico.wav", "at": round(s["A04"] + 1.1, 2), "gain_db": -3},
    {"file": "pico.wav", "at": round(s["A10"] + 1.4, 2), "gain_db": 0},
]
(HERE / "timeline_anime.json").write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
print("total", total, s)
