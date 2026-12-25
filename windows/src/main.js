'use strict';
/**
 * 피클과 아이들 — Windows 데스크톱 래퍼 (Electron 메인 프로세스)
 *
 *  · 기동: 저장된 단톡방 서버 주소(settings.json) → 없으면 서버 연결 창(setup.html)
 *  · 서버 주소 기본값: 환경변수 CHATROOM_URL || http://127.0.0.1:8787
 *  · 모든 http(s) 요청에 X-Client-Version: <앱 버전> 헤더 자동 주입 (session.webRequest)
 *  · 강제 업데이트 오버레이는 웹앱(webapp/index.html v7)이 그대로 담당:
 *      /version.json 조회 → 차단 시 #forceUpdate 오버레이 → 다운로드 링크 클릭
 *      → 여기서 setWindowOpenHandler / will-navigate 가 가로채 https 허용 호스트만 시스템 브라우저로 연다.
 *  · 서버 연결 실패(did-fail-load) → 로컬 offline.html (다시 시도 · 서버 주소 변경)
 */
const { app, BrowserWindow, ipcMain, Menu, shell, session, dialog } = require('electron');
const path = require('node:path');
const fs = require('node:fs');

const APP_VERSION = app.getVersion();
const DEFAULT_SERVER_URL = process.env.CHATROOM_URL || 'https://chat.trendpicklog.com';   // v1.0.3: 고정 도메인(구 127.0.0.1:8787)
const HEADER_VERSION = 'X-Client-Version';
const MAX_AUTO_RECONNECT = 30;   // v1.0.8 PK-11: 오프라인 자동 재연결 상한(회)
const DOWNLOAD_HOSTS = new Set([
  'github.com',
  'objects.githubusercontent.com',
  'release-assets.githubusercontent.com'
]);

let mainWindow = null;
let setupWindow = null;
let currentServerUrl = null; // 메인 창이 지금 보고 있는 단톡방 서버 '기준 주소'(쿼리 제외)
let pendingLaunchUrl = null;  // ?token=… 포함 1회용 첫 로드 URL — 파일에 저장하지 않는다
// v1.0.8 PK-11: 연결 실패 후 자동 재연결 시도 횟수 — offline.html 이 매번 새로 로드돼도 리셋되지 않도록
//  메인 프로세스가 보존한다. 서버 페이지가 정상 로드되거나 수동 '다시 시도'/주소 변경/새로고침 때만 0 으로 돌아간다.
let autoReconnectCount = 0;

// ------------------------------------------------------------------ settings

function settingsPath() {
  return path.join(app.getPath('userData'), 'settings.json');
}

function loadSettings() {
  try {
    const raw = fs.readFileSync(settingsPath(), 'utf8');
    const d = JSON.parse(raw);
    return d && typeof d === 'object' ? d : {};
  } catch (e) {
    return {};
  }
}

function saveSettings(s) {
  try {
    fs.mkdirSync(path.dirname(settingsPath()), { recursive: true });
    fs.writeFileSync(settingsPath(), JSON.stringify(s, null, 2), 'utf8');
  } catch (e) {
    console.error('[settings] save failed:', e && e.message);
  }
}

/** 입력 URL → { base(저장용·기준 주소, 쿼리 제외), launch(첫 로드용, ?token= 포함) } 또는 null. (v1.0.3) */
function splitServerInput(input) {
  const s = String(input == null ? '' : input).trim();
  if (!s) return null;
  let u;
  try {
    u = new URL(s);
  } catch (e) {
    return null;
  }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
  if (!u.hostname) return null;
  const base = u.origin + (u.pathname && u.pathname !== '/' ? u.pathname.replace(/\/+$/, '') : '');
  const launch = base + (u.search || '');
  return { base, launch };
}

function normalizeServerUrl(input) {
  const r = splitServerInput(input);
  return r ? r.base : null;
}

/** v12.11(C19): 오프라인 오류 화면에 넘길 표시 주소 — origin(프로토콜+호스트+포트)만.
 *  로드 실패 URL 전체(쿼리 ?token=… 같은 일회성 값·경로)를 오류 페이지 주소·화면·진단에 남기지 않는다. */
