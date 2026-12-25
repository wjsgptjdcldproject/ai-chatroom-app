package com.chunbong.aichatroom;

import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.webkit.WebView;
import androidx.activity.EdgeToEdge;
import androidx.appcompat.app.ActionBar;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

/**
 * 피클과 아이들 Android 진입점 (Capacitor) — v1.0.7
 *  - 첫 실행: 번들된 서버 연결 화면(web/index.html).
 *  - 저장된 기준 주소가 있으면 ChatroomWebActivity 를 바로 위에 띄운다(뒤로 가면 연결 화면).
 *  - 딥링크 https://chat.trendpicklog.com/?token=… (또는 aichatroom://?token=…) 를 받으면
 *    기준 주소만 저장하고, 토큰 포함 URL 은 1회용 launchUrl 로 넘겨 바로 웹뷰를 연다.
 *  - v1.0.8 PK-10: KEY_URL 에는 순수 origin(scheme+host+비표준 port)만 저장한다 — 딥링크에 경로가 붙어 있어도
 *    (https://chat.trendpicklog.com/video-team?token=…) 경로·쿼리·해시는 1회용 launchUrl 로만 넘기고 저장하지 않는다.
 *    (v1.0.7 이전에 경로 포함 딥링크가 KEY_URL 에 남은 설치는 실행 시 healSavedBase 로 origin 으로 복구)
 *  - v1.0.4 Edge-to-Edge: 상태바·내비게이션 바 투명 + 라이트 배경용 어두운 아이콘.
 *  - v1.0.5 ActionBar 제거: super.onCreate 이전 supportRequestWindowFeature(FEATURE_NO_TITLE) +
 *    테마(AppTheme.NoActionBarLaunch)의 windowActionBar=false/windowNoTitle=true +
 *    super.onCreate 이후 남아 있으면 getSupportActionBar().hide() — 연결 화면 위에 겹치던
 *    AppCompat ActionBar(Toolbar, 98.4 CSS px) 를 완전히 없앤다.
 *  - v1.0.5 윈도우 인셋: AppCompat NoActionBar 서브데코(abc_screen_simple)의 fitsSystemWindows=true
 *    부모들이 상태바 인셋(129px=34.4 CSS)만큼 content 를 밀어내던 것 → fitsSystemWindows=false 로
 *    내려 연결 화면 웹뷰가 상태바 뒤까지 100%.
 *  - v1.0.7 인셋 보정(WindowInsetsCompat.Type.systemBars() 기준): v1.0.5~v1.0.6 실기기에서 연결 화면
 *    content 가 상태바 129px 아래(LinearLayout 0,129-1440,3120)에서 시작했다 — Capacitor SystemBars
 *    플러그인이 DecorView 에 상태바 인셋을 패딩으로 주는 경로(insetsHandling=css · WebView<140 또는
 *    viewport-fit 감지 전)가 원인. → capacitor.config.json 의 SystemBars.insetsHandling 을 "disable"
 *    로 끄고, 이 Activity 가 DecorView 인셋 리스너를 직접 소유한다:
 *      · DecorView 상단·좌우 패딩 0 (상태바·내비게이션 바·컷아웃 뒤까지 100%)
 *      · 키보드(IME)가 올라올 때만 DecorView 하단을 IME 높이로 (입력칸이 가리지 않게)
 *      · systemBars() | displayCutout() 인셋을 CSS px 로 환산해 연결 화면에 --safe-area-inset-* 주입
 *        (WebView 140 미만에서도 env() 없이 동작 — 예전 SystemBars 플러그인 CSS 주입을 대체)
 */
public class MainActivity extends BridgeActivity {

    public static final String DEEP_LINK_HOST = "chat.trendpicklog.com";

    // v1.0.7: 연결 화면 안전영역(CSS px) — 인셋 리스너가 계산해 웹뷰에 주입한다.
    private int safeTopCss = 0;
    private int safeRightCss = 0;
    private int safeBottomCss = 0;
    private int safeLeftCss = 0;
    private String lastSafeKey = "";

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
        applyConnectionInsetListener();  // v1.0.7: DecorView 인셋은 이 Activity 가 직접 처리(systemBars 기준)

