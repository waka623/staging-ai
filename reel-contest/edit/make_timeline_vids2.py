"""timeline_vids.json をもとに、参考動画（告知リール）風の編集に寄せた timeline_vids2.json を作る。
- 冒頭: 画面上部に大きな問いかけタイトル
- 各カット: 画面下に主人公の「心の声」テロップ（音声のセリフは無し）
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
cfg = json.loads((HERE / "timeline_vids.json").read_text(encoding="utf-8"))

TITLE = {"text": "もしも、他人の評価が\n頭の上に見えたら？", "y": 0.11, "size": 84}
SUB = {"y": 0.82, "size": 66}
lines = {
    "V01": "え…なにこれ。",
    "V03": "みんなの頭に、数字…？",
    "V04": "俺は…12。",
    "V05": "服を変えたら、500！？",
    "V06": "話しかけられるたびに、\n増えていく。",
    "V08": "映える写真を撮れば、\nもっと。",
    "V09": "このダンス動画…\nウケなさそう。",
    "V10": "…消そう。",
    "V11": "次は、何をすれば増える？",
    "V12": "見られてる。",
    "V13": "数字、数字、数字。",
    "V14": "うるさい…！",
    "V15": "もう、わからない。",
    "V17": "あの子には、数字がない。",
    "V18": "…楽しそうだな。",
}

for c in cfg["cuts"]:
    cid = c["id"]
    if cid in ("V01", "V03", "V04"):
        # 冒頭3カットはタイトルを上部に固定（つなぎ目でちらつかないよう fade 0）
        c["captions"] = [dict(TITLE, t0=0, t1=c["dur"], fade=0)]
        for b in c.get("badges", []):
            if "y" in b:
                b["y"] = 0.30
    if cid in lines:
        c.setdefault("captions", []).append(
            dict(SUB, text=lines[cid], t0=0.05, t1=c["dur"], fade=0.12))

# 参考動画に合わせて頭上カードを大きめに
for c in cfg["cuts"]:
    for b in c.get("badges", []):
        if "crowd" in b:
            b["crowd"]["size"] = int(b["crowd"]["size"] * 1.3)
        elif "size" in b:
            b["size"] = int(b["size"] * 1.5)

(HERE / "timeline_vids2.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
print("ok")