function safeDisplayOrigin(url) {
  try {
    const u = new URL(String(url || ''));
    if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
    return u.origin;
  } catch (e) {
    return '';
  }
}

function getServerUrl() {
  const s = loadSettings();
  return normalizeServerUrl(s.serverUrl) || normalizeServerUrl(DEFAULT_SERVER_URL) || null;
}

// ------------------------------------------------------------------- helpers

function isSameHost(urlA, urlB) {
  try {
    // v1.0.3: 호스트명이 아니라 origin(프로토콜+호스트+포트)까지 비교 — https→http 다운그레이드 이동 차단
    return new URL(urlA).origin.toLowerCase() === new URL(urlB).origin.toLowerCase();
  } catch (e) {
    return false;
  }
}

function openExternalIfSafe(url) {
  let u;
  try {
    u = new URL(String(url));
  } catch (e) {
    return false;
  }
  if (u.protocol !== 'https:') return false;
  const host = u.hostname.toLowerCase();
  const allowed = DOWNLOAD_HOSTS.has(host) || host.endsWith('.githubusercontent.com');
  if (!allowed) return false;
  shell.openExternal(u.href).catch(() => {});
  return true;
}

/** 모든 http(s) 요청에 X-Client-Version 자동 주입 (웹앱 fetch·문서·에셋 전부) */
function installHeaderInjection() {
  session.defaultSession.webRequest.onBeforeSendHeaders((details, callback) => {
    try {
      if (/^https?:/i.test(details.url)) {
        details.requestHeaders[HEADER_VERSION] = APP_VERSION;
      }
    } catch (e) {
      // 헤더 주입 실패해도 요청은 계속
    }
    callback({ requestHeaders: details.requestHeaders });
  });
}

// -------------------------------------------------------------------- windows

function createMainWindow(serverUrl) {
  currentServerUrl = serverUrl;   // 기준 주소(쿼리 없음)
  autoReconnectCount = 0;         // v1.0.8 PK-11: 새 창/새 주소 연결은 자동 재연결 사이클을 새로 시작한다
  const firstLoad = pendingLaunchUrl || serverUrl;   // ?token=… 은 첫 로드에만
  pendingLaunchUrl = null;
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.loadURL(firstLoad);
    if (!mainWindow.isVisible()) mainWindow.show();
    return mainWindow;
  }
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 980,
    minHeight: 640,
    title: '피클과 아이들',
    backgroundColor: '#f4f7f5',
    icon: path.join(__dirname, '..', 'build', 'icon.ico'),
    show: false,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false
    }
  });

  mainWindow.once('ready-to-show', () => mainWindow.show());
  // v1.0.3: 첫 페이지(오프라인 안내 포함) 로딩이 느려도 창이 영영 안 보이는 일이 없게 4초 폴백
  setTimeout(() => { if (mainWindow && !mainWindow.isDestroyed() && !mainWindow.isVisible()) mainWindow.show(); }, 4000);

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  const wc = mainWindow.webContents;

  // target="_blank" / window.open
  wc.setWindowOpenHandler(({ url }) => {
    if (isSameHost(url, currentServerUrl) && /^https?:/i.test(url)) {
      mainWindow.loadURL(url);
    } else {
      openExternalIfSafe(url);
    }
    return { action: 'deny' };
  });

  // 같은 창에서의 외부 이동 (강제 업데이트 오버레이의 .exe/.apk 링크 포함)
  wc.on('will-navigate', (event, url) => {
    if (isSameHost(url, currentServerUrl) && /^https?:/i.test(url)) return; // 같은 서버 안 이동은 허용
    event.preventDefault();
    openExternalIfSafe(url);
  });

  wc.on('will-redirect', (event, url) => {
    if (isSameHost(url, currentServerUrl) && /^https?:/i.test(url)) return;
    event.preventDefault();
    openExternalIfSafe(url);
  });

  // v1.0.8 PK-11: 서버 페이지가 실제로 로드되면(파일 페이지 아님) 자동 재연결 카운터를 리셋한다.
  wc.on('did-finish-load', () => {
    try {
      const u = wc.getURL();
      if (u && !u.startsWith('file://')) autoReconnectCount = 0;
    } catch (e) {}
  });

  // 서버 연결 실패 → 로컬 안내 페이지
  wc.on('did-fail-load', (event, errorCode, errorDescription, validatedURL, isMainFrame) => {
    if (!isMainFrame) return;
    if (errorCode === -3) return; // ERR_ABORTED (탐색 취소·리다이렉트)
    if (validatedURL && validatedURL.startsWith('file://')) return;
    setImmediate(() => {
      if (!mainWindow || mainWindow.isDestroyed()) return;
      // v1.0.8 PK-11: 자동 재연결 카운터(메인 프로세스 보존)를 쿼리로 넘긴다 — offline.html 재로드로 리셋되지 않는다.
      mainWindow.loadFile(path.join(__dirname, 'offline.html'), {
        query: {
          // v12.11(C19): origin+오류 코드만 — 일회성 접속 주소 전체(쿼리 token 포함)를 넘기지 않는다
          url: safeDisplayOrigin(validatedURL || serverUrl),
          code: String(errorCode),
          desc: String(errorDescription || ''),
          autoRetries: String(autoReconnectCount),
          maxAutoRetries: String(MAX_AUTO_RECONNECT),
          auto: autoReconnectCount < MAX_AUTO_RECONNECT ? '1' : '0'
        }
      });
    });
  });

  mainWindow.loadURL(firstLoad);
  return mainWindow;
}

