#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""release-manifest.json 생성 — GitHub Actions 빌드 워크플로가 릴리스 자산으로 올린다.

  python3 scripts/make_release_manifest.py \
      --version 1.0.0 --repo OWNER/REPO --tag v1.0.0 \
      --exe dist/AI-Chatroom-Setup-1.0.0.exe --apk dist/AI-Chatroom-1.0.0.apk \
      --notes-file release_notes.md --out release-manifest.json

출력은 다운로드 사이트 `public/version.json` 과 같은 스키마(schema_version 1)이며,
download_urls 가 이번 GitHub Release 자산 주소로 채워진 `build_status: "released"` 매니페스트다.
(`scripts/update_release_manifest.py` 로 그대로 public/version.json 에 반영할 수 있다.)
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_notes(path):
    if not path:
        return None
    txt = pathlib.Path(path).read_text(encoding="utf-8")
    out = []
    for line in txt.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            continue
        s = re.sub(r"^[-*•]\s*", "", s)
        if s:
            out.append(s)
    return out or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--repo", required=True, help="GitHub owner/repo")
    ap.add_argument("--tag", default="")
    ap.add_argument("--exe", required=True)
    ap.add_argument("--apk", required=True)
    ap.add_argument("--min-supported", default="")
    ap.add_argument("--force-update", default="true")
    ap.add_argument("--released-at", default="")
    ap.add_argument("--notes-file", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    version = args.version.strip()
    if not SEMVER.match(version):
        sys.exit("version must be x.y.z: %r" % args.version)
    repo = args.repo.strip().strip("/")
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo) or "OWNER" in repo or "REPO" in repo:
        sys.exit("repo must be GitHub owner/repo (실제 값): %r" % args.repo)
    tag = (args.tag or ("v" + version)).strip()
    min_v = (args.min_supported or version).strip()
    if not SEMVER.match(min_v):
        sys.exit("min-supported must be x.y.z: %r" % min_v)
    if tuple(int(x) for x in min_v.split(".")) > tuple(int(x) for x in version.split(".")):
        sys.exit("min_supported_version(%s) > latest_version(%s)" % (min_v, version))
    force = args.force_update.strip().lower() in ("1", "true", "yes")

    exe = pathlib.Path(args.exe)
    apk = pathlib.Path(args.apk)
    for p in (exe, apk):
        if not p.is_file():
            sys.exit("missing binary: %s" % p)
    exe_name, apk_name = exe.name, apk.name
    if exe_name != "AI-Chatroom-Setup-%s.exe" % version:
        sys.exit("exe 파일 이름이 규칙과 다릅니다: %s (기대: AI-Chatroom-Setup-%s.exe)" % (exe_name, version))
    if apk_name != "AI-Chatroom-%s.apk" % version:
        sys.exit("apk 파일 이름이 규칙과 다릅니다: %s (기대: AI-Chatroom-%s.apk)" % (apk_name, version))

    base = "https://github.com/%s/releases/download/%s" % (repo, tag)
    released_at = args.released_at.strip() or datetime.datetime.now(
        datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d")
    notes = parse_notes(args.notes_file) or ["피클과 아이들 v%s (Windows · Android)" % version]

    manifest = {
        "schema_version": 1,
        "app_name": "피클과 아이들",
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
        "sha256": {
            "windows_exe": sha256_of(exe),
            "android_apk": sha256_of(apk),
        },
        "files": {
            "windows_exe": {"filename": exe_name, "size_bytes": exe.stat().st_size, "status": "released"},
            "android_apk": {"filename": apk_name, "size_bytes": apk.stat().st_size, "status": "released"},
        },
    }
    out = pathlib.Path(args.out)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote %s" % out)
    print("  version      = %s (min %s, force_update %s, tag %s)" % (version, min_v, force, tag))
    print("  windows_exe  = %s  %d B  sha256 %s" % (exe_name, manifest["files"]["windows_exe"]["size_bytes"], manifest["sha256"]["windows_exe"]))
    print("  android_apk  = %s  %d B  sha256 %s" % (apk_name, manifest["files"]["android_apk"]["size_bytes"], manifest["sha256"]["android_apk"]))


if __name__ == "__main__":
    main()
