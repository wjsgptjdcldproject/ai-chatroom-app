package com.chunbong.aichatroom;

import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.activity.EdgeToEdge;
import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 피클과 아이들 Android 본 화면 — 서버 URL을 전체 화면 WebView 로 띄우는 래퍼.
 *
 *  · 메인 문서 요청에 X-Client-Version: <versionName> 헤더를 붙여 보낸다.
 *    (API 요청의 X-Client-Version 은 웹앱 index.html 의 jfetch/fetchFeed 가 직접 붙인다.)
 *  · 기동 전 · 5분마다 · 포그라운드 복귀 시 <서버>/version.json 을 네이티브로 확인해
 *    강제 업데이트 규칙(웹앱·서버와 동일)으로 차단하면 웹뷰 입력을 막는 전체 화면 오버레이를 띄운다.
 *      차단 ⇔ client < min_supported_version  OR  (force_update && client < latest_version)
 *  · 다운로드 버튼(웹앱 오버레이·네이티브 오버레이 모두)은 허용 https 호스트만 시스템 브라우저로 연다.
 *  · 같은 서버 안의 링크만 웹뷰에서 이동하고, 외부 https 링크는 시스템 브라우저로 넘긴다.
 *  · v1.0.4 Edge-to-Edge: 상태바·내비게이션 바를 투명하게 하고, 웹뷰를 시스템 바 뒤까지 꽉 채운다.
 *      (오로라 메쉬 배경이 화면 맨 위·맨 아래까지 — 상단 헤더·하단 독 안전 여백은 웹앱의 env(safe-area-inset-*))
 *      라이트 배경 위에서 상태바 아이콘(시계·배터리)·제스처 바를 어둡게 표시한다.
 */
public class ChatroomWebActivity extends AppCompatActivity {

    public static final String EXTRA_URL = "url";
    public static final String EXTRA_LAUNCH_URL = "launch_url";   // v1.0.3: ?token=… 포함 1회용 첫 로드 URL(저장 안 함)
    private static final long CHECK_INTERVAL_MS = 5 * 60 * 1000L;
    private static final int MAX_MANIFEST_BYTES = 256 * 1024;

    private WebView webView;
    private ProgressBar progress;
    private LinearLayout fuOverlay;
    private TextView fuTxt;
    private LinearLayout errOverlay;
    private TextView errTxt;

    private String serverUrl;      // 기준 주소(쿼리 없음)
    private String launchUrl;      // 첫 로드 1회용(토큰 포함 가능)
    private String serverHost;
    private String appVersion;
    private VersionInfo current;
    private boolean webLoaded = false;
    private boolean blocked = false;
    private boolean checking = false;
    private boolean firstResume = true;
    // v1.0.4: Edge-to-Edge 안전영역 — 네이티브 인셋 픽셀과 마지막 주입값(중복 JS 주입 방지)
    private int safeTop = 0;
    private int safeBottom = 0;
    private String lastSafeKey = "";
    // v1.0.3: 로딩 워치독·오프라인 자동 재시도
    private Runnable loadTimeout = null;
    private long retryDelayMs = 8000L;
    private final Runnable autoRetry = new Runnable() {
        @Override public void run() { if (webView != null) loadWeb(); }
    };

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable periodicCheck = new Runnable() {
        @Override public void run() { checkVersion(false); }
    };

    // ---------------------------------------------------------------- lifecycle

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        EdgeToEdge.enable(this);   // v1.0.4: super.onCreate 이전에 Edge-to-Edge 활성화(상태바·내비게이션 바 뒤까지)
        super.onCreate(savedInstanceState);
        applyEdgeToEdge();         // v1.0.4: 투명 시스템 바 + 라이트 배경용 어두운 아이콘
        appVersion = ChatroomShellPlugin.appVersion(this);
        serverUrl = ChatroomShellPlugin.normalizeBase(getIntent() != null ? getIntent().getStringExtra(EXTRA_URL) : null);
        if (serverUrl == null) {
            Toast.makeText(this, "서버 주소가 올바르지 않습니다.", Toast.LENGTH_SHORT).show();
            finish();
            return;
        }
        String l = getIntent() != null ? getIntent().getStringExtra(EXTRA_LAUNCH_URL) : null;
        launchUrl = ChatroomShellPlugin.sameOrigin(serverUrl, l) ? l : null;   // 같은 origin 일 때만 토큰 URL 허용
        try { if (getIntent() != null) getIntent().removeExtra(EXTRA_LAUNCH_URL); } catch (Exception ignored) {}
        try { serverHost = Uri.parse(serverUrl).getHost(); } catch (Exception e) { serverHost = null; }

