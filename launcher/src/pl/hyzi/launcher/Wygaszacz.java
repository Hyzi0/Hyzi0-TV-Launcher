package pl.hyzi.launcher;

import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaPlayer;
import android.os.Handler;
import android.os.Looper;
import android.service.dreams.DreamService;
import android.view.Gravity;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Random;

/**
 * Wygaszacz: animowane tapety (klasa Tapety) na pełnym ekranie (zmiana co 5 min, z przenikaniem)
 * i mały zegar, który co minutę przesuwa się w inne miejsce (ochrona OLED przed wypaleniem).
 */
public class Wygaszacz extends DreamService implements TextureView.SurfaceTextureListener {
    static final Locale PL = new Locale("pl", "PL");
    static final long SWITCH = 5 * 60 * 1000;
    final Handler h = new Handler(Looper.getMainLooper());
    final Random rnd = new Random();
    TextureView video;
    View veil;
    LinearLayout clockBox;
    TextView clock, date;
    Surface surface;
    MediaPlayer mp;
    String cur;
    float dens;

    @Override public void onAttachedToWindow() {
        super.onAttachedToWindow();
        setInteractive(false);
        setFullscreen(true);
        setScreenBright(true);
        dens = getResources().getDisplayMetrics().density;
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        video = new TextureView(this);
        video.setAlpha(0f);
        video.setSurfaceTextureListener(this);
        root.addView(video, new FrameLayout.LayoutParams(-1, -1));
        veil = new View(this);
        veil.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{0x22000000, 0x00000000, 0x55000000}));
        root.addView(veil, new FrameLayout.LayoutParams(-1, -1));
        Typeface semi = Typeface.createFromAsset(getAssets(), "semibold.ttf");
        Typeface reg = Typeface.createFromAsset(getAssets(), "regular.ttf");
        clockBox = new LinearLayout(this);
        clockBox.setOrientation(LinearLayout.VERTICAL);
        clock = new TextView(this);
        clock.setTypeface(semi);
        clock.setTextSize(46);
        clock.setTextColor(0xddffffff);
        clock.setShadowLayer(18, 0, 2, 0xaa000000);
        date = new TextView(this);
        date.setTypeface(reg);
        date.setTextSize(17);
        date.setTextColor(0xbbffffff);
        date.setShadowLayer(12, 0, 2, 0xaa000000);
        clockBox.addView(clock);
        clockBox.addView(date);
        root.addView(clockBox, new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.START));
        setContentView(root);
    }

    @Override public void onDreamingStarted() {
        super.onDreamingStarted();
        h.post(tick);
        h.postDelayed(next, SWITCH);
    }

    @Override public void onDreamingStopped() {
        h.removeCallbacksAndMessages(null);
        release();
        super.onDreamingStopped();
    }

    final Runnable tick = new Runnable() {
        @Override public void run() {
            Date now = new Date();
            clock.setText(new SimpleDateFormat("HH:mm", PL).format(now));
            String d = new SimpleDateFormat("EEEE, d MMMM", PL).format(now);
            date.setText(d.substring(0, 1).toUpperCase(PL) + d.substring(1));
            moveClock();
            h.postDelayed(this, 60000 - (System.currentTimeMillis() % 60000) + 50);
        }
    };

    final Runnable next = new Runnable() {
        @Override public void run() {
            video.animate().alpha(0f).setDuration(1200).withEndAction(() -> play(pick())).start();
            h.postDelayed(this, SWITCH);
        }
    };

    void moveClock() {
        View p = (View) clockBox.getParent();
        if (p == null || p.getWidth() == 0) { h.postDelayed(this::moveClock, 300); return; }
        int m = Math.round(48 * dens);
        float x = m + rnd.nextFloat() * Math.max(0, p.getWidth() - clockBox.getWidth() - 2 * m);
        float y = m + rnd.nextFloat() * Math.max(0, p.getHeight() - clockBox.getHeight() - 2 * m);
        clockBox.animate().alpha(0f).setDuration(600).withEndAction(() -> {
            clockBox.setTranslationX(x);
            clockBox.setTranslationY(y);
            clockBox.animate().alpha(1f).setDuration(600).start();
        }).start();
    }

    String pick() {
        List<File> l = Tapety.all(this);
        if (l.isEmpty()) return null;
        if (l.size() > 1 && cur != null) l.removeIf(f -> f.getAbsolutePath().equals(cur));
        return l.get(rnd.nextInt(l.size())).getAbsolutePath();
    }

    void play(String p) {
        if (p == null || surface == null) return;
        if (mp != null) { try { mp.release(); } catch (Exception ignored) { } mp = null; }
        cur = p;
        try {
            MediaPlayer m = new MediaPlayer();
            mp = m;
            m.setDataSource(p);
            m.setSurface(surface);
            m.setLooping(true);
            m.setVolume(0f, 0f);
            m.setOnPreparedListener(x -> { if (mp == x) { fit(x.getVideoWidth(), x.getVideoHeight()); x.start(); } });
            m.setOnInfoListener((x, what, extra) -> {
                if (what == MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START) video.animate().alpha(1f).setDuration(1500).start();
                return false;
            });
            m.setOnErrorListener((x, a, b) -> { h.postDelayed(() -> play(pick()), 2000); return true; });
            m.prepareAsync();
        } catch (Exception e) {
            mp = null;
        }
    }

    void fit(int vw, int vh) {
        float W = video.getWidth(), H = video.getHeight();
        if (vw == 0 || vh == 0 || W == 0) return;
        float s = Math.max(W / vw, H / vh);
        Matrix mx = new Matrix();
        mx.setScale(vw * s / W, vh * s / H, W / 2, H / 2);
        video.setTransform(mx);
    }

    void release() {
        if (mp != null) { try { mp.release(); } catch (Exception ignored) { } mp = null; }
    }

    @Override public void onSurfaceTextureAvailable(SurfaceTexture st, int w, int hh) {
        surface = new Surface(st);
        play(pick());
    }
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture st, int w, int hh) { }
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture st) { release(); if (surface != null) surface.release(); surface = null; return true; }
    @Override public void onSurfaceTextureUpdated(SurfaceTexture st) { }
}
