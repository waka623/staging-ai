"""警備スタッフ募集バナー合成スクリプト（1080x1080）。
使い方: python3 make_banner.py photos/photo1.png photos/photo2.png photos/photo3.png

ルール
- フォント: Noto Sans CJK JP の Bold / Regular の2種のみ（apt: fonts-noto-cjk）
- 色: ベース=白 / メイン=紺 / アクセント=黄 の3色のみ
- 文字サイズの優先順位:
    1. 警備スタッフ募集中！（最大）
    2. 日給12,000円〜
    3. 未経験者歓迎 / 週2日〜OK
    4. まずはお気軽にご応募ください（本文）
    5. 社名（最小）
"""
import sys
from PIL import Image, ImageDraw, ImageFont

W = H = 1080
BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

BASE = (255, 255, 255)   # ベース
MAIN = (13, 38, 89)      # メイン（紺）
ACCENT = (255, 210, 0)   # アクセント（黄）

# 文字サイズ（階層）
S_HEAD = 104     # 1
S_WAGE = 92      # 2（数字）
S_WAGE_SUB = 40  #   日給・円〜
S_POINT = 46     # 3
S_BODY = 38      # 4
S_CORP = 28      # 5


def font(size, bold=True):
    return ImageFont.truetype(BOLD if bold else REG, size, index=0)


def tw(d, s, size, bold=True):
    return d.textlength(s, font=font(size, bold))


def put(d, xy, s, size, fill, bold=True, anchor="la"):
    d.text(xy, s, font=font(size, bold), fill=fill, anchor=anchor)


def run(d, x, y, parts, anchor_center=False):
    """parts=[(text,size,fill)] をベースライン y で横に並べる。"""
    total = sum(tw(d, s, sz) for s, sz, _ in parts)
    if anchor_center:
        x -= total / 2
    for s, sz, c in parts:
        put(d, (x, y), s, sz, c, anchor="ls")
        x += tw(d, s, sz)
    return total


def wage(d, x, y, fg, unit, center=False):
    return run(d, x, y, [("日給", S_WAGE_SUB, unit), ("12,000", S_WAGE, fg), ("円〜", S_WAGE_SUB, unit)], center)


