#!/usr/bin/env python3
"""リール動画の編集スクリプト。

timeline.json の指示どおりに、クリップの切り出し → 色の調整 → 頭上の数字・テロップの合成 →
音の配置 → 書き出し までを行う。

使い方:
  python3 build.py                     # clips/ と audio/ の素材で本番書き出し
  python3 build.py --placeholder       # テスト用の仮素材（make_placeholders.py で作成）で書き出し
  python3 build.py --only C03 C05      # 指定したカットだけ作り直す（確認用）
  python3 build.py --stills            # 書き出し後に確認用の静止画（1秒ごと）も作る
"""
import argparse
import json
import math
import random
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent


# ---------------------------------------------------------------- 共通の小道具
def lerp_keys(keys, t, default=None):
    """[[t, v], ...] を t で直線補間する。keys が無ければ default。"""
    if not keys:
        return default
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            if t1 == t0:
                return v1
            a = (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * a
    return keys[-1][1]


def ease_keys(keys, t):
    """数字のカウントアップ用。区間ごとに ease-out で補間する。"""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            a = 0 if t1 == t0 else (t - t0) / (t1 - t0)
            a = 1 - (1 - a) ** 3
            return v0 + (v1 - v0) * a
    return keys[-1][1]


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stderr[-3000:])
        raise SystemExit(f"ffmpeg が失敗しました: {' '.join(cmd[:6])} ...")
    return r


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


