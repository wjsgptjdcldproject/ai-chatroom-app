#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""피클과 아이들 앱 빌드 파이프라인 — 전체 자체 검증 러너.

  python3 tests/run_all_checks.py

검사
  C1  JSON 문법 (windows/package.json · android/package.json · capacitor.config.json · 아이콘 manifest 등)
  C2  워크플로 YAML 파싱 · 잡/스텝 구조 · 모든 run 스텝 `bash -n`
  C3  prepare 잡 스크립트 시뮬레이션 (태그 push · 수동 입력 · 버전 불일치 · 잘못된 버전)
  C4  manifest 잡 스텝 시뮬레이션 (더미 exe/apk → SHA256SUMS · release-manifest.json · 요약)
  C5  scripts/update_release_manifest.py · make_release_manifest.py 테스트 (45개)
  C6  windows/src/main.js · preload.js 동작 테스트 (node · 가짜 electron 모듈 · 53개)
  C7  산출물 존재 (icon.ico · android assets · web/index.html · java 3종 · 템플릿 사본)
  C8  Android 템플릿 적용 스크립트 멱등성 (node)
결과: tests/report_all_checks.json
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = pathlib.Path(__file__).resolve().parent
BUILD = HERE.parent
WORKSPACE = BUILD.parent.parent

results = []


def rec(name, ok, detail=""):
    results.append({"name": name, "pass": bool(ok), "detail": str(detail)[:500]})
    print(("PASS " if ok else "FAIL ") + name + (("  — " + str(detail)[:170]) if detail else ")"))


def find_node():
    for c in (shutil.which("node"), "/workspace/bin/node24/bin/node", "/workspace/bin/node22/bin/node"):
        if c and os.path.isfile(c):
            return c
    return None


def find_npm_bin():
    n = find_node()
    if n:
        d = os.path.dirname(n)
        if os.path.isfile(os.path.join(d, "npm")):
            return d
    return None


