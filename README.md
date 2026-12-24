# 📦 피클과 아이들 — 무료 `.exe` / `.apk` 빌드·배포 파이프라인

> **피클과 아이들 v7**(그록 7명 공식 아바타 + 강제 업데이트 게이트 포함)을
> **Windows(`.exe`)** · **Android(`.apk`)** 설치 파일로 **무료** 빌드·배포하기 위한 완전한 패키지.
> Play Store $25 · 유료 도메인 · 유료 플랜 없이 **GitHub Actions + GitHub Releases** 만으로 돈다.

- 상세 절차: **[BUILD_AND_RELEASE_GUIDE.md](BUILD_AND_RELEASE_GUIDE.md)** (초보자 단계별)
- 빌드 결과물 이름 규칙(정본):
  - Windows `AI-Chatroom-Setup-<version>.exe` (electron-builder NSIS x64)
  - Android `AI-Chatroom-<version>.apk` (Capacitor · `com.chunbong.aichatroom`)
  - 현재 버전 `1.0.6`
  - 버전 정본: `version.json` · `windows|android/package.json` · `android/web/index.html` `<meta name="app-version">` 3자 일치 — CI 하드게이트 `scripts/check_version_gate.py` (어긋나면 빌드 실패)

---

## 1. 이 폴더가 곧 GitHub 저장소 루트입니다

```
ai-chatroom-app-build/                 ← 새 GitHub 저장소에 그대로 push
├─ .github/workflows/build-apps.yml    ← 태그 push(v*) / Run workflow → .exe + .apk 동시 빌드 → GitHub Release + release-manifest.json
├─ windows/                            ← Windows(.exe) Electron 프로젝트
│  ├─ package.json                     ← electron-builder NSIS 설정 · artifactName AI-Chatroom-Setup-${version}.exe
│  ├─ src/main.js                      ← 메인 프로세스 (서버 URL · X-Client-Version 주입 · 외부 링크 가로채기 · 오프라인 페이지)
│  ├─ src/preload.js                   ← contextBridge (로컬 페이지에만 셸 API)
│  ├─ src/setup.html                   ← 첫 실행 서버 주소 입력 창
│  ├─ src/offline.html                 ← 서버 연결 실패 안내(다시 시도 · 서버 주소 변경)
│  └─ build/icon.ico · icon.png        ← 확정 아이콘 3번(화이트 세라믹+6 AI 궤도 링 · work/ai-chatroom-app-icons/icon-3-orbit-prism.png) 변환
├─ android/                            ← Android(.apk) Capacitor 프로젝트
│  ├─ package.json · capacitor.config.json   ← appId com.chunbong.aichatroom · appName 피클과 아이들
│  ├─ web/index.html                   ← 첫 실행 서버 주소 연결 화면(1회 입력·저장)
│  ├─ assets/                          ← @capacitor/assets 입력(icon-only · foreground · background · splash · splash-dark)
│  ├─ scripts/apply_android_template.mjs ← 멱등 템플릿 적용(멱등 · versionName · release 서명 블록)
│  ├─ template/android/...             ← AndroidManifest · MainActivity · ChatroomWebActivity · ChatroomShellPlugin · strings.xml
│  └─ android/                         ← `npx cap add android` 로 생성된 실제 Gradle 프로젝트(템플릿 적용 완료)
├─ scripts/
│  ├─ update_release_manifest.py       ← 실제 .exe/.apk → public/version.json 원자 갱신 + validate_manifest.py 검증
│  ├─ make_release_manifest.py         ← CI용 release-manifest.json 생성
│  └─ make_icons.py                    ← 확정 아이콘 → .ico · png · 스플래시 재생성(16~48px 대비 보정 프레임 포함)
├─ tests/                              ← 자체 검증(45 + 53 + 30여 항목) · report_*.json
├─ docs/                               ← 아이콘 미리보기 · 안드로이드 런처/스플래시 미리보기
├─ BUILD_AND_RELEASE_GUIDE.md          ← 단계별 가이드
└─ README.md
```

## 2. 설계 선택 (사유 명시)

