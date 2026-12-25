# 피클과 아이들 `.exe` / `.apk` 무료 빌드·배포 가이드 (초보자용)

> 목표: **피클과 아이들 v7**을 Windows 설치 파일(`AI-Chatroom-Setup-1.0.0.exe`)과 Android 설치 파일(`AI-Chatroom-1.0.0.apk`)로
> **돈 한 푼 안 쓰고**(Play Store $25 없음 · 유료 도메인 없음 · 유료 플랜 없음) 빌드·배포하고,
> 다운로드 사이트의 `version.json` 한 파일을 바꾸면 **구버전 앱이 자동으로 잠기는 강제 업데이트**까지 이어지는 절차.

---

## 0. 한눈에 보는 흐름

```
[이 폴더 = GitHub 저장소]
        │  git push (태그 v1.0.0 또는 Actions → Run workflow)
        ▼
GitHub Actions (무료 러너)
  ├─ windows-latest : Electron + electron-builder(NSIS x64) ─► AI-Chatroom-Setup-1.0.0.exe
  ├─ ubuntu-latest  : Capacitor 9 + Gradle(JDK 21)         ─► AI-Chatroom-1.0.0.apk
  └─ manifest 잡    : SHA256SUMS.txt · release-manifest.json 생성
        ▼
GitHub Releases (무료 호스팅) ─ https://github.com/<owner>/<repo>/releases/tag/v1.0.0
        │  두 파일 + SHA256SUMS.txt + release-manifest.json
        ▼
내 PC에서: python3 scripts/update_release_manifest.py --exe … --apk …
        │  SHA256 계산 → work/ai-chatroom-download-site/public/version.json 원자 갱신 → validate_manifest.py 통과 확인
        ▼
다운로드 사이트 재배포 (Cloudflare Pages / GitHub Pages)
        │  public/version.json 이 build_status:"released" + 실 https URL + SHA256 → 사이트 버튼 활성화
        ▼
구버전 앱(1.0.0) → 서버가 원격 version.json 동기화(≤5분) → 오버레이 + 426 차단 (강제 업데이트 발동)
```

| 산출물 | 이름 규칙(정본) | 만드는 곳 |
|---|---|---|
| Windows 설치 파일 | `AI-Chatroom-Setup-1.0.0.exe` | `windows/package.json` (`build.win.artifactName` · `build.nsis.artifactName`) |
| Android 설치 파일 | `AI-Chatroom-1.0.0.apk` | `.github/workflows/build-apps.yml` (android 잡) |
| 릴리스 매니페스트 | `release-manifest.json` | `scripts/make_release_manifest.py` (manifest 잡) |
| 사이트 매니페스트 | `public/version.json` | `scripts/update_release_manifest.py` (내 PC) |

**무료 한도 참고**: GitHub Free — public 저장소 Actions 무제한, private 저장소 월 2,000분.
이 워크플로 1회 ≈ Ubuntu(Android) 수 분 + Windows(×2 배율) 수 분 → 대략 10~20분/회.
Electron `node_modules`·Gradle 캐시는 매 실행 새로 받으므로 첫 빌드가 조금 더 걸릴 수 있습니다.

---

## 1. 준비물

- GitHub 계정 (무료)
- 이 폴더 `work/ai-chatroom-app-build/` (그대로 저장소 루트가 됩니다)
- Python 3 (내 PC에서 `update_release_manifest.py` 실행용 — 이미 이 작업실에 있음)
- (선택) Android 릴리스 서명을 할 경우에만 JDK의 `keytool` (Android Studio 또는 무료 Temurin JDK)
- ⚠️ 이 폴더에는 **비밀번호·키스토어·토큰이 없습니다.** 앞으로도 넣지 마세요.

---

## 2. 1단계 — GitHub 저장소 만들기 + 첫 push