function openSetupWindow() {
  if (setupWindow && !setupWindow.isDestroyed()) {
    setupWindow.focus();
    return setupWindow;
  }
  setupWindow = new BrowserWindow({
    width: 560,
    height: 620,
    resizable: false,
    maximizable: false,
    minimizable: true,
    title: '피클과 아이들 — 서버 주소',
    backgroundColor: '#f4f7f5',
    icon: path.join(__dirname, '..', 'build', 'icon.ico'),
    parent: mainWindow && !mainWindow.isDestroyed() ? mainWindow : undefined,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });
  setupWindow.setMenuBarVisibility(false);
  setupWindow.on('closed', () => {
    setupWindow = null;
  });
  setupWindow.loadFile(path.join(__dirname, 'setup.html'));
  return setupWindow;
}

function reloadMain() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const cur = mainWindow.webContents.getURL();
  if (!cur || cur.startsWith('file://')) {
    const u = getServerUrl();
    if (!u) { openSetupWindow(); return; }
    autoReconnectCount = 0;   // v1.0.8 PK-11: 사용자가 직접 새로고침(F5·Ctrl+R) → 수동 시도로 새 사이클
    mainWindow.loadURL(pendingLaunchUrl || u);
    pendingLaunchUrl = null;
  } else {
    mainWindow.webContents.reload();
  }
}

function showAbout() {
  const detail = [
    '피클과 아이들 v' + APP_VERSION + ' (Windows · Electron)',
    '서버: ' + getServerUrl(),
    '공식 춘봉 아바타 · 강제 업데이트 게이트(version.json) 호환',
    '',
    '서버 주소 변경: Ctrl+,'
  ].join('\n');
  dialog.showMessageBox(mainWindow && !mainWindow.isDestroyed() ? mainWindow : undefined, {
    type: 'info',
    title: '피클과 아이들',
    message: '피클과 아이들',
    detail,
    buttons: ['확인']
  });
}

