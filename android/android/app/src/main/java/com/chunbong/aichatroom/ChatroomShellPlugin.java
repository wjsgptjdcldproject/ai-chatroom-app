package com.chunbong.aichatroom;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * 연결 화면(web/index.html) → 네이티브 ChatroomWebActivity 를 여는 다리.
 *  - open({ url }): 서버 주소를 저장하고 피클과 아이들 웹뷰 화면을 연다.
 *  - getSavedUrl(): 저장된 서버 주소
 *  - getAppVersion(): 앱 버전(versionName)
 */
@CapacitorPlugin(name = "ChatroomShell")
public class ChatroomShellPlugin extends Plugin {

    public static final String PREFS = "chatroom_shell";
    public static final String KEY_URL = "server_url";

    public static String normalizeUrl(String raw) {
        if (raw == null) return null;
        String s = raw.trim();
        if (s.isEmpty()) return null;
        if (!s.startsWith("http://") && !s.startsWith("https://")) return null;
        while (s.endsWith("/")) s = s.substring(0, s.length() - 1);
        return s;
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
        String url = normalizeUrl(call.getString("url", ""));
        if (url == null) {
            call.reject("서버 주소는 http:// 또는 https:// 로 시작해야 합니다.");
            return;
        }
        Context ctx = getContext();
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        sp.edit().putString(KEY_URL, url).apply();
        try {
            Intent i = new Intent(ctx, ChatroomWebActivity.class);
            i.putExtra(ChatroomWebActivity.EXTRA_URL, url);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(i);
        } catch (Exception e) {
            call.reject("화면을 열 수 없습니다: " + e.getMessage());
            return;
        }
        JSObject ret = new JSObject();
        ret.put("opened", true);
        ret.put("url", url);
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
    public void getAppVersion(PluginCall call) {
        JSObject ret = new JSObject();
        ret.put("version", appVersion(getContext()));
        call.resolve(ret);
    }
}