> 공개(public) 저장소를 권장합니다(Actions 무료 무제한 · 다운로드 사이트도 같은 공개 저장소의 Release 링크를 씀).
> 이 폴더에는 공개돼도 되는 파일만 있습니다(설치 스크립트·문서·테스트뿐, 서버 소스·비밀값 없음).

1. GitHub 웹 → **New repository** → 이름 예: `ai-chatroom-app` → **Public** → Create (README 추가 안 함).
2. 작업실 터미널:
   ```bash
   cd work/ai-chatroom-app-build
   git init -b main
   git add .
   git commit -m "feat: 피클과 아이들 exe/apk 무료 빌드 파이프라인 v1.0.0"
   git remote add origin https://github.com/<owner>/ai-chatroom-app.git
   git push -u origin main
   ```
   - `node_modules/` · `windows/dist/` · `*.jks` 는 `.gitignore` 로 빠집니다.
   - `git remote` 주소의 `<owner>/<repo>` 를 메모해 두세요(4단계에서 `--repo` 로 씁니다).
3. (확인) 저장소 → **Actions** 탭에 `Build 피클과 아이들 Apps (.exe + .apk)` 워크플로가 보이면 성공.

---

## 3. 2단계 — Actions 탭 1클릭 빌드

### 방법 A — 수동 실행 (가장 쉬움)
1. 저장소 → **Actions** → 왼쪽 `Build 피클과 아이들 Apps (.exe + .apk)` → **Run workflow**.
2. 입력값:
   - `version` : **비워 두세요** (→ `windows/package.json` 의 `1.0.0` 사용)
   - `publish_release` : `true` (GitHub Release 생성·업로드)
   - `prerelease` : `false`
3. **Run workflow** 클릭 → 5개 잡이 차례로 돈다: `prepare → windows ∥ android → manifest → publish`.
4. 초록 체크가 되면 **Releases** 탭에 `v1.0.0` 이 생기고 자산 4개가 올라갑니다:
   - `AI-Chatroom-Setup-1.0.0.exe`
   - `AI-Chatroom-1.0.0.apk`
   - `SHA256SUMS.txt`
   - `release-manifest.json`

### 방법 B — 태그 push (버전 올릴 때 정석)
```bash
git tag v1.0.0
git push origin v1.0.0
```
태그 이름 `v1.0.0` 에서 `v` 를 뗀 값이 빌드 버전이 됩니다.
`prepare` 잡이 **windows/package.json · android/package.json 의 version 과 태그가 다르면 빨간불로 멈춥니다**(사고 방지).

### 잡별로 하는 일(로그 볼 때 참고)
| 잡 | 러너 | 핵심 단계 |
|---|---|---|
| `prepare` | ubuntu | 버전 확정 · package.json 두 개 일치 검사 · tag 계산 |
| `windows` | windows-latest | `npm install` → `npm run check`(main/preload 문법) → `npm run dist:win` (electron-builder NSIS x64) → 산출물 이름 확인 · sha256 |
| `android` | ubuntu-latest | Node 24 · JDK 21 · Android SDK → `npm install` → `node scripts/apply_android_template.mjs` → `npx capacitor-assets generate --android` → `npx cap sync android` → (키스토어 secret 있으면 `assembleRelease`, 없으면 `assembleDebug`) → `out/AI-Chatroom-1.0.0.apk` |
| `manifest` | ubuntu | 두 아티팩트 내려받기 → `sha256sum` → `release-manifest.json` 생성 · 자체 검증 → `release-bundle` 아티팩트 + Job Summary |
| `publish` | ubuntu | `gh release create v1.0.0` (이미 있으면 `gh release upload --clobber`) |

> `publish_release=false` 로 돌리면 Release 없이 아티팩트(`windows-exe` · `android-apk` · `release-bundle`, 14일 보관)만 남습니다. 시험 빌드용.

---

## 4. 3단계(선택) — Android 릴리스 키스토어 무료 생성 + GitHub Secrets

