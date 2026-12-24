# 자체 검증 보고 — 피클과 아이들 앱 빌드 파이프라인 (2026-12-24)

실행 명령: `python3 tests/run_all_checks.py` → `tests/report_all_checks.json`

| 묶음 | 항목 | 결과 | 보고서 |
|---|---|---:|---|
| 전체 러너 `run_all_checks.py` | JSON · YAML · bash -n · 잡 시뮬 · 산출물 존재 · 멱등성 | **38 / 38 PASS** | `tests/report_all_checks.json` |
| `update_release_manifest.py` · `make_release_manifest.py` | 더미 바이너리 · dry-run · 원자 교체 · 검증 실패 시 원본 불변 · 백업 · sha 재계산 · 이름 규칙 · repo placeholder 거부 · min>latest 거부 · `--json` · release-manifest 스키마 | **45 / 45 PASS** | `tests/report_update_release_manifest.json` |
| `windows/src/main.js` · `preload.js` (가짜 electron 모듈로 실제 코드 실행) | 최초 setup 창 · 주소 정규화·저장 · `X-Client-Version` 주입/덮어쓰기 · will-navigate·window-open 허용 호스트만 외부 열기 · offline 전환 · 메뉴 · preload 로컬/원격 API 분리 · NSIS 이름 규칙 | **53 / 53 PASS** | `tests/report_windows_main.json` |

## 실제로 돌려 확인한 도구 체인 (샌드박스)

| 검증 | 결과 |
|---|---|
| `npx cap add android` (Capacitor 9.2.1 · Node 24 · compileSdk 37 · Gradle 9.8.2 · AGP 9.4.1) | 성공 — `android/android/` 생성 |
| `node android/scripts/apply_android_template.mjs` (2회 실행) | 성공 · 멱등(build.gradle 동일) — versionName 1.0.0 · versionCode 10000 · `chatroom-signing` 블록 1개 |
| `npx capacitor-assets generate --android` | 성공 — **74개 리소스 · 3.52MB** (mipmap 전 해상도 · 밝은/어두운 스플래시) |
| `npx cap sync android` | 성공 — web/index.html · icon.png · capacitor.config.json 복사 |
| `npm install` (windows: electron 45.8.2 · electron-builder 26.18.0) | 성공 |
| `npx electron-builder --linux dir` | 성공 — `dist/linux-unpacked` 생성, `app.asar` 안에 `src/*` · `build/icon.ico` · `build/icon.png` 포함 확인 (검증 후 `dist/`·`node_modules/` 삭제) |
| 워크플로 YAML 파싱 · `run` 스텝 17개 `bash -n` | 전부 통과 |
| `prepare` 잡 스크립트 5케이스 (태그 · 수동 · 브랜치 · 버전 불일치 · 잘못된 형식) | 기대대로 rc 0/0/0/1/1 |
| `manifest` 잡 스텝 로컬 시뮬레이션 (더미 exe 5KB · apk 7KB) | `SHA256SUMS.txt`(2줄) · `release-manifest.json`(released · 64hex · github URL) · `release_notes.md` · Job Summary 생성 확인 |

## 이 샌드박스에서 못 한 것 (첫 GitHub Actions 실행에서 확인)

- Windows NSIS `.exe` 실빌드 (Linux 샌드박스 · wine 없음 → `windows-latest` 러너가 수행)
- Android Gradle APK 컴파일 (JDK 21 · Android SDK 없음 → `ubuntu-latest` 러너가 수행)
- 실제 GitHub Release 업로드 · 다운로드 사이트 재배포 (대표 확인 뒤 진행)
- Electron GUI 실행 (샌드박스에 libgtk-3 없음 → main/preload 는 가짜 electron 모듈 테스트로 대체 검증)
