#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""피클과 아이들 앱 아이콘·스플래시 생성 — 확정 아이콘(3번 화이트 세라믹 + 6 AI 궤도 링) 변환.

실행:
    python3 scripts/make_icons.py            # 기본 정본 사용
    python3 scripts/make_icons.py --source <icon.png>

입력(기본): <워크스페이스>/work/ai-chatroom-app-icons/icon-3-orbit-prism.png
  · 1024×1024 스튜디오 배경 3D 렌더(화이트 세라믹 말풍선 + 6색 궤도 링)
  · 배경은 좌상 ~255 → 우하 ~232 의 부드러운 그라디언트라 2차 다항식으로 모델링한다.

변환 원칙
  1) 피사체(말풍선+궤도 링+그림자) 바운딩 박스를 찾아 정중앙 정사각 크롭(피사체 폭 ≈ 82%)
     → 1024 마스터. 여백을 줄여 16~32px 작은 크기에서도 형체가 읽히게 한다.
  2) Windows(.ico 16·24·32·48·64·128·256) · icon.png(512) · icon-256.png(256) = 둥근 사각 타일
  3) Android(@capacitor/assets 입력)
       icon-only.png       1024 둥근 사각 타일(레거시 ic_launcher · ic_launcher_round)
       icon-foreground.png 1024 RGBA — 마스터(꽉 찬 이미지) + 가장자리 4.5% 소프트 페이드
       icon-background.png 1024 RGBA — 마스터 그대로(전경과 같은 화소 → 이음매 0)
       splash.png / splash-dark.png 2732 — 배경 위에 둥근 타일을 30% 크기로 중앙 배치
  4) android/web/icon.png(256) · docs 미리보기 4종

출력 파일
    windows/build/icon.ico        (16·24·32·48·64·128·256 멀티 아이콘)
    windows/build/icon.png        (512)
    windows/build/icon-256.png    (256 · 창 아이콘 폴백)
    android/assets/icon-only.png  (1024)
    android/assets/icon-foreground.png (1024 RGBA)
    android/assets/icon-background.png (1024 RGBA)
    android/assets/splash.png     (2732 밝은 배경)
    android/assets/splash-dark.png(2732 어두운 배경)
    android/web/icon.png          (256 · 연결 화면 히어로)
    docs/icon-preview.png         (512)
    docs/icon-preview-sheet.png   (크기 비교 시트)
    docs/android-launcher-xxxhdpi-preview.png (192 · 런처 마스크 시뮬레이션)
    docs/android-splash-preview.png (320×480 · 스플래시 미리보기)
"""
import argparse
import pathlib

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

HERE = pathlib.Path(__file__).resolve().parent
BUILD = HERE.parent
WORKSPACE = BUILD.parent.parent
DEFAULT_SOURCE = WORKSPACE / "work" / "ai-chatroom-app-icons" / "icon-3-orbit-prism.png"

SPLASH_BG = (244, 247, 245)     # #F4F7F5
SPLASH_DARK = (16, 35, 26)      # #10231A

SUBJECT_FRAC = 0.82             # 마스터 안에서 피사체(가로 최대)가 차지하는 비율
SMALL_FRAC = 0.90               # 16~48px 전용(작은 크기 가독성) 크롭 — 피사체를 더 꽉 채움
SMALL_SIZES = (16, 24, 32, 48)  # 이 크기들은 대비·채도를 올린 전용 프레임을 쓴다
SMALL_CONTRAST = 1.45           # 작은 프레임 톤 커브(237 중심)
SMALL_SATURATION = 1.25         # 작은 프레임 채도(색 오브 점 강조)
CORNER_RATIO = 0.225            # 앱 타일 둥근 모서리 비율
EDGE_FADE = 0.045               # 어댑티브 전경 가장자리 소프트 페이드 비율


# ── 배경 모델 ────────────────────────────────────────────────────────────────
def estimate_background(rgb):
    """스튜디오 배경 그라디언트를 2차 다항식으로 추정한다(피사체 제외 반복 피팅)."""
    h, w, _ = rgb.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = (xx - (w - 1) / 2) / ((w - 1) / 2)
    yn = (yy - (h - 1) / 2) / ((h - 1) / 2)
    feats = np.stack([np.ones_like(xn), xn, yn, xn * yn, xn * xn, yn * yn], axis=-1)
    flat = feats.reshape(-1, 6)
    border = (xx < 60) | (xx > w - 60) | (yy < 60) | (yy > h - 60)
    core = (xx > 140) & (xx < w - 140) & (yy > 200) & (yy < h - 160)   # 피사체가 있는 중심권
    bg = np.zeros_like(rgb, dtype=np.float32)
    for ch in range(3):
        b = rgb[..., ch].reshape(-1)
        mask = border.copy()
        for _ in range(4):
            coef, *_ = np.linalg.lstsq(flat[mask.reshape(-1)], b[mask.reshape(-1)], rcond=None)
            pred = (flat @ coef).reshape(h, w)
            resid = np.abs(rgb[..., ch] - pred)
            mask = (resid < 6.0) & (~core)
        bg[..., ch] = (flat @ coef).reshape(h, w)
    return np.clip(bg, 0, 255)


def subject_bbox(diff, thresh=12.0, min_run=6):
    """차이맵에서 잡음(드문드문한 점)을 뺀 피사체 바운딩 박스."""
    mask = diff > thresh
    cols = np.where(mask.sum(axis=0) >= min_run)[0]
    rows = np.where(mask.sum(axis=1) >= min_run)[0]
    return int(cols.min()), int(cols.max()), int(rows.min()), int(rows.max())


# ── 이미지 가공 ───────────────────────────────────────────────────────────────
def rounded(img, radius_ratio=CORNER_RATIO):
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=int(min(w, h) * radius_ratio), fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def edge_fade_alpha(size, band_frac=EDGE_FADE):
    """가장자리로 갈수록 0 이 되는 선형 알파(안쪽은 255)."""
    band = max(1, int(round(size * band_frac)))
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.minimum(np.minimum(xx, size - 1 - xx), np.minimum(yy, size - 1 - yy))
    a = np.clip(d / band, 0.0, 1.0)
    return Image.fromarray((a * 255).astype(np.uint8), "L")


def drop_shadow(canvas, tile, xy, blur, offset, alpha):
    """타일 실루엣 기반 부드러운 그림자를 canvas 에 먼저 합성."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    a = tile.getchannel("A").point(lambda v: int(v * alpha / 255))
    sh = Image.new("RGBA", tile.size, (0, 0, 0, 0))
    sh.putalpha(a)
    layer.alpha_composite(sh, (xy[0] + offset[0], xy[1] + offset[1]))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    canvas.alpha_composite(layer)


