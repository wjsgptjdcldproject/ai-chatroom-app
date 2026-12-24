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
import java.util.Locale;

/**
 * 연결 화면(web/index.html) → 네이티브 ChatroomWebActivity 를 여는 다리 — v1.0.3
 *  · open({ url: 기준주소(base), launchUrl: 토큰 포함 1회용 URL }): base 만 저장하고, launchUrl 은 Intent 로만 전달(저장 안 함)
 *  · getSavedUrl(): 저장된 기준 주소   · clearSavedUrl(): 저장 주소 삭제
 *  · getAppVersion(): 앱 버전(versionName)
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
        String base = normalizeBase(call.getString("url", ""));
        if (base == null) {
            call.reject("서버 주소는 http:// 또는 https:// 로 시작해야 합니다.");
            return;
        }
        String launch = call.getString("launchUrl", base);
        if (launch == null || !sameOrigin(base, launch)) launch = base;   // 다른 origin 으로 토큰 넘김 금지

        Context ctx = getContext();
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        sp.edit().putString(KEY_URL, base).apply();   // v1.0.3: 기준 주소만 저장 (토큰·쿼리 저장 안 함)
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
