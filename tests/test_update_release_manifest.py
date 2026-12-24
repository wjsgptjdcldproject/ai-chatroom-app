#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""update_release_manifest.py · make_release_manifest.py 자체 테스트.

실제 다운로드 사이트(`work/ai-chatroom-download-site/`)는 건드리지 않고,
임시 폴더에 같은 구조(scripts/validate_manifest.py · force-update-patch/webapp/index.html · public/version.json)를
복사해 더미 바이너리로 검증한다. 원상 복구는 임시 폴더 삭제로 자동.

실행: python3 tests/test_update_release_manifest.py
결과: tests/report_update_release_manifest.json + 표준출력 요약
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
BUILD = HERE.parent
WORKSPACE = BUILD.parent.parent
DS = WORKSPACE / "work" / "ai-chatroom-download-site"
UPD = BUILD / "scripts" / "update_release_manifest.py"
MAKE = BUILD / "scripts" / "make_release_manifest.py"

def _app_version():
    """실제 force-update-patch/webapp/index.html 의 APP_VERSION (validator 기준 버전)."""
    html = (DS / "force-update-patch" / "webapp" / "index.html").read_text(encoding="utf-8")
    m = re.search(r'const APP_VERSION = "([^"]+)";', html)
    return m.group(1) if m else "1.0.0"


VER = _app_version()                                   # 현재 앱 버전 (예: 1.0.1)
_va = [int(x) for x in VER.split(".")]
NEXT = "%d.%d.%d" % (_va[0], _va[1], _va[2] + 1)       # 한 칸 위 버전 (불일치 시험용)


def placeholder_manifest():
    """테스트용 고정 placeholder 매니페스트 — 실제 public/version.json(릴리스 상태)과 무관하게 자체 완결."""
    return {
        "schema_version": 1,
        "app_name": "피클과 아이들",
        "latest_version": VER,
        "min_supported_version": VER,
        "force_update": True,
        "released_at": "2026-12-24",
        "build_status": "placeholder",
        "download_urls": {
            "windows_exe": "#download-windows",
            "android_apk": "#download-android",
            "releases_page": "https://github.com/OWNER/REPO/releases/latest",
        },
        "release_notes": ["첫 공개 빌드 — 피클과 아이들 (Windows · Android)"],
        "sha256": {"windows_exe": "", "android_apk": ""},
        "files": {
            "windows_exe": {"filename": "AI-Chatroom-Setup-%s.exe" % VER, "size_bytes": None, "status": "pending_build"},
            "android_apk": {"filename": "AI-Chatroom-%s.apk" % VER, "size_bytes": None, "status": "pending_build"},
        },
    }


results = []