        buildUi();
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override public void handleOnBackPressed() {
                if (webView != null && webView.canGoBack()) { webView.goBack(); return; }
                finish(); // 연결 화면(서버 주소 변경)으로 돌아간다
            }
        });
        checkVersion(true);
    }

    /** v1.0.4 — Edge-to-Edge: 상태바·내비게이션 바를 투명하게 하고 밝은 배경 위에서 아이콘(시계·배터리·제스처 바)을 어둡게. */
    private void applyEdgeToEdge() {
        Window w = getWindow();
        WindowCompat.setDecorFitsSystemWindows(w, false);
        w.setStatusBarColor(Color.TRANSPARENT);
        w.setNavigationBarColor(Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            w.setStatusBarContrastEnforced(false);
            w.setNavigationBarContrastEnforced(false);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            WindowManager.LayoutParams lp = w.getAttributes();
            lp.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            w.setAttributes(lp);
        }
        WindowInsetsControllerCompat ctrl = WindowCompat.getInsetsController(w, w.getDecorView());
        ctrl.setAppearanceLightStatusBars(true);
        ctrl.setAppearanceLightNavigationBars(true);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (webView != null) webView.onResume();
        if (firstResume) { firstResume = false; return; }
        checkVersion(false);
        // v1.0.3: 백그라운드에서 돌아오면 웹앱에 즉시 새로고침 신호(폴링 3초 대기 없이 최신 메시지)
        if (webView != null && webLoaded) {
            try {
                webView.evaluateJavascript(
                    "(function(){try{window.dispatchEvent(new Event('focus'));document.dispatchEvent(new Event('visibilitychange'));}catch(e){}})()",
                    null);
            } catch (Exception ignored) {}
            injectSafeAreaFallback();   // v1.0.4: 회전 등으로 인셋이 바뀌었으면 다시 확인
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (webView != null) webView.onPause();
        try { CookieManager.getInstance().flush(); } catch (Exception ignored) {}   // v1.0.3: 인증 쿠키 디스크 반영
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacksAndMessages(null);
        if (webView != null) {
            try { webView.stopLoading(); webView.destroy(); } catch (Exception ignored) {}
            webView = null;
        }
        super.onDestroy();
    }

    // ---------------------------------------------------------------------- UI

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, (float) v, getResources().getDisplayMetrics());
    }

    private TextView mkText(String text, int sp, int color, boolean bold) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        t.setGravity(Gravity.CENTER);
        t.setLineSpacing(dp(3), 1f);
        return t;
    }

    private Button mkButton(String text, int bgColor, int fgColor) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        b.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        b.setTextColor(fgColor);
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(16));
        g.setColor(bgColor);
        b.setBackground(g);
        b.setPadding(dp(12), dp(13), dp(12), dp(13));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(10);
        b.setLayoutParams(lp);
        return b;
    }

    private void buildUi() {
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.parseColor("#F4F7F5"));

        webView = new WebView(this);
        webView.setVisibility(View.INVISIBLE);
        webView.setBackgroundColor(Color.parseColor("#F4F7F5"));
        webView.setFitsSystemWindows(false);   // v1.0.4: 웹뷰가 시스템 바 인셋만큼 안으로 들어가지 않고 그대로 시스템 바 뒤까지 그린다
        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);   // v1.0.3: https 고정 도메인 · 혼합 콘텐츠 차단
        try {
            CookieManager cm = CookieManager.getInstance();
            cm.setAcceptCookie(true);
            cm.setAcceptThirdPartyCookies(webView, false);
        } catch (Exception ignored) {}
        webView.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String u = (request != null && request.getUrl() != null) ? request.getUrl().toString() : null;
                return handleUrl(u);
            }
            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                // v1.0.3: 로딩 워치독 — 15초 안에 안 뜨면 오프라인 안내(무한 스피너 방지)
                cancelLoadTimeout();
                loadTimeout = new Runnable() {
                    @Override public void run() {
                        if (webView != null && progress.getVisibility() == View.VISIBLE && errOverlay.getVisibility() != View.VISIBLE) {
                            showError("응답 시간 초과 (15초)");
                        }
                    }
                };
                handler.postDelayed(loadTimeout, 15000L);
            }
            @Override public void onPageFinished(WebView view, String url) {
                cancelLoadTimeout();
                progress.setVisibility(View.GONE);
                retryDelayMs = 8000L;
                // v1.0.4: 새 문서마다 안전영역 폴백(WebView 140 미만 대비) 판정을 다시 한다
                lastSafeKey = "";
                injectSafeAreaFallback();
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request != null && request.isForMainFrame()) {
                    String desc = (error != null && error.getDescription() != null) ? error.getDescription().toString() : "";
                    showError(desc);
                }
            }
            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, android.webkit.WebResourceResponse errorResponse) {
                // v1.0.3: 터널이 죽으면 Cloudflare 5xx HTML(530 등)이 그대로 뜨는 문제 → 오류 화면으로 안내(401 로그인 화면은 그대로 표시)
                if (request != null && request.isForMainFrame() && errorResponse != null && errorResponse.getStatusCode() >= 500) {
                    showError("HTTP " + errorResponse.getStatusCode());
                }
            }
        });
        root.addView(webView, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        progress = new ProgressBar(this);
        root.addView(progress, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER));

        fuOverlay = buildFuOverlay();
        fuOverlay.setVisibility(View.GONE);
        root.addView(fuOverlay, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        errOverlay = buildErrorOverlay();
        errOverlay.setVisibility(View.GONE);
        root.addView(errOverlay, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            // v1.0.4 Edge-to-Edge: 루트·웹뷰에는 패딩을 주지 않는다 → 오로라 메쉬 배경이 상태바·내비게이션 바 뒤까지 꽉 찬다.
            //  (상단 헤더·하단 독의 안전 여백은 웹앱의 env(safe-area-inset-*) 이 처리)
            //  네이티브 오버레이(강제 업데이트·오류)만 시스템 바 인셋만큼 안쪽으로 들인다.
            v.setPadding(0, 0, 0, 0);
            safeTop = bars.top;
            safeBottom = bars.bottom;
            if (fuOverlay != null) fuOverlay.setPadding(dp(26), dp(26) + bars.top, dp(26), dp(26) + bars.bottom);
            if (errOverlay != null) errOverlay.setPadding(dp(26), dp(26) + bars.top, dp(26), dp(26) + bars.bottom);
            if (webLoaded) injectSafeAreaFallback();
            return insets;
        });
        setContentView(root);
    }

    /**
     * v1.0.4 — WebView 140 미만(Chromium 이 WebView 에서 env(safe-area-inset-*) 를 0 으로 주던 문제) 대비 폴백.
     *  네이티브 인셋(CSS px)을 재서 env() 가 0 이면 헤더(.topbar 또는 .main)·독(.dock)에 안전 여백을 주입한다.
     *  env() 가 정상인 새 WebView 에서는 아무것도 바꾸지 않는다.
     */
    private void injectSafeAreaFallback() {
        if (webView == null || (safeTop <= 0 && safeBottom <= 0)) return;
        float d = getResources().getDisplayMetrics().density;
        final int topCss = (int) Math.ceil(safeTop / d);
        final int botCss = (int) Math.ceil(safeBottom / d);
        String key = topCss + ":" + botCss;
        if (key.equals(lastSafeKey)) return;
        lastSafeKey = key;
        String js = "(function(){try{"
                + "var root=document.documentElement;"
                + "var p=document.createElement('div');"
                + "p.style.cssText='position:fixed;top:0;left:0;width:0;height:env(safe-area-inset-top,0px);visibility:hidden;pointer-events:none';"
                + "root.appendChild(p);"
                + "var et=p.getBoundingClientRect().height;"
                + "p.style.height='env(safe-area-inset-bottom,0px)';"
                + "var eb=p.getBoundingClientRect().height;"
                + "p.remove();"
                + "var nt=" + topCss + ",nb=" + botCss + ";"
                + "var needT=(nt>0 && et < nt-0.5), needB=(nb>0 && eb < nb-0.5);"
                + "var old=document.getElementById('cr-native-safe-area');"
                + "if(!needT && !needB){ if(old) old.remove(); root.style.removeProperty('--cr-safe-top'); root.style.removeProperty('--cr-safe-bottom'); return; }"
                + "root.style.setProperty('--cr-safe-top',(needT?nt:0)+'px');"
                + "root.style.setProperty('--cr-safe-bottom',(needB?nb:0)+'px');"
                + "var all=''; var ss=document.querySelectorAll('style'); for(var i=0;i<ss.length;i++){ all += ss[i].textContent || ''; }"
                + "var css='';"
                + "if(needT){ if(/\\.topbar\\{[^}]*padding-top:env\\(safe-area-inset-top\\)/.test(all)) css+='.topbar{padding-top:var(--cr-safe-top)!important}'; else css+='.main{padding-top:calc(7px + var(--cr-safe-top))!important}'; }"
                + "if(needB){ css+='.dock{padding-bottom:var(--cr-safe-bottom)!important}'; }"
                + "if(!old){ old=document.createElement('style'); old.id='cr-native-safe-area'; (document.head||root).appendChild(old); }"
                + "old.textContent=css;"
                + "}catch(e){}})()";
        try { webView.evaluateJavascript(js, null); } catch (Exception ignored) {}
    }

    private LinearLayout buildFuOverlay() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(Color.parseColor("#F4F7F5"));
        box.setPadding(dp(26), dp(26), dp(26), dp(26));
        box.setClickable(true);      // 뒤 웹뷰로 터치가 새지 않게 소비
        box.setFocusable(true);

        box.addView(mkText("피클과 아이들", 13, Color.parseColor("#0F8F45"), true));
        TextView title = mkText("업데이트가 필요합니다", 22, Color.parseColor("#12251B"), true);
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        tlp.topMargin = dp(6);
        title.setLayoutParams(tlp);
        box.addView(title);

        fuTxt = mkText("", 15, Color.parseColor("#5D6F64"), false);
        LinearLayout.LayoutParams mlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        mlp.topMargin = dp(14);
        fuTxt.setLayoutParams(mlp);
        box.addView(fuTxt);

        Button apk = mkButton("Android (.apk) 다운로드", Color.parseColor("#18B25A"), Color.WHITE);
        apk.setOnClickListener(v -> openDownload("apk"));
        box.addView(apk);

        Button win = mkButton("Windows (.exe) 다운로드", Color.parseColor("#E7F1EA"), Color.parseColor("#1B4A30"));
        win.setOnClickListener(v -> openDownload("win"));
        box.addView(win);

        Button reload = mkButton("업데이트했어요, 다시 확인", Color.parseColor("#E7F1EA"), Color.parseColor("#1B4A30"));
        reload.setOnClickListener(v -> {
            hideBlock();
            checkVersion(false);
        });
        box.addView(reload);

        LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        blp.topMargin = dp(16);
        TextView foot = mkText("현재 버전 v" + appVersion, 12, Color.parseColor("#7A8B81"), false);
        foot.setLayoutParams(blp);
        box.addView(foot);

        return box;
    }

    private LinearLayout buildErrorOverlay() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(Color.parseColor("#F4F7F5"));
        box.setPadding(dp(26), dp(26), dp(26), dp(26));

        box.addView(mkText("피클과 아이들", 13, Color.parseColor("#0F8F45"), true));
        TextView title = mkText("서버에 연결할 수 없습니다", 22, Color.parseColor("#12251B"), true);
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        tlp.topMargin = dp(6);
        title.setLayoutParams(tlp);
        box.addView(title);

        errTxt = mkText("", 14, Color.parseColor("#5D6F64"), false);
        LinearLayout.LayoutParams mlp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        mlp.topMargin = dp(14);
        errTxt.setLayoutParams(mlp);
        box.addView(errTxt);

        Button retry = mkButton("다시 시도", Color.parseColor("#18B25A"), Color.WHITE);
        retry.setOnClickListener(v -> {
            retryDelayMs = 8000L;
            errOverlay.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            loadWeb();
        });
        box.addView(retry);

        Button change = mkButton("서버 주소 변경", Color.parseColor("#E7F1EA"), Color.parseColor("#1B4A30"));
        change.setOnClickListener(v -> finish());
        box.addView(change);

        return box;
    }

    // ----------------------------------------------------------- update gate

    private static class VersionInfo {
        boolean blocked;
        String latest;
        String min;
        String winUrl;
        String apkUrl;
    }

    private static final Pattern VER = Pattern.compile("^v?(\\d+)\\.(\\d+)\\.(\\d+)");

    private static int[] parseVer(String v) {
        int[] out = {0, 0, 0};
        if (v == null) return out;
        Matcher m = VER.matcher(v.trim());
        if (!m.find()) return out;
        try {
            out[0] = Integer.parseInt(m.group(1));
            out[1] = Integer.parseInt(m.group(2));
            out[2] = Integer.parseInt(m.group(3));
        } catch (Exception ignored) {}
        return out;
    }

    private static boolean validVer(String v) {
        return v != null && v.matches("^\\d+\\.\\d+\\.\\d+$");
    }

    private static int cmpVer(String a, String b) {
        int[] x = parseVer(a), y = parseVer(b);
        for (int i = 0; i < 3; i++) {
            if (x[i] != y[i]) return x[i] < y[i] ? -1 : 1;
        }
        return 0;
    }

    /** <서버>/version.json 을 네이티브로 가져와 검증한다. 실패·비정상 값이면 null(fail-open → 웹앱 게이트가 담당). */
    private VersionInfo fetchVersion() {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(serverUrl + "/version.json?t=" + System.currentTimeMillis());   // serverUrl 은 쿼리 없는 기준 주소(v1.0.3)
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(8000);
            conn.setRequestMethod("GET");
            conn.setUseCaches(false);
            conn.setRequestProperty("X-Client-Version", appVersion);
            conn.setRequestProperty("Accept", "application/json");
            if (conn.getResponseCode() != 200) return null;
            InputStream in = conn.getInputStream();
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n, total = 0;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > MAX_MANIFEST_BYTES) return null;
                bos.write(buf, 0, n);
            }
            in.close();
            JSONObject m = new JSONObject(bos.toString("UTF-8"));
            String latest = m.optString("latest_version", "");
            String min = m.optString("min_supported_version", latest);
            if (!validVer(latest)) return null;
            if (!validVer(min)) min = latest;
            if (cmpVer(min, latest) > 0) return null;   // 전체 잠금 위험 매니페스트는 무시
            boolean force = m.optBoolean("force_update", false);
            VersionInfo info = new VersionInfo();
            info.latest = latest;
            info.min = min;
            info.blocked = cmpVer(appVersion, min) < 0 || (force && cmpVer(appVersion, latest) < 0);
            JSONObject urls = m.optJSONObject("download_urls");
            if (urls != null) {
                info.winUrl = urls.optString("windows_exe", "");
                info.apkUrl = urls.optString("android_apk", "");
            }
            return info;
        } catch (Exception e) {
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private void checkVersion(final boolean initial) {
        if (checking) return;
        checking = true;
        new Thread(new Runnable() {
            @Override public void run() {
                final VersionInfo info = fetchVersion();
                runOnUiThread(new Runnable() {
                    @Override public void run() {
                        checking = false;
                        if (isFinishing() || isDestroyed()) return;
                        if (info == null) {
                            if (initial && !webLoaded) loadWeb();
                            scheduleNext();
                            return;
                        }
                        current = info;
                        if (info.blocked) {
                            blocked = true;
                            showBlock(info);
                        } else {
                            blocked = false;
                            fuOverlay.setVisibility(View.GONE);
                            if (!webLoaded) {
                                loadWeb();
                            } else if (errOverlay.getVisibility() != View.VISIBLE) {
                                webView.setVisibility(View.VISIBLE);
                                if (initial) webView.reload();
                            }
                        }
                        scheduleNext();
                    }
                });
            }
        }, "chatroom-version-check").start();
    }

    private void scheduleNext() {
        handler.removeCallbacks(periodicCheck);
        handler.postDelayed(periodicCheck, CHECK_INTERVAL_MS);
    }

    private void showBlock(VersionInfo info) {
        String msg = "현재 버전 v" + appVersion + " 은(는) 더 이상 지원되지 않습니다.\n"
                + "최소 지원 v" + info.min + " · 최신 v" + info.latest + "\n\n"
                + "최신 버전으로 업데이트한 뒤 다시 확인해 주세요.";
        fuTxt.setText(msg);
        progress.setVisibility(View.GONE);
        errOverlay.setVisibility(View.GONE);
        webView.setVisibility(View.INVISIBLE);   // 웹뷰 입력 차단
        fuOverlay.setVisibility(View.VISIBLE);
    }

    private void hideBlock() {
        fuOverlay.setVisibility(View.GONE);
        if (webLoaded && errOverlay.getVisibility() != View.VISIBLE) webView.setVisibility(View.VISIBLE);
    }

    // ------------------------------------------------------------ web loading

    private void cancelLoadTimeout() {
        if (loadTimeout != null) { handler.removeCallbacks(loadTimeout); loadTimeout = null; }
    }

    private void loadWeb() {
        if (blocked) return;
        handler.removeCallbacks(autoRetry);
        cancelLoadTimeout();
        errOverlay.setVisibility(View.GONE);
        progress.setVisibility(View.VISIBLE);
        webView.setVisibility(View.VISIBLE);
        if (webLoaded) {
            webView.reload();
            return;
        }
        webLoaded = true;
        Map<String, String> headers = new HashMap<>();
        headers.put("X-Client-Version", appVersion);
        // v1.0.3: 첫 로드는 토큰 포함 launchUrl 이 있으면 그것으로(1회용), 없으면 기준 주소
        String first = launchUrl != null ? launchUrl : serverUrl;
        launchUrl = null;
        webView.loadUrl(first, headers);
    }

    private void showError(String desc) {
        cancelLoadTimeout();
        progress.setVisibility(View.GONE);
        String msg = "피클과 아이들 서버에 연결하지 못했습니다.\n\n" + serverUrl
                + (TextUtils.isEmpty(desc) ? "" : "\n(" + desc + ")")
                + "\n\n서버가 켜져 있는지·인터넷 연결을 확인해 주세요. " + (retryDelayMs / 1000) + "초 후 자동으로 다시 연결합니다."
                + "\n주소가 바뀌었다면 '서버 주소 변경'을 눌러 새 링크(기본 https://chat.trendpicklog.com)를 넣어 주세요.";
        errTxt.setText(msg);
        webView.setVisibility(View.INVISIBLE);
        errOverlay.setVisibility(View.VISIBLE);
        handler.removeCallbacks(autoRetry);
        handler.postDelayed(autoRetry, retryDelayMs);
        retryDelayMs = Math.min(retryDelayMs * 2, 60000L);
    }

    // ------------------------------------------------------------- navigation

    private boolean handleUrl(String url) {
        if (url == null) return false;
        Uri u = Uri.parse(url);
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase();
        String host = u.getHost() == null ? "" : u.getHost().toLowerCase();
        if ((scheme.equals("http") || scheme.equals("https")) && serverHost != null && host.equals(serverHost.toLowerCase())) {
            return false; // 같은 서버 = 웹뷰 안에서 이동
        }
        if (scheme.equals("https")) {
            openExternal(u);
            return true;
        }
        return true; // 외부 http·javascript:·file:·intent: 등은 차단
    }

    private void openExternal(Uri u) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u));
        } catch (Exception e) {
            Toast.makeText(this, "브라우저를 열 수 없습니다.", Toast.LENGTH_SHORT).show();
        }
    }

    private void openDownload(String which) {
        String url = null;
        if (current != null) url = which.equals("apk") ? current.apkUrl : current.winUrl;
        String s = url == null ? "" : url.trim();
        if (s.isEmpty() || s.startsWith("#") || s.contains("OWNER") || s.contains("REPO")) {
            Toast.makeText(this, "빌드는 아직 준비 중입니다. 정식 빌드가 게시되면 이 버튼이 바로 연결됩니다.", Toast.LENGTH_LONG).show();
            return;
        }
        Uri u = Uri.parse(s);
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase();
        String host = u.getHost() == null ? "" : u.getHost().toLowerCase();
        boolean hostOk = host.equals("github.com")
                || host.equals("objects.githubusercontent.com")
                || host.equals("release-assets.githubusercontent.com")
                || host.endsWith(".githubusercontent.com");
        if (!scheme.equals("https") || !hostOk) {
            Toast.makeText(this, "다운로드 주소가 허용된 https 주소가 아닙니다.", Toast.LENGTH_LONG).show();
            return;
        }
        openExternal(u);
    }
}
