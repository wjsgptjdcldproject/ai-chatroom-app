#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""실제 .exe / .apk → `public/version.json` 원자 갱신 + 검증 (다운로드 사이트 배포용).

  python3 scripts/update_release_manifest.py \
      --exe  AI-Chatroom-Setup-1.0.0.exe \
      --apk  AI-Chatroom-1.0.0.apk \
      --repo <owner>/<repo> [--tag v1.0.0] \
      [--min-supported 1.0.0] [--force-update true|false] [--notes-file release_notes.md] \
      [--version 1.0.0] [--released-at YYYY-MM-DD] \
      [--manifest PATH] [--validator PATH] [--dry-run] [--no-validate]

동작
  1) 두 파일의 SHA256·크기를 계산하고, 파일 이름 규칙을 확인한다
       windows_exe = AI-Chatroom-Setup-<version>.exe
       android_apk = AI-Chatroom-<version>.apk
  2) version.json 을 build_status: "released", download_urls(github release 자산 주소),
     sha256, latest_version, min_supported_version, files 로 다시 만든다
  3) 같은 폴더의 임시 파일에 쓰고 fsync → `scripts/validate_manifest.py` 로 검증 통과할 때만
     os.replace 로 원자 교체 (실패하면 기존 파일 그대로 · 임시 파일 삭제)
  4) 교체 전 기존 version.json 은 `../backups/version.json.bak-<시각>` 에 보관(있을 때만)
  5) 교체 후 한 번 더 검증, 실패하면 백업으로 롤백

기본 경로: 이 스크립트가 work/ai-chatroom-app-build/scripts 에 있을 때
  manifest  = work/ai-chatroom-download-site/public/version.json
  validator = work/ai-chatroom-download-site/scripts/validate_manifest.py
다른 저장소에 복사해 쓸 때는 --manifest / --validator 를 지정한다.
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
SHA = re.compile(r"^[0-9a-f]{64}$")
KST = datetime.timezone(datetime.timedelta(hours=9))

HERE = pathlib.Path(__file__).resolve().parent


def find_default_manifest():
    cands = [
        HERE.parent.parent / "ai-chatroom-download-site" / "public" / "version.json",
        HERE.parent / "public" / "version.json",
        HERE.parent.parent / "public" / "version.json",
    ]
    for c in cands:
        if c.is_file():
            return c
    return None


def find_default_validator(manifest):
    cands = [
        HERE.parent.parent / "ai-chatroom-download-site" / "scripts" / "validate_manifest.py",
        HERE / "validate_manifest.py",
        manifest.parent.parent / "scripts" / "validate_manifest.py",
    ]
    for c in cands:
        if c.is_file():
            return c
    return None


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def tup(v):
    return tuple(int(x) for x in v.split("."))


def parse_notes(path):
    txt = pathlib.Path(path).read_text(encoding="utf-8")
    out = []
    for line in txt.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        s = re.sub(r"^[-*•]\s*", "", s)
        if s:
            out.append(s)
    return out


def run_validator(validator, manifest_path):
    """validate_manifest.py 실행 → (ok, 출력)."""
    if validator is None or not pathlib.Path(validator).is_file():
        return True, "(validator 없음 — 검증 생략)"
    p = subprocess.run([sys.executable, str(validator), str(manifest_path)],
                       capture_output=True, text=True)
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode == 0, out.strip()