# ---------------------------------------------------------------- 数字（バッジ）
class BadgeRenderer:
    def __init__(self, font_path, style):
        self.font_path = font_path
        self.style = style
        self.cache = {}

    def image(self, text, size, color, tail=False, icon=False, label=None):
        key = (text, size, color, tail, icon, label)
        if key in self.cache:
            return self.cache[key]
        font = ImageFont.truetype(str(self.font_path), size)
        l, t, r, b = font.getbbox(text)
        tw, th = r - l, b - t
        px, py = int(size * 0.45), int(size * 0.28)
        iw = int(th * 0.95) if icon else 0          # 人のアイコンの幅
        ig = int(size * 0.2) if icon else 0         # アイコンと数字のすき間
        lfont = ImageFont.truetype(str(self.font_path), max(10, int(size * 0.36))) if label else None
        if label:
            ll, lt, lr, lb = lfont.getbbox(label)
            lw, lh = lr - ll, lb - lt
        else:
            lw = lh = 0
        lgap = int(size * 0.12) if label else 0
        w = max(tw + iw + ig, lw) + px * 2
        h = th + lh + lgap + py * 2
        ox = (w - px * 2 - (tw + iw + ig)) // 2      # 数字の行を中央に
        oy = lh + lgap
        pad = int(size * 0.5)  # 光彩のぶんの余白
        tl = int(size * 0.42) if tail else 0  # しっぽの長さ
        img = Image.new("RGBA", (w + pad * 2, h + pad * 2 + tl), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        bg = tuple(self.style["pill_rgba"])
        radius = int(h * self.style.get("radius_ratio", 0.5))
        if self.style.get("shadow"):
            # 札の下に落ちる影
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
            o = max(2, size // 14)
            ImageDraw.Draw(sh).rounded_rectangle([pad + o, pad + o, pad + w + o, pad + h + o],
                                                 radius=radius, fill=(0, 0, 0, 110))
            img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(size * 0.08)))
            d = ImageDraw.Draw(img)
        border = self.style.get("border_rgba")
        bw = max(2, size // 18) if border else 0
        cxm = pad + w / 2
        tri = [(cxm - size * 0.28, pad + h - bw), (cxm + size * 0.28, pad + h - bw), (cxm, pad + h + tl)]
        if tail and border:
            d.polygon([(tri[0][0] - bw, tri[0][1]), (tri[1][0] + bw, tri[1][1]), (cxm, tri[2][1] + bw * 1.6)],
                      fill=tuple(border))
        d.rounded_rectangle([pad, pad, pad + w, pad + h], radius=radius, fill=bg,
                            outline=tuple(border) if border else None, width=bw)
        if tail:
            d.polygon(tri, fill=bg)
        img.info["tip"] = (int(cxm), pad + h + tl)
        rgb = hex_rgb(color)
        if label:
            d.text((pad + (w - lw) // 2 - ll, pad + py - lt), label, font=lfont, fill=(110, 110, 110, 255))
        if icon:
            x0, y0 = pad + px + ox, pad + py + oy
            r0 = th * 0.24
            d.ellipse([x0 + iw / 2 - r0, y0 + th * 0.04, x0 + iw / 2 + r0, y0 + th * 0.04 + r0 * 2], fill=rgb + (255,))
            d.chord([x0 + iw * 0.06, y0 + th * 0.58, x0 + iw * 0.94, y0 + th * 1.42], 180, 360, fill=rgb + (255,))
        tx, ty = pad + px + ox + iw + ig - l, pad + py + oy - t
        if self.style.get("glow", True):
            # 光彩
            glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(glow).text((tx, ty), text, font=font, fill=rgb + (200,))
            glow = glow.filter(ImageFilter.GaussianBlur(size * 0.18))
            img = Image.alpha_composite(img, glow)
        ImageDraw.Draw(img).text((tx, ty), text, font=font, fill=rgb + (255,))
        self.cache[key] = img
        return img


def expand_crowds(badges, seed_base=0):
    """{"crowd": {...}} を、ランダムな位置と値を持つ複数のバッジに展開する。"""
    out = []
    for i, b in enumerate(badges):
        c = b.get("crowd")
        if not c:
            out.append(b)
            continue
        rnd = random.Random(c.get("seed", seed_base + i))
        x0, y0, x1, y1 = c["region"]
        for k in range(c["n"]):
            v = int(math.exp(rnd.uniform(math.log(c["min"]), math.log(c["max"]))))
            appear = c.get("appear", 0) + rnd.uniform(0, c.get("stagger", 0))
            nb = {k2: v2 for k2, v2 in b.items() if k2 != "crowd"}
            nb.update({
                "x": rnd.uniform(x0, x1), "y": rnd.uniform(y0, y1),
                "values": [[0, v]],
                "size": int(c.get("size", 36) * rnd.uniform(0.8, 1.2)),
                "alpha": [[appear, 0], [appear + 0.25, 1]] if "alpha" not in b else b["alpha"],
            })
            out.append(nb)
    return out


def draw_badges(canvas, badges, t, renderer, W, H):
    for b in badges:
        if "values" in b:
            v = ease_keys(b["values"], t)
            text = b.get("prefix", "") + f"{int(round(v)):,}"
        else:
            text = b["text"]
        alpha = lerp_keys(b.get("alpha"), t, 1.0)
        if alpha <= 0.01:
            continue
        color = b.get("color", renderer.style.get("text_color", "#FFFFFF"))
        bl = b.get("blink")
        if bl and bl["t0"] <= t <= bl["t1"]:
            if int((t - bl["t0"]) * bl.get("hz", 4) * 2) % 2 == 0:
                color = bl.get("color", "#FF2A2A")
        scale = lerp_keys(b.get("scale"), t, 1.0)
        x, y = b["x"], b["y"]
        if "path" in b:
            x = lerp_keys([[p[0], p[1]] for p in b["path"]], t)
            y = lerp_keys([[p[0], p[2]] for p in b["path"]], t)
        conv = lerp_keys(b.get("converge"), t, 0.0)
        if conv:
            cx, cy = b.get("center", [0.5, 0.5])
            x, y = x + (cx - x) * conv, y + (cy - y) * conv
        sx = sy = 0
        sh = b.get("shake")
        if sh and sh.get("t0", 0) <= t <= sh.get("t1", 1e9):
            sx = math.sin(t * 53.1) * sh["px"]
            sy = math.cos(t * 47.3) * sh["px"]
        tail = b.get("tail", False)
        img = renderer.image(text, max(8, int(b.get("size", 64) * scale)), color, tail,
                             b.get("icon", False), b.get("label"))
        tip = img.info.get("tip")
        mist = b.get("mist")
        drift = 0
        if mist:
            mp = min(max((t - mist["t0"]) / (mist["t1"] - mist["t0"]), 0.0), 1.0)
            if mp > 0:
                img, tip, drift = mist_effect(img, tip, mp, b.get("size", 64) * scale, t)
        if alpha < 1:
            a = img.getchannel("A").point(lambda p: int(p * alpha))
            img = img.copy()
            img.putalpha(a)
        if tail:
            bob = math.sin(t * 2.4) * H * 0.003
            cx, cy = int(x * W + sx - tip[0]), int(y * H + sy + bob - tip[1] - drift)
            cy = max(cy, int(-H * 0.005))  # 画面の上にはみ出す場合は下げる（頭に少し重なる）
            pad_x = int(img.width * 0.12)
            cx = min(max(cx, -pad_x), W - img.width + pad_x)  # 左右にはみ出さない
        else:
            cx, cy = int(x * W + sx - img.width / 2), int(y * H + sy - img.height / 2)
        canvas.paste(img, (cx, cy), img)

        cf = b.get("confetti")
        if cf and t >= cf["t0"]:
            draw_confetti(canvas, cf, t - cf["t0"], x * W, y * H, renderer)


def draw_fx(img, fx, t, W, H):
    """ハッと気づく演出：集中線と白いフラッシュ"""
    if not fx:
        return
    sl = fx.get("speedlines")
    if sl and sl["t0"] <= t <= sl["t1"]:
        a = lerp_keys(sl.get("alpha"), t, 1.0)
        rnd = random.Random(int(t * 12))  # 1秒に12回ゆらす（アニメの集中線らしく）
        cx, cy = sl.get("cx", 0.5) * W, sl.get("cy", 0.4) * H
        R = math.hypot(W, H)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        col = tuple(sl.get("color", (20, 20, 20)))
        for _ in range(sl.get("n", 90)):
            ang = rnd.uniform(0, math.tau)
            r0 = rnd.uniform(sl.get("r_in", 0.32), sl.get("r_in", 0.32) + 0.22) * min(W, H)
            wd = rnd.uniform(0.004, 0.016)
            ca, sa = math.cos(ang), math.sin(ang)
            pa, pb = math.cos(ang + wd), math.sin(ang + wd)
            pc, pd_ = math.cos(ang - wd), math.sin(ang - wd)
            d.polygon([(cx + ca * r0, cy + sa * r0), (cx + pa * R, cy + pb * R), (cx + pc * R, cy + pd_ * R)],
                      fill=col + (int(220 * a),))
        img.alpha_composite(ov)
    fl = fx.get("flash")
    if fl:
        a = lerp_keys(fl, t, 0.0)
        if a > 0.01:
            img.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, int(255 * a))))


