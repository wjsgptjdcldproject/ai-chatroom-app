package com.chunbong.aichatroom;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import org.junit.Test;

/**
 * v1.0.8 PK-10 — Android 딥링크 origin 정규화 단위 테스트 (순수 JVM · android.net.Uri 미사용).
 *
 *  https://chat.trendpicklog.com/<경로>?token=… 딥링크를 열면 경로가 포함된 URL 이 KEY_URL 로 영구 저장돼
 *  다음 실행부터 404 가 나던 결함(PK-10)을 막기 위해, 저장용 기준 주소는 순수 origin(스킴+호스트+비표준 포트)만
 *  남긴다. 경로·쿼리·해시·userinfo·기본 포트는 저장하지 않는다.
 */
public class ChatroomUrlNormalizeTest {

    private static final String HOST = "chat.trendpicklog.com";

    // ------------------------------------------------------------- normalizeOrigin

    @Test public void deepLinkWithPath_token_query_hash_storesOriginOnly() {
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.normalizeOrigin("https://chat.trendpicklog.com/video-team?token=abc123#msg-7"));
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.normalizeOrigin("https://chat.trendpicklog.com/video-team/general/"));
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.normalizeOrigin("https://chat.trendpicklog.com/?token=abc123"));
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.normalizeOrigin("https://chat.trendpicklog.com"));
    }

    @Test public void schemeAndHostCaseAndDefaultPortAreNormalized() {
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.normalizeOrigin("HTTPS://CHAT.TrendpickLog.COM:443/room/general?token=t"));
        assertEquals("http://127.0.0.1",
                ChatroomShellPlugin.normalizeOrigin("http://127.0.0.1:80/some/path?token=t"));
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.normalizeOrigin("  https://chat.trendpicklog.com/room  "));
    }

    @Test public void nonStandardPortIsKept() {
        assertEquals("http://127.0.0.1:8787",
                ChatroomShellPlugin.normalizeOrigin("http://127.0.0.1:8787/some/path?token=t"));
        assertEquals("https://example.com:8443",
                ChatroomShellPlugin.normalizeOrigin("https://example.com:8443/a/b?x=1"));
    }

    @Test public void userInfoIsDroppedFromStoredOrigin() {
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.normalizeOrigin("https://user:pass@chat.trendpicklog.com/p?token=1"));
    }

    @Test public void nonHttpOrBrokenUrlsAreRejected() {
        assertNull(ChatroomShellPlugin.normalizeOrigin(null));
        assertNull(ChatroomShellPlugin.normalizeOrigin(""));
        assertNull(ChatroomShellPlugin.normalizeOrigin("   "));
        assertNull(ChatroomShellPlugin.normalizeOrigin("ftp://chat.trendpicklog.com/"));
        assertNull(ChatroomShellPlugin.normalizeOrigin("javascript:alert(1)"));
        assertNull(ChatroomShellPlugin.normalizeOrigin("aichatroom://?token=1"));
        assertNull(ChatroomShellPlugin.normalizeOrigin("chat.trendpicklog.com/video-team"));
        assertNull(ChatroomShellPlugin.normalizeOrigin("https://"));
        assertNull(ChatroomShellPlugin.normalizeOrigin("not a url"));
    }

    // ------------------------------------------------------------- healSavedBase

    @Test public void healSavedBase_repairsPathStoredByOldDeepLink() {
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.healSavedBase("https://chat.trendpicklog.com/video-team?token=abc", HOST));
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.healSavedBase("https://chat.trendpicklog.com/prefix/", HOST));
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.healSavedBase("https://chat.trendpicklog.com/", HOST));
    }

    @Test public void healSavedBase_keepsAlreadyOriginOrOtherHosts() {
        assertEquals("https://chat.trendpicklog.com",
                ChatroomShellPlugin.healSavedBase("https://chat.trendpicklog.com", HOST));
        // 사용자가 연결 화면에 직접 넣은 다른 호스트(경로 접두 포함)는 건드리지 않는다.
        assertEquals("http://127.0.0.1:8787/prefix",
                ChatroomShellPlugin.healSavedBase("http://127.0.0.1:8787/prefix", HOST));
        assertEquals("https://other.example.com/prefix",
                ChatroomShellPlugin.healSavedBase("https://other.example.com/prefix", HOST));
        assertEquals("", ChatroomShellPlugin.healSavedBase("", HOST));
        assertNull(ChatroomShellPlugin.healSavedBase(null, HOST));
        assertEquals("garbage", ChatroomShellPlugin.healSavedBase("garbage", HOST));
    }
}