def place_center(canvas, tile, frac, shadow=None):
    cw, ch = canvas.size
    target = int(min(cw, ch) * frac)
    resized = tile.resize((target, target), Image.LANCZOS)
    x = (cw - target) // 2
    y = (ch - target) // 2
    if shadow:
        drop_shadow(canvas, resized, (x, y), shadow["blur"], shadow["offset"], shadow["alpha"])
    canvas.alpha_composite(resized, (x, y))
    return resized


def launcher_mask(size, ratio=0.24):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * ratio), fill=255)
    return mask


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(DEFAULT_SOURCE))
    args = ap.parse_args()
    src = pathlib.Path(args.source)
    if not src.is_file():
        raise SystemExit("source not found: %s" % src)

    src_img = Image.open(src).convert("RGB")
    rgb = np.asarray(src_img).astype(np.float32)
    h, w, _ = rgb.shape
    print("source:", src, src_img.size)

    bg = estimate_background(rgb)
    diff = np.abs(rgb - bg).max(axis=2)
    x0, x1, y0, y1 = subject_bbox(diff)
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    side = int(round(max(bw, bh) / SUBJECT_FRAC))
    side = min(side, w, h)
    left = int(round(cx - side / 2.0))
    top = int(round(cy - side / 2.0))
    left = max(0, min(w - side, left))
    top = max(0, min(h - side, top))
    crop = (left, top, left + side, top + side)
    print("subject bbox: x %d..%d  y %d..%d (%dx%d)  → crop %s side %d (%.1f%% of master)"
          % (x0, x1, y0, y1, bw, bh, crop, side, 100.0 * bw / side))

    master_img = src_img.crop(crop).resize((1024, 1024), Image.LANCZOS)
    bg_img = master_img          # 적응형 배경 = 마스터와 같은 화소(페이드 전경과 이음매 0)
    tile = rounded(master_img)

    # 16~48px 전용: 조금 더 타이트하게 크롭 + 대비·채도 보정 → 작은 크기에서 형체가 읽힌다
    side_small = int(round(max(bw, bh) / SMALL_FRAC))
    side_small = min(side_small, w, h)
    ls = max(0, min(w - side_small, int(round(cx - side_small / 2.0))))
    ts = max(0, min(h - side_small, int(round(cy - side_small / 2.0))))
    small_crop = src_img.crop((ls, ts, ls + side_small, ts + side_small)).resize((1024, 1024), Image.LANCZOS)
    sa = np.asarray(small_crop).astype(np.float32)
    sa = np.clip(237.0 + (sa - 237.0) * SMALL_CONTRAST, 0, 255).astype(np.uint8)
    small_rgb = ImageEnhance.Color(Image.fromarray(sa, "RGB")).enhance(SMALL_SATURATION)
    small_tile = rounded(small_rgb)

    wbuild = BUILD / "windows" / "build"
    aassets = BUILD / "android" / "assets"
    aweb = BUILD / "android" / "web"
    docs = BUILD / "docs"
    for d in (wbuild, aassets, aweb, docs):
        d.mkdir(parents=True, exist_ok=True)

    # --- Windows: 멀티 사이즈 .ico ------------------------------------------
    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = {s: (small_tile if s in SMALL_SIZES else tile).resize((s, s), Image.LANCZOS) for s in ico_sizes}
    frames[256].save(wbuild / "icon.ico", format="ICO", sizes=[(s, s) for s in ico_sizes],
                     append_images=[frames[s] for s in ico_sizes if s != 256])
    tile.resize((512, 512), Image.LANCZOS).save(wbuild / "icon.png")
    frames[256].save(wbuild / "icon-256.png")
    tile.resize((512, 512), Image.LANCZOS).save(docs / "icon-preview.png")

    # 크기 비교 시트 — 실제 .ico 프레임을 그대로 확대해 보여준다
    sheet = Image.new("RGBA", (860, 320), (244, 247, 245, 255))
    d = ImageDraw.Draw(sheet)
    ico_check = Image.open(wbuild / "icon.ico")
    x = 26
    base_y = 190
    for s in ico_sizes:
        f = ico_check.ico.getimage((s, s)).convert("RGBA")
        sheet.alpha_composite(f, (x, base_y - s // 2))
        d.text((x + max(0, s // 2 - 8), 250), "%d" % s, fill=(70, 86, 76, 255))
        x += s + 30
    sheet.save(docs / "icon-preview-sheet.png")

    # --- Android: @capacitor/assets 입력 ------------------------------------
    tile.save(aassets / "icon-only.png")                              # 1024 레거시 타일
    fg = master_img.convert("RGBA")
    fg.putalpha(edge_fade_alpha(1024))                                # 가장자리 4.5% 페이드
    fg.save(aassets / "icon-foreground.png")
    bg_img.convert("RGBA").save(aassets / "icon-background.png")       # 부드러운 배경 모델

    splash = Image.new("RGBA", (2732, 2732), SPLASH_BG + (255,))
    place_center(splash, tile, 0.30, shadow={"blur": 36, "offset": (0, 26), "alpha": 46})
    splash.save(aassets / "splash.png")

    splash_d = Image.new("RGBA", (2732, 2732), SPLASH_DARK + (255,))
    place_center(splash_d, tile, 0.30, shadow={"blur": 44, "offset": (0, 30), "alpha": 120})
    splash_d.save(aassets / "splash-dark.png")

    tile.resize((256, 256), Image.LANCZOS).save(aweb / "icon.png")

    # --- docs 미리보기 --------------------------------------------------------
    # 런처 마스크 시뮬레이션: 배경(그라디언트) + 전경(페이드 알파) → 둥근 사각 마스크(192)
    launcher = bg_img.convert("RGBA").resize((192, 192), Image.LANCZOS)
    fg_small = fg.resize((192, 192), Image.LANCZOS)
    launcher.alpha_composite(fg_small)
    launcher.putalpha(launcher_mask(192))
    launcher.save(docs / "android-launcher-xxxhdpi-preview.png")

    # 스플래시 미리보기(320×480 세로 크롭)
    sp = splash.convert("RGB")
    sp_crop = sp.crop((int((2732 - 2732 * 320 / 480) / 2), 0, int((2732 + 2732 * 320 / 480) / 2), 2732))
    sp_crop.resize((320, 480), Image.LANCZOS).save(docs / "android-splash-preview.png")

    for p in [
        wbuild / "icon.ico", wbuild / "icon.png", wbuild / "icon-256.png",
        aassets / "icon-only.png", aassets / "icon-foreground.png", aassets / "icon-background.png",
        aassets / "splash.png", aassets / "splash-dark.png", aweb / "icon.png",
        docs / "icon-preview.png", docs / "icon-preview-sheet.png",
        docs / "android-launcher-xxxhdpi-preview.png", docs / "android-splash-preview.png",
    ]:
        print("  wrote %-52s %8d B" % (p.relative_to(BUILD), p.stat().st_size))

    ico = Image.open(wbuild / "icon.ico")
    print("small crop: side %d  (subject %.1f%%)  contrast %.2f sat %.2f"
          % (side_small, 100.0 * max(bw, bh) / side_small, SMALL_CONTRAST, SMALL_SATURATION))
    print("ico sizes:", sorted(ico.info.get("sizes", [])))
    print("make_icons OK")


if __name__ == "__main__":
    main()