def mist_effect(img, tip, p, size, t):
    """もやのようにぼやけ、上へ流れながら薄れていく"""
    m = int(size * 1.6)
    big = Image.new("RGBA", (img.width + m * 2, img.height + m * 2), (0, 0, 0, 0))
    e = p * p * (3 - 2 * p)
    # 本体：だんだんぼやけて薄くなる
    core = img.filter(ImageFilter.GaussianBlur(size * 0.22 * e)) if e > 0.02 else img
    core = core.copy()
    core.putalpha(core.getchannel("A").point(lambda v: int(v * (1 - e * 0.85))))
    big.alpha_composite(core, (m, m))
    # 立ちのぼる煙の筋：上へずれた半透明のぼかしを重ねる
    for k in range(4):
        dy = int(size * (0.35 + 0.35 * k) * e)
        dx = int(math.sin(t * 1.7 + k * 1.9) * size * 0.25 * e)
        g = img.filter(ImageFilter.GaussianBlur(size * (0.25 + 0.12 * k) * max(e, 0.1)))
        g.putalpha(g.getchannel("A").point(lambda v, k=k: int(v * 0.45 * e * (1 - e) * 1.8 / (k + 1))))
        big.alpha_composite(g, (m + dx, max(0, m - dy)))
    return big, (tip[0] + m, tip[1] + m), size * 0.5 * e