def chip(d, x, y, s, bg, fg, pad=26, h=74):
    w = tw(d, s, S_POINT) + pad * 2
    d.rounded_rectangle([x, y, x + w, y + h], h // 2, fill=bg)
    put(d, (x + w / 2, y + h / 2), s, S_POINT, fg, anchor="mm")
    return w


def footer(d):
    y = 940
    d.rectangle([0, y, W, H], fill=MAIN)
    d.rectangle([0, y, W, y + 6], fill=ACCENT)
    put(d, (W // 2, y + 52), "まずはお気軽にご応募ください", S_BODY, BASE, anchor="mm")
    put(d, (W // 2, y + 105), "中央警備保障株式会社", S_CORP, ACCENT, bold=False, anchor="mm")


def load_photo(path):
    im = Image.open(path).convert("RGB")
    s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    return im.resize((W, H), Image.LANCZOS).convert("RGBA")


def overlay(im, draw_fn):
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(ov))
    return Image.alpha_composite(im, ov)


def layout_a(im):
    """人物右・左に白パネル"""
    def panel(od):
        for x in range(640):
            a = 240 if x < 520 else int(240 * (640 - x) / 120)
            od.line([(x, 0), (x, H)], fill=BASE + (a,))
    im = overlay(im, panel); d = ImageDraw.Draw(im)
    put(d, (56, 70), "警備スタッフ", S_HEAD - 22, MAIN)
    # 最重要語「募集中！」を最大に。黄色マーカーで強調
    bb = d.textbbox((56, 160), "募集中！", font=font(S_HEAD + 30))
    d.rectangle([bb[0] - 6, bb[3] - 34, bb[2] + 6, bb[3] + 8], fill=ACCENT)
    put(d, (56, 160), "募集中！", S_HEAD + 30, MAIN)
    d.rounded_rectangle([48, 380, 600, 530], 20, fill=MAIN)
    wage(d, 324, 492, ACCENT, BASE, center=True)
    chip(d, 56, 580, "未経験者歓迎", ACCENT, MAIN)
    chip(d, 56, 680, "週2日〜OK", ACCENT, MAIN)
    footer(d); return im


def layout_b(im):
    """上に紺帯の見出し・空に条件"""
    im = overlay(im, lambda od: od.rectangle([0, 0, W, 210], fill=MAIN + (245,)))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 210, W, 218], fill=ACCENT)
    put(d, (W // 2, 108), "警備スタッフ募集中！", S_HEAD, BASE, anchor="mm")
    c = (240, 440); r = 175
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=ACCENT)
    put(d, (c[0], c[1] - 70), "日給", S_WAGE_SUB, MAIN, anchor="mm")
    put(d, (c[0], c[1] + 10), "12,000", S_WAGE - 8, MAIN, anchor="mm")
    put(d, (c[0], c[1] + 88), "円〜", S_WAGE_SUB, MAIN, anchor="mm")
    chip(d, 60, 680, "未経験者歓迎", MAIN, BASE)
    chip(d, 60, 778, "週2日〜OK", MAIN, BASE)
    footer(d); return im


def layout_c(im):
    """顔を避けて下部に白パネル"""
    im = overlay(im, lambda od: od.rectangle([0, 500, W, 940], fill=BASE + (240,)))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 500, W, 508], fill=ACCENT)
    put(d, (W // 2, 575), "警備スタッフ募集中！", S_HEAD - 8, MAIN, anchor="mm")
    d.rounded_rectangle([140, 650, 940, 780], 20, fill=MAIN)
    wage(d, W / 2, 752, ACCENT, BASE, center=True)
    w1 = tw(d, "未経験者歓迎", S_POINT) + 52
    w2 = tw(d, "週2日〜OK", S_POINT) + 52
    x = (W - (w1 + w2 + 30)) / 2
    chip(d, x, 815, "未経験者歓迎", ACCENT, MAIN)
    chip(d, x + w1 + 30, 815, "週2日〜OK", ACCENT, MAIN)
    footer(d); return im


# ---------- v2: 独創的レイアウト ----------
import math


def footer_slant(d):
    """斜めカットのフッター"""
    d.polygon([(0, 958), (W, 918), (W, H), (0, H)], fill=MAIN)
    d.line([(0, 958), (W, 918)], fill=ACCENT, width=8)
    put(d, (W // 2, 1000), "まずはお気軽にご応募ください", S_BODY, BASE, anchor="mm")
    put(d, (W // 2, 1050), "中央警備保障株式会社", S_CORP, ACCENT, bold=False, anchor="mm")


def shield_pts(x0, y0, w, h, n=40):
    """警備の象徴・盾（エンブレム）形"""
    x1, cx, ym, yb = x0 + w, x0 + w / 2, y0 + h * 0.52, y0 + h
    pts = [(x0, y0 + 30), (cx - 40, y0 + 30), (cx, y0), (cx + 40, y0 + 30), (x1, y0 + 30), (x1, ym)]
    for i in range(1, n + 1):  # 右辺→下の尖り（2次ベジェ）
        t = i / n
        pts.append(((1 - t) ** 2 * x1 + 2 * (1 - t) * t * x1 + t * t * cx,
                    (1 - t) ** 2 * ym + 2 * (1 - t) * t * (yb - h * 0.12) + t * t * yb))
    for i in range(1, n):
        t = i / n
        pts.append(((1 - t) ** 2 * cx + 2 * (1 - t) * t * x0 + t * t * x0,
                    (1 - t) ** 2 * yb + 2 * (1 - t) * t * (yb - h * 0.12) + t * t * ym))
    return pts


def star_pts(cx, cy, r1, r2, n=22):
    return [(cx + (r1 if i % 2 == 0 else r2) * math.cos(math.pi * i / n - math.pi / 2),
             cy + (r1 if i % 2 == 0 else r2) * math.sin(math.pi * i / n - math.pi / 2)) for i in range(2 * n)]


def layout_a2(im):
    """エンブレム（盾）型：警備会社の信頼感をモチーフ化"""
    d = ImageDraw.Draw(im)
    x0, y0, w, h = 40, 40, 580, 720
    d.polygon(shield_pts(x0 - 10, y0 - 10, w + 20, h + 22), fill=BASE)
    d.polygon(shield_pts(x0, y0, w, h), fill=MAIN)
    d.polygon(shield_pts(x0 + 18, y0 + 18, w - 36, h - 34), outline=ACCENT, width=4)
    cx = x0 + w / 2
    put(d, (cx, 150), "警備スタッフ", 74, BASE, anchor="mm")
    put(d, (cx, 280), "募集中！", 128, ACCENT, anchor="mm")
    d.line([(cx - 200, 370), (cx + 200, 370)], fill=BASE, width=3)
    put(d, (cx, 420), "日給", S_WAGE_SUB, BASE, anchor="mm")
    run(d, cx, 545, [("12,000", S_WAGE + 8, BASE), ("円〜", S_WAGE_SUB, BASE)], True)
    w1 = chip(d, 40, 790, "未経験者歓迎", ACCENT, MAIN)
    chip(d, 40 + w1 + 20, 790, "週2日〜OK", ACCENT, MAIN)
    footer_slant(d); return im


def layout_b2(im):
    """交通誘導のバリケード柄の斜め帯＋吹き出し＋星形バッジ"""
    bw, bh, st = 1500, 250, 34
    band = Image.new("RGBA", (bw, bh), (0, 0, 0, 0)); bd = ImageDraw.Draw(band)
    bd.rectangle([0, 0, bw, bh], fill=MAIN)
    for yy in (0, bh - st):  # 上下にゼブラ柄
        bd.rectangle([0, yy, bw, yy + st], fill=ACCENT)
        for x in range(-st, bw + st, st * 2):
            bd.polygon([(x, yy + st), (x + st, yy), (x + st * 2, yy), (x + st, yy + st)], fill=MAIN)
    put(bd, (bw / 2, bh / 2 + 2), "警備スタッフ募集中！", S_HEAD, BASE, anchor="mm")
    band = band.rotate(5, resample=Image.BICUBIC, expand=True)
    im.alpha_composite(band, (int(W / 2 - band.width / 2), 175 - band.height // 2))
    d = ImageDraw.Draw(im)
    # 星形の給与バッジ
    c = (240, 560)
    d.polygon(star_pts(*c, 200, 172), fill=BASE)
    d.polygon(star_pts(*c, 186, 160), fill=ACCENT)
    put(d, (c[0], c[1] - 72), "日給", S_WAGE_SUB, MAIN, anchor="mm")
    put(d, (c[0], c[1] + 8), "12,000", S_WAGE - 6, MAIN, anchor="mm")
    put(d, (c[0], c[1] + 86), "円〜", S_WAGE_SUB, MAIN, anchor="mm")
    # 人物の吹き出し
    bx0, by0, bx1, by1 = 470, 360, 830, 450
    d.polygon([(760, by1 - 4), (830, by1 - 4), (880, 520)], fill=BASE)
    d.rounded_rectangle([bx0, by0, bx1, by1], 45, fill=BASE)
    put(d, ((bx0 + bx1) / 2, (by0 + by1) / 2), "未経験者歓迎！", S_POINT, MAIN, anchor="mm")
    chip(d, 70, 805, "週2日〜OK", MAIN, BASE)
    footer_slant(d); return im


def layout_c2(im):
    """斜めパネル＋チケット型の給与表示（イベント警備モチーフ）"""
    d = ImageDraw.Draw(im)
    d.polygon([(0, 545), (W, 475), (W, H), (0, H)], fill=MAIN)
    d.line([(0, 545), (W, 475)], fill=ACCENT, width=10)
    put(d, (W // 2, 600), "警備スタッフ募集中！", S_HEAD - 8, BASE, anchor="mm")
    # チケット
    tx0, ty0, tx1, ty1 = 150, 670, 930, 810
    d.rounded_rectangle([tx0, ty0, tx1, ty1], 14, fill=ACCENT)
    for x in (tx0, tx1):
        d.ellipse([x - 26, (ty0 + ty1) / 2 - 26, x + 26, (ty0 + ty1) / 2 + 26], fill=MAIN)
    for x in range(tx0 + 40, tx1 - 30, 24):
        d.line([(x, ty0 + 14), (x + 12, ty0 + 14)], fill=MAIN, width=3)
        d.line([(x, ty1 - 14), (x + 12, ty1 - 14)], fill=MAIN, width=3)
    wage(d, W / 2, 775, MAIN, MAIN, center=True)
    w1 = tw(d, "未経験者歓迎", S_POINT) + 52
    w2 = tw(d, "週2日〜OK", S_POINT) + 52
    x = (W - (w1 + w2 + 30)) / 2
    chip(d, x, 835, "未経験者歓迎", BASE, MAIN)
    chip(d, x + w1 + 30, 835, "週2日〜OK", BASE, MAIN)
    d.line([(340, 935), (740, 935)], fill=ACCENT, width=3)
    put(d, (W // 2, 985), "まずはお気軽にご応募ください", S_BODY, BASE, anchor="mm")
    put(d, (W // 2, 1040), "中央警備保障株式会社", S_CORP, ACCENT, bold=False, anchor="mm")
    return im


PALETTES = {"navy": (13, 38, 89), "green": (0, 112, 74)}

if __name__ == "__main__":
    # 使い方: python3 make_banner.py [--color navy|green] [--v2] photo1 photo2 photo3
    args = sys.argv[1:]
    color = "navy"
    if args and args[0] == "--color":
        color, args = args[1], args[2:]
    v2 = bool(args and args[0] == "--v2")
    if v2:
        args = args[1:]
    MAIN = PALETTES[color]
    suffix = ("_v2" if v2 else "") + ("" if color == "navy" else f"_{color}")
    layouts = [layout_a2, layout_b2, layout_c2] if v2 else [layout_a, layout_b, layout_c]
    for i, (fn, p) in enumerate(zip(layouts, args[:3])):
        out = fn(load_photo(p)).convert("RGB")
        name = f"banner_{i + 1}{suffix}.png"
        out.save(name); print("saved", name, out.size)
