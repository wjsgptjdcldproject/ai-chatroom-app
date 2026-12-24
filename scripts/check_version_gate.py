#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""버전 3자 일치 하드게이트 — package.json · version.json · index.html meta app-version.

  python3 scripts/check_version_gate.py
  python3 scripts/check_version_gate.py --expect 1.0.5
  python3 scripts/check_version_gate.py --webapp-index <서버 webapp/index.html 경로>

왜 있나
  v1.0.4 빌드 때 webapp/index.html 의 <meta name="app-version"> 이 1.0.3 으로 남아
  v1.0.4 앱이 웹 강제 업데이트 게이트(APP_VERSION 1.0.3 < latest 1.0.4 · force_update)에
  막히는 사고가 있었다. 버전을 세 곳(package.json · version.json · index.html meta)에
  따로 적어 두고 서로 다른 채 빌드·배포한 것이 원인이라, 한 곳이라도 어긋나면
  CI prepare 잡이 빌드 자체를 실패시킨다(exit 1).

검사 항목
  G1  windows/package.json version == android/package.json version
  G2  version.json(루트 정본) latest_version == package.json version
  G3  version.json min_supported_version x.y.z · <= latest_version · force_update bool · tag == "v"+version
  G4  android/web/index.html <meta name="app-version"> == version (JS fallback `|| "x.y.z"` 도 있으면 일치)
  G5  android/android/app/build.gradle versionName == version · versionCode == x*10000+y*100+z
  G6  --expect VER 가 있으면 version == VER (CI 의 빌드 버전과 대조)
  G7  --webapp-index PATH (또는 환경변수 CHATROOM_WEBAPP_INDEX) 가 있으면
      서버 webapp/index.html 의 <meta name="app-version"> 와 JS fallback 까지 version 과 일치
"""
import argparse
import json
import os
import pathlib
import re
import sys

SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
META_RE = re.compile(r"""<meta\s+name=["']app-version["']\s+content=["']([^"']*)["']""")
FALLBACK_RE = re.compile(r"""content\s*\|\|\s*["'](\d+\.\d+\.\d+)["']""")

ROOT = pathlib.Path(__file__).resolve().parent.parent


def tup(v):
    m = SEMVER.match(str(v or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def vcode(v):
    m = SEMVER.match(v)
    return int(m.group(1)) * 10000 + int(m.group(2)) * 100 + int(m.group(3))


def read_meta(path):
    txt = path.read_text(encoding="utf-8")
    m = META_RE.search(txt)
    meta = m.group(1).strip() if m else None
    fbs = FALLBACK_RE.findall(txt)
    return meta, fbs


def main():
    ap = argparse.ArgumentParser(description="package.json · version.json · index.html meta app-version 3자 일치 하드게이트")
    ap.add_argument("--expect", default="", help="CI 빌드 버전(x.y.z) — 있으면 version 과 일치해야 한다")
    ap.add_argument("--webapp-index", default=os.environ.get("CHATROOM_WEBAPP_INDEX", ""),
                    help="서버 webapp/index.html 경로(선택) — meta app-version 까지 대조")
    ap.add_argument("--root", default=str(ROOT), help="저장소 루트(기본: 이 스크립트의 부모)")
    a = ap.parse_args()

    root = pathlib.Path(a.root).resolve()
    errs = []

    def ok(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (("  — " + detail) if detail else ""))
        if not cond:
            errs.append(name + ((": " + detail) if detail else ""))

    # --- G1 package.json -----------------------------------------------------
    try:
        wver = json.loads((root / "windows/package.json").read_text(encoding="utf-8")).get("version")
        aver = json.loads((root / "android/package.json").read_text(encoding="utf-8")).get("version")
    except Exception as e:  # noqa: BLE001
        wver = aver = None
        ok("G1 package.json 읽기", False, str(e))
    else:
        ok("G1 windows/package.json == android/package.json", wver == aver, "windows=%r android=%r" % (wver, aver))
    if not (isinstance(wver, str) and SEMVER.match(wver)):
        errs.append("G1 package.json version 형식 오류: %r" % (wver,))
    version = wver

    # --- G2/G3 version.json --------------------------------------------------
    try:
        vj = json.loads((root / "version.json").read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        vj = {}
        ok("G2 version.json 읽기", False, str(e))
    latest = str(vj.get("latest_version") or "")
    minimum = str(vj.get("min_supported_version") or "")
    ok("G2 version.json latest_version == package.json version", latest == version, "version.json=%r package.json=%r" % (latest, version))
    ok("G3 min_supported_version x.y.z · <= latest", bool(tup(minimum)) and bool(tup(latest)) and tup(minimum) <= tup(latest),
       "min=%r latest=%r" % (minimum, latest))
    ok("G3 force_update boolean", isinstance(vj.get("force_update"), bool), repr(vj.get("force_update")))
    ok("G3 tag == v+version", str(vj.get("tag") or "") == "v" + str(version), repr(vj.get("tag")))

    # --- G4 android/web/index.html meta ---------------------------------------
    conn = root / "android/web/index.html"
    if not conn.is_file():
        ok("G4 android/web/index.html 존재", False, str(conn))
    else:
        meta, fbs = read_meta(conn)
        ok("G4 android/web/index.html meta app-version == version", meta == version, "meta=%r version=%r" % (meta, version))
        bad = [f for f in fbs if f != version]
        ok("G4 android/web/index.html JS fallback 일치", not bad, "fallback=%r" % (fbs,))

    # --- G5 build.gradle ------------------------------------------------------
    bg = root / "android/android/app/build.gradle"
    if bg.is_file() and tup(version):
        g = bg.read_text(encoding="utf-8")
        m1 = re.search(r'versionName\s+"([^"]*)"', g)
        m2 = re.search(r"versionCode\s+(\d+)", g)
        ok("G5 build.gradle versionName == version", bool(m1) and m1.group(1) == version, "versionName=%r" % (m1.group(1) if m1 else None))
        ok("G5 build.gradle versionCode == %d" % vcode(version), bool(m2) and int(m2.group(1)) == vcode(version),
           "versionCode=%r" % (m2.group(1) if m2 else None))
    else:
        ok("G5 build.gradle 존재", False, str(bg))

    # --- G6 --expect ----------------------------------------------------------
    if a.expect:
        ok("G6 --expect == version", a.expect.strip() == version, "expect=%r version=%r" % (a.expect, version))

    # --- G7 서버 webapp/index.html (선택) -------------------------------------
    if a.webapp_index:
        wp = pathlib.Path(a.webapp_index)
        if not wp.is_file():
            ok("G7 webapp/index.html 존재", False, str(wp))
        else:
            meta, fbs = read_meta(wp)
            ok("G7 webapp/index.html meta app-version == version", meta == version, "meta=%r version=%r (%s)" % (meta, version, wp))
            bad = [f for f in fbs if f != version]
            ok("G7 webapp/index.html JS fallback 일치", not bad, "fallback=%r" % (fbs,))

    print("")
    if errs:
        print("[version-gate] FAIL %d건 — 버전을 모두 %s 로 맞추기 전에는 빌드·배포하지 않는다." % (len(errs), version))
        for e in errs:
            print("  - " + e)
        return 1
    print("[version-gate] PASS — package.json %s · version.json %s · index.html meta %s 일치" % (version, latest, version))
    return 0


if __name__ == "__main__":
    sys.exit(main())