def main():
    ap = argparse.ArgumentParser(description="exe/apk → public/version.json 원자 갱신 + 검증")
    ap.add_argument("--exe", required=True, help="Windows 설치 파일 (AI-Chatroom-Setup-<version>.exe)")
    ap.add_argument("--apk", required=True, help="Android 설치 파일 (AI-Chatroom-<version>.apk)")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""), help="GitHub owner/repo")
    ap.add_argument("--tag", default="", help="릴리스 태그 (기본 v<version>)")
    ap.add_argument("--version", default="", help="버전 x.y.z (기본: 파일 이름에서 추출)")
    ap.add_argument("--min-supported", default="", help="최소 지원 버전 (기본: 기존 값 유지, 없으면 version)")
    ap.add_argument("--force-update", default="", help="true|false (기본: 기존 값 유지)")
    ap.add_argument("--notes-file", default="", help="릴리스 노트 md (한 줄 = 한 항목)")
    ap.add_argument("--released-at", default="", help="YYYY-MM-DD (기본: 오늘 KST)")
    ap.add_argument("--manifest", default="", help="갱신할 version.json 경로")
    ap.add_argument("--validator", default="", help="validate_manifest.py 경로")
    ap.add_argument("--dry-run", action="store_true", help="검증까지만 하고 원본은 그대로")
    ap.add_argument("--no-validate", action="store_true", help="validator 실행 생략(비권장)")
    ap.add_argument("--json", action="store_true", help="결과를 JSON 한 줄로 출력")
    args = ap.parse_args()

    manifest_path = pathlib.Path(args.manifest).resolve() if args.manifest else find_default_manifest()
    if manifest_path is None or not manifest_path.is_file():
        sys.exit("version.json 을 찾을 수 없습니다. --manifest 로 지정하세요.")
    orig_text = manifest_path.read_text(encoding="utf-8")
    orig = json.loads(orig_text)

    validator = pathlib.Path(args.validator).resolve() if args.validator else find_default_validator(manifest_path)

    exe = pathlib.Path(args.exe)
    apk = pathlib.Path(args.apk)
    for p in (exe, apk):
        if not p.is_file():
            sys.exit("파일이 없습니다: %s" % p)

    # ---- version ---------------------------------------------------------
    version = args.version.strip()
    if not version:
        m = re.match(r"^AI-Chatroom-Setup-(\d+\.\d+\.\d+)\.exe$", exe.name)
        version = m.group(1) if m else str(orig.get("latest_version", "")).strip()
    if not SEMVER.match(version):
        sys.exit("version 을 정할 수 없습니다(x.y.z). --version 으로 지정하세요: %r" % version)

    exe_name, apk_name = exe.name, apk.name
    if exe_name != "AI-Chatroom-Setup-%s.exe" % version:
        sys.exit("exe 파일 이름이 규칙과 다릅니다: %s (기대: AI-Chatroom-Setup-%s.exe)" % (exe_name, version))
    if apk_name != "AI-Chatroom-%s.apk" % version:
        sys.exit("apk 파일 이름이 규칙과 다릅니다: %s (기대: AI-Chatroom-%s.apk)" % (apk_name, version))

    # ---- repo / tag --------------------------------------------------------
    repo = (args.repo or "").strip().strip("/")
    if not repo:
        rp = str(((orig.get("download_urls") or {}).get("releases_page")) or "")
        m = re.match(r"^https://github\.com/([^/]+/[^/]+)/releases", rp)
        if m and "OWNER" not in m.group(1) and "REPO" not in m.group(1):
            repo = m.group(1)
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo) or "OWNER" in repo or "REPO" in repo:
        sys.exit("GitHub 저장소(owner/repo)가 필요합니다. --repo 로 지정하세요 (현재: %r)." % (repo or None))
    tag = (args.tag or ("v" + version)).strip()

    # ---- min / force -------------------------------------------------------
    min_v = args.min_supported.strip() or str(orig.get("min_supported_version") or "").strip() or version
    if not SEMVER.match(min_v):
        min_v = version
    if tup(min_v) > tup(version):
        sys.exit("min_supported_version(%s) > latest_version(%s) — 전체 잠금이 되어 거부합니다." % (min_v, version))
    if args.force_update.strip():
        fv = args.force_update.strip().lower()
        if fv not in ("true", "false", "1", "0", "yes", "no"):
            sys.exit("--force-update 는 true 또는 false")
        force = fv in ("true", "1", "yes")
    else:
        force = bool(orig.get("force_update", True))

    released_at = args.released_at.strip() or datetime.datetime.now(KST).strftime("%Y-%m-%d")
    notes = parse_notes(args.notes_file) if args.notes_file else list(orig.get("release_notes") or [])
    if not notes:
        notes = ["피클과 아이들 v%s (Windows · Android)" % version]

    exe_sha, apk_sha = sha256_of(exe), sha256_of(apk)
    exe_size, apk_size = exe.stat().st_size, apk.stat().st_size
    base = "https://github.com/%s/releases/download/%s" % (repo, tag)

    new = {
        "schema_version": int(orig.get("schema_version", 1)),
        "app_name": orig.get("app_name", "피클과 아이들"),
        "latest_version": version,
        "min_supported_version": min_v,
        "force_update": force,
        "released_at": released_at,
        "build_status": "released",
        "tag": tag,
        "repository": repo,
        "download_urls": {
            "windows_exe": "%s/%s" % (base, exe_name),
            "android_apk": "%s/%s" % (base, apk_name),
            "releases_page": "https://github.com/%s/releases/latest" % repo,
        },
        "release_notes": notes,
        "sha256": {"windows_exe": exe_sha, "android_apk": apk_sha},
        "files": {
            "windows_exe": {"filename": exe_name, "size_bytes": exe_size, "status": "released"},
            "android_apk": {"filename": apk_name, "size_bytes": apk_size, "status": "released"},
        },
    }
    for k in ("windows_exe", "android_apk"):
        assert SHA.match(new["sha256"][k])

    # ---- 1차 검증: 임시 파일 ------------------------------------------------
    tmp_path = manifest_path.with_name(manifest_path.name + ".tmp.%d" % os.getpid())
    payload = json.dumps(new, ensure_ascii=False, indent=2) + "\n"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())

    if args.no_validate:
        ok1, out1 = True, "(검증 생략 --no-validate)"
    else:
        ok1, out1 = run_validator(validator, tmp_path)

    def cleanup_tmp():
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass

    def emit(code, result, message):
        if args.json:
            print(json.dumps({"result": result, "message": message, "version": version,
                              "manifest": str(manifest_path), "dry_run": bool(args.dry_run)},
                             ensure_ascii=False))
        else:
            print(message)
        cleanup_tmp()
        sys.exit(code)

    if not ok1:
        emit(1, "failed", "검증 실패 — version.json 을 바꾸지 않았습니다.\n" + out1)

    if args.dry_run:
        emit(0, "dry-run-ok", "dry-run 통과(원본 그대로).\n" + out1)

    # ---- 백업 + 원자 교체 ----------------------------------------------------
    backup_dir = manifest_path.parent.parent / "backups"
    backup_path = backup_dir / ("version.json.bak-" + datetime.datetime.now(KST).strftime("%Y%m%d-%H%M%S-%f")[:-3])
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(manifest_path, backup_path)
    except OSError as e:
        emit(1, "failed", "백업 실패 — 원본 유지: %s" % e)

    os.replace(tmp_path, manifest_path)

    ok2, out2 = (True, "(검증 생략)") if args.no_validate else run_validator(validator, manifest_path)
    if not ok2:
        # 롤백
        try:
            shutil.copy2(backup_path, manifest_path)
        except OSError:
            with open(manifest_path, "w", encoding="utf-8") as f:
                f.write(orig_text)
        emit(1, "rolled-back", "교체 후 검증 실패 → 백업으로 롤백했습니다.\n" + out2)

    summary = [
        "version.json 갱신 완료 (원자 교체·검증 통과)",
        "  manifest     = %s" % manifest_path,
        "  backup       = %s" % backup_path,
        "  latest       = %s (min %s, force_update %s)" % (version, min_v, force),
        "  windows_exe  = %s  %d B  sha256 %s" % (exe_name, exe_size, exe_sha),
        "  android_apk  = %s  %d B  sha256 %s" % (apk_name, apk_size, apk_sha),
        "  download     = %s/%s" % (base, exe_name),
        "  download     = %s/%s" % (base, apk_name),
        out2,
    ]
    emit(0, "updated", "\n".join(summary))


if __name__ == "__main__":
    main()
