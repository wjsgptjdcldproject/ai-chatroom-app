package com.chunbong.aichatroom;

import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import androidx.activity.EdgeToEdge;
import com.getcapacitor.BridgeActivity;

/**
 * 피클과 아이들 Android 진입점 (Capacitor).
 *  - 첫 실행: 번들된 서버 연결 화면(web/index.html)을 그대로 보여 준다.
 *  - 저장된 서버 주소가 있으면 ChatroomWebActivity 를 바로 위에 띄운다(뒤로 가면 연결 화면으로 돌아와 주소 변경 가능).
 */
public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(ChatroomShellPlugin.class);
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);

        boolean showSettings = getIntent() != null && getIntent().getBooleanExtra("settings", false);
        SharedPreferences sp = getSharedPreferences(ChatroomShellPlugin.PREFS, MODE_PRIVATE);
        String saved = sp.getString(ChatroomShellPlugin.KEY_URL, "");
        if (!showSettings && saved != null && !saved.isEmpty() && savedInstanceState == null) {
            try {
                Intent i = new Intent(this, ChatroomWebActivity.class);
                i.putExtra(ChatroomWebActivity.EXTRA_URL, saved);
                startActivity(i);
            } catch (Exception ignored) {
                // 연결 화면이 그대로 남는다.
            }
        }
    }
}
