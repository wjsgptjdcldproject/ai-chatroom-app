#!/usr/bin/env node
/**
 * windows/src/main.js + preload.js 동작 검증 — Electron 을 가짜 모듈로 바꿔 끼워
 * 실제 main.js 코드를 Node 에서 실행한다 (GUI 없이 · 네트워크 없이).
 *
 * 실행: node tests/test_windows_main.cjs
 * 결과: tests/report_windows_main.json
 */
'use strict';
const Module = require('node:module');
const path = require('node:path');
const os = require('node:os');
const fs = require('node:fs');

const BUILD = path.resolve(__dirname, '..');
const MAIN = path.join(BUILD, 'windows', 'src', 'main.js');
const PRELOAD = path.join(BUILD, 'windows', 'src', 'preload.js');

const results = [];
function check(name, cond, detail) {
  results.push({ name, pass: !!cond, detail: detail == null ? '' : String(detail).slice(0, 400) });
  console.log((cond ? 'PASS ' : 'FAIL ') + name + (detail !== undefined ? '  — ' + String(detail).slice(0, 160) : ''));
}

// ---------------------------------------------------------------- electron mock
const state = {
  windows: [],
  ipcHandle: {},
  ipcOn: {},
  openExternalCalls: [],
  dialogCalls: [],
  quit: 0,
  appOn: {},
  webRequestHandler: null,
  menu: null,
  userData: fs.mkdtempSync(path.join(os.tmpdir(), 'aichatroom-win-'))
};

class FakeWebContents {
  constructor(win) {
    this.win = win;
    this.windowOpenHandler = null;
    this.handlers = {};
    this.url = '';
    this.reloaded = 0;
  }
  setWindowOpenHandler(fn) { this.windowOpenHandler = fn; }
  on(ev, fn) { (this.handlers[ev] = this.handlers[ev] || []).push(fn); }
  emit(ev, ...args) { (this.handlers[ev] || []).forEach((fn) => fn(...args)); }
  getURL() { return this.url; }
  reload() { this.reloaded++; }
}

class FakeBrowserWindow {
  constructor(opts) {
    this.opts = opts || {};
    this.webContents = new FakeWebContents(this);
    this.events = {};
    this.destroyed = false;
    this.visible = false;
    this.closed = false;
    this.minimized = false;
    this.focused = false;
    this.loadURLCalls = [];
    this.loadFileCalls = [];
    state.windows.push(this);
  }
  once(ev, fn) { (this.events[ev] = this.events[ev] || []).push(fn); }
  on(ev, fn) { (this.events[ev] = this.events[ev] || []).push(fn); }
  emit(ev, ...args) { (this.events[ev] || []).forEach((fn) => fn(...args)); }
  loadURL(url, opts) { this.loadURLCalls.push([url, opts]); this.webContents.url = url; return Promise.resolve(); }
  loadFile(file, opts) { this.loadFileCalls.push([file, opts]); this.webContents.url = 'file://' + file; return Promise.resolve(); }
  show() { this.visible = true; }
  focus() { this.focused = true; }
  close() { this.closed = true; this.destroyed = true; this.emit('closed'); }
  isDestroyed() { return this.destroyed; }
  isVisible() { return this.visible; }
  isMinimized() { return this.minimized; }
  restore() { this.minimized = false; }
  setMenuBarVisibility() {}
  static getAllWindows() { return state.windows.filter((w) => !w.destroyed); }
}

const electronMock = {
  app: {
    getVersion: () => '1.0.0',
    getPath: (name) => (name === 'userData' ? state.userData : os.tmpdir()),
    requestSingleInstanceLock: () => true,
    on: (ev, fn) => { (state.appOn[ev] = state.appOn[ev] || []).push(fn); },
    whenReady: () => Promise.resolve(),
    quit: () => { state.quit++; },
    setAppUserModelId: () => {}
  },
  BrowserWindow: FakeBrowserWindow,
  ipcMain: {
    handle: (ch, fn) => { state.ipcHandle[ch] = fn; },
    on: (ch, fn) => { state.ipcOn[ch] = fn; }
  },
  Menu: { setApplicationMenu: (m) => { state.menu = m; }, buildFromTemplate: (t) => t },
  shell: { openExternal: (url) => { state.openExternalCalls.push(url); return Promise.resolve(); } },
  session: { defaultSession: { webRequest: { onBeforeSendHeaders: (fn) => { state.webRequestHandler = fn; } } } },
  dialog: { showMessageBox: (...a) => { state.dialogCalls.push(a); return Promise.resolve({ response: 0 }); } }
};