def check(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)[:600]})
    print(("PASS " if cond else "FAIL ") + name + (("  — " + str(detail)[:180]) if detail else ""))


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def make_site(root):
    site = root / "ds"
    (site / "scripts").mkdir(parents=True)
    (site / "public").mkdir(parents=True)
    (site / "force-update-patch" / "webapp").mkdir(parents=True)
    shutil.copy2(DS / "scripts" / "validate_manifest.py", site / "scripts" / "validate_manifest.py")
    # 실제 사이트 파일이 아니라 고정 fixture 를 쓴다(실제 사이트 상태와 무관하게 자체 완결).
    (site / "public" / "version.json").write_text(
        json.dumps(placeholder_manifest(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    real_html = (DS / "force-update-patch" / "webapp" / "index.html").read_text(encoding="utf-8")
    fix_html = re.sub(r'const APP_VERSION = "[^"]+";', 'const APP_VERSION = "%s";' % VER, real_html, count=1)
    (site / "force-update-patch" / "webapp" / "index.html").write_text(fix_html, encoding="utf-8")
    return site


def run(args, env=None):
    e = os.environ.copy()
    e.pop("GITHUB_REPOSITORY", None)
    if env:
        e.update(env)
    p = subprocess.run([sys.executable] + [str(a) for a in args], capture_output=True, text=True, env=e)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def write_bin(path, size, seed=b"dummy"):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (seed * ((size // len(seed)) + 1))[:size]
    path.write_bytes(data)
    return path


def main():
    root = pathlib.Path(tempfile.mkdtemp(prefix="aichatroom_manifest_test_"))
    real_before = (DS / "public" / "version.json").read_bytes()
    try:
        site = make_site(root)
        manifest = site / "public" / "version.json"
        orig_text = manifest.read_text(encoding="utf-8")
        bindir = root / "dist"
        exe = write_bin(bindir / ("AI-Chatroom-Setup-%s.exe" % VER), 2048, b"EXE")
        apk = write_bin(bindir / ("AI-Chatroom-%s.apk" % VER), 3072, b"APK")
        notes = root / "notes.md"
        notes.write_text("# v%s\n- 첫 공개 빌드 — Windows · Android\n- 강제 업데이트 게이트 포함\n" % VER, encoding="utf-8")

        # T0 기준선: 원본 placeholder 매니페스트는 validator 통과
        rc, out = run([site / "scripts" / "validate_manifest.py", manifest])
        check("T0 원본 placeholder validator 통과", rc == 0 and "OK" in out, out.strip().splitlines()[-1] if out else "")

        # T1 dry-run → 원본 불변, 임시파일 없음
        rc, out = run([UPD, "--exe", exe, "--apk", apk, "--repo", "demo/ai-chatroom", "--manifest", manifest, "--dry-run"])
        check("T1 dry-run 성공", rc == 0 and "dry-run 통과" in out, out.strip()[-200:])
        check("T1 dry-run 후 원본 불변", manifest.read_text(encoding="utf-8") == orig_text)
        check("T1 임시파일 없음", not list(manifest.parent.glob("version.json.tmp*")))

        # T7 placeholder repo(OWNER/REPO) + --repo 없음 → 거부
        rc, out = run([UPD, "--exe", exe, "--apk", apk, "--manifest", manifest])
        check("T7 repo 없음(placeholder) → 거부", rc != 0 and "저장소" in out, out.strip()[-160:])
        check("T7 거부 후 원본 불변", manifest.read_text(encoding="utf-8") == orig_text)

        # T4 파일 이름 규칙 위반 → 거부
        bad_exe = bindir / "Setup.exe"
        shutil.copy2(exe, bad_exe)
        rc, out = run([UPD, "--exe", bad_exe, "--apk", apk, "--repo", "demo/ai-chatroom", "--manifest", manifest])
        check("T4 파일 이름 규칙 위반 → 거부", rc != 0 and "이름" in out, out.strip()[-160:])
        check("T4 거부 후 원본 불변", manifest.read_text(encoding="utf-8") == orig_text)

        # T5 없는 파일 → 거부
        rc, out = run([UPD, "--exe", bindir / ("AI-Chatroom-Setup-%s.exe" % VER), "--apk", bindir / "nope.apk",
                       "--repo", "demo/ai-chatroom", "--manifest", manifest])
        check("T5 없는 파일 → 거부", rc != 0 and "없습니다" in out, out.strip()[-160:])

        # T8 min_supported > latest → 거부
        rc, out = run([UPD, "--exe", exe, "--apk", apk, "--repo", "demo/ai-chatroom",
                       "--min-supported", "2.0.0", "--manifest", manifest])
        check("T8 min>latest → 거부(전체 잠금 방지)", rc != 0 and "전체 잠금" in out, out.strip()[-160:])
        check("T8 거부 후 원본 불변", manifest.read_text(encoding="utf-8") == orig_text)

        # T2 실제 갱신 (원자 교체 · 검증 · 백업)
        rc, out = run([UPD, "--exe", exe, "--apk", apk, "--repo", "demo/ai-chatroom",
                       "--notes-file", notes, "--manifest", manifest])
        check("T2 실제 갱신 rc=0", rc == 0 and "갱신 완료" in out, out.strip()[-260:])
        m = json.loads(manifest.read_text(encoding="utf-8"))
        check("T2 build_status=released", m.get("build_status") == "released", m.get("build_status"))
        check("T2 latest/min = %s/%s" % (VER, VER), m.get("latest_version") == VER and m.get("min_supported_version") == VER)
        check("T2 windows_exe URL", m["download_urls"]["windows_exe"] == "https://github.com/demo/ai-chatroom/releases/download/v%s/AI-Chatroom-Setup-%s.exe" % (VER, VER), m["download_urls"]["windows_exe"])
        check("T2 android_apk URL", m["download_urls"]["android_apk"] == "https://github.com/demo/ai-chatroom/releases/download/v%s/AI-Chatroom-%s.apk" % (VER, VER), m["download_urls"]["android_apk"])
        check("T2 releases_page URL", m["download_urls"]["releases_page"] == "https://github.com/demo/ai-chatroom/releases/latest")
        check("T2 exe sha256 일치", m["sha256"]["windows_exe"] == sha(exe), m["sha256"]["windows_exe"])
        check("T2 apk sha256 일치", m["sha256"]["android_apk"] == sha(apk), m["sha256"]["android_apk"])
        check("T2 size_bytes 일치", m["files"]["windows_exe"]["size_bytes"] == 2048 and m["files"]["android_apk"]["size_bytes"] == 3072)
        check("T2 files.status=released", m["files"]["windows_exe"]["status"] == "released" and m["files"]["android_apk"]["status"] == "released")
        check("T2 release_notes(notes-file 파싱)", m["release_notes"] == ["첫 공개 빌드 — Windows · Android", "강제 업데이트 게이트 포함"], m["release_notes"])
        check("T2 force_update 유지(true)", m.get("force_update") is True)
        rc2, out2 = run([site / "scripts" / "validate_manifest.py", manifest])
        check("T2 갱신본 validator 통과", rc2 == 0 and "validate_manifest OK" in out2, out2.strip().splitlines()[-1] if out2 else "")
        baks = sorted((site / "backups").glob("version.json.bak-*"))
        check("T2 백업 생성(원본 보관)", len(baks) == 1 and baks[0].read_text(encoding="utf-8") == orig_text, [b.name for b in baks])
        check("T2 임시파일 정리", not list(manifest.parent.glob("version.json.tmp*")))

        # T3 apk 내용 변경 후 재실행 → sha256 갱신
        write_bin(apk, 4096, b"APK2")
        rc, out = run([UPD, "--exe", exe, "--apk", apk, "--repo", "demo/ai-chatroom", "--manifest", manifest])
        m3 = json.loads(manifest.read_text(encoding="utf-8"))
        check("T3 재실행 rc=0", rc == 0, out.strip()[-120:])
        check("T3 apk sha 재계산·반영", m3["sha256"]["android_apk"] == sha(apk) and m3["files"]["android_apk"]["size_bytes"] == 4096)
        check("T3 exe sha 유지", m3["sha256"]["windows_exe"] == sha(exe))
        rc3, out3 = run([site / "scripts" / "validate_manifest.py", manifest])
        check("T3 재검증 통과", rc3 == 0, out3.strip().splitlines()[-1] if out3 else "")
        check("T3 백업 누적(2개)", len(list((site / "backups").glob("version.json.bak-*"))) == 2)

        # T6 validator 실패(APP_VERSION 불일치) → 롤백 없이 원본 유지
        site2 = make_site(root / "rollback")
        manifest2 = site2 / "public" / "version.json"
        orig2 = manifest2.read_text(encoding="utf-8")
        exe2 = write_bin(root / "dist2" / ("AI-Chatroom-Setup-%s.exe" % NEXT), 1024, b"E2")
        apk2 = write_bin(root / "dist2" / ("AI-Chatroom-%s.apk" % NEXT), 1024, b"A2")
        rc, out = run([UPD, "--exe", exe2, "--apk", apk2, "--repo", "demo/ai-chatroom", "--manifest", manifest2])
        check("T6 APP_VERSION 불일치(%s) → 검증 실패 rc≠0" % NEXT, rc != 0 and "APP_VERSION" in out, out.strip()[-220:])
        check("T6 실패 시 원본 불변", manifest2.read_text(encoding="utf-8") == orig2)
        check("T6 실패 시 임시파일 없음", not list(manifest2.parent.glob("version.json.tmp*")))
        check("T6 실패 시 백업 없음", not (site2 / "backups").exists())
        rc6, out6 = run([site2 / "scripts" / "validate_manifest.py", manifest2])
        check("T6 원본 여전히 유효(placeholder)", rc6 == 0)

        # T6b 대안: --version 으로 다른 버전 강제해도 파일 이름 규칙·APP_VERSION 에서 걸림
        exe2b = write_bin(root / "dist2b" / ("AI-Chatroom-Setup-%s.exe" % VER), 1024, b"E3")
        apk2b = write_bin(root / "dist2b" / ("AI-Chatroom-%s.apk" % VER), 1024, b"A3")
        rc, out = run([UPD, "--exe", exe2b, "--apk", apk2b, "--repo", "demo/ai-chatroom",
                       "--manifest", manifest2, "--force-update", "false", "--min-supported", "0.9.0"])
        m2 = json.loads(manifest2.read_text(encoding="utf-8"))
        check("T6b force_update=false·min 유지 반영", rc == 0 and m2["force_update"] is False and m2["min_supported_version"] == "0.9.0", m2.get("min_supported_version"))
        rc6b, _ = run([site2 / "scripts" / "validate_manifest.py", manifest2])
        check("T6b validator 통과", rc6b == 0)

        # T9 make_release_manifest.py
        out_manifest = root / "release-manifest.json"
        rc, out = run([MAKE, "--version", VER, "--repo", "demo/ai-chatroom", "--tag", "v" + VER,
                       "--exe", exe, "--apk", apk, "--notes-file", notes, "--out", out_manifest])
        check("T9 make_release_manifest rc=0", rc == 0 and out_manifest.is_file(), out.strip()[-160:])
        rm = json.loads(out_manifest.read_text(encoding="utf-8"))
        check("T9 release-manifest 스키마", rm["build_status"] == "released" and rm["sha256"]["windows_exe"] == sha(exe)
              and rm["download_urls"]["android_apk"].endswith("/v%s/AI-Chatroom-%s.apk" % (VER, VER)) and rm.get("tag") == "v" + VER)
        rc9, out9 = run([DS / "scripts" / "validate_manifest.py", out_manifest])
        check("T9 release-manifest 을 사이트 validator 로 검증 통과", rc9 == 0 and "validate_manifest OK" in out9, out9.strip().splitlines()[-1] if out9 else "")
        rc, out = run([MAKE, "--version", VER, "--repo", "OWNER/REPO", "--exe", exe, "--apk", apk, "--out", root / "x.json"])
        check("T9 placeholder repo → 거부", rc != 0 and "owner/repo" in out, out.strip()[-120:])
        rc, out = run([MAKE, "--version", VER, "--repo", "demo/ai-chatroom", "--exe", exe, "--apk", exe, "--out", root / "x.json"])
        check("T9 apk 이름 규칙 위반 → 거부", rc != 0 and "apk" in out, out.strip()[-120:])

        # T10 release-manifest.json → update_release_manifest.py 로 사이트 매니페스트에 그대로 반영 가능
        site3 = make_site(root / "fromrelease")
        manifest3 = site3 / "public" / "version.json"
        rc, out = run([UPD, "--exe", exe, "--apk", apk, "--repo", "demo/ai-chatroom", "--manifest", manifest3, "--json"])
        check("T10 --json 출력", rc == 0 and '"result": "updated"' in out, out.strip()[-200:])

        # 실제 다운로드 사이트 원본은 손대지 않았는지(테스트 전후 바이트 동일 + validator 통과)
        real_text = (DS / "public" / "version.json").read_text(encoding="utf-8")
        check("T11 실제 public/version.json 변경 없음(전후 동일)", (DS / "public" / "version.json").read_bytes() == real_before)
        rc11, out11 = run([DS / "scripts" / "validate_manifest.py"], env=None)
        check("T11 실제 public/version.json validator 통과", rc11 == 0 and "validate_manifest OK" in out11, out11.strip().splitlines()[-1] if out11 else "")
        _ = real_text
    finally:
        shutil.rmtree(root, ignore_errors=True)

    passed = sum(1 for r in results if r["pass"])
    total = len(results)
    report = {"total": total, "passed": passed, "failed": total - passed, "results": results}
    (HERE / "report_update_release_manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== %d / %d PASS ===" % (passed, total))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