        if (savedInstanceState == null) {
            if (handleDeepLink(getIntent())) return;
            boolean showSettings = getIntent() != null && getIntent().getBooleanExtra("settings", false);
            SharedPreferences sp = getSharedPreferences(ChatroomShellPlugin.PREFS, MODE_PRIVATE);
            String saved = sp.getString(ChatroomShellPlugin.KEY_URL, "");
            if (saved != null && !saved.isEmpty()) {
                // v1.0.8 PK-10: v1.0.7 이전에 경로 포함 딥링크가 저장된 설치를 순수 origin 으로 복구한다.
                String healed = ChatroomShellPlugin.healSavedBase(saved, DEEP_LINK_HOST);
                if (!healed.equals(saved)) {
                    sp.edit().putString(ChatroomShellPlugin.KEY_URL, healed).apply();
                    saved = healed;
                }
            }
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
        // v1.0.8 PK-10: 저장하는 기준 주소는 순수 origin(스킴+호스트+비표준 포트)만 — 딥링크의 경로·쿼리·해시는
        //  여기서 저장하지 않고 launch(1회용 네비게이션 URL)로만 넘긴다. 그래야 다음 실행부터 404 가 나지 않는다.
        String base = ChatroomShellPlugin.normalizeOrigin(launch);
        if (base == null) return false;
        SharedPreferences sp = getSharedPreferences(ChatroomShellPlugin.PREFS, MODE_PRIVATE);
        sp.edit().putString(ChatroomShellPlugin.KEY_URL, base).apply();   // 순수 origin 만 저장 (경로 저장 안 함)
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

    /**
     * v1.0.7 — 연결 화면 인셋: WindowInsetsCompat.Type.systemBars() 기준.
     *  DecorView 의 OnApplyWindowInsetsListener 를 이 Activity 가 소유한다(Capacitor SystemBars 플러그인의
     *  insetsHandling 은 capacitor.config.json 에서 "disable").
     *   · 상단·좌우 패딩은 항상 0 → 연결 화면 그라디언트·웹뷰가 상태바·내비게이션 바·컷아웃 뒤까지 100%.
     *   · 키보드(IME)가 보일 때만 하단 패딩 = IME 높이 → 연결 화면 입력칸이 키보드에 가리지 않는다.
     *   · 인셋은 그대로 아래로 전달해 웹뷰(WebView 140+)의 env(safe-area-inset-*) 에도 닿게 하고,
     *     동시에 CSS px 로 환산한 --safe-area-inset-* 변수를 연결 화면에 주입한다(구형 WebView 대비).
     */
    private void applyConnectionInsetListener() {
        final Window w = getWindow();
        final View decor = w.getDecorView();
        ViewCompat.setOnApplyWindowInsetsListener(decor, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            Insets ime = insets.getInsets(WindowInsetsCompat.Type.ime());
            boolean imeVisible = insets.isVisible(WindowInsetsCompat.Type.ime());
            // v1.0.7: 상태바 인셋(129px)을 DecorView 패딩으로 먹지 않는다 — 하단만 키보드 높이로 든다.
            v.setPadding(0, 0, 0, imeVisible ? ime.bottom : 0);
            float density = getResources().getDisplayMetrics().density;
            if (density <= 0f) density = 1f;
            safeTopCss = (int) Math.ceil(bars.top / density);
            safeRightCss = (int) Math.ceil(bars.right / density);
            safeBottomCss = (int) Math.ceil(bars.bottom / density);
            safeLeftCss = (int) Math.ceil(bars.left / density);
            injectSafeAreaCss(false);
            return insets;
        });
        Bridge b = getBridge();
        if (b != null) {
            // 연결 화면 문서가 뜬 뒤 한 번 더 주입한다 — 첫 인셋 배치는 문서 파싱 전에 올 수 있다.
            b.addWebViewListener(new WebViewListener() {
                @Override public void onPageCommitVisible(WebView view, String url) {
                    lastSafeKey = "";
                    injectSafeAreaCss(false);
                    if (view != null) view.requestApplyInsets();
                }
                @Override public void onPageLoaded(WebView webView) {
                    injectSafeAreaCss(false);
                }
            });
        }
        ViewCompat.requestApplyInsets(decor);
    }

    /** v1.0.7 — 연결 화면(web/index.html)에 --safe-area-inset-* CSS 변수를 주입한다(값이 바뀔 때만). */
    private void injectSafeAreaCss(boolean force) {
        Bridge b = getBridge();
        WebView wv = (b != null) ? b.getWebView() : null;
        if (wv == null) return;
        String key = safeTopCss + ":" + safeRightCss + ":" + safeBottomCss + ":" + safeLeftCss;
        if (!force && key.equals(lastSafeKey)) return;
        lastSafeKey = key;
        String js = "(function(){try{var r=document.documentElement.style;"
                + "r.setProperty('--safe-area-inset-top','" + safeTopCss + "px');"
                + "r.setProperty('--safe-area-inset-right','" + safeRightCss + "px');"
                + "r.setProperty('--safe-area-inset-bottom','" + safeBottomCss + "px');"
                + "r.setProperty('--safe-area-inset-left','" + safeLeftCss + "px');"
                + "}catch(e){}})()";
        try { wv.evaluateJavascript(js, null); } catch (Exception ignored) {}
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