| 항목 | 선택 | 사유 |
|---|---|---|
| Windows 래퍼 | **Electron 45 + electron-builder 26 (NSIS)** — Tauri 대신 | GitHub `windows-latest` 러너에 Node만 있으면 되고 Rust·MSVC 빌드 체인이 필요 없다. `electron-builder` NSIS는 산출물 이름(`artifactName`)·설치 경로 선택·바로가기를 그대로 제어한다. `session.webRequest.onBeforeSendHeaders`로 모든 http(s) 요청에 `X-Client-Version`을 한 줄로 주입하고, `setWindowOpenHandler`/`will-navigate`로 강제 업데이트 오버레이의 다운로드 링크를 안전하게 가로채기 쉽다. Tauri는 Rust 툴체인·WebView2 로더·커스텀 HTTP 레이어가 필요해 유지보수 부담이 크다. |
| Android 래퍼 | **Capacitor 9** (앱 ID `com.chunbong.aichatroom`) | Capacitor CLI가 Gradle 프로젝트·wrapper·리소스 파이프라인을 만들어 주고 `@capacitor/assets`로 확정 아이콘·스플래시(적응형 아이콘 포함)를 자동 생성한다. Capacitor 브리지 화면(연결 화면) → 네이티브 `ChatroomWebActivity`(전체 화면 WebView)로 넘겨 원격 서버를 로드하고, 네이티브로 `version.json`을 확인해 강제 업데이트를 웹뷰 진입 전에도 차단한다. |
| 배포 | **GitHub Releases(무료)** + 다운로드 사이트(Cloudflare Pages / GitHub Pages) | 설치 파일은 GitHub Release 자산으로 올리고, 다운로드 사이트 `public/version.json`의 `download_urls`가 그 주소를 가리킨다. Play Store·유료 서명 불필요. |

## 3. 강제 업데이트 게이트 호환 (v7 웹앱·서버와 같은 규칙)

```
차단 ⇔ client_version < min_supported_version
       OR (force_update === true AND client_version < latest_version)
```

| 위치 | 하는 일 |
|---|---|
| 웹앱 `webapp/index.html` (v7) | 기동·5분·포커스 복귀 시 `/version.json` 조회 → 차단 시 `#forceUpdate` 전체 화면 오버레이. 모든 API 요청에 `X-Client-Version` 부착. |
| **Windows Electron** | 모든 http(s) 요청에 `X-Client-Version: <앱 버전>` **자동 주입**. 오버레이의 `.exe/.apk` 링크(`#fuWin`·`#fuApk`)는 `will-navigate`/`setWindowOpenHandler`가 가로채 **허용 https 호스트(github.com 계열)만 시스템 브라우저로** 연다. 같은 서버 안 링크는 앱 안에서 이동. |
| **Android Capacitor** | `ChatroomWebActivity`가 기동 전·5분·포그라운드 복귀 시 `<서버>/version.json`을 **네이티브로** 확인 → 차단이면 웹뷰를 로드하지 않고(또는 입력을 막고) 네이티브 오버레이 + 다운로드 버튼(https 허용 호스트만 시스템 브라우저). 메인 문서 요청에 `X-Client-Version` 헤더, API 요청은 웹앱이 부착. |
| 서버 `webapp/server.py` | `X-Client-Version` 없음/미달 → `426 CLIENT_VERSION_UNSUPPORTED`. 원격 `version.json` 동기화. |

- 앱은 `min_supported_version`을 하드코딩하지 않고 항상 서버가 서빙하는 `version.json`에서 받는다(원격으로 잠글 수 있음).
- 매니페스트 `build_status: "released"` + 실 https URL + SHA256 64hex 가 모두 맞을 때만 서버가 원격 정본으로 채택한다(`scripts/update_release_manifest.py`가 이 형식을 보장).

## 4. 30초 요약 (자세한 건 가이드)

```bash
# 1) 새 GitHub 저장소에 이 폴더를 push (public 권장 — Actions 무료)
cd work/ai-chatroom-app-build
git init -b main && git add . && git commit -m "feat: 피클과 아이들 exe/apk 빌드 파이프라인 v1.0.0"
git remote add origin https://github.com/<owner>/ai-chatroom-app.git
git push -u origin main

# 2) 태그 push → Actions가 .exe + .apk 빌드 → GitHub Release + release-manifest.json
git tag v1.0.0 && git push origin v1.0.0
#    (또는 GitHub Actions 탭 → Build 피클과 아이들 Apps → Run workflow)

# 3) 릴리스 자산(exe · apk)을 내려받아 다운로드 사이트 version.json 갱신 (원자 교체 · 검증 · 백업)
python3 scripts/update_release_manifest.py --dry-run \
  --exe ~/Downloads/AI-Chatroom-Setup-1.0.0.exe --apk ~/Downloads/AI-Chatroom-1.0.0.apk \
  --repo <owner>/ai-chatroom-app
python3 scripts/update_release_manifest.py \
  --exe ~/Downloads/AI-Chatroom-Setup-1.0.0.exe --apk ~/Downloads/AI-Chatroom-1.0.0.apk \
  --repo <owner>/ai-chatroom-app

# 4) 다운로드 사이트 재배포 (work/ai-chatroom-download-site/DEPLOY_GUIDE.md) → 버튼 활성화 · 강제 업데이트 발동
```

> 미실행(대표 확인 대기): 공개 저장소 생성·푸시, 키스토어 생성·Secrets 등록, Cloudflare Pages 배포, 결제.
> 이 폴더에는 비밀값·키스토어가 없다.