function buildMenu() {
  const template = [
    {
      label: '피클과 아이들',
      submenu: [
        { label: '서버 주소 변경…', accelerator: 'CmdOrCtrl+,', click: () => openSetupWindow() },
        { label: '지금 새로고침 (F5)', accelerator: 'F5', click: () => reloadMain() },
        { label: '새로고침 (Ctrl+R)', accelerator: 'CmdOrCtrl+R', click: () => reloadMain() },
        { type: 'separator' },
        { label: '버전 정보', click: () => showAbout() },
        { type: 'separator' },
        { role: 'quit', label: '종료' }
      ]
    },
    {
      label: '보기',
      submenu: [
        { label: '전체 화면', role: 'togglefullscreen' },
        { label: '확대', role: 'zoomIn' },
        { label: '축소', role: 'zoomOut' },
        { label: '기본 크기', role: 'resetZoom' }
      ]
    }
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

// ----------------------------------------------------------------------- ipc

function isSetupSender(event) {
  return !!(setupWindow && !setupWindow.isDestroyed() && event.sender === setupWindow.webContents);
}

function isMainSender(event) {
  return !!(mainWindow && !mainWindow.isDestroyed() && event.sender === mainWindow.webContents);
}

function registerIpc() {
  ipcMain.handle('app:version', () => APP_VERSION);

  ipcMain.handle('setup:get', (event) => {
    if (!isSetupSender(event)) return null;
    return {
      serverUrl: getServerUrl() || '',
      defaultUrl: normalizeServerUrl(DEFAULT_SERVER_URL) || 'https://chat.trendpicklog.com',
      appVersion: APP_VERSION
    };
  });

  ipcMain.handle('setup:save', (event, input) => {
    if (!isSetupSender(event)) return { ok: false, error: '허용되지 않은 요청입니다.' };
    const parts = splitServerInput(input);
    if (!parts) return { ok: false, error: 'http:// 또는 https:// 로 시작하는 서버 주소를 입력해 주세요.' };
    const s = loadSettings();
    s.serverUrl = parts.base;          // v1.0.3: 기준 주소만 저장(?token=… 은 저장하지 않음)
    saveSettings(s);
    pendingLaunchUrl = (parts.launch !== parts.base) ? parts.launch : null;
    createMainWindow(parts.base); // 먼저 메인 창을 띄운 뒤 연결 창을 닫는다 (창 0개 → 종료 방지)
    if (setupWindow && !setupWindow.isDestroyed()) setupWindow.close();
    return { ok: true, url: parts.base };
  });

  ipcMain.on('setup:cancel', (event) => {
    if (!isSetupSender(event)) return;
    if (mainWindow && !mainWindow.isDestroyed()) {
      setupWindow.close();
    } else {
      app.quit();
    }
  });

  ipcMain.on('app:showSetup', (event) => {
    if (!isMainSender(event)) return;
    openSetupWindow();
  });

  ipcMain.on('app:reconnect', (event, opts) => {
    if (!isMainSender(event)) return;
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const u = getServerUrl();
    if (!u) { openSetupWindow(); return; }   // v1.0.3: 저장 주소가 없으면 설정 창
    // v1.0.8 PK-11: 자동 재연결은 MAX_AUTO_RECONNECT(30)회에서 정지하고, 수동 '다시 시도'(manual)만 카운터를 리셋한다.
    const manual = !!(opts && opts.manual);
    if (manual) {
      autoReconnectCount = 0;
    } else {
      if (autoReconnectCount >= MAX_AUTO_RECONNECT) return;   // 상한 도달 — 자동 재연결 거부
      autoReconnectCount += 1;
    }
    mainWindow.loadURL(pendingLaunchUrl || u);
    pendingLaunchUrl = null;
  });

  ipcMain.on('shell:openExternal', (event, url) => {
    if (!isMainSender(event) && !isSetupSender(event)) return;
    openExternalIfSafe(url);
  });
}

// ----------------------------------------------------------------- bootstrap

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    const w = mainWindow && !mainWindow.isDestroyed() ? mainWindow : setupWindow;
    if (w && !w.isDestroyed()) {
      if (w.isMinimized()) w.restore();
      w.show();
      w.focus();
    }
  });

  app.whenReady().then(() => {
    try {
      app.setAppUserModelId('com.chunbong.aichatroom');
    } catch (e) {}
    installHeaderInjection();
    registerIpc();
    buildMenu();

    const saved = normalizeServerUrl(loadSettings().serverUrl);
    if (saved) {
      createMainWindow(saved);
    } else {
      openSetupWindow();
    }

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) {
        const s = normalizeServerUrl(loadSettings().serverUrl);
        if (s) createMainWindow(s);
        else openSetupWindow();
      }
    });
  });

  app.on('window-all-closed', () => {
    app.quit();
  });
}
