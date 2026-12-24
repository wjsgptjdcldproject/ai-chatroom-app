package com.chunbong.aichatroom;

import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import androidx.activity.EdgeToEdge;
import androidx.appcompat.app.ActionBar;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.BridgeActivity;

/**
 * 피클과 아이들 Android 진입점 (Capacitor) — v1.0.5
 *  - 첫 실행: 번들된 서버 연결 화면(web/index.html).
 *  - 저장된 기준 주소가 있으면 ChatroomWebActivity 를 바로 위에 띄운다(뒤로 가면 연결 화면).
 *  - 딥링크 https://chat.trendpicklog.com/?token=… (또는 aichatroom://?token=…) 를 받으면
 *    기준 주소만 저장하고, 토큰 포함 URL 은 1회용 launchUrl 로 넘겨 바로 웹뷰를 연다.
 *  - v1.0.4 Edge-to-Edge: 상태바·내비게이션 바 투명 + 라이트 배경용 어두운 아이콘.
 *  - v1.0.5 ActionBar 제거: super.onCreate 이전 supportRequestWindowFeature(FEATURE_NO_TITLE) +
 *    테마(AppTheme.NoActionBarLaunch)의 windowActionBar=false/windowNoTitle=true +
 *    super.onCreate 이후 남아 있으면 getSupportActionBar().hide() — 연결 화면 위에 겹치던
 *    AppCompat ActionBar(Toolbar, 98.4 CSS px) 를 완전히 없앤다.
 *  - v1.0.5 윈도우 인셋: AppCompat NoActionBar 서브데코(abc_screen_simple)의 fitsSystemWindows=true
 *    부모들이 상태바 인셋(129px=34.4 CSS)만큼 content 를 밀어내던 것 → fitsSystemWindows=false 로
 *    내려 연결 화면 웹뷰가 상태바 뒤까지 100% (실기기 계층: 0,129-1440,3120 → 0,0-1440,3120).
 */
public class MainActivity extends BridgeActivity {

    public static final String DEEP_LINK_HOST = "chat.trendpicklog.com";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        // v1.0.5: AppCompat ActionBar(Toolbar) 를 만들지 않는다 — super.onCreate 보다 먼저 요청해야 효력이 있다.
        supportRequestWindowFeature(Window.FEATURE_NO_TITLE);
        EdgeToEdge.enable(this);   // v1.0.4: super.onCreate 이전에 Edge-to-Edge 활성화
        registerPlugin(ChatroomShellPlugin.class);
        super.onCreate(savedInstanceState);
        applyLightSystemBars();
        hideActionBar();           // v1.0.5: 만일 남아 있으면 숨긴다(2중 차단)
        clearDecorFitsSystemWindows();   // v1.0.5: AppCompat 서브데코가 상태바 인셋만큼 content 를 밀어내지 않게

        if (savedInstanceState == null) {
            if (handleDeepLink(getIntent())) return;
            boolean showSettings = getIntent() != null && getIntent().getBooleanExtra("settings", false);
            SharedPreferences sp = getSharedPreferences(ChatroomShellPlugin.PREFS, MODE_PRIVATE);
            String saved = sp.getString(ChatroomShellPlugin.KEY_URL, "");
            if (!showSettings && saved != null && !saved.isEmpty()) {
                openWeb(saved, null);
            }
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleDeepLink(intent);   // 앱이 켜져 있을 때 링크를 눌러도 열림
    }

    private boolean handleDeepLink(Intent intent) {
        if (intent == null) return false;
        Uri data = intent.getData();
        if (data == null) return false;
        String scheme = data.getScheme() == null ? "" : data.getScheme().toLowerCase();
        String host = data.getHost() == null ? "" : data.getHost().toLowerCase();
        String launch;
        if ("https".equals(scheme) && DEEP_LINK_HOST.equals(host)) {
            launch = data.toString();
        } else if ("aichatroom".equals(scheme)) {
            String q = data.getEncodedQuery();
            launch = "https://" + DEEP_LINK_HOST + "/" + (q != null && !q.isEmpty() ? "?" + q : "");
        } else {
            return false;
        }
        String base = ChatroomShellPlugin.normalizeBase(launch);
        if (base == null) return false;
        SharedPreferences sp = getSharedPreferences(ChatroomShellPlugin.PREFS, MODE_PRIVATE);
        sp.edit().putString(ChatroomShellPlugin.KEY_URL, base).apply();   // 기준 주소만 저장
        return openWeb(base, launch);
    }

    /** v1.0.5 — AppCompat ActionBar 가 만들어졌더라도 연결 화면 위에 겹치지 않게 숨긴다. */
    private void hideActionBar() {
        ActionBar ab = getSupportActionBar();
        if (ab != null) ab.hide();
    }

    /**
     * v1.0.5 — 연결 화면을 진짜 Edge-to-Edge 로.
     *  ActionBar 를 없애자 AppCompat 이 abc_screen_simple(FitWindowsLinearLayout) 서브데코를 쓰면서
     *  PhoneWindow 의 fitsSystemWindows=true LinearLayout 이 상태바 인셋 129px 을 패딩으로 먹어
     *  content 가 0,129 에서 시작했다(v1.0.4 는 ActionBar 서브데코라 0,0 전체).
     *  → decor 부터 모든 조상 View 의 fitsSystemWindows 를 false 로 내려 인셋을 웹뷰까지 통과시킨다.
     */
    private void clearDecorFitsSystemWindows() {
        Window w = getWindow();
        WindowCompat.setDecorFitsSystemWindows(w, false);
        clearFitsSystemWindows(w.getDecorView());
    }

    private static void clearFitsSystemWindows(View v) {
        if (v == null) return;
        ViewCompat.setFitsSystemWindows(v, false);
        if (v instanceof ViewGroup) {
            ViewGroup g = (ViewGroup) v;
            for (int i = 0; i < g.getChildCount(); i++) clearFitsSystemWindows(g.getChildAt(i));
        }
    }

    /** v1.0.4 — 상태바·내비게이션 바 투명 + 라이트 배경 위에서 아이콘(시계·배터리·제스처 바)을 어둡게. */
    private void applyLightSystemBars() {
        Window w = getWindow();
        WindowCompat.setDecorFitsSystemWindows(w, false);
        w.setStatusBarColor(Color.TRANSPARENT);
        w.setNavigationBarColor(Color.TRANSPARENT);
        WindowInsetsControllerCompat ctrl = WindowCompat.getInsetsController(w, w.getDecorView());
        ctrl.setAppearanceLightStatusBars(true);
        ctrl.setAppearanceLightNavigationBars(true);
    }

    private boolean openWeb(String base, String launch) {
        try {
            Intent i = new Intent(this, ChatroomWebActivity.class);
            i.putExtra(ChatroomWebActivity.EXTRA_URL, base);
            if (launch != null) i.putExtra(ChatroomWebActivity.EXTRA_LAUNCH_URL, launch);
            startActivity(i);
            return true;
        } catch (Exception e) {
            return false;
        }
    }
}
