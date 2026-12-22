package pl.hyzi.launcher;

import android.app.Activity;
import android.content.Intent;
import android.media.tv.TvContract;
import android.media.tv.TvView;
import android.os.Bundle;
import android.view.View;
import android.view.WindowManager;
import android.widget.Toast;

/** Zapasowy ekran wejścia HDMI dla telewizorów, w których systemowa aplikacja TV nie przyjmuje takich żądań. */
public class Podglad extends Activity {
    TvView tv;
    String id;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        tv = new TvView(this);
        tv.setCallback(new TvView.TvInputCallback() {
            @Override public void onConnectionFailed(String i) { fail(); }
        });
        setContentView(tv);
        tv.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        id = getIntent().getStringExtra("input");
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); id = i.getStringExtra("input"); }

    @Override protected void onResume() {
        super.onResume();
        try { tv.tune(id, TvContract.buildChannelUriForPassthroughInput(id)); } catch (Exception e) { fail(); }
    }

    @Override protected void onPause() { super.onPause(); tv.reset(); }

    void fail() {
        Toast.makeText(this, "Telewizor nie pozwala otworzyć tego wejścia", Toast.LENGTH_LONG).show();
        finish();
    }
}
