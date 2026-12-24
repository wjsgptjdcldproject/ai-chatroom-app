#!/usr/bin/env node
/**
 * 피클과 아이들 Android — 템플릿 적용 스크립트 (멱등)
 *
 *   cd android && node scripts/apply_android_template.mjs
 *
 * 하는 일
 *  1) template/android/** 를 android/(= `npx cap add android` 가 만든 폴더) 위에 복사
 *       - AndroidManifest.xml (ChatroomWebActivity 등록 · cleartext 허용)
 *       - MainActivity.java / ChatroomWebActivity.java / ChatroomShellPlugin.java
 *       - res/values/strings.xml
 *  2) android/app/build.gradle 패치
 *       - versionName / versionCode 를 package.json version 으로
 *       - release: minifyEnabled false (R8 이 플러그인을 걷어내지 않게)
 *       - CHATROOM_KEYSTORE_FILE 환경변수가 있으면 release 서명 설정 블록 추가
 *  3) 결과 확인 출력 (누락 파일 → exit 1)
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');           // android/
const ANDROID_DIR = path.join(ROOT, 'android');       // cap add android 결과
const TEMPLATE_DIR = path.join(ROOT, 'template', 'android');

function fail(msg) {
  console.error('[apply-android-template] ERROR: ' + msg);
  process.exit(1);
}

if (!fs.existsSync(ANDROID_DIR)) {
  fail('android/ 폴더가 없습니다. 먼저 `npx cap add android` 를 실행하세요.');
}

const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
const version = String(pkg.version || '1.0.0');
const mv = version.match(/^(\d+)\.(\d+)\.(\d+)$/);
if (!mv) fail('package.json version 이 x.y.z 형식이 아닙니다: ' + version);
const versionCode = Number(mv[1]) * 10000 + Number(mv[2]) * 100 + Number(mv[3]);

// ---- 1) 템플릿 복사 ---------------------------------------------------------
function copyRecursive(src, dst) {
  const st = fs.statSync(src);
  if (st.isDirectory()) {
    fs.mkdirSync(dst, { recursive: true });
    for (const name of fs.readdirSync(src)) {
      copyRecursive(path.join(src, name), path.join(dst, name));
    }
  } else {
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.copyFileSync(src, dst);
  }
}

if (!fs.existsSync(TEMPLATE_DIR)) fail('template/android 가 없습니다: ' + TEMPLATE_DIR);
copyRecursive(TEMPLATE_DIR, ANDROID_DIR);

// ---- 2) app/build.gradle 패치 ----------------------------------------------
const gradlePath = path.join(ANDROID_DIR, 'app', 'build.gradle');
if (!fs.existsSync(gradlePath)) fail('app/build.gradle 이 없습니다: ' + gradlePath);
let g = fs.readFileSync(gradlePath, 'utf8');
const before = g;

g = g.replace(/versionName\s+"[^"]*"/, `versionName "${version}"`);
g = g.replace(/versionCode\s+\d+/, `versionCode ${versionCode}`);
if (/minifyEnabled\s+true/.test(g)) {
  g = g.replace(/minifyEnabled\s+true/, 'minifyEnabled false');
}
if (!/shrinkResources/.test(g)) {
  g = g.replace(/(minifyEnabled\s+false)/, '$1\n            shrinkResources false');
}

const START = '// >>> chatroom-signing (자동 생성: apply_android_template.mjs)';
const END = '// <<< chatroom-signing';
const reBlock = /\n?\/\/ >>> chatroom-signing[\s\S]*?\/\/ <<< chatroom-signing[^\n]*\n?/g;
g = g.replace(reBlock, '\n');

const signingBlock = [
  '',
  START,
  '// GitHub Secrets(CHATROOM_KEYSTORE_FILE / CHATROOM_KEYSTORE_PASSWORD / CHATROOM_KEY_ALIAS / CHATROOM_KEY_PASSWORD)가',
  '// CI 환경에 있을 때만 release APK 에 서명한다. 없으면 assembleDebug(디버그 서명)로 빌드한다.',
  'if (System.getenv("CHATROOM_KEYSTORE_FILE")) {',
  '    android {',
  '        signingConfigs {',
  '            release {',
  '                storeFile file(System.getenv("CHATROOM_KEYSTORE_FILE"))',
  '                storePassword System.getenv("CHATROOM_KEYSTORE_PASSWORD")',
  '                keyAlias System.getenv("CHATROOM_KEY_ALIAS")',
  '                keyPassword System.getenv("CHATROOM_KEY_PASSWORD")',
  '            }',
  '        }',
  '        buildTypes {',
  '            release {',
  '                signingConfig signingConfigs.release',
  '            }',
  '        }',
  '    }',
  '}',
  END,
  ''
].join('\n');
g = g.replace(/\s*$/, '\n') + signingBlock;

if (g !== before) fs.writeFileSync(gradlePath, g, 'utf8');

// ---- 3) 확인 ----------------------------------------------------------------
const mustExist = [
  'app/src/main/AndroidManifest.xml',
  'app/src/main/java/com/chunbong/aichatroom/MainActivity.java',
  'app/src/main/java/com/chunbong/aichatroom/ChatroomWebActivity.java',
  'app/src/main/java/com/chunbong/aichatroom/ChatroomShellPlugin.java',
  'app/src/main/res/values/strings.xml'
];
for (const rel of mustExist) {
  if (!fs.existsSync(path.join(ANDROID_DIR, rel))) fail('템플릿 적용 후 누락: ' + rel);
}
const check = fs.readFileSync(gradlePath, 'utf8');
for (const needle of [`versionName "${version}"`, `versionCode ${versionCode}`, START]) {
  if (!check.includes(needle)) fail('build.gradle 패치 확인 실패: ' + needle);
}
console.log('[apply-android-template] OK');
console.log('  version      = ' + version + ' (versionCode ' + versionCode + ')');
console.log('  appId        = com.chunbong.aichatroom');
console.log('  signing      = ' + (process.env.CHATROOM_KEYSTORE_FILE ? 'release 서명 블록 활성(환경변수 있음)' : '환경변수 없음 → debug APK 용'));
console.log('  copied files = ' + mustExist.length + ' (manifest · java 3 · strings)');
