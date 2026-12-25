'use strict';
/**
 * 피클과 아이들 — preload (contextIsolation · sandbox)
 *
 * 로컬 페이지(file:// — setup.html · offline.html)에만 전체 셸 API 를 노출하고,
 * 원격 단톡방 페이지에는 읽기 전용 최소 API(버전 조회 · 허용 호스트 외부 열기)만 준다.
 *  - X-Client-Version 헤더 주입은 메인 프로세스의 session.webRequest 가 담당한다.
 */
const { contextBridge, ipcRenderer } = require('electron');

const isLocalPage = window.location.protocol === 'file:';

const DOWNLOAD_HOSTS = new Set([
  'github.com',
  'objects.githubusercontent.com',
  'release-assets.githubusercontent.com'
]);

function openExternal(url) {
  try {
    const u = new URL(String(url));
    if (u.protocol !== 'https:') return false;
    const host = u.hostname.toLowerCase();
    if (!DOWNLOAD_HOSTS.has(host) && !host.endsWith('.githubusercontent.com')) return false;
    ipcRenderer.send('shell:openExternal', u.href);
    return true;
  } catch (e) {
    return false;
  }
}

if (isLocalPage) {
  contextBridge.exposeInMainWorld('chatroomShell', {
    local: true,
    getVersion: () => ipcRenderer.invoke('app:version'),
    getSetup: () => ipcRenderer.invoke('setup:get'),
    saveServerUrl: (url) => ipcRenderer.invoke('setup:save', url),
    cancelSetup: () => ipcRenderer.send('setup:cancel'),
    showSetup: () => ipcRenderer.send('app:showSetup'),
    reconnect: () => ipcRenderer.send('app:reconnect'),                      // 자동 재연결(상한 카운트)
    retryNow: () => ipcRenderer.send('app:reconnect', { manual: true }),   // v1.0.8 PK-11: 수동 '다시 시도' → 카운터 리셋
    openExternal
  });
} else {
  contextBridge.exposeInMainWorld('chatroomShell', {
    local: false,
    version: () => ipcRenderer.invoke('app:version'),
    openExternal
  });
}
