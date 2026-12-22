package pl.hyzi.plextv;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.TextView;

import java.net.HttpURLConnection;
import java.net.URL;

/** Interfejs: static/ w WebView, z serwera Pythona w procesie. */
public class MainActivity extends Activity {
    static MainActivity current;
    WebView web;
    TextView splash;
    boolean loaded;

    @SuppressLint("SetJavaScriptEnabled")
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        current = this;
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        web = new WebView(this);
        web.setBackgroundColor(Color.BLACK);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setTextZoom(100);
        web.setWebViewClient(new WebViewClient());
        web.setWebChromeClient(new WebChromeClient());
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        web.setVisibility(View.INVISIBLE);
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));
        splash = new TextView(this);
        splash.setText("Hyzi0 Plex");
        splash.setTextColor(0xffe5a00d);
        splash.setTextSize(40);
        splash.setGravity(Gravity.CENTER);
        root.addView(splash, new FrameLayout.LayoutParams(-1, -1));
        setContentView(root);
        root.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        waitForServer();
    }

    void waitForServer() {
        new Thread(() -> {
            for (int i = 0; i < 600; i++) {
                try {
                    HttpURLConnection c = (HttpURLConnection) new URL(PlexApp.BASE + "/static/style.css").openConnection();
                    c.setConnectTimeout(500);
                    c.setReadTimeout(1000);
                    if (c.getResponseCode() == 200) {
                        runOnUiThread(() -> {
                            web.loadUrl(PlexApp.BASE + "/");
                            web.postDelayed(() -> { web.setVisibility(View.VISIBLE); splash.setVisibility(View.GONE); web.requestFocus(); }, 600);
                            loaded = true;
                        });
                        return;
                    }
                } catch (Exception ignored) { }
                try { Thread.sleep(100); } catch (InterruptedException e) { return; }
            }
        }).start();
    }

    void jsKey(String key) {
        web.evaluateJavascript("document.dispatchEvent(new KeyboardEvent('keydown',{key:" + org.json.JSONObject.quote(key) + ",bubbles:true}))", null);
    }

    @Override public boolean dispatchKeyEvent(KeyEvent e) {
        String k = null;
        switch (e.getKeyCode()) {
            case KeyEvent.KEYCODE_BACK: case KeyEvent.KEYCODE_ESCAPE: k = "Escape"; break;
            case KeyEvent.KEYCODE_MENU: case KeyEvent.KEYCODE_INFO: case KeyEvent.KEYCODE_SETTINGS: k = "c"; break;
            case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE: case KeyEvent.KEYCODE_MEDIA_PLAY: case KeyEvent.KEYCODE_MEDIA_PAUSE: k = " "; break;
            case KeyEvent.KEYCODE_PAGE_UP: case KeyEvent.KEYCODE_CHANNEL_UP: case KeyEvent.KEYCODE_MEDIA_REWIND: k = "PageUp"; break;
            case KeyEvent.KEYCODE_PAGE_DOWN: case KeyEvent.KEYCODE_CHANNEL_DOWN: case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD: k = "PageDown"; break;
        }
        if (k != null && loaded) {
            if (e.getAction() == KeyEvent.ACTION_DOWN) jsKey(k);
            return true;
        }
        return super.dispatchKeyEvent(e);
    }

    @Override protected void onResume() {
        super.onResume();
        current = this;
        if (loaded) web.onResume();
    }

    @Override protected void onDestroy() {
        if (current == this) current = null;
        web.destroy();
        super.onDestroy();
    }
}