> **적용됨 (2026-12-25 · v1.0.6)** — 전용 키스토어 `pickle-kids-release.jks`(alias `picklekids` · RSA 4096 · 유효 10,000일 · 인증서 SHA-256 `4f9368c26bb9d1b4988363ba2db23f379b58d91612e178917d83127e35f07d91`)로 서명합니다. 원본·비밀번호 백업은 `work/.secrets/pickle-kids-release/`(금고 `PICKLEKIDS_KEYSTORE_PASSWORD`)에만 있고 저장소에는 없습니다. Secrets 4개가 모두 있을 때만 `assembleRelease` → `apksigner verify --verbose --print-certs` → 인증서 지문·비debuggable 하드게이트를 거치고, 하나라도 없으면 종전처럼 debug 서명으로 빌드합니다.
> ⚠️ 키를 새로 만들면(재발급) 서명이 바뀌어 기존 설치본 위에 `install -r` 이 안 된다 — 이 키를 옮기거나 지우지 말 것. 아래 4-1~4-3 은 키를 처음 만들 때의 절차입니다.
>
> **적용됨 (2026-12-25 · v1.0.7)** — 연결 화면 인셋은 `MainActivity` 가 `WindowInsetsCompat.Type.systemBars()` 기준으로 직접 소유합니다(`capacitor.config.json` `SystemBars.insetsHandling: "disable"`). SystemBars 플러그인의 `css` 모드는 DecorView 에 상태바 인셋을 패딩으로 줘 연결 화면이 상태바 129px 아래에서 시작할 수 있어 쓰지 않습니다(`--safe-area-inset-*` CSS 변수도 `MainActivity` 가 직접 주입). `insetsHandling` 을 `css`/`native` 로 되돌리지 말 것.
>
> **적용됨 (2026-12-26 · v1.0.8)** — PK-10(딥링크 경로 저장 404) · PK-11(Windows offline.html 자동 재연결 30회 상한 리셋) 수정 릴리스. Android `KEY_URL` 에는 `ChatroomShellPlugin.normalizeOrigin()` 의 **순수 origin**(스킴+호스트+비표준 포트)만 저장하고 딥링크 경로·쿼리·해시는 1회용 `EXTRA_LAUNCH_URL` 로만 넘긴다(저장 금지 — `normalizeBase` 를 다시 `KEY_URL` 저장에 쓰지 말 것). Windows 자동 재연결 카운터는 메인 프로세스(`autoReconnectCount` · `MAX_AUTO_RECONNECT=30`)가 보존하고 `offline.html` 재로드 시 쿼리(`autoRetries`·`maxAutoRetries`·`auto`)로 받는다 — 수동 '다시 시도'(`retryNow` → `app:reconnect {manual:true}`)만 카운터를 리셋한다.

- **안 해도 됩니다.** Secrets가 없으면 워크플로가 **debug 서명 APK**(`assembleDebug`)를 만들어 폰에 바로 설치됩니다.
- 릴리스 서명(정식 배포·업데이트용)을 하려면 아래 4개 Secret을 등록합니다. **무료**입니다.

