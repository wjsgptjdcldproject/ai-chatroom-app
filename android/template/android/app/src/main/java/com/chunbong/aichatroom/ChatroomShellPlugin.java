package com.chunbong.aichatroom;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.text.TextUtils;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.net.URI;
import java.util.Locale;

/**
 * 연결 화면(web/index.html) → 네이티브 ChatroomWebActivity 를 여는 다리 — v1.0.3 · v1.0.8
 *  · open({ url: 기준주소(base), launchUrl: 토큰 포함 1회용 URL }): KEY_URL 에는 순수 origin 만 저장(v1.0.8 PK-10),
 *    launchUrl 은 Intent 로만 전달(저장 안 함)
 *  · getSavedUrl(): 저장된 기준 주소   · clearSavedUrl(): 저장 주소 삭제
 *  · getAppVersion(): 앱 버전(versionName)
 *  · v1.0.8 PK-10: KEY_URL 에는 scheme+host+비표준 port 만(순수 origin). 경로·쿼리·해시·기본 포트는 저장하지 않는다
 *    — 경로가 포함된 딥링크가 저장돼 다음 실행부터 404 가 되던 결함 수정.
 */
@CapacitorPlugin(name = "ChatroomShell")
public class ChatroomShellPlugin extends Plugin {

    public static final String PREFS = "chatroom_shell";
    public static final String KEY_URL = "server_url";

    /** http/https 절대 URL만 허용. 쿼리·해시를 뗀 '기준 주소'로 정규화. 이상하면 null. */
    public static String normalizeBase(String raw) {
        if (raw == null) return null;
        String s = raw.trim();
        if (s.isEmpty()) return null;
        Uri u;
        try { u = Uri.parse(s); } catch (Exception e) { return null; }
        String sc = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT);
        if (!sc.equals("http") && !sc.equals("https")) return null;
        if (TextUtils.isEmpty(u.getHost())) return null;
        String path = u.getPath() == null ? "" : u.getPath().replaceAll("/+$", "");
        return sc + "://" + u.getHost().toLowerCase(Locale.ROOT)
                + (u.getPort() > 0 ? ":" + u.getPort() : "") + path;
    }

    /**
     * v1.0.8 PK-10 — 순수 origin(scheme + host + 비표준 port)만 남긴다. 경로·쿼리·해시·userinfo·기본 포트는 버린다.
     *  KEY_URL 에는 이 값만 저장한다(딥링크 경로는 일회성 launchUrl 로만 쓰고 저장하지 않는다).
     *  java.net.URI 만 써서 JVM 단위 테스트(ChatroomUrlNormalizeTest)로 그대로 검증한다. 이상하면 null.
     */
    public static String normalizeOrigin(String raw) {
        if (raw == null) return null;
        String s = raw.trim();
        if (s.isEmpty()) return null;
        URI u;
        try { u = new URI(s); } catch (Exception e) { return null; }
        String sc = u.getScheme() == null ? "" : u.getScheme().toLowerCase(Locale.ROOT);
        if (!sc.equals("http") && !sc.equals("https")) return null;
        String host = u.getHost();
        if (host == null || host.isEmpty()) return null;
        host = host.toLowerCase(Locale.ROOT);
        int port = u.getPort();
        boolean defaultPort = (sc.equals("https") && port == 443) || (sc.equals("http") && port == 80);
        boolean hasPort = port > 0 && !defaultPort;
        return sc + "://" + host + (hasPort ? ":" + port : "");
    }

    /**
     * v1.0.8 PK-10 — v1.0.7 이전에 경로 포함 딥링크가 KEY_URL 로 저장돼 남은 값을 복구한다.
     *  저장 주소의 호스트가 deepLinkHost(chat.trendpicklog.com)이고 경로·쿼리·해시·기본 포트가 남아 있으면
     *  순수 origin 으로 되돌린다. 그 밖의 주소(예: 사용자가 직접 넣은 경로 접두 127.0.0.1:8787/prefix)는 그대로 둔다.
     */
    public static String healSavedBase(String saved, String deepLinkHost) {
        if (saved == null) return null;
        String origin = normalizeOrigin(saved);
        if (origin == null || origin.equals(saved)) return saved;
        try {
            URI u = new URI(saved.trim());
            String host = u.getHost() == null ? "" : u.getHost().toLowerCase(Locale.ROOT);
            String want = deepLinkHost == null ? "" : deepLinkHost.toLowerCase(Locale.ROOT);
            if (!host.isEmpty() && host.equals(want)) return origin;
        } catch (Exception ignored) {}
        return saved;
    }

    /** 같은 origin(스킴+호스트+포트)인지 — 토큰이 붙은 launchUrl 이 기준 주소와 같은 서버인지 검증용 */
    public static boolean sameOrigin(String a, String b) {
        if (a == null || b == null) return false;
        try {
            Uri x = Uri.parse(a), y = Uri.parse(b);
            return x.getHost() != null && x.getHost().equalsIgnoreCase(y.getHost())
                    && TextUtils.equals(x.getScheme(), y.getScheme()) && x.getPort() == y.getPort();
        } catch (Exception e) { return false; }
    }

    public static String appVersion(Context ctx) {
        try {
            PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            return pi.versionName == null ? "0.0.0" : pi.versionName;
        } catch (Exception e) {
            return "0.0.0";
        }
    }

    @PluginMethod
    public void open(PluginCall call) {
        String raw = call.getString("url", "");
        String base = normalizeBase(raw);        // 이번 실행에서 열 주소(경로 접두가 있으면 유지)
        String origin = normalizeOrigin(raw);    // v1.0.8 PK-10: KEY_URL 에는 순수 origin 만 저장한다
        if (base == null || origin == null) {
            call.reject("서버 주소는 http:// 또는 https:// 로 시작해야 합니다.");
            return;
        }
        String launch = call.getString("launchUrl", base);
        if (launch == null || !sameOrigin(base, launch)) launch = base;   // 다른 origin 으로 토큰 넘김 금지

        Context ctx = getContext();
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        sp.edit().putString(KEY_URL, origin).apply();   // v1.0.8: 순수 origin 만 저장 (경로·토큰·쿼리 저장 안 함)
        try {
            Intent i = new Intent(ctx, ChatroomWebActivity.class);
            i.putExtra(ChatroomWebActivity.EXTRA_URL, base);
            i.putExtra(ChatroomWebActivity.EXTRA_LAUNCH_URL, launch);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(i);
        } catch (Exception e) {
            call.reject("화면을 열 수 없습니다: " + e.getMessage());
            return;
        }
        JSObject ret = new JSObject();
        ret.put("opened", true);
        ret.put("url", base);
        call.resolve(ret);
    }

    @PluginMethod
    public void getSavedUrl(PluginCall call) {
        Context ctx = getContext();
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        JSObject ret = new JSObject();
        ret.put("url", sp.getString(KEY_URL, ""));
        ret.put("version", appVersion(ctx));
        call.resolve(ret);
    }

    @PluginMethod
    public void clearSavedUrl(PluginCall call) {
        Context ctx = getContext();
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        sp.edit().remove(KEY_URL).apply();
        JSObject ret = new JSObject();
        ret.put("cleared", true);
        call.resolve(ret);
    }

    @PluginMethod
    public void getAppVersion(PluginCall call) {
        JSObject ret = new JSObject();
        ret.put("version", appVersion(getContext()));
        call.resolve(ret);
    }
}