def draw_confetti(canvas, cf, dt, ox, oy, renderer):
    life = cf.get("dur", 1.6)
    if dt > life:
        return
    rnd = random.Random(cf.get("seed", 7))
    for _ in range(cf.get("n", 40)):
        ang = rnd.uniform(-math.pi, 0)  # 上方向へ散る
        spd = rnd.uniform(500, 1300)
        vx, vy = math.cos(ang) * spd, math.sin(ang) * spd
        g = 1800
        px = ox + vx * dt
        py = oy + vy * dt + 0.5 * g * dt * dt
        txt = rnd.choice(cf.get("texts", ["+1", "+12", "+48", "+120", "+300", "♥"]))
        col = rnd.choice(cf.get("colors", renderer.style.get("confetti_colors", ["#FFFFFF", "#FFD84A", "#FF6FA8", "#59D8FF"])))
        img = renderer.image(txt, rnd.randint(22, 40), col)
        a = max(0.0, 1 - dt / life)
        img = img.copy()
        img.putalpha(img.getchannel("A").point(lambda p: int(p * a)))
        canvas.paste(img, (int(px - img.width / 2), int(py - img.height / 2)), img)


# ---------------------------------------------------------------- テロップ
def draw_captions(canvas, caps, t, font_path, W, H, cache):
    for c in caps:
        if not (c["t0"] <= t <= c["t1"]):
            continue
        fade = c.get("fade", 0.3)
        a = min(1.0, (t - c["t0"]) / fade if fade else 1, (c["t1"] - t) / fade if fade else 1)
        key = (c["text"], c.get("size", 72))
        if key not in cache:
            font = ImageFont.truetype(str(font_path), c.get("size", 72))
            tmp = Image.new("RGBA", (W, H // 2), (0, 0, 0, 0))
            d = ImageDraw.Draw(tmp)
            if c.get("band_rgba"):
                bh = int(c.get("band_h", 0.08) * H)
                d.rectangle([0, H // 4 - bh // 2, W, H // 4 + bh // 2], fill=tuple(c["band_rgba"]))
            d.multiline_text((W // 2, H // 4), c["text"], font=font, fill=(255, 255, 255, 255),
                             anchor="mm", align="center", spacing=int(c.get("size", 72) * 0.35),
                             stroke_width=max(3, c.get("size", 72) // 14), stroke_fill=(0, 0, 0, 230))
            cache[key] = tmp
        img = cache[key]
        if a < 1:
            img = img.copy()
            img.putalpha(img.getchannel("A").point(lambda p: int(p * a)))
        canvas.paste(img, (0, int(c.get("y", 0.7) * H - H // 4)), img)


# ---------------------------------------------------------------- 色
def grade(frame, gt, cut, color_cfg, mask_cache):
    """frame: HxWx3 uint8。gt: 作品全体での経過秒。"""
    f = frame.astype(np.float32)
    sat = lerp_keys(color_cfg["saturation"], gt, 1.0)
    bri = lerp_keys(color_cfg.get("brightness"), gt, 1.0)
    gray = (f[..., 0] * 0.299 + f[..., 1] * 0.587 + f[..., 2] * 0.114)[..., None]
    m = cut.get("color_mask")
    if m:
        H, W = frame.shape[:2]
        key = (cut["id"], W, H)
        if key not in mask_cache:
            yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
            d = np.sqrt(((xx / W - m["cx"]) * W / H) ** 2 + (yy / H - m["cy"]) ** 2)
            r, soft = m.get("r", 0.25), m.get("soft", 0.12)
            mask_cache[key] = np.clip((r + soft - d) / soft, 0, 1)[..., None]
        mk = mask_cache[key]
        s = sat + (m.get("sat", 1.0) - sat) * mk
    else:
        s = sat
    out = gray + (f - gray) * s
    out *= bri
    return np.clip(out, 0, 255).astype(np.uint8)


def blur_region(img, br, W, H):
    x0, y0, x1, y1 = [int(v * (W if i % 2 == 0 else H)) for i, v in enumerate(br["box"])]
    region = img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(br.get("radius", 20)))
    mask = Image.new("L", region.size, 0)
    ImageDraw.Draw(mask).ellipse([0, 0, region.width, region.height], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(br.get("radius", 20)))
    img.paste(region, (x0, y0), mask)


# ---------------------------------------------------------------- カットの書き出し

def toonify(rgb, opt):
    """実写フレームをアニメ（セル画）風にする：平滑化＋明るさの段階化＋輪郭線。"""
    import cv2
    h, w = rgb.shape[:2]
    sm = cv2.resize(rgb, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    for _ in range(opt.get("smooth", 4)):
        sm = cv2.bilateralFilter(sm, 9, 45, 7)
    sm = cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR)
    hsv = cv2.cvtColor(sm, cv2.COLOR_RGB2HSV).astype(np.float32)
    L = opt.get("levels", 5)
    q = hsv[..., 2] / 255.0 * L
    f = np.clip((q - np.floor(q) - 0.35) / 0.3, 0, 1)
    f = f * f * (3 - 2 * f)
    hsv[..., 2] = np.clip((np.floor(q) + f) / L * 255 * 1.05 + 8, 0, 255)
    hsv[..., 1] = np.clip(hsv[..., 1] * opt.get("sat", 1.25), 0, 255)
    sm = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2RGB).astype(np.float32)
    g = cv2.medianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), 9)
    e = 255 - cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY,
                                    opt.get("edge_block", 15), opt.get("edge_c", 6))
    e = cv2.GaussianBlur(e, (3, 3), 0).astype(np.float32)[..., None] / 255 * opt.get("edge", 0.7)
    return np.clip(sm * (1 - e) + sm * 0.2 * e, 0, 255).astype(np.uint8)



def kb_map(kb, u, SW, SH, W, H):
    """kb の切り出し：画面上の座標 = (元映像の座標 - (x0, y0)) * s"""
    e = u * u * (3 - 2 * u) if kb.get("ease", True) else u
    z0, z1 = kb.get("z", [1.0, 1.0])
    (ax, ay), (bx, by) = kb.get("c", [[0.5, 0.5], [0.5, 0.5]])
    z = z0 + (z1 - z0) * e
    ch = SH / z
    cw = ch * W / H
    cx = min(max((ax + (bx - ax) * e) * SW, cw / 2), SW - cw / 2)
    cy = min(max((ay + (by - ay) * e) * SH, ch / 2), SH - ch / 2)
    return H / ch, cx - cw / 2, cy - ch / 2


def place_anchors(badges, kb, u, t, SW, SH, W, H):
    s, x0, y0 = kb_map(kb, u, SW, SH, W, H)
    for b in badges:
        a = b.get("anchor")
        if not a:
            continue
        if isinstance(a[0], list):  # [[t, x, y], ...]
            ax = lerp_keys([[k[0], k[1]] for k in a], t)
            ay = lerp_keys([[k[0], k[2]] for k in a], t)
        else:
            ax, ay = a
        if b.get("head_h"):  # 頭の見かけの大きさに合わせて札の大きさを決める
            b["size"] = int(min(b.get("max_size", 110), max(b.get("min_size", 46), b["head_h"] * SH * s * b.get("size_ratio", 0.42))))
        b["x"] = (ax * SW - x0) * s / W
        b["y"] = (ay * SH - y0) * s / H - b.get("gap", 0.008)


def kb_frame(src, kb, u, W, H):
    """kb = {"z": [z0, z1], "c": [[x0, y0], [x1, y1]]}（c は元映像上の中心位置 0〜1）。
    z=1 で元映像の高さいっぱいを縦長に切り出す。u は 0〜1 の進み具合。"""
    import cv2
    SH, SW = src.shape[:2]
    e = u * u * (3 - 2 * u) if kb.get("ease", True) else u
    z0, z1 = kb.get("z", [1.0, 1.0])
    (x0, y0), (x1, y1) = kb.get("c", [[0.5, 0.5], [0.5, 0.5]])
    z = z0 + (z1 - z0) * e
    ch = SH / z
    cw = ch * W / H
    cx = min(max((x0 + (x1 - x0) * e) * SW, cw / 2), SW - cw / 2)
    cy = min(max((y0 + (y1 - y0) * e) * SH, ch / 2), SH - ch / 2)
    s = H / ch
    M = np.float32([[s, 0, -(cx - cw / 2) * s], [0, s, -(cy - ch / 2) * s]])
    return cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def render_cut(cut, gstart, cfg, clips_dir, tmp_dir, renderer, tail=0.0):
    """tail: 次のカットと重ねて溶け合わせるため、カットの後ろに余分に作る秒数"""
    W, H, fps = cfg["width"], cfg["height"], cfg["fps"]
    dur = cut["dur"]
    nframes = int(round((dur + tail) * fps))
    src = clips_dir / cut["file"]
    out = tmp_dir / f"{cut['id']}.mp4"

    kb = cut.get("kb")
    if src.exists() and kb:
        # カメラワーク（寄り・パン）付き：元の解像度で読み込み、1フレームずつ切り出して拡大する
        SW, SH = map(int, subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip().split(","))
        sp = cut.get("speed", 1.0)
        mi = (f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,"
              if cut.get("interp") and sp < 1.0 else "")
        pre = ""
        if cut.get("loop") == "pingpong":
            # 止め絵にせず、行って戻ってをくり返して表情やしぐさを動かし続ける
            n = max(2, int(round(cut["src_dur"] * fps)))
            k = int(math.ceil((dur + tail) * sp * fps / (2 * n))) + 1
            pre = (f"fps={fps},split[pa][pb];[pb]reverse[pr];[pa][pr]concat=n=2:v=1:a=0,"
                   f"loop=loop={k}:size={2 * n}:start=0,setpts=N/({fps}*TB),")
        vf = (pre + (f"setpts=PTS/{sp}," if sp != 1.0 else "") + mi +
              f"fps={fps},tpad=stop_mode=clone:stop_duration={dur + tail}")
        lim = ["-t", str(cut["src_dur"])] if cut.get("src_dur") else []
        dec = ["ffmpeg", "-v", "error", "-ss", str(cut.get("in", 0)), *lim, "-i", str(src),
               "-vf", vf, "-frames:v", str(nframes), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    elif src.exists():
        z = cut.get("zoom", 1.0)
        sp = cut.get("speed", 1.0)
        vf = ((f"setpts=PTS/{sp}," if sp != 1.0 else "") + f"fps={fps},scale={round(W*z/2)*2}:{round(H*z/2)*2}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H}:(iw-{W})*{cut.get('crop_x', 0.5)}:(ih-{H})*{cut.get('crop_y', 0.5)},"
              f"tpad=stop_mode=clone:stop_duration={dur}")
        lim = ["-t", str(cut["src_dur"])] if cut.get("src_dur") else []
        dec = ["ffmpeg", "-v", "error", "-ss", str(cut.get("in", 0)), *lim, "-i", str(src),
               "-vf", vf, "-frames:v", str(nframes), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    else:
        print(f"  ! {src} が無いため、{cut['id']} は黒い画面で仮作成します")
        dec = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x202020:s={W}x{H}:r={fps}",
               "-frames:v", str(nframes), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]

    enc = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", str(out)]

    pd = subprocess.Popen(dec, stdout=subprocess.PIPE)
    pe = subprocess.Popen(enc, stdin=subprocess.PIPE)
    badges = expand_crowds(cut.get("badges", []))
    caps = cut.get("captions", [])
    mask_cache, cap_cache = {}, {}
    fsize = (SW * SH * 3) if (src.exists() and kb) else W * H * 3
    last = None
    for i in range(nframes):
        buf = pd.stdout.read(fsize)
        if len(buf) < fsize:
            buf = last if last is not None else bytes(fsize)
        last = buf
        t = i / fps
        if src.exists() and kb:
            frame = kb_frame(np.frombuffer(buf, np.uint8).reshape(SH, SW, 3), kb, min(t / dur, 1.0), W, H)
        else:
            frame = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        if cfg.get("toon"):
            frame = toonify(np.ascontiguousarray(frame), cfg["toon"])
        frame = grade(frame, gstart + t, cut, cfg["color"], mask_cache)
        img = Image.fromarray(frame).convert("RGBA")
        br = cut.get("blur")
        if br and br.get("enabled"):
            blur_region(img, br, W, H)
        if src.exists() and kb:
            place_anchors(badges, kb, min(t / dur, 1.0), t, SW, SH, W, H)
        draw_badges(img, badges, t, renderer, W, H)
        draw_fx(img, cut.get("fx"), t, W, H)
        draw_captions(img, caps, t, HERE / cfg["font_caption"], W, H, cap_cache)
        pe.stdin.write(img.convert("RGB").tobytes())
    pd.stdout.close()
    pd.wait()
    pe.stdin.close()
    if pe.wait() != 0:
        raise SystemExit(f"{cut['id']} の書き出しに失敗しました")
    return out


# ---------------------------------------------------------------- 音
def build_audio(cfg, audio_dir, total, out_path):
    inputs, chains, labels = [], [], []
    for cue in cfg["audio"]:
        src = audio_dir / cue["file"]
        if not src.exists():
            print(f"  ! 音声 {src} が無いため、{cue['at']}秒の音を省きます")
            continue
        idx = len(labels)
        inputs += ["-i", str(src)]
        f = [f"atrim=start={cue.get('in', 0)}" + (f":duration={cue['dur']}" if cue.get("dur") else ""),
             "asetpts=PTS-STARTPTS", "aresample=48000", "aformat=channel_layouts=stereo"]
        if cue.get("af"):
            f.append(cue["af"])
        if cue.get("fade_in"):
            f.append(f"afade=t=in:d={cue['fade_in']}")
        if cue.get("fade_out") and cue.get("dur"):
            f.append(f"afade=t=out:st={cue['dur'] - cue['fade_out']}:d={cue['fade_out']}")
        f.append(f"volume={cue.get('gain_db', 0)}dB")
        ms = int(cue["at"] * 1000)
        f.append(f"adelay={ms}|{ms}")
        chains.append(f"[{idx}:a]{','.join(f)}[a{idx}]")
        labels.append(f"[a{idx}]")
    if not labels:
        run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
             "-t", str(total), "-c:a", "pcm_s16le", str(out_path)])
        return
    # 無音の土台を最初に入れて、全体の長さを total にそろえる
    inputs += ["-f", "lavfi", "-t", str(total), "-i", "anullsrc=r=48000:cl=stereo"]
    base = len(labels)
    mix = (";".join(chains) + f";[{base}:a]anull[base];"
           f"[base]{''.join(labels)}amix=inputs={len(labels) + 1}:normalize=0:duration=first,"
           f"atrim=duration={total},loudnorm=I={cfg.get('loudness_lufs', -14)}:TP=-1.5:LRA=11,"
           f"aresample=48000[out]")
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", mix, "-map", "[out]",
         "-c:a", "pcm_s16le", str(out_path)])


# ---------------------------------------------------------------- 本体
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeline", default=str(HERE / "timeline.json"))
    ap.add_argument("--placeholder", action="store_true", help="テスト用の仮素材を使う")
    ap.add_argument("--only", nargs="*", help="作り直すカットID（他は前回の結果を使う）")
    ap.add_argument("--stills", action="store_true", help="確認用の静止画を書き出す")
    a = ap.parse_args()

    cfg = json.loads(Path(a.timeline).read_text(encoding="utf-8"))
    clips_dir = HERE / ("placeholder/clips" if a.placeholder else "clips")
    audio_dir = HERE / ("placeholder/audio" if a.placeholder else "audio")
    out_dir = HERE / "out"
    tmp_dir = out_dir / ("tmp_placeholder" if a.placeholder else "tmp")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    renderer = BadgeRenderer(HERE / cfg["font_badge"], cfg["badge_style"])

    total = round(sum(c["dur"] for c in cfg["cuts"]), 3)
    limit = cfg.get("max_seconds", 60)
    if total > limit:
        raise SystemExit(f"合計 {total} 秒が上限 {limit} 秒を超えています")
    print(f"合計 {total} 秒 / {len(cfg['cuts'])} カット")

    cuts = cfg["cuts"]
    dxf = cfg.get("xfade", 0.0)
    # 各カットの入り方：次のカットの "trans"（秒）だけ前のカットを長めに作って重ねる
    trans = [0.0] + [float(c.get("trans", dxf)) for c in cuts[1:]]
    parts, g = [], 0.0
    for i, cut in enumerate(cuts):
        tail = trans[i + 1] if i + 1 < len(cuts) else 0.0
        p = tmp_dir / f"{cut['id']}.mp4"
        if a.only is None or cut["id"] in a.only or not p.exists():
            print(f"- {cut['id']} ({g:.1f}〜{g + cut['dur']:.1f}秒) を作成中")
            p = render_cut(cut, g, cfg, clips_dir, tmp_dir, renderer, tail)
        parts.append(p)
        g += cut["dur"]

    video = tmp_dir / "video.mp4"
    if any(trans):
        # なめらかな場面転換：前のカットの余分な尾と次のカットの頭を溶け合わせる
        inputs, fc, prev, g = [], [], "[0:v]", 0.0
        for i, p in enumerate(parts):
            inputs += ["-i", str(p)]
        for i in range(1, len(parts)):
            g += cuts[i - 1]["dur"]
            d = trans[i]
            out = f"[x{i}]"
            if d > 0:
                kind = cuts[i].get("trans_type", "fade")
                fc.append(f"{prev}[{i}:v]xfade=transition={kind}:duration={d}:offset={round(g, 3)}{out}")
            else:
                fc.append(f"{prev}trim=duration={round(g, 3)}[t{i}];[t{i}][{i}:v]concat=n=2:v=1:a=0{out}")
            prev = out
        run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(fc), "-map", prev,
             "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", str(video)])
    else:
        lst = tmp_dir / "concat.txt"
        lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts), encoding="utf-8")
        run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video)])

    print("- 音を作成中")
    audio = tmp_dir / "audio.wav"
    build_audio(cfg, audio_dir, total, audio)

    name = "reel_placeholder.mp4" if a.placeholder else "reel.mp4"
    final = out_dir / name
    run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(audio),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
         "-t", str(total), "-movflags", "+faststart", str(final)])
    d = probe_duration(final)
    print(f"書き出し完了: {final}（{d:.2f}秒）")

    if a.stills:
        sd = out_dir / ("stills_placeholder" if a.placeholder else "stills")
        shutil.rmtree(sd, ignore_errors=True)
        sd.mkdir()
        run(["ffmpeg", "-v", "error", "-y", "-i", str(final), "-vf", "fps=1,scale=360:-2",
             str(sd / "t%02d.jpg")])
        print(f"静止画: {sd}")


if __name__ == "__main__":
    main()
