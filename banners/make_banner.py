"""警備スタッフ募集バナー合成スクリプト。
使い方: python3 make_banner.py [photo1.png photo2.png photo3.png]
写真を省略するとプレースホルダー背景で出力。"""
import sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W = H = 1080
FONT = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"
NAVY = (12, 35, 84); YELLOW = (255, 204, 0); RED = (220, 30, 40); WHITE = (255, 255, 255)

def f(size): return ImageFont.truetype(FONT, size)

def text(d, xy, s, size, fill, stroke=0, sfill=None, anchor="la", bold=True):
    sw = max(stroke, (2 if size >= 40 else 1) if bold else 0)
    d.text(xy, s, font=f(size), fill=fill, anchor=anchor,
           stroke_width=sw, stroke_fill=sfill if stroke else fill)

def load_photo(path, seed):
    if path:
        im = Image.open(path).convert("RGB")
        s = min(im.size); im = im.crop(((im.width-s)//2, (im.height-s)//2, (im.width+s)//2, (im.height+s)//2))
        return im.resize((W, H), Image.LANCZOS)
    # placeholder: 明るい空グラデ＋人物シルエット
    im = Image.new("RGB", (W, H)); d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H; d.line([(0, y), (W, y)], fill=(int(150+80*t), int(200+40*t), 255))
    cx = [760, 800, 540][seed]
    d.ellipse([cx-90, 380, cx+90, 560], fill=(235, 200, 170))
    d.rectangle([cx-115, 330, cx+115, 400], fill=NAVY); d.rectangle([cx-140, 385, cx+140, 410], fill=NAVY)
    d.rounded_rectangle([cx-200, 560, cx+200, 1080], 60, fill=NAVY)
    text(d, (cx, 820), "写真差し替え", 34, WHITE, anchor="mm", bold=False)
    return im

def badge(d, c, r, lines, bg, fg):
    d.ellipse([c[0]-r, c[1]-r, c[0]+r, c[1]+r], fill=bg, outline=WHITE, width=6)
    n = len(lines); step = r*0.55
    for i, (s, size) in enumerate(lines):
        text(d, (c[0], c[1] + (i-(n-1)/2)*step), s, size, fg, anchor="mm")

def footer(d, y=930):
    d.rectangle([0, y, W, H], fill=NAVY)
    d.rectangle([0, y, W, y+8], fill=YELLOW)
    text(d, (W//2, y+50), "まずはお気軽にご応募ください", 46, WHITE, anchor="mm")
    text(d, (W//2, y+112), "中央警備保障株式会社", 34, YELLOW, anchor="mm")

def layout_a(photo):  # 左テキストパネル
    im = photo.copy(); ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    for x in range(620):
        a = 235 if x < 440 else int(235*(620-x)/180)
        od.line([(x, 0), (x, H)], fill=(255, 255, 255, a))
    im = Image.alpha_composite(im.convert("RGBA"), ov); d = ImageDraw.Draw(im)
    d.rectangle([60, 70, 520, 130], fill=NAVY)
    text(d, (290, 100), "施設・交通誘導・イベント", 30, WHITE, anchor="mm", bold=False)
    text(d, (60, 160), "警備スタッフ", 82, NAVY)
    text(d, (60, 260), "募集中！", 120, RED, stroke=6, sfill=WHITE)
    for i, s in enumerate(["未経験者歓迎", "週2日〜OK"]):
        y = 430 + i*95
        d.rounded_rectangle([60, y, 470, y+76], 38, fill=YELLOW)
        text(d, (265, y+38), s, 46, NAVY, anchor="mm")
    text(d, (60, 650), "日給", 48, NAVY)
    text(d, (165, 615), "12,000", 104, RED, stroke=5, sfill=WHITE)
    x = 165 + d.textlength("12,000", font=f(104)) + 12
    text(d, (x, 680), "円〜", 48, NAVY)
    footer(d); return im

def layout_b(photo):  # 上部見出し＋右下円バッジ
    im = photo.convert("RGBA"); ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    od.polygon([(0, 0), (W, 0), (W, 250), (0, 330)], fill=(12, 35, 84, 235))
    im = Image.alpha_composite(im, ov); d = ImageDraw.Draw(im)
    text(d, (60, 50), "未経験者歓迎！", 44, YELLOW)
    text(d, (60, 115), "警備スタッフ募集中！", 92, WHITE)
    badge(d, (220, 520), 170, [("日給", 40), ("12,000", 72), ("円〜", 40)], RED, WHITE)
    badge(d, (190, 790), 120, [("週2日〜", 44), ("OK", 54)], YELLOW, NAVY)
    footer(d); return im

def layout_c(photo):  # 中央下帯＋アイコン行
    im = photo.convert("RGBA"); ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    od.rectangle([0, 40, W, 230], fill=(255, 255, 255, 230))
    od.rectangle([0, 690, W, 930], fill=(255, 255, 255, 235))
    im = Image.alpha_composite(im, ov); d = ImageDraw.Draw(im)
    text(d, (W//2, 100), "警備スタッフ", 78, NAVY, anchor="mm")
    text(d, (W//2, 185), "募集中！", 84, RED, anchor="mm")
    items = [("未経験者", "歓迎"), ("週2日〜", "OK"), ("日給", "12,000円〜")]
    for i, (a, b) in enumerate(items):
        cx = 190 + i*350
        d.rounded_rectangle([cx-165, 715, cx+165, 905], 24, fill=NAVY if i < 2 else RED)
        text(d, (cx, 770), a, 42, YELLOW if i < 2 else WHITE, anchor="mm")
        text(d, (cx, 850), b, 54 if i < 2 else 46, WHITE, anchor="mm")
    footer(d); return im

if __name__ == "__main__":
    paths = sys.argv[1:] + [None]*3
    for i, fn in enumerate([layout_a, layout_b, layout_c]):
        out = fn(load_photo(paths[i], i)).convert("RGB")
        out.save(f"banner_{i+1}.png"); print("saved", f"banner_{i+1}.png", out.size)