def main():
    # C1 JSON
    for rel in ["windows/package.json", "android/package.json", "android/capacitor.config.json",
                "android/android/app/src/main/assets/capacitor.config.json"]:
        try:
            json.loads((BUILD / rel).read_text(encoding="utf-8"))
            rec("C1 JSON " + rel, True)
        except Exception as e:
            rec("C1 JSON " + rel, False, e)

    # C2 YAML + bash -n
    wf = BUILD / ".github" / "workflows" / "build-apps.yml"
    try:
        d = yaml.safe_load(wf.read_text(encoding="utf-8"))
        jobs = d["jobs"]
        rec("C2 YAML 파싱 · 잡 " + ",".join(jobs.keys()),
            set(jobs) == {"prepare", "windows", "android", "manifest", "publish"})
        nrun = 0
        bad = []
        for jn, j in jobs.items():
            for i, s in enumerate(j["steps"]):
                if "run" in s:
                    nrun += 1
                    f = tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False)
                    f.write(s["run"])
                    f.close()
                    r = subprocess.run(["bash", "-n", f.name], capture_output=True, text=True)
                    os.unlink(f.name)
                    if r.returncode != 0:
                        bad.append("%s#%d %s" % (jn, i, r.stderr.strip()[:120]))
        rec("C2 모든 run 스텝 bash -n (%d개)" % nrun, not bad, "; ".join(bad))
        # 트리거
        on = d.get("on", d.get(True))
        rec("C2 트리거(v* 태그 · workflow_dispatch)", "push" in on and "workflow_dispatch" in on)
        # 필수 스텝 키워드
        wtxt = wf.read_text(encoding="utf-8")
        for kw in ["electron-builder", "dist:win", "npx cap sync android", "capacitor-assets generate --android",
                   "apply_android_template.mjs", "make_release_manifest.py", "gh release create",
                   "sha256sum", "actions/upload-artifact@v4", "actions/download-artifact@v4"]:
            rec("C2 워크플로 핵심 단계 포함: " + kw, kw in wtxt)
    except Exception as e:
        rec("C2 YAML 파싱", False, e)
        d = None

    node = find_node()
    npmbin = find_npm_bin()
    env = os.environ.copy()
    if npmbin:
        env["PATH"] = npmbin + os.pathsep + env.get("PATH", "")

    if d is not None:
        # C3 prepare 시뮬레이션 (버전은 windows/package.json 에서 읽어 하드코딩을 피한다)
        sc = [s for s in d["jobs"]["prepare"]["steps"] if s.get("id") == "v"][0]["run"]
        ver = json.loads((BUILD / "windows" / "package.json").read_text(encoding="utf-8"))["version"]
        cases = [
            (dict(INPUT_VERSION="", GITHUB_REF_TYPE="tag", GITHUB_REF_NAME="v" + ver), 0, "version=" + ver),
            (dict(INPUT_VERSION=ver, GITHUB_REF_TYPE="branch", GITHUB_REF_NAME="main"), 0, "tag=v" + ver),
            (dict(INPUT_VERSION="", GITHUB_REF_TYPE="branch", GITHUB_REF_NAME="main"), 0, "publish=true"),
            (dict(INPUT_VERSION="9.9.9", GITHUB_REF_TYPE="branch", GITHUB_REF_NAME="main"), 1, "불일치"),
            (dict(INPUT_VERSION="v" + ver, GITHUB_REF_TYPE="branch", GITHUB_REF_NAME="main"), 1, "x.y.z"),
        ]
        for case, exp_rc, must in cases:
            e = env.copy()
            e.update(case)
            e["INPUT_PUBLISH"] = ""
            e["INPUT_PRERELEASE"] = ""
            of = tempfile.NamedTemporaryFile("w", delete=False)
            of.close()
            e["GITHUB_OUTPUT"] = of.name
            r = subprocess.run(["bash", "-c", sc], capture_output=True, text=True, env=e, cwd=str(BUILD))
            out = (r.stdout or "") + (r.stderr or "") + "\n" + pathlib.Path(of.name).read_text(encoding="utf-8")
            ok = r.returncode == exp_rc and must in out
            rec("C3 prepare 시뮬 %s → rc %d" % (case.get("INPUT_VERSION") or case["GITHUB_REF_NAME"], exp_rc), ok, out.strip()[:160])
            os.unlink(of.name)

        # C4 manifest 잡 시뮬레이션
        root = pathlib.Path(tempfile.mkdtemp())
        try:
            shutil.copytree(BUILD / "scripts", root / "scripts")
            (root / "release-assets").mkdir()
            (root / "release-assets" / "AI-Chatroom-Setup-1.0.0.exe").write_bytes(b"MZ" + b"0" * 5000)
            (root / "release-assets" / "AI-Chatroom-1.0.0.apk").write_bytes(b"PK" + b"1" * 7000)
            summary = root / "summary.md"
            summary.write_text("")
            e = env.copy()
            e.update(VERSION="1.0.0", TAG="v1.0.0", REPO="demo/ai-chatroom", PUBLISH="true",
                     GITHUB_STEP_SUMMARY=str(summary))
            allok = True
            for s in d["jobs"]["manifest"]["steps"]:
                if "run" in s:
                    r = subprocess.run(["bash", "-c", s["run"]], capture_output=True, text=True, env=e, cwd=str(root))
                    if r.returncode != 0:
                        allok = False
                        rec("C4 manifest 스텝 " + str(s.get("name")), False, r.stderr[-200:])
            rec("C4 manifest 잡 스텝 전부 성공", allok)
            mp = root / "release-assets" / "release-manifest.json"
            okm = mp.is_file()
            m = json.loads(mp.read_text(encoding="utf-8")) if okm else {}
            rec("C4 release-manifest.json 생성 · released · SHA256 64hex · github URL",
                okm and m.get("build_status") == "released" and len(m.get("sha256", {}).get("windows_exe", "")) == 64
                and m["download_urls"]["windows_exe"] == "https://github.com/demo/ai-chatroom/releases/download/v1.0.0/AI-Chatroom-Setup-1.0.0.exe")
            sums = (root / "release-assets" / "SHA256SUMS.txt").read_text(encoding="utf-8") if (root / "release-assets" / "SHA256SUMS.txt").is_file() else ""
            rec("C4 SHA256SUMS.txt (exe · apk 두 줄)", len([x for x in sums.splitlines() if x.strip()]) == 2)
            stxt = summary.read_text(encoding="utf-8")
            rec("C4 step summary 표기", "피클과 아이들 v1.0.0 빌드 완료" in stxt and m.get("sha256", {}).get("android_apk", "x") in stxt)
            notes_ok = (root / "release_notes.md").is_file() and "AI-Chatroom-Setup-1.0.0.exe" in (root / "release_notes.md").read_text(encoding="utf-8")
            rec("C4 release_notes.md", notes_ok)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    # C5 update_release_manifest 테스트
    r = subprocess.run([sys.executable, str(HERE / "test_update_release_manifest.py")], capture_output=True, text=True)
    last = [l for l in (r.stdout or "").splitlines() if "PASS ===" in l]
    rec("C5 update/make release manifest 테스트", r.returncode == 0, last[-1] if last else (r.stdout or r.stderr)[-200:])

    # C6 windows node 테스트
    if node:
        r = subprocess.run([node, str(HERE / "test_windows_main.cjs")], capture_output=True, text=True, env=env)
        last = [l for l in (r.stdout or "").splitlines() if "PASS ===" in l]
        rec("C6 Windows main/preload 테스트(node)", r.returncode == 0, last[-1] if last else (r.stdout or r.stderr)[-200:])
    else:
        rec("C6 Windows main/preload 테스트(node)", False, "node 없음")

    # C7 산출물 존재
    must = [
        "windows/src/main.js", "windows/src/preload.js", "windows/src/setup.html", "windows/src/offline.html",
        "windows/build/icon.ico", "windows/build/icon.png",
        "android/web/index.html", "android/web/icon.png", "android/capacitor.config.json",
        "android/assets/icon-only.png", "android/assets/icon-foreground.png", "android/assets/icon-background.png",
        "android/assets/splash.png", "android/assets/splash-dark.png",
        "android/template/android/app/src/main/AndroidManifest.xml",
        "android/template/android/app/src/main/java/com/chunbong/aichatroom/MainActivity.java",
        "android/template/android/app/src/main/java/com/chunbong/aichatroom/ChatroomWebActivity.java",
        "android/template/android/app/src/main/java/com/chunbong/aichatroom/ChatroomShellPlugin.java",
        "android/template/android/app/src/main/res/values/strings.xml",
        "android/template/android/app/src/main/res/values/styles.xml",
        "android/template/android/app/src/main/res/values/colors.xml",
        "android/android/app/src/main/java/com/chunbong/aichatroom/ChatroomWebActivity.java",
        "android/android/app/src/main/AndroidManifest.xml",
        "scripts/update_release_manifest.py", "scripts/make_release_manifest.py", "scripts/make_icons.py",
        ".github/workflows/build-apps.yml", "BUILD_AND_RELEASE_GUIDE.md", "README.md",
    ]
    missing = [m for m in must if not (BUILD / m).is_file()]
    rec("C7 필수 산출물 %d개 존재" % len(must), not missing, "누락: " + ", ".join(missing))
    # 템플릿 ↔ 적용본 동일성
    same = True
    for rel in ["app/src/main/AndroidManifest.xml",
                "app/src/main/java/com/chunbong/aichatroom/MainActivity.java",
                "app/src/main/java/com/chunbong/aichatroom/ChatroomWebActivity.java",
                "app/src/main/java/com/chunbong/aichatroom/ChatroomShellPlugin.java",
                "app/src/main/res/values/strings.xml",
                "app/src/main/res/values/styles.xml",
                "app/src/main/res/values/colors.xml"]:
        a = (BUILD / "android/template/android" / rel).read_bytes()
        b = (BUILD / "android/android" / rel).read_bytes()
        if a != b:
            same = False
    rec("C7 android/template == android/android (적용본 일치)", same)
    # 앱 ID · 이름 · 산출물 이름
    meta = json.loads((BUILD / "android/capacitor.config.json").read_text(encoding="utf-8"))
    rec("C7 capacitor appId/appName", meta["appId"] == "com.chunbong.aichatroom" and meta["appName"] == "피클과 아이들")
    sxml = (BUILD / "android/android/app/src/main/res/values/strings.xml").read_text(encoding="utf-8")
    rec("C7 strings.xml app_name=피클과 아이들", "<string name=\"app_name\">피클과 아이들</string>" in sxml)
    bg = (BUILD / "android/android/app/build.gradle").read_text(encoding="utf-8")
    aver = json.loads((BUILD / "android/package.json").read_text(encoding="utf-8"))["version"]
    _m = aver.split(".")
    avercode = int(_m[0]) * 10000 + int(_m[1]) * 100 + int(_m[2])
    rec("C7 build.gradle versionName %s · versionCode %d · signing 블록" % (aver, avercode),
        ('versionName "%s"' % aver) in bg and ("versionCode %d" % avercode) in bg and "chatroom-signing" in bg and "minifyEnabled false" in bg)
    icxml = (BUILD / "android/android/app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml").read_text(encoding="utf-8")
    rec("C7 어댑티브 아이콘(공식 아이콘 반영 mipmap)", "ic_launcher_foreground" in icxml)
    jmx = (BUILD / "android/android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    # v1.0.3: usesCleartextTraffic=false + network_security_config(127.0.0.1·localhost 만 cleartext) + allowBackup=false
    nsc = (BUILD / "android/android/app/src/main/res/xml/network_security_config.xml")
    rec("C7 manifest: ChatroomWebActivity · cleartext=false · networkSecurityConfig · allowBackup=false · INTERNET",
        'android:name=".ChatroomWebActivity"' in jmx and 'android:usesCleartextTraffic="false"' in jmx
        and 'android:networkSecurityConfig="@xml/network_security_config"' in jmx and 'android:allowBackup="false"' in jmx
        and "android.permission.INTERNET" in jmx and nsc.is_file() and 'cleartextTrafficPermitted="false"' in nsc.read_text(encoding="utf-8"))
    # v1.0.4 Edge-to-Edge 풀스크린: 액티비티 2개 + 테마 + WebView 확장 + 라이트 배경용 어두운 아이콘
    cwa = (BUILD / "android/android/app/src/main/java/com/chunbong/aichatroom/ChatroomWebActivity.java").read_text(encoding="utf-8")
    mja = (BUILD / "android/android/app/src/main/java/com/chunbong/aichatroom/MainActivity.java").read_text(encoding="utf-8")
    stx = (BUILD / "android/android/app/src/main/res/values/styles.xml").read_text(encoding="utf-8")
    edge_java = all(k in cwa for k in [
        "EdgeToEdge.enable(this)", "WindowCompat.setDecorFitsSystemWindows(w, false)",
        "w.setStatusBarColor(Color.TRANSPARENT)", "w.setNavigationBarColor(Color.TRANSPARENT)",
        "setAppearanceLightStatusBars(true)", "setAppearanceLightNavigationBars(true)",
        "webView.setFitsSystemWindows(false)", "v.setPadding(0, 0, 0, 0)",
        "injectSafeAreaFallback"]) and "v.setPadding(0, bars.top, 0, bars.bottom)" not in cwa
    rec("C7 v1.0.4 Edge-to-Edge ChatroomWebActivity(투명 바·라이트 아이콘·웹뷰 확장·safe-area 폴백)", edge_java)
    edge_main = all(k in mja for k in ["EdgeToEdge.enable(this)", "setAppearanceLightStatusBars(true)",
                                        "setAppearanceLightNavigationBars(true)", "setDecorFitsSystemWindows(w, false)"])
    rec("C7 v1.0.4 Edge-to-Edge MainActivity(연결 화면)", edge_main)
    edge_style = all(k in stx for k in [
        '<item name="android:statusBarColor">@android:color/transparent</item>',
        '<item name="android:navigationBarColor">@android:color/transparent</item>',
        '<item name="android:windowLightStatusBar">true</item>',
        '<item name="android:windowLightNavigationBar">true</item>',
        '<item name="android:windowLayoutInDisplayCutoutMode">shortEdges</item>',
        '<item name="android:enforceStatusBarContrast">false</item>'])
    rec("C7 v1.0.4 styles.xml(투명 statusBar/navigationBar · 라이트 아이콘 · 컷아웃 shortEdges)", edge_style)
    ccfg = json.loads((BUILD / "android/capacitor.config.json").read_text(encoding="utf-8"))
    sb = (ccfg.get("plugins") or {}).get("SystemBars") or {}
    # v1.0.7: SystemBars 인셋 처리는 disable — DecorView 인셋은 MainActivity 가 직접 소유한다(아래 C11)
    rec("C7 v1.0.4 capacitor SystemBars(style LIGHT 유지 · v1.0.7 insetsHandling disable)",
        sb.get("style") == "LIGHT" and sb.get("insetsHandling") == "disable")
    wconn = (BUILD / "android/web/index.html").read_text(encoding="utf-8")
    rec("C7 v1.0.4 연결 화면 safe-area(--safe-area-inset-top/bottom · viewport-fit=cover)",
        "--safe-area-inset-top" in wconn and "--safe-area-inset-bottom" in wconn and "viewport-fit=cover" in wconn)
    # v1.0.5 ActionBar 제거 — 연결 화면(MainActivity) 위에 겹치던 AppCompat ActionBar(Toolbar) 완전 제거
    nobar_main = all(k in mja for k in [
        "supportRequestWindowFeature(Window.FEATURE_NO_TITLE)",
        "getSupportActionBar()", "ab.hide()", "hideActionBar();"]) and mja.index("supportRequestWindowFeature") < mja.index("super.onCreate(savedInstanceState)")
    rec("C7 v1.0.5 ActionBar 제거 MainActivity(super 이전 FEATURE_NO_TITLE · hideActionBar)", nobar_main)
    edge_main_inset = all(k in mja for k in [
        "clearDecorFitsSystemWindows()", "ViewCompat.setFitsSystemWindows(v, false)",
        "clearFitsSystemWindows(w.getDecorView())", "WindowCompat.setDecorFitsSystemWindows(w, false)"])
    rec("C7 v1.0.5 MainActivity 윈도우 인셋(서브데코 fitsSystemWindows=false → 상태바 뒤까지 100%)", edge_main_inset)
    launch = stx.split("AppTheme.NoActionBarLaunch")[1] if "AppTheme.NoActionBarLaunch" in stx else ""
    nobar_style = ('<item name="windowActionBar">false</item>' in launch and '<item name="windowNoTitle">true</item>' in launch
                   and '<item name="android:windowNoTitle">true</item>' in launch
                   and 'parent="Theme.SplashScreen"' in launch)
    rec("C7 v1.0.5 styles.xml NoActionBarLaunch(windowActionBar=false · windowNoTitle=true · android:windowNoTitle)", nobar_style)
    rec("C7 v1.0.5 AppTheme 부모 NoActionBar", 'name="AppTheme" parent="Theme.AppCompat.Light.NoActionBar"' in stx)
    rec("C7 v1.0.5 연결 화면 meta app-version == %s" % aver,
        ('<meta name="app-version" content="%s">' % aver) in wconn)
    rn = BUILD / "release-notes" / ("v%s.md" % aver)
    rec("C7 release-notes/v%s.md 존재" % aver, rn.is_file() and "- " in rn.read_text(encoding="utf-8"))

    # C8 apply 스크립트 멱등성
    if node:
        r1 = subprocess.run([node, str(BUILD / "android/scripts/apply_android_template.mjs")], capture_output=True, text=True, env=env, cwd=str(BUILD / "android"))
        g1 = (BUILD / "android/android/app/build.gradle").read_text(encoding="utf-8")
        r2 = subprocess.run([node, str(BUILD / "android/scripts/apply_android_template.mjs")], capture_output=True, text=True, env=env, cwd=str(BUILD / "android"))
        g2 = (BUILD / "android/android/app/build.gradle").read_text(encoding="utf-8")
        rec("C8 android 템플릿 적용 멱등(2회 실행 동일 · rc 0)", r1.returncode == 0 and r2.returncode == 0 and g1 == g2 and g2.count(">>> chatroom-signing") == 1,
            (r2.stdout or r2.stderr).strip().splitlines()[0] if (r2.stdout or r2.stderr).strip() else "")
    # py_compile
    pc = subprocess.run([sys.executable, "-m", "py_compile",
                         str(BUILD / "scripts/update_release_manifest.py"),
                         str(BUILD / "scripts/make_release_manifest.py"),
                         str(BUILD / "scripts/make_icons.py"),
                         str(BUILD / "scripts/check_version_gate.py")], capture_output=True, text=True)
    rec("C9 python 스크립트 py_compile", pc.returncode == 0, pc.stderr[-200:])

    # C9 v1.0.5 버전 3자 일치 하드게이트 (package.json · version.json · index.html meta app-version)
    gate = BUILD / "scripts" / "check_version_gate.py"
    r = subprocess.run([sys.executable, str(gate), "--expect", aver], capture_output=True, text=True, cwd=str(BUILD))
    rec("C9 version-gate PASS(현재 저장소 · expect=%s)" % aver, r.returncode == 0 and "[version-gate] PASS" in r.stdout,
        (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr).strip() else "")
    r = subprocess.run([sys.executable, str(gate), "--expect", "9.9.9"], capture_output=True, text=True, cwd=str(BUILD))
    rec("C9 version-gate --expect 불일치 → exit 1", r.returncode == 1 and "FAIL" in r.stdout)
    # index.html meta 만 1.0.0 으로 어긋난 사본 → exit 1 (v1.0.4 사고 재현)
    gtmp = pathlib.Path(tempfile.mkdtemp())
    try:
        for rel in ("windows/package.json", "android/package.json", "version.json", "android/web/index.html",
                    "android/android/app/build.gradle"):
            dst = gtmp / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes((BUILD / rel).read_bytes())
        h = (gtmp / "android/web/index.html").read_text(encoding="utf-8")
        h = h.replace('<meta name="app-version" content="%s">' % aver, '<meta name="app-version" content="1.0.0">')
        (gtmp / "android/web/index.html").write_text(h, encoding="utf-8")
        r = subprocess.run([sys.executable, str(gate), "--root", str(gtmp), "--expect", aver], capture_output=True, text=True)
        rec("C9 version-gate index.html meta 어긋나면 exit 1(v1.0.4 사고 재현)", r.returncode == 1 and "FAIL G4" in r.stdout)
        # version.json latest_version 만 어긋난 사본 → exit 1
        vjd = json.loads((gtmp / "version.json").read_text(encoding="utf-8"))
        vjd["latest_version"] = "1.0.4"
        (gtmp / "version.json").write_text(json.dumps(vjd, ensure_ascii=False), encoding="utf-8")
        (gtmp / "android/web/index.html").write_bytes((BUILD / "android/web/index.html").read_bytes())
        r = subprocess.run([sys.executable, str(gate), "--root", str(gtmp), "--expect", aver], capture_output=True, text=True)
        rec("C9 version-gate version.json latest_version 어긋나면 exit 1", r.returncode == 1 and "FAIL G2" in r.stdout)
    finally:
        shutil.rmtree(gtmp, ignore_errors=True)
    # C9 워크플로 prepare 잡에 하드게이트 스텝 포함
    wf2 = (BUILD / ".github/workflows/build-apps.yml").read_text(encoding="utf-8")
    gate_before_build = ("check_version_gate.py --expect" in wf2) and (wf2.index("check_version_gate.py") < wf2.index("\n  windows:"))
    rec("C9 워크플로 prepare 잡에 check_version_gate 스텝(빌드 잡보다 앞)", gate_before_build)

    # C10 v1.0.6 정식 릴리스 서명 CI (Secrets 4개 확인 · apksigner verify · 인증서 지문 하드게이트)
    rec("C10 워크플로 서명 Secrets 4개 확인(ANDROID_KEYSTORE_BASE64/PASSWORD/ALIAS/KEY_PASSWORD)",
        all(("secrets." + n) in wf2 for n in ("ANDROID_KEYSTORE_BASE64", "ANDROID_KEYSTORE_PASSWORD",
                                               "ANDROID_KEY_ALIAS", "ANDROID_KEY_PASSWORD")))
    rec("C10 워크플로 apksigner verify + 인증서 SHA-256 지문 하드게이트",
        'apksigner" verify --verbose --print-certs' in wf2
        and "EXPECTED_RELEASE_CERT_SHA256: '4f9368c26bb9d1b4988363ba2db23f379b58d91612e178917d83127e35f07d91'" in wf2
        and "certificate SHA-256 digest:" in wf2 and "application-debuggable" in wf2)
    rec("C10 서명 검증은 서명 빌드(has_keystore == 'true')에만 · 버전 게이트 유지",
        "has_keystore == 'true'" in wf2 and "check_version_gate.py --expect" in wf2)

    # C11 v1.0.7 연결 화면 인셋 보정 — WindowInsetsCompat.Type.systemBars() 기준 · SystemBars 플러그인 패딩 제거
    v107_main = all(k in mja for k in [
        "WindowInsetsCompat.Type.systemBars()", "WindowInsetsCompat.Type.displayCutout()",
        "WindowInsetsCompat.Type.ime()", "ViewCompat.setOnApplyWindowInsetsListener(decor",
        "v.setPadding(0, 0, 0, imeVisible ? ime.bottom : 0)", "injectSafeAreaCss",
        "--safe-area-inset-top", "addWebViewListener", "onPageCommitVisible",
        "ViewCompat.requestApplyInsets(decor)"])
    rec("C11 v1.0.7 MainActivity 인셋(DecorView 리스너 · systemBars 기준 · 상단패딩0 · IME 하단 · CSS 변수 주입)", v107_main)
    no_plugin_pad = ("applyConnectionInsetListener();" in mja
                     and mja.index("applyConnectionInsetListener();") > mja.index("super.onCreate(savedInstanceState)")
                     and "insetsHandling" in (BUILD / "android/capacitor.config.json").read_text(encoding="utf-8"))
    rec("C11 v1.0.7 연결 화면 인셋 리스너가 super.onCreate 이후에 설치된다", no_plugin_pad)
    acc = json.loads((BUILD / "android/android/app/src/main/assets/capacitor.config.json").read_text(encoding="utf-8"))
    sb2 = (acc.get("plugins") or {}).get("SystemBars") or {}
    rec("C11 v1.0.7 적용본 assets/capacitor.config.json SystemBars insetsHandling disable",
        sb2.get("insetsHandling") == "disable" and sb2.get("style") == "LIGHT")
    vj2 = json.loads((BUILD / "version.json").read_text(encoding="utf-8"))
    rec("C11 version.json latest_version %s · tag v%s" % (aver, aver),
        vj2.get("latest_version") == aver and vj2.get("tag") == ("v" + aver) and vj2.get("min_supported_version") == "1.0.0")
    rn107 = BUILD / "release-notes" / "v1.0.7.md"
    rec("C11 v1.0.7 release-notes 존재 · 인셋 보정 문구",
        rn107.is_file() and "insetsHandling" in rn107.read_text(encoding="utf-8"))

    # C12 v1.0.8 — PK-10(Android 딥링크 origin 정규화) · PK-11(Windows offline.html 자동 재연결 30회 상한 보존)
    csj = (BUILD / "android/android/app/src/main/java/com/chunbong/aichatroom/ChatroomShellPlugin.java").read_text(encoding="utf-8")
    pk10_java = all(k in mja for k in [
        "ChatroomShellPlugin.normalizeOrigin(launch)",
        "sp.edit().putString(ChatroomShellPlugin.KEY_URL, base).apply()",
        "healSavedBase(saved, DEEP_LINK_HOST)",
        "return openWeb(base, launch);",
    ]) and "normalizeBase(launch)" not in mja
    rec("C12 v1.0.8 PK-10 MainActivity: KEY_URL 에 normalizeOrigin(launch) 순수 origin 저장 · 경로는 launchUrl 로만", pk10_java)
    pk10_plugin = all(k in csj for k in [
        "public static String normalizeOrigin(String raw)",
        "new URI(s)",
        "port == 443", "port == 80",
        "public static String healSavedBase(String saved, String deepLinkHost)",
        "sp.edit().putString(KEY_URL, origin).apply()",
    ])
    rec("C12 v1.0.8 PK-10 ChatroomShellPlugin: normalizeOrigin(URI·기본포트 제거·비표준 포트 유지) · healSavedBase · open() 도 origin 저장", pk10_plugin)
    tpl_main = (BUILD / "android/template/android/app/src/main/java/com/chunbong/aichatroom/MainActivity.java").read_text(encoding="utf-8")
    tpl_csj = (BUILD / "android/template/android/app/src/main/java/com/chunbong/aichatroom/ChatroomShellPlugin.java").read_text(encoding="utf-8")
    rec("C12 v1.0.8 템플릿 == 적용본(PK-10 수정)", tpl_main == mja and tpl_csj == csj)
    ut = BUILD / "android/android/app/src/test/java/com/chunbong/aichatroom/ChatroomUrlNormalizeTest.java"
    ut_t = BUILD / "android/template/android/app/src/test/java/com/chunbong/aichatroom/ChatroomUrlNormalizeTest.java"
    utxt = ut.read_text(encoding="utf-8") if ut.is_file() else ""
    rec("C12 v1.0.8 Android 단위 테스트 ChatroomUrlNormalizeTest(템플릿=적용본 · deepLink 경로→origin)",
        ut.is_file() and ut_t.is_file() and utxt == ut_t.read_text(encoding="utf-8")
        and 'normalizeOrigin("https://chat.trendpicklog.com/video-team?token=abc123#msg-7")' in utxt and "healSavedBase" in utxt)
    wmain = (BUILD / "windows/src/main.js").read_text(encoding="utf-8")
    woff = (BUILD / "windows/src/offline.html").read_text(encoding="utf-8")
    wpre = (BUILD / "windows/src/preload.js").read_text(encoding="utf-8")
    pk11_main = all(k in wmain for k in [
        "MAX_AUTO_RECONNECT = 30", "let autoReconnectCount = 0", "autoRetries: String(autoReconnectCount)",
        "maxAutoRetries: String(MAX_AUTO_RECONNECT)", "auto: autoReconnectCount < MAX_AUTO_RECONNECT ? '1' : '0'",
        "if (autoReconnectCount >= MAX_AUTO_RECONNECT) return;", "if (manual) {", "wc.on('did-finish-load'"])
    rec("C12 v1.0.8 PK-11 Windows main: 메인 프로세스 재연결 카운터(30 상한) · 쿼리 전달 · 수동 리셋 · did-finish-load 리셋", pk11_main)
    pk11_html = all(k in woff for k in [
        'q.get("autoRetries")', 'q.get("maxAutoRetries")', 'q.get("auto")', "api.retryNow", "if (!autoOn) return;",
        '자동 재연결 " + maxTries + "회를 모두 시도']) and "if (tries > 30)" not in woff
    rec("C12 v1.0.8 PK-11 offline.html: 메인 카운터 쿼리 사용 · 30회 도달 시 자동 재시도 정지 · 수동 retryNow", pk11_html)
    rec("C12 v1.0.8 preload: retryNow(app:reconnect manual:true)",
        "retryNow: () => ipcRenderer.send('app:reconnect', { manual: true })" in wpre)
    rec("C12 v1.0.8 release-notes/v1.0.8.md 존재 · PK-10/PK-11 문구",
        rn.is_file() and rn.name == "v1.0.8.md" and "PK-10" in rn.read_text(encoding="utf-8") and "PK-11" in rn.read_text(encoding="utf-8"))

    passed = sum(1 for r in results if r["pass"])
    total = len(results)
    report = {"total": total, "passed": passed, "failed": total - passed, "node": node, "results": results}
    (HERE / "report_all_checks.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n=== %d / %d PASS ===" % (passed, total))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