// preload 용 가짜 렌더러 환경 (contextBridge 가 노출하는 객체를 잡아 둔다)
let lastExposed = null;
const preloadElectronMock = {
  contextBridge: { exposeInMainWorld: (name, api) => { lastExposed = { name, api }; } },
  ipcRenderer: {
    invoke: (ch, ...a) => { (preloadElectronMock.calls = preloadElectronMock.calls || []).push(['invoke', ch, a]); return Promise.resolve(null); },
    send: (ch, ...a) => { (preloadElectronMock.calls = preloadElectronMock.calls || []).push(['send', ch, a]); }
  }
};

const origLoad = Module._load;
Module._load = function (request) {
  if (request === 'electron') return electronMock;
  return origLoad.apply(this, arguments);
};

function flush() { return new Promise((r) => setImmediate(r)); }

(async () => {
  require(MAIN);
  await flush(); await flush();

  const setupWin = state.windows.find((w) => w.loadFileCalls.some((c) => /setup\.html$/.test(c[0])));
  check('W1 최초 기동: 설정 없음 → 서버 주소 창(setup.html)', !!setupWin && state.windows.length === 1,
    setupWin && path.basename(setupWin.loadFileCalls[0][0]));
  check('W1 메뉴 등록됨', Array.isArray(state.menu) && state.menu.length === 2, state.menu && state.menu.map((m) => m.label).join('/'));

  // W2 setup:get
  const info = state.ipcHandle['setup:get']({ sender: setupWin.webContents });
  // v1.0.3: 기본 서버 주소가 고정 도메인 https://chat.trendpicklog.com 으로 바뀜(구 127.0.0.1:8787)
  check('W2 setup:get → 기본 서버·버전', info && info.serverUrl === 'https://chat.trendpicklog.com' && info.defaultUrl === 'https://chat.trendpicklog.com' && info.appVersion === '1.0.0', JSON.stringify(info));
  check('W2 setup:get 다른 sender 거부', state.ipcHandle['setup:get']({ sender: {} }) === null);

  // W3 잘못된 주소 거부
  const badInputs = ['', 'ftp://x', 'javascript:alert(1)', 'not a url', 'file:///etc/passwd'];
  let allRejected = true;
  for (const b of badInputs) {
    const r = state.ipcHandle['setup:save']({ sender: setupWin.webContents }, b);
    if (!r || r.ok) allRejected = false;
  }
  check('W3 잘못된 서버 주소 전부 거부', allRejected);
  check('W3 거부 시 설정 파일 미생성', !fs.existsSync(path.join(state.userData, 'settings.json')));
  check('W3 거부 시 메인 창 미생성', state.windows.length === 1);

  // W4 setup:save 정상
  const saved = state.ipcHandle['setup:save']({ sender: setupWin.webContents }, '  http://10.1.2.3:8787/  ');
  const mainWin = state.windows.find((w) => w.opts && w.opts.width === 1440);
  check('W4 setup:save 성공·정규화(끝 슬래시 제거)', saved && saved.ok === true && saved.url === 'http://10.1.2.3:8787', JSON.stringify(saved));
  check('W4 메인 창 생성 + loadURL', !!mainWin && mainWin.loadURLCalls[0][0] === 'http://10.1.2.3:8787');
  check('W4 설정 창 닫힘', setupWin.closed === true);
  const st = JSON.parse(fs.readFileSync(path.join(state.userData, 'settings.json'), 'utf8'));
  check('W4 settings.json 저장', st.serverUrl === 'http://10.1.2.3:8787', JSON.stringify(st));
  check('W4 다른 sender 의 setup:save 거부', state.ipcHandle['setup:save']({ sender: mainWin.webContents }, 'http://evil.example').ok === false);
  check('W4 메인 창 webPreferences 격리', mainWin.opts.webPreferences.contextIsolation === true && mainWin.opts.webPreferences.nodeIntegration === false && mainWin.opts.webPreferences.sandbox === true);
  check('W4 메인 창 preload 경로', /preload\.js$/.test(mainWin.opts.webPreferences.preload));

  // W5 X-Client-Version 자동 주입
  let hdr = null;
  state.webRequestHandler({ url: 'http://10.1.2.3:8787/api/rooms', requestHeaders: {} }, (r) => { hdr = r.requestHeaders; });
  check('W5 http 요청에 X-Client-Version=1.0.0', hdr && hdr['X-Client-Version'] === '1.0.0', JSON.stringify(hdr));
  state.webRequestHandler({ url: 'https://chat.example.com/version.json?t=1', requestHeaders: { 'X-Client-Version': '0.1.0', 'X-Other': 'a' } }, (r) => { hdr = r.requestHeaders; });
  check('W5 https 요청 헤더 덮어쓰기 + 다른 헤더 보존', hdr && hdr['X-Client-Version'] === '1.0.0' && hdr['X-Other'] === 'a', JSON.stringify(hdr));
  state.webRequestHandler({ url: 'file:///C:/app/offline.html', requestHeaders: { A: 'b' } }, (r) => { hdr = r.requestHeaders; });
  check('W5 file:// 요청에는 미주입', hdr && hdr['X-Client-Version'] === undefined && hdr.A === 'b');

  // W6 will-navigate
  const wc = mainWin.webContents;
  function nav(url) {
    const ev = { prevented: false, preventDefault() { this.prevented = true; } };
    wc.emit('will-navigate', ev, url);
    return ev.prevented;
  }
  state.openExternalCalls.length = 0;
  check('W6 같은 서버 내부 이동 허용', nav('http://10.1.2.3:8787/room/general') === false);
  check('W6 다운로드(github release) → 차단 + 시스템 브라우저', nav('https://github.com/demo/ai-chatroom/releases/download/v1.0.0/AI-Chatroom-Setup-1.0.0.exe') === true
    && state.openExternalCalls[0] === 'https://github.com/demo/ai-chatroom/releases/download/v1.0.0/AI-Chatroom-Setup-1.0.0.exe', state.openExternalCalls[0]);
  check('W6 외부 http 링크 → 차단(브라우저 안 엶)', nav('http://example.com/') === true && state.openExternalCalls.length === 1);
  check('W6 허용 호스트 아닌 https → 차단(브라우저 안 엶)', nav('https://example.com/') === true && state.openExternalCalls.length === 1);
  check('W6 javascript: → 차단', nav('javascript:alert(1)') === true);
  check('W6 release-assets.githubusercontent.com 허용', nav('https://release-assets.githubusercontent.com/x.exe') === true && state.openExternalCalls.length === 2);

  // W7 setWindowOpenHandler
  state.openExternalCalls.length = 0;
  const r1 = wc.windowOpenHandler({ url: 'https://github.com/demo/ai-chatroom/releases/latest' });
  check('W7 target=_blank github → deny + 외부 열기', r1.action === 'deny' && state.openExternalCalls[0] === 'https://github.com/demo/ai-chatroom/releases/latest');
  const r2 = wc.windowOpenHandler({ url: 'https://objects.githubusercontent.com/file.apk' });
  check('W7 objects.githubusercontent.com 허용', r2.action === 'deny' && state.openExternalCalls.length === 2);
  const nLoad = mainWin.loadURLCalls.length;
  const r3 = wc.windowOpenHandler({ url: 'http://10.1.2.3:8787/artifact/1' });
  check('W7 같은 서버 target=_blank → 앱 안에서 열기', r3.action === 'deny' && mainWin.loadURLCalls.length === nLoad + 1);
  const r4 = wc.windowOpenHandler({ url: 'https://evil.example/steal' });
  check('W7 외부 비허용 호스트 → deny·안 엶', r4.action === 'deny' && state.openExternalCalls.length === 2);

  // W8 did-fail-load
  const fileCallsBefore = mainWin.loadFileCalls.length;
  wc.emit('did-fail-load', {}, -106, 'ERR_INTERNET_DISCONNECTED', 'http://10.1.2.3:8787', true);
  await flush();
  const offlineCall = mainWin.loadFileCalls[fileCallsBefore];
  check('W8 메인프레임 연결 실패 → offline.html(query 포함)', !!offlineCall && /offline\.html$/.test(offlineCall[0])
    && offlineCall[1].query.url === 'http://10.1.2.3:8787' && offlineCall[1].query.code === '-106', offlineCall && JSON.stringify(offlineCall[1].query));
  const fc2 = mainWin.loadFileCalls.length;
  wc.emit('did-fail-load', {}, -105, 'ERR_NAME_NOT_RESOLVED', 'http://10.1.2.3:8787/sub.js', false);
  wc.emit('did-fail-load', {}, -3, 'ERR_ABORTED', 'http://10.1.2.3:8787/', true);
  await flush();
  check('W8 서브프레임·ABORTED 무시', mainWin.loadFileCalls.length === fc2);

  // W9 reconnect (offline.html "다시 시도")
  const loadsBefore = mainWin.loadURLCalls.length;
  state.ipcOn['app:reconnect']({ sender: mainWin.webContents });
  check('W9 app:reconnect → 현재 서버로 다시 loadURL', mainWin.loadURLCalls.length === loadsBefore + 1 && mainWin.loadURLCalls[loadsBefore][0] === 'http://10.1.2.3:8787');
  const loadsBeforeX = mainWin.loadURLCalls.length;
  state.ipcOn['app:reconnect']({ sender: {} });
  check('W9 다른 sender reconnect 무시', mainWin.loadURLCalls.length === loadsBeforeX);

  // W10 서버 주소 변경 → 새 주소
  state.ipcOn['app:showSetup']({ sender: mainWin.webContents });
  const setupWin2 = state.windows.filter((w) => !w.destroyed && w.loadFileCalls.some((c) => /setup\.html$/.test(c[0]))).pop();
  check('W10 app:showSetup → 새 setup 창', !!setupWin2 && setupWin2 !== setupWin);
  const saved2 = state.ipcHandle['setup:save']({ sender: setupWin2.webContents }, 'https://chat.example.com/prefix/');
  check('W10 https·경로 정규화 저장', saved2.ok && saved2.url === 'https://chat.example.com/prefix' && mainWin.loadURLCalls[mainWin.loadURLCalls.length - 1][0] === 'https://chat.example.com/prefix', saved2.url);
  check('W10 같은 호스트 다른 경로 이동 허용(will-navigate)', nav('https://chat.example.com/other') === false);
  // 서버 주소를 바꾼 뒤에는 옛 주소로의 이동이 차단된다 (같은 서버 판정 = 현재 서버)
  const evOld = { prevented: false, preventDefault() { this.prevented = true; } };
  wc.emit('will-navigate', evOld, 'http://10.1.2.3:8787/');
  check('W10 서버 변경 후 옛 주소 이동 차단', evOld.prevented === true);

  // W11 메뉴 동작
  const appMenu = state.menu[0].submenu;
  const reloadItem = appMenu.find((i) => /지금 새로고침/.test(i.label));
  const serverItem = appMenu.find((i) => /서버 주소 변경/.test(i.label));
  const aboutItem = appMenu.find((i) => /버전 정보/.test(i.label));
  check('W11 메뉴 항목 존재(주소 변경·새로고침·버전)', !!reloadItem && !!serverItem && !!aboutItem && reloadItem.accelerator === 'F5' && serverItem.accelerator === 'CmdOrCtrl+,');
  // offline 상태(file://)에서 새로고침 → 서버 주소로 loadURL
  mainWin.webContents.url = 'file:///offline.html';
  const lb = mainWin.loadURLCalls.length;
  reloadItem.click();
  check('W11 연결 실패 화면에서 새로고침 → 서버로 이동', mainWin.loadURLCalls.length === lb + 1 && mainWin.loadURLCalls[lb][0] === 'https://chat.example.com/prefix');
  // 정상(서버) 상태에서 새로고침 → webContents.reload
  mainWin.webContents.url = 'https://chat.example.com/prefix';
  const rb = mainWin.webContents.reloaded;
  reloadItem.click();
  check('W11 서버 화면에서 새로고침 → reload()', mainWin.webContents.reloaded === rb + 1);
  aboutItem.click();
  check('W11 버전 정보 다이얼로그(버전·서버 표기)', state.dialogCalls.length === 1 && /v1\.0\.0/.test(state.dialogCalls[0][1].detail) && /chat\.example\.com/.test(state.dialogCalls[0][1].detail));
  serverItem.click();
  const setupWin3 = state.windows.filter((w) => !w.destroyed && w.loadFileCalls.some((c) => /setup\.html$/.test(c[0]))).pop();
  check('W11 메뉴 서버 주소 변경 → setup 창', !!setupWin3 && setupWin3 !== setupWin2);
  state.ipcOn['setup:cancel']({ sender: setupWin3.webContents });
  check('W11 취소 → setup 창만 닫힘(메인 있음 · 앱 종료 안 함)', setupWin3.closed === true && state.quit === 0);

  // W16 shell:openExternal IPC
  state.openExternalCalls.length = 0;
  state.ipcOn['shell:openExternal']({ sender: mainWin.webContents }, 'https://evil.example/a.exe');
  state.ipcOn['shell:openExternal']({ sender: mainWin.webContents }, 'https://github.com/demo/ai-chatroom/releases/latest');
  state.ipcOn['shell:openExternal']({ sender: {} }, 'https://github.com/demo/evil/releases/latest');
  check('W16 shell:openExternal 허용 호스트만', state.openExternalCalls.length === 1 && state.openExternalCalls[0].startsWith('https://github.com/demo/ai-chatroom/'), JSON.stringify(state.openExternalCalls));

  // W18 v1.0.8 PK-11: offline.html 자동 재연결 30회 상한이 재로드로 리셋되지 않는다(메인 프로세스 카운터 · 쿼리 전달)
  const offQ = (idx) => mainWin.loadFileCalls[idx] && mainWin.loadFileCalls[idx][1] && mainWin.loadFileCalls[idx][1].query;
  state.ipcOn['app:reconnect']({ sender: mainWin.webContents }, { manual: true });   // 수동: 카운터 0 → 새 사이클
  let fcA = mainWin.loadFileCalls.length;
  wc.emit('did-fail-load', {}, -106, 'ERR_INTERNET_DISCONNECTED', 'https://chat.example.com/prefix', true);
  await flush();
  const qA = offQ(fcA);
  check('W18 최초 실패 → offline query auto=1 · autoRetries=0 · maxAutoRetries=30',
    qA && qA.auto === '1' && qA.autoRetries === '0' && qA.maxAutoRetries === '30', JSON.stringify(qA));
  let loopOk = true;
  let loopDetail = '';
  for (let i = 1; i <= 30; i++) {
    const lu = mainWin.loadURLCalls.length;
    const fb = mainWin.loadFileCalls.length;
    state.ipcOn['app:reconnect']({ sender: mainWin.webContents });   // 자동 재연결(8초 간격 tick)
    if (mainWin.loadURLCalls.length !== lu + 1) { loopOk = false; loopDetail = 'loadURL 없음 i=' + i; break; }
    wc.emit('did-fail-load', {}, -106, 'ERR_INTERNET_DISCONNECTED', 'https://chat.example.com/prefix', true);
    await flush();
    const q = offQ(fb);
    const wantAuto = i < 30 ? '1' : '0';
    if (!q || q.autoRetries !== String(i) || q.auto !== wantAuto) { loopOk = false; loopDetail = 'i=' + i + ' ' + JSON.stringify(q); break; }
  }
  check('W18 자동 재연결 1~30회: autoRetries 0→30 증가 · 30회째 auto=0(정지) — 페이지 재로드에도 리셋 0', loopOk, loopDetail);
  const lu30 = mainWin.loadURLCalls.length;
  state.ipcOn['app:reconnect']({ sender: mainWin.webContents });   // 31번째 자동 재연결은 상한으로 거부
  check('W18 상한(30) 도달 후 자동 reconnect 거부 — loadURL 0', mainWin.loadURLCalls.length === lu30, mainWin.loadURLCalls.length - lu30);
  state.ipcOn['app:reconnect']({ sender: mainWin.webContents }, { manual: true });   // 수동 '다시 시도'
  check('W18 수동 재시도(manual) → 카운터 리셋 + loadURL 실행', mainWin.loadURLCalls.length === lu30 + 1);
  const fcB = mainWin.loadFileCalls.length;
  wc.emit('did-fail-load', {}, -106, 'ERR_INTERNET_DISCONNECTED', 'https://chat.example.com/prefix', true);
  await flush();
  const qB = offQ(fcB);
  check('W18 수동 재시도 후 실패 → autoRetries=0 · auto=1(새 사이클)', qB && qB.autoRetries === '0' && qB.auto === '1', JSON.stringify(qB));
  // 서버 페이지 정상 로드(did-finish-load · file:// 아님) → 카운터 리셋
  state.ipcOn['app:reconnect']({ sender: mainWin.webContents });   // 자동 1회 → 카운터 1
  wc.url = 'https://chat.example.com/prefix';
  wc.emit('did-finish-load');                                     // 서버 페이지 로드 성공 → 카운터 0 으로 리셋
  state.ipcOn['app:reconnect']({ sender: mainWin.webContents });   // 다시 자동 1회 → 1 (리셋 안 됐으면 2)
  const fcC = mainWin.loadFileCalls.length;
  wc.emit('did-fail-load', {}, -106, 'ERR_INTERNET_DISCONNECTED', 'https://chat.example.com/prefix', true);
  await flush();
  const qC = offQ(fcC);
  check('W18 정상 로드(did-finish-load) 후 자동 재연결 카운터 리셋(autoRetries=1)', qC && qC.autoRetries === '1' && qC.auto === '1', JSON.stringify(qC));

  // W19 v12.11(C19): 오프라인 오류 화면에는 origin·오류 코드만 — 일회성 쿼리 값(token)을 넘기지 않는다
  const fc19 = mainWin.loadFileCalls.length;
  wc.emit('did-fail-load', {}, -106, 'ERR_INTERNET_DISCONNECTED',
    'https://chat.example.com/prefix/?token=SECRET-ONE-TIME-TOKEN&x=1', true);
  await flush();
  const off19 = mainWin.loadFileCalls[fc19];
  const q19s = off19 && off19[1] && off19[1].query ? JSON.stringify(off19[1].query) : '';
  check('W19 C19 offline query: 원본 URL·쿼리(일회성 token) 제거 → origin 과 오류 코드만',
    !!off19 && /offline\.html$/.test(off19[0]) && off19[1].query.url === 'https://chat.example.com'
    && off19[1].query.code === '-106' && q19s.indexOf('SECRET-ONE-TIME-TOKEN') < 0
    && q19s.indexOf('/prefix') < 0, q19s);
  const offHtml19 = fs.readFileSync(path.join(BUILD, 'windows', 'src', 'offline.html'), 'utf8');
  check('W19 C19 offline.html: 표시 주소를 origin 으로 정규화(방어 재확인)',
    offHtml19.includes('uu.origin') && offHtml19.includes('v12.11(C19)'));

  // W13 second-instance → 메인 창 포커스
  mainWin.focused = false;
  (state.appOn['second-instance'] || []).forEach((fn) => fn());
  check('W13 second-instance → 메인 창 focus', mainWin.focused === true);

  // W17 main window closed 후 reconnect 무시 (크래시 없음)
  mainWin.close();
  state.ipcOn['app:reconnect']({ sender: mainWin.webContents });
  check('W17 메인 창 닫힌 뒤 reconnect 무시(예외 없음)', state.windows.includes(mainWin) && mainWin.destroyed === true);

  // ---------------------------------------------------------------- preload
  // 로컬(file://) — 전체 셸 API
  global.window = { location: { protocol: 'file:' } };
  delete require.cache[require.resolve(PRELOAD)];
  Module._load = function (request) { if (request === 'electron') return preloadElectronMock; return origLoad.apply(this, arguments); };
  require(PRELOAD);
  const localApi = lastExposed;
  check('P1 preload(file://) → chatroomShell 전체 API', localApi && localApi.name === 'chatroomShell' && localApi.api.local === true
    && ['getVersion', 'getSetup', 'saveServerUrl', 'cancelSetup', 'showSetup', 'reconnect', 'retryNow', 'openExternal'].every((k) => typeof localApi.api[k] === 'function'));
  preloadElectronMock.calls = [];
  const okOpen = localApi.api.openExternal('https://github.com/demo/x/releases/latest');
  const badOpen1 = localApi.api.openExternal('https://evil.example/x');
  const badOpen2 = localApi.api.openExternal('http://github.com/x');
  const badOpen3 = localApi.api.openExternal('javascript:alert(1)');
  check('P2 preload openExternal 허용 호스트(https)만', okOpen === true && badOpen1 === false && badOpen2 === false && badOpen3 === false
    && preloadElectronMock.calls.length === 1 && preloadElectronMock.calls[0][1] === 'shell:openExternal', JSON.stringify(preloadElectronMock.calls));
  localApi.api.saveServerUrl('http://127.0.0.1:8787');
  localApi.api.reconnect();
  localApi.api.retryNow();
  check('P3 preload IPC 채널 연결', preloadElectronMock.calls.some((c) => c[1] === 'setup:save' && c[0] === 'invoke')
    && preloadElectronMock.calls.some((c) => c[1] === 'app:reconnect' && c[0] === 'send' && c[2].length === 0)
    && preloadElectronMock.calls.some((c) => c[1] === 'app:reconnect' && c[0] === 'send' && c[2][0] && c[2][0].manual === true),
    JSON.stringify(preloadElectronMock.calls));

  // 원격(http) 페이지 — 최소 API 만
  global.window = { location: { protocol: 'http:' } };
  delete require.cache[require.resolve(PRELOAD)];
  require(PRELOAD);
  const remoteApi = lastExposed;
  check('P4 preload(원격 페이지) → 최소 API만(local:false, setup/reconnect 없음)', remoteApi && remoteApi.api.local === false
    && typeof remoteApi.api.version === 'function' && typeof remoteApi.api.openExternal === 'function'
    && remoteApi.api.saveServerUrl === undefined && remoteApi.api.reconnect === undefined && remoteApi.api.getSetup === undefined);

  // HTML 파일 존재·핵심 문구
  for (const [f, needles] of [
    ['setup.html', ['chatroomShell', 'saveServerUrl', 'getSetup', '취소']],
    ['offline.html', ['reconnect', 'showSetup', '다시 시도', '서버 주소 변경', 'autoRetries', 'retryNow']]
  ]) {
    const p = path.join(BUILD, 'windows', 'src', f);
    const html = fs.readFileSync(p, 'utf8');
    check('H1 ' + f + ' 내용', needles.every((n) => html.includes(n)) && /Content-Security-Policy/.test(html));
  }
  // 아이콘·설정 산출물
  const ico = fs.statSync(path.join(BUILD, 'windows', 'build', 'icon.ico'));
  check('H2 icon.ico 존재(멀티프레임)', ico.size > 10000);
  const pkg = JSON.parse(fs.readFileSync(path.join(BUILD, 'windows', 'package.json'), 'utf8'));
  check('H3 electron-builder NSIS 산출물 이름 규칙', pkg.build.win.artifactName === 'AI-Chatroom-Setup-${version}.${ext}' && pkg.build.nsis.artifactName === 'AI-Chatroom-Setup-${version}.${ext}'
    && pkg.build.appId === 'com.chunbong.aichatroom' && pkg.build.win.icon === 'build/icon.ico' && pkg.build.productName === '피클과 아이들');
  check('H4 산출물 이름 실제 규칙(version ' + pkg.version + ' → AI-Chatroom-Setup-' + pkg.version + '.exe)', pkg.build.win.artifactName.replace('${version}', pkg.version).replace('${ext}', 'exe') === 'AI-Chatroom-Setup-' + pkg.version + '.exe');

  fs.rmSync(state.userData, { recursive: true, force: true });

  const passed = results.filter((r) => r.pass).length;
  const total = results.length;
  fs.writeFileSync(path.join(BUILD, 'tests', 'report_windows_main.json'),
    JSON.stringify({ total, passed, failed: total - passed, results }, null, 2) + '\n');
  console.log('\n=== ' + passed + ' / ' + total + ' PASS ===');
  process.exit(passed === total ? 0 : 1);
})().catch((e) => {
  console.error('TEST CRASH', e);
  process.exit(2);
});
