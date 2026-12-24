#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 단톡방 앱 아이콘·스플래시 생성 — 공식 춘봉 아바타(chunbong_still.png) 변환.

실행:
    python3 scripts/make_icons.py            # 기본 정본 사용
    python3 scripts/make_icons.py --source <chunbong_still.png>

입력(기본): <워크스페이스>/work/ai-chatroom-download-site/public/assets/avatars/chunbong_still.png
출력:
    windows/build/icon.ico        (16·24·32·48·64·128·256 멀티 아이콘 · electron-builder NSIS)
    windows/build/icon.png        (512)
    windows/build/icon-256.png    (256 · 창 아이콘 폴백)
    android/assets/icon-only.png  (1024 · 풀블리드 라운드 스퀘어 · @capacitor/assets)
    android/assets/icon-foreground.png (1024 · 투명 · 어댑티브 전경)
    android/assets/icon-background.png (1024 · 그라디언트 배경)
    android/assets/splash.png     (2732 · 밝은 배경)
    android/assets/splash-dark.png(2732 · 어두운 배경)
    android/web/icon.png          (256 · 연결 화면 히어로)
    docs/icon-preview.png         (512 · 미리보기)
    docs/icon-preview-sheet.png   (16·32·48·64·128·256 크기 비교 시트)
"""
import argparse
import pathlib

import numpy as np
from PIL import Image, ImageDraw

HERE = pathlib.Path(__file__).resolve().parent
BUILD = HERE.parent
WORKSPACE = BUILD.parent.parent
DEFAULT_SOURCE = WORKSPACE / "work" / "ai-chatroom-download-site" / "public" / "assets" / "avatars" / "chunbong_still.png"

GRAD_TOP = (244, 255, 249)      # #F4FFF9
GRAD_BOTTOM = (205, 240, 221)   # #CDF0DD
SPLASH_BG = (244, 247, 245)     # #F4F7F5
SPLASH_DARK = (16, 35, 26)      # #10231A


def gradient_square(size, top, bottom):
    t = np.linspace(0.0, 1.0, size)[:, None, None]
    top_a = np.array(top, dtype=np.float32)[None, None, :]
    bot_a = np.array(bottom, dtype=np.float32)[None, None, :]
    rgb = (top_a * (1.0 - t) + bot_a * t)
    arr = np.repeat(rgb, size, axis=1).astype(np.uint8)
    return Image.fromarray(arr, "RGB").convert("RGBA")


def rounded(img, radius_ratio=0.225):
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=int(min(w, h) * radius_ratio), fill=255)
    out = img.copy()
    out.putalpha(mask)
    return out


def place_center(canvas, char, frac):
    """char 를 canvas 크기의 frac 비율로 리샘플해 가운데 배치."""
    cw, ch = canvas.size
    target = int(min(cw, ch) * frac)
    scale = target / max(char.size)
    nw, nh = max(1, int(round(char.size[0] * scale))), max(1, int(round(char.size[1] * scale)))
    resized = char.resize((nw, nh), Image.LANCZOS)
    x = (cw - nw) // 2
    y = (ch - nh) // 2
    canvas.alpha_composite(resized, (x, y))
    return canvas


def make_rounded_icon(char, size, frac=0.80):
    base = gradient_square(size, GRAD_TOP, GRAD_BOTTOM)
    place_center(base, char, frac)
    return rounded(base)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(DEFAULT_SOURCE))
    args = ap.parse_args()
    src = pathlib.Path(args.source)
    if not src.is_file():
        raise SystemExit("source not found: %s" % src)

    char = Image.open(src).convert("RGBA")
    print("source:", src, char.size)

    wbuild = BUILD / "windows" / "build"
    aassets = BUILD / "android" / "assets"
    aweb = BUILD / "android" / "web"
    docs = BUILD / "docs"
    for d in (wbuild, aassets, aweb, docs):
        d.mkdir(parents=True, exist_ok=True)

    # --- Windows: 멀티 사이즈 .ico ------------------------------------------
    master = make_rounded_icon(char, 1024, 0.80)
    ico_sizes = [16, 24, 32, 48, 64, 128, 256]
    frames = [master.resize((s, s), Image.LANCZOS) for s in ico_sizes]
    # Pillow ICO: 첫 프레임(가장 큰 것) 기준으로 sizes= 로 저장
    big = master.resize((256, 256), Image.LANCZOS)
    big.save(wbuild / "icon.ico", format="ICO", sizes=[(s, s) for s in ico_sizes])
    master.resize((512, 512), Image.LANCZOS).save(wbuild / "icon.png")
    master.resize((256, 256), Image.LANCZOS).save(wbuild / "icon-256.png")
    master.resize((512, 512), Image.LANCZOS).save(docs / "icon-preview.png")

    # 크기 비교 시트
    sheet = Image.new("RGBA", (760, 300), (244, 247, 245, 255))
    x = 24
    for s in ico_sizes:
        f = master.resize((s, s), Image.LANCZOS)
        sheet.alpha_composite(f, (x, 150 - s // 2))
        x += s + 22
    sheet.save(docs / "icon-preview-sheet.png")

    # --- Android: @capacitor/assets 입력 ------------------------------------
    master.save(aassets / "icon-only.png")                       # 1024 풀블리드
    bg = gradient_square(1024, GRAD_TOP, GRAD_BOTTOM)
    bg.save(aassets / "icon-background.png")
    fg = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    place_center(fg, char, 0.58)                                  # 적응형 아이콘 안전영역(가운데 66%)
    fg.save(aassets / "icon-foreground.png")

    splash = Image.new("RGBA", (2732, 2732), SPLASH_BG + (255,))
    place_center(splash, char, 0.30)
    splash.save(aassets / "splash.png")

    splash_d = Image.new("RGBA", (2732, 2732), SPLASH_DARK + (255,))
    place_center(splash_d, char, 0.30)
    splash_d.save(aassets / "splash-dark.png")

    master.resize((256, 256), Image.LANCZOS).save(aweb / "icon.png")

    for p in [
        wbuild / "icon.ico", wbuild / "icon.png", wbuild / "icon-256.png",
        aassets / "icon-only.png", aassets / "icon-foreground.png", aassets / "icon-background.png",
        aassets / "splash.png", aassets / "splash-dark.png", aweb / "icon.png",
        docs / "icon-preview.png", docs / "icon-preview-sheet.png",
    ]:
        print("  wrote %-52s %8d B" % (p.relative_to(BUILD), p.stat().st_size))

    # 검증: ico 프레임
    ico = Image.open(wbuild / "icon.ico")
    print("ico sizes:", sorted(ico.info.get("sizes", [])))
    print("make_icons OK")


if __name__ == "__main__":
    main()