### 4-1. 키스토어 만들기 (내 PC에서 한 번만)
Android Studio가 있으면 그 안의 JDK, 없으면 [Temurin JDK 21](https://adoptium.net/) 설치 후:

```bash
keytool -genkeypair -v -keystore chatroom-release.jks -alias aichatroom \
  -keyalg RSA -keysize 2048 -validity 10000
# 물어보는 항목: 비밀번호(2번) · 이름/조직/도시/국가(아무 값이나, 예: Chunbong / Pickle / Daegu / KR)
```
- `chatroom-release.jks` 파일과 비밀번호는 **vault(비밀 금고)에 보관**. 절대 저장소에 커밋하지 마세요(`.gitignore`에 `*.jks`).
- 이 파일을 잃으면 같은 서명으로 새 버전을 올릴 수 없으니 백업 필수.

### 4-2. base64 로 만들기
- **Windows PowerShell**
  ```powershell
  [Convert]::ToBase64String([IO.File]::ReadAllBytes("chatroom-release.jks")) | Set-Content -NoNewline keystore.b64
  ```
- **macOS / Linux**
  ```bash
  base64 < chatroom-release.jks | tr -d '\n' > keystore.b64
  ```
(`keystore.b64` 내용 전체를 복사)

### 4-3. GitHub Secrets 등록
저장소 → **Settings → Secrets and variables → Actions → New repository secret**:

| Secret 이름 | 값 |
|---|---|
| `ANDROID_KEYSTORE_BASE64` | `keystore.b64` 내용 전체 |
| `ANDROID_KEYSTORE_PASSWORD` | 키스토어 비밀번호 |
| `ANDROID_KEY_ALIAS` | `aichatroom` |
| `ANDROID_KEY_PASSWORD` | 키 비밀번호(보통 키스토어와 같음) |

등록 후 다시 빌드하면 `assembleRelease`(서명된 `app-release.apk`)가 나옵니다.
로컬 복사본(`keystore.b64`·`chatroom-release.jks`)은 등록 후 지워도 됩니다(금고에 원본 보관).

---

## 5. 4단계 — 실제 파일로 `public/version.json` 갱신

릴리스 자산을 내려받습니다(둘 중 하나):
```bash
# gh CLI
gh release download v1.0.0 --repo <owner>/ai-chatroom-app --dir ~/Downloads/aichatroom-v1.0.0
# 또는 Releases 페이지에서 클릭 다운로드
```

그다음 **먼저 dry-run**(검증만, 파일 안 바꿈):
```bash
cd work/ai-chatroom-app-build
python3 scripts/update_release_manifest.py --dry-run \
  --exe ~/Downloads/aichatroom-v1.0.0/AI-Chatroom-Setup-1.0.0.exe \
  --apk ~/Downloads/aichatroom-v1.0.0/AI-Chatroom-1.0.0.apk \
  --repo <owner>/ai-chatroom-app
```
`dry-run 통과 … validate_manifest OK` 가 나오면 실제로:
```bash
python3 scripts/update_release_manifest.py \
  --exe ~/Downloads/aichatroom-v1.0.0/AI-Chatroom-Setup-1.0.0.exe \
  --apk ~/Downloads/aichatroom-v1.0.0/AI-Chatroom-1.0.0.apk \
  --repo <owner>/ai-chatroom-app \
  --notes-file release_notes.md      # 선택: 한 줄 = 변경 내역 한 항목(없으면 기존 release_notes 유지)
```

이 스크립트가 하는 일:
1. 두 파일의 **SHA256·크기** 계산, 파일 이름 규칙(`AI-Chatroom-Setup-<v>.exe`, `AI-Chatroom-<v>.apk`) 확인
2. `work/ai-chatroom-download-site/public/version.json` 을 다음으로 채움
   - `build_status: "released"`, `latest_version`, `min_supported_version`, `force_update`, `released_at`
   - `download_urls.windows_exe / android_apk` = `https://github.com/<owner>/<repo>/releases/download/v<v>/<파일명>`
   - `download_urls.releases_page` = `https://github.com/<owner>/<repo>/releases/latest`
   - `sha256`, `files`(filename · size_bytes · status `released`), `release_notes`
3. 같은 폴더 임시 파일에 쓰고 `fsync` → `work/ai-chatroom-download-site/scripts/validate_manifest.py` 로 검증 → **통과할 때만** `os.replace` 로 원자 교체
4. 교체 전 원본은 `work/ai-chatroom-download-site/backups/version.json.bak-<시각>` 에 백업
5. 교체 후 한 번 더 검증, 실패하면 백업으로 롤백

옵션 요약:

| 옵션 | 의미 |
|---|---|
| `--version 1.0.0` | 기본: exe 파일 이름에서 추출 |
| `--tag v1.0.0` | 기본: `v<version>` |
| `--min-supported 1.0.0` | 최소 지원 버전. 기본: 기존 값 유지(없으면 version). **version 보다 크면 거부**(전체 잠금 방지) |
| `--force-update true\|false` | 기본: 기존 값 유지 (`true`면 latest 미만 전부 차단) |
| `--released-at YYYY-MM-DD` | 기본: 오늘(KST) |
| `--manifest PATH` `--validator PATH` | 다른 위치의 version.json / validator 를 쓸 때 |
| `--json` | 결과를 JSON 한 줄로(자동화용) |

> ⚠️ `validate_manifest.py` 는 `work/ai-chatroom-download-site/force-update-patch/webapp/index.html` 의
> `const APP_VERSION` 이 `latest_version` 과 같은지도 확인합니다. **1.0.0 은 이미 같아서 그대로 통과**합니다.
> 나중에 1.1.0 을 올리면 7단계처럼 `APP_VERSION` 도 함께 올려야 합니다(어긋나면 "최신 앱도 잠기는 사고" → 스크립트가 거부).

---

## 6. 5단계 — 다운로드 사이트 재배포 → 강제 업데이트 발동

`work/ai-chatroom-download-site/` 의 `public/` 만 다시 배포합니다(자세한 건 그 폴더의 `DEPLOY_GUIDE.md`).

- **Cloudflare Pages (권장 · `_headers` 적용 · 무료)**
  ```bash
  cd work/ai-chatroom-download-site
  npx wrangler pages deploy            # 또는 대시보드 → Workers & Pages → ai-chatroom-download → Direct Upload → public 폴더
  ```
- **GitHub Pages**: 공개 전용 저장소의 `public/` 를 push → 워크플로가 `public/` 만 배포.

배포 후 확인:
```bash
SITE=https://<배포주소>
curl -s "$SITE/version.json" | python3 -m json.tool | head -20      # build_status: released · sha256 64hex · github URL
python3 work/ai-chatroom-download-site/scripts/validate_manifest.py work/ai-chatroom-download-site/public/version.json --check-urls
```
- 사이트를 열면 Windows/Android 버튼이 **활성**으로 바뀌고 `[빌드 대기]` 배지가 사라집니다(사이트는 `released` + https URL + SHA256 이 모두 맞을 때만 버튼을 켬).
- 다운로드 후 해시 확인
  ```powershell
  certutil -hashfile AI-Chatroom-Setup-1.0.0.exe SHA256   # SHA256SUMS.txt 와 같아야 함
  ```
  ```bash
  sha256sum AI-Chatroom-1.0.0.apk                         # SHA256SUMS.txt 와 같아야 함
  ```
- **강제 업데이트 발동 확인**: 단톡방 서버(`webapp/server.py`)를 `CHATROOM_VERSION_URL=https://<배포주소>/version.json` 으로 켜 두면
  기동 직후 + 5분마다 원격 `version.json` 을 동기화합니다. 이제 `min_supported_version` 을 올리면(또는 새 버전을 내면)
  그보다 낮은 클라이언트는 `/version.json` 오버레이 + 서버 `426` 으로 잠깁니다. 즉시 확인하려면 서버 재기동(또는 5분 대기).

---

## 7. 새 버전 올리기 (예: 1.0.0 → 1.1.0) 체크리스트

1. **웹앱 버전 올리기** — v7 정본 `webapp/index.html` 의 `const APP_VERSION = "1.0.0";` → `"1.1.0"`
   (뮤즈 VM `~/ai-chatroom/webapp/index.html` 도 같은 값으로. `work/ai-chatroom-download-site/force-update-patch/webapp/index.html` 은 validator 가 보는 사본이므로 잊지 말고 함께.)
2. **패키지 버전 올리기** — `windows/package.json` · `android/package.json` 의 `"version": "1.1.0"`
   (`apply_android_template.mjs` 가 `versionName "1.1.0"` / `versionCode 10100` 을 자동 반영)
3. 커밋 → `git tag v1.1.0 && git push origin main v1.1.0` → Actions 빌드 완료 확인
4. 릴리스 자산 다운로드 → `update_release_manifest.py --version 1.1.0 --min-supported 1.1.0 --force-update true …` (또는 `--min-supported 1.0.0` 로 권장 업데이트만)
5. 다운로드 사이트 재배포 → 구버전 1.0.0 앱에서 오버레이(닫기·ESC 불가) + 서버 426 확인 → 새 1.1.0 설치 → "업데이트했어요, 다시 불러오기" 정상 진입
6. **긴급 롤백**: 직전 `version.json`(백업 `backups/version.json.bak-*` 또는 이전 커밋)을 다시 배포 → ≤5분 동기화로 잠금 해제

---

## 8. 앱 동작 & 설치 안내

### Windows (`AI-Chatroom-Setup-1.0.0.exe` · Electron · NSIS)
- 설치: 실행 → (서명 안 된 빌드라 SmartScreen 이 뜨면 **추가 정보 → 실행**) → 설치 폴더 선택 → 바탕화면·시작 메뉴 바로가기 `피클과 아이들`.
- 첫 실행: **서버 주소 창**(`setup.html`) — 기본 `http://127.0.0.1:8787`. 이 PC에서 단톡방 서버(`python3 webapp/server.py`)를 켰다면 그대로 **연결**.
  저장 위치: `%APPDATA%\피클과 아이들\settings.json` (`serverUrl`).
- 언제든 바꾸기: 메뉴 `피클과 아이들 → 서버 주소 변경…` (`Ctrl+,`) · 새로고침 `F5`/`Ctrl+R` · `보기`(전체화면·확대/축소) · `버전 정보`.
- 유지 기능
  - 모든 http(s) 요청에 `X-Client-Version: <앱 버전>` 자동 주입 (웹앱이 426/오버레이와 같은 판정을 쓰도록).
  - 웹앱의 강제 업데이트 오버레이(`#forceUpdate`) 그대로 표시. 오버레이의 `Windows (.exe)` / `Android (.apk)` 버튼은 **github.com 계열 https 주소만** 시스템 브라우저로 엽니다(그 외 주소·`javascript:` 등 차단).
  - 서버와 같은 호스트의 링크는 앱 안에서 이동, 외부 https 링크·`target=_blank` 는 시스템 브라우저로.
  - 서버에 연결 실패하면 로컬 안내 화면(`offline.html`) — 다시 시도 / 서버 주소 변경. 웹앱은 로컬 manifest 캐시로 오프라인에서도 차단 유지.
- 보안: `contextIsolation: true` · `nodeIntegration: false` · `sandbox: true`. 원격 페이지의 preload 는 `version()`·허용 호스트 `openExternal` 만 노출(설정 변경 API 없음). IPC 는 발신자 검사.

### Android (`AI-Chatroom-1.0.0.apk` · Capacitor 9 · `com.chunbong.aichatroom`)
- 설치: 폰에서 APK 열기 → "출처를 알 수 없는 앱 허용" → 설치. (`adb install AI-Chatroom-1.0.0.apk` 도 가능)
- 첫 실행: **서버 연결 화면**(`web/index.html`) — 주소 입력(기본 `http://127.0.0.1:8787`) → **연결**. 한 번 저장하면 다음부터 자동 연결.
  뒤로 가기(서버 화면 루트) → 연결 화면으로 돌아와 주소 변경 가능.
- 화면: `ChatroomWebActivity`(전체 화면 WebView)가 서버를 로드. 상태바·내비게이션바 인셋 처리(edge-to-edge 대응).
- 강제 업데이트: 기동 전 · 5분마다 · 포그라운드 복귀 시 `<서버>/version.json` 을 **네이티브**로 확인
  → 차단이면 웹뷰를 띄우지 않고 네이티브 오버레이(`Android (.apk) 다운로드` · `Windows (.exe) 다운로드` · `업데이트했어요, 다시 확인`).
  → 다운로드 버튼은 허용 https 호스트(github.com · *githubusercontent.com · release-assets.githubusercontent.com)만 시스템 브라우저로.
  → 매니페스트가 없거나 깨졌으면 fail-open(웹앱 자체 게이트가 담당). `min > latest` 같은 잘못된 매니페스트는 무시.
  → 웹앱의 `#forceUpdate` 오버레이도 그대로 동작(이중 방어).
- 아이콘·스플래시: 확정 아이콘 3번(화이트 세라믹 + 6 AI 궤도 링, `work/ai-chatroom-app-icons/icon-3-orbit-prism.png`) → `@capacitor/assets` 로 적응형 아이콘(mipmap 전 해상도) + 밝은/어두운 스플래시 생성.
  미리보기: `docs/icon-preview.png` · `docs/icon-preview-sheet.png` · `docs/android-launcher-xxxhdpi-preview.png` · `docs/android-splash-preview.png`.

---

## 9. 서버 쪽 주의사항 (중요 · 범위 밖 후속)

- **Windows `.exe`** 는 기본값 `http://127.0.0.1:8787` 로 두면 지금 v7 `webapp/server.py`(`HOST="127.0.0.1"`, `ALLOWED_HOSTS` = `127.0.0.1:8787`·`localhost:8787`·`[::1]:8787`)와 **그대로 호환**됩니다.
- **Android 실기기**는 폰에서 서버 주소에 닿아야 합니다. 현재 v7 `server.py` 는
  - `HOST = "127.0.0.1"` 고정(같은 Wi-Fi 의 `192.168.x.x` 로 못 들어옴)
  - `Host` 헤더 화이트리스트가 loopback 3종만
  이라서, **폰에서 연결하려면 서버 쪽 변경이 필요**합니다:
  - 같은 Wi-Fi: 서버 `HOST` 를 `0.0.0.0`(또는 PC LAN IP)으로 바인딩 + `ALLOWED_HOSTS`/`ALLOWED_ORIGINS` 에 `<PC_IP>:8787` 추가 (방화벽 8787 허용)
  - 외부: HTTPS 터널(Cloudflare Tunnel 등) → 그 도메인을 `ALLOWED_HOSTS`·`ALLOWED_ORIGINS` 에 추가, 서버에는 `CHATROOM_VERSION_URL=https://<다운로드 사이트>/version.json` 설정
  - 앱 쪽은 `http://`·`https://`·경로 접두 모두 입력 가능하고, cleartext 허용(`usesCleartextTraffic` + network_security_config)이 켜져 있습니다.
- 원격 강제 업데이트(서버가 원격 `version.json` 을 채택)는 `CHATROOM_VERSION_URL` 이 설정돼 있을 때만 동작합니다(미설정 시 로컬 `version.json` 기준).

---

## 10. 로컬 검증 (자동 테스트) 와 이번 실행에서 확인한 범위

```bash
cd work/ai-chatroom-app-build
python3 tests/run_all_checks.py          # 전체 자체 검증 → tests/report_all_checks.json
python3 tests/test_update_release_manifest.py   # 45개 (임시 폴더 · 실제 사이트 파일 불변)
node tests/test_windows_main.cjs          # 53개 (Electron 없이 가짜 모듈로 main/preload 실행)
```

이번 준비에서 실제로 돌려 확인한 것:
- `update_release_manifest.py`·`make_release_manifest.py` **45 / 45 PASS** (더미 바이너리 · dry-run · 원자 교체 · 검증 실패 시 원본 불변 · 백업 · sha 재계산 · 이름 규칙 · repo placeholder 거부 · min>latest 거부 · `--json`)
- `windows/src/main.js`·`preload.js` **53 / 53 PASS** (가짜 electron 모듈로 실제 코드 실행: 최초 setup 창 · 주소 정규화·저장 · `X-Client-Version` 주입/덮어쓰기 · will-navigate/window-open 허용 호스트만 외부 열기 · offline 전환 · 메뉴 · preload 로컬/원격 API 분리 · NSIS 산출물 이름 규칙)
- 워크플로 YAML 파싱 + 모든 `run` 스텝 `bash -n` · `prepare` 잡 5케이스 시뮬레이션 · `manifest` 잡 스텝 로컬 시뮬레이션(더미 exe/apk → `SHA256SUMS.txt` · `release-manifest.json` · Job Summary)
- `npx cap add android`(Capacitor 9.2.1 · compileSdk 37 · Gradle 9.8.2 · AGP 9.4.1 · JDK 21) 실행 성공 · `apply_android_template.mjs` 멱등 확인 · `npx capacitor-assets generate --android` → **74개 리소스(3.52MB)** 생성 · `npx cap sync android` 성공
- `electron-builder 26.18.0` + Electron 45.8.2 — 이 샌드박스에서 `--linux dir` 패키징까지 성공(`dist/linux-unpacked`, `app.asar` 안에 `src/*` · `build/icon.*` 포함 확인). Windows NSIS(.exe) 실빌드는 `windows-latest` 러너에서 수행
- **미확인(첫 Actions 실행에서 검증)**: Electron Windows NSIS 실빌드, Android Gradle APK 컴파일(이 샌드박스에 JDK·Android SDK 없음), 실제 GitHub Release 업로드.

---

## 11. 자주 겪는 문제

| 증상 | 원인·해결 |
|---|---|
| `prepare` 잡 빨간불: "package.json version 불일치" | 태그/입력 버전과 `windows/package.json`·`android/package.json` version 을 같게 맞춰 커밋 후 다시 태그(push). |
| `windows` 잡 실패 (electron 다운로드/네트워크) | 재실행(Run workflow). 사내망이 아니면 대부분 일시적. |
| `android` 잡 Gradle 실패 | 로그에서 `compileSdk`/`SDK platform` 문구 확인 → 러너 Android SDK 문제면 재실행. Java 버전은 워크플로가 21로 고정. |
| APK가 설치 안 됨 | 기존 설치본과 서명이 다르면 삭제 후 설치(debug ↔ release 서명 교차 금지). "출처를 알 수 없는 앱" 허용. |
| Windows 에서 "Windows의 PC 보호" | 코드 서명 안 한 무료 빌드라 정상 → **추가 정보 → 실행**. (유료 EV 인증서 없이 서명 경고를 없앨 수 없음) |
| `update_release_manifest.py` 가 "APP_VERSION(1.0.0) != latest_version(1.0.1)" 로 실패 | 7단계 ①처럼 `webapp/index.html`·`force-update-patch/webapp/index.html` 의 `APP_VERSION` 을 새 버전으로 올려야 함(최신 앱이 잠기는 사고 방지). |
| 사이트 버튼이 계속 `빌드 대기` | `version.json` 이 `released` 인지, URL 이 `https://github.com/...` 인지, `sha256` 이 64자리 16진수인지 확인. 재배포 후 캐시(`?t=`) 새로고침. |
| 앱에서 "서버에 연결할 수 없습니다" | 서버가 켜져 있는지(`cd ~/ai-chatroom && python3 webapp/server.py`), 주소가 맞는지(Windows 기본 `http://127.0.0.1:8787`), Android 는 9장의 서버 바인딩·Host 허용 확인. |
| 앱이 426 / 업데이트 오버레이 | 정상 동작. 새 버전 설치 후 "업데이트했어요, 다시 불러오기". |

---

## 12. 안전선

- 이 폴더에는 비밀값이 없고, 워크플로는 `permissions: contents: write`(Release 업로드용)만 씁니다.
- 키스토어(`*.jks`·`*.keystore`)·base64·비밀번호는 **커밋 금지**(`.gitignore` 에 포함) — GitHub Secrets 로만.
- 결제·유료 플랜·유료 도메인 없음. 공개 저장소 생성·푸시, 첫 Actions 실행, 다운로드 사이트 재배포는 **대표 확인 뒤** 진행합니다.
