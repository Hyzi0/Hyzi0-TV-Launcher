package pl.hyzi.launcher;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaPlayer;
import android.media.tv.TvInputInfo;
import android.media.tv.TvInputManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;

import pl.hyzi.launcher.Aplikacje.App;

/**
 * Hyzi0 TV: ekran główny dla Google TV / Android TV.
 * Tło = losowa pętla wideo (zmiana przy starcie i co 12 h), zegar w prawym górnym rogu,
 * rzędy: ulubione (duże kafle), reszta aplikacji, wejścia telewizora (HDMI…). Długie OK / Menu na kaflu = opcje.
 */
public class MainActivity extends Activity implements TextureView.SurfaceTextureListener {
    static final String[] DEFAULT_FAVS = {"pl.hyzi.plextv", "com.plexapp.android", "org.smarttube.stable", "nl.giejay.android.tv.immich", "com.valvesoftware.steamlink"};
    static final String SETTINGS = "#settings";
    static final long WALL_PERIOD = 12L * 3600 * 1000;
    static final Locale PL = new Locale("pl", "PL");

    final Handler h = new Handler(Looper.getMainLooper());
    SharedPreferences prefs;
    Typeface semi, reg;
    float dens;

    TextureView video;
    View veil;
    MediaPlayer mp;
    Surface surface;
    String curWall;
    TextView clock, date, wallName;
    LinearLayout favRow, appRow, inRow;
    TextView inHead;
    TvInputManager tvIn;
    HorizontalScrollView favScroll, appScroll, inScroll;
    boolean resumed;
    String focusPkg;

    final BroadcastReceiver pkgReceiver = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) { h.postDelayed(MainActivity.this::buildRows, 500); }
    };

    final TvInputManager.TvInputCallback inputs = new TvInputManager.TvInputCallback() {
        @Override public void onInputStateChanged(String id, int st) { later(); }
        @Override public void onInputAdded(String id) { later(); }
        @Override public void onInputRemoved(String id) { later(); }
        @Override public void onInputUpdated(String id) { later(); }
        void later() { h.removeCallbacks(rebuildInputs); h.postDelayed(rebuildInputs, 500); }
    };
    final Runnable rebuildInputs = this::buildRows;

    int dp(float v) { return Math.round(v * dens); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        dens = getResources().getDisplayMetrics().density;
        Konfig.migrate(this);
        prefs = Konfig.prefs(this);
        semi = Typeface.createFromAsset(getAssets(), "semibold.ttf");
        reg = Typeface.createFromAsset(getAssets(), "regular.ttf");
        Window w = getWindow();
        w.setBackgroundDrawable(new ColorDrawable(Color.BLACK));
        w.addFlags(WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xff0b0b0d);

        video = new TextureView(this);
        video.setSurfaceTextureListener(this);
        video.setAlpha(0f);
        root.addView(video, new FrameLayout.LayoutParams(-1, -1));

        // przyciemnienie: dół pod kafle, prawy górny róg pod zegar
        veil = new View(this);
        veil.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0x77000000, 0x10000000, 0x00000000, 0x88000000, 0xdd000000}));
        root.addView(veil, new FrameLayout.LayoutParams(-1, -1));

        LinearLayout clockBox = new LinearLayout(this);
        clockBox.setOrientation(LinearLayout.VERTICAL);
        clockBox.setGravity(Gravity.END);
        clock = text(34, semi, 0xffffffff);
        clock.setShadowLayer(dp(8), 0, dp(1), 0xaa000000);
        date = text(13, reg, 0xddffffff);
        date.setShadowLayer(dp(6), 0, dp(1), 0xaa000000);
        clockBox.addView(clock);
        clockBox.addView(date);
        FrameLayout.LayoutParams clp = new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.END);
        clp.setMargins(0, dp(22), dp(40), 0);
        root.addView(clockBox, clp);

        wallName = text(10, reg, 0x88ffffff);
        FrameLayout.LayoutParams wlp = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.END);
        wlp.setMargins(0, 0, dp(40), dp(10));
        root.addView(wallName, wlp);

        LinearLayout rows = new LinearLayout(this);
        rows.setOrientation(LinearLayout.VERTICAL);
        rows.setClipChildren(false);
        rows.setClipToPadding(false);
        favScroll = scroller();
        favRow = row();
        favScroll.addView(favRow);
        appScroll = scroller();
        appRow = row();
        appScroll.addView(appRow);
        rows.addView(header("Ulubione"));
        rows.addView(favScroll);
        rows.addView(header("Aplikacje"));
        rows.addView(appScroll);
        inScroll = scroller();
        inRow = row();
        inScroll.addView(inRow);
        inHead = header("Wejścia");
        rows.addView(inHead);
        rows.addView(inScroll);
        FrameLayout.LayoutParams rlp = new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM);
        rlp.setMargins(0, 0, 0, dp(26));
        root.addView(rows, rlp);

        setContentView(root);
        root.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);

        IntentFilter f = new IntentFilter();
        f.addAction(Intent.ACTION_PACKAGE_ADDED);
        f.addAction(Intent.ACTION_PACKAGE_REMOVED);
        f.addAction(Intent.ACTION_PACKAGE_CHANGED);
        f.addDataScheme("package");
        registerReceiver(pkgReceiver, f);

        tvIn = (TvInputManager) getSystemService(TV_INPUT_SERVICE);
        if (tvIn != null) try { tvIn.registerCallback(inputs, h); } catch (Exception e) { tvIn = null; }

        if (!prefs.getBoolean(Konfig.SETUP, false)) startActivity(new Intent(this, Instalator.class));

        Boot.ensureWatcher(this);
        buildRows();
        tick.run();
    }

    TextView text(float sp, Typeface tf, int color) {
        TextView t = new TextView(this);
        t.setTextSize(sp);
        t.setTypeface(tf);
        t.setTextColor(color);
        t.setIncludeFontPadding(false);
        return t;
    }

    TextView header(String s) {
        TextView t = text(15, semi, 0xeeffffff);
        t.setText(s);
        t.setShadowLayer(dp(6), 0, dp(1), 0xaa000000);
        t.setPadding(dp(48), dp(14), 0, dp(4));
        return t;
    }

    HorizontalScrollView scroller() {
        HorizontalScrollView s = new HorizontalScrollView(this);
        s.setHorizontalScrollBarEnabled(false);
        s.setClipChildren(false);
        s.setClipToPadding(false);
        s.setFillViewport(false);
        s.setSmoothScrollingEnabled(true);
        return s;
    }

    LinearLayout row() {
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setClipChildren(false);
        r.setClipToPadding(false);
        r.setPadding(dp(44), dp(8), dp(44), dp(8));
        return r;
    }

    // ---------- aplikacje ----------
    Map<String, App> loadApps() {
        Map<String, App> out = Aplikacje.all(this);
        App s = new App();
        s.pkg = SETTINGS;
        s.label = "Ustawienia";
        s.launch = new Intent(this, Ustawienia.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        s.icon = getDrawable(android.R.drawable.ic_menu_preferences);
        out.put(SETTINGS, s);
        return out;
    }

    List<String> favs() {
        String s = prefs.getString("favs", null);
        if (s == null) return new ArrayList<>(Arrays.asList(DEFAULT_FAVS));
        List<String> l = new ArrayList<>();
        for (String x : s.split(",")) if (!x.isEmpty()) l.add(x);
        return l;
    }

    void saveFavs(List<String> l) { prefs.edit().putString("favs", TextUtils.join(",", l)).apply(); }

    void buildRows() {
        View f = getCurrentFocus();
        if (f != null && f.getTag() instanceof App) focusPkg = ((App) f.getTag()).pkg;
        Map<String, App> apps = loadApps();
        favRow.removeAllViews();
        appRow.removeAllViews();
        List<String> fav = favs();
        View first = null, refocus = null;
        for (String p : fav) {
            App a = apps.get(p);
            if (a == null) continue;
            View c = card(a, true);
            favRow.addView(c);
            if (first == null) first = c;
            if (p.equals(focusPkg)) refocus = c;
        }
        List<App> rest = new ArrayList<>();
        for (App a : apps.values()) if (!fav.contains(a.pkg) && !a.pkg.equals(SETTINGS)) rest.add(a);
        Collections.sort(rest, (x, y) -> x.label.compareToIgnoreCase(y.label));
        if (apps.containsKey(SETTINGS) && !fav.contains(SETTINGS)) rest.add(apps.get(SETTINGS));
        for (App a : rest) {
            View c = card(a, false);
            appRow.addView(c);
            if (first == null) first = c;
            if (a.pkg.equals(focusPkg)) refocus = c;
        }
        inRow.removeAllViews();
        for (Wejscia.Wejscie w : Wejscia.all(this, false)) {
            App a = new App();
            a.pkg = "input:" + w.id;
            a.label = w.label;
            a.sub = w.device;
            a.icon = getDrawable(w.type == TvInputInfo.TYPE_TUNER ? R.drawable.antena : R.drawable.hdmi);
            a.icon.setAlpha(w.connected ? 255 : 90);
            View c = card(a, false);
            inRow.addView(c);
            if (a.pkg.equals(focusPkg)) refocus = c;
        }
        int vis = inRow.getChildCount() > 0 ? View.VISIBLE : View.GONE;
        inHead.setVisibility(vis);
        inScroll.setVisibility(vis);
        View target = refocus != null ? refocus : first;
        if (target != null) target.post(target::requestFocus);
    }

    View card(App a, boolean big) {
        int w = dp(big ? 144 : 104), hh = Math.round(w * 9f / 16f);
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setClipChildren(false);

        FrameLayout box = new FrameLayout(this);
        box.setClipToOutline(true);
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(10));
        bg.setColor(0xff26262b);
        box.setBackground(bg);
        if (a.banner != null) {
            ImageView iv = new ImageView(this);
            iv.setImageDrawable(a.banner);
            iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
            box.addView(iv, new FrameLayout.LayoutParams(-1, -1));
        } else {
            LinearLayout in = new LinearLayout(this);
            in.setOrientation(LinearLayout.VERTICAL);
            in.setGravity(Gravity.CENTER);
            ImageView iv = new ImageView(this);
            iv.setImageDrawable(a.icon);
            in.addView(iv, new LinearLayout.LayoutParams(dp(big ? 40 : 30), dp(big ? 40 : 30)));
            TextView t = text(big ? 14 : 11, semi, 0xffffffff);
            t.setText(a.label);
            t.setSingleLine(true);
            t.setEllipsize(TextUtils.TruncateAt.END);
            t.setPadding(dp(8), dp(6), dp(8), 0);
            in.addView(t);
            box.addView(in, new FrameLayout.LayoutParams(-1, -1));
        }
        View ring = new View(this);
        GradientDrawable rd = new GradientDrawable();
        rd.setCornerRadius(dp(10));
        rd.setStroke(dp(3), 0xffffffff);
        rd.setColor(0x00000000);
        ring.setBackground(rd);
        ring.setVisibility(View.INVISIBLE);
        box.addView(ring, new FrameLayout.LayoutParams(-1, -1));
        col.addView(box, new LinearLayout.LayoutParams(w, hh));

        TextView label = text(big ? 14 : 12, semi, 0xffffffff);
        label.setText(a.sub != null ? a.sub : a.label);
        label.setSingleLine(true);
        label.setEllipsize(TextUtils.TruncateAt.END);
        label.setShadowLayer(dp(5), 0, dp(1), 0xcc000000);
        label.setPadding(dp(2), dp(big ? 10 : 8), 0, 0);
        label.setAlpha(0f);
        col.addView(label, new LinearLayout.LayoutParams(w, -2));

        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(w, -2);
        lp.setMargins(dp(8), 0, dp(8), 0);
        col.setLayoutParams(lp);
        col.setFocusable(true);
        col.setFocusableInTouchMode(true);
        col.setTag(a);
        col.setOnFocusChangeListener((v, has) -> {
            float s = has ? 1.07f : 1f;
            box.setPivotX(w / 2f);
            box.setPivotY(hh / 2f);
            box.animate().scaleX(s).scaleY(s).setDuration(140).start();
            box.setElevation(has ? dp(10) : 0);
            ring.setVisibility(has ? View.VISIBLE : View.INVISIBLE);
            label.animate().alpha(has ? 1f : 0f).setDuration(140).start();
            label.animate().translationY(has ? dp(4) : 0).setDuration(140).start();
        });
        col.setOnClickListener(v -> launch(a));
        col.setOnLongClickListener(v -> { menu(a); return true; });
        col.setOnKeyListener((v, code, ev) -> {
            if (ev.getAction() == KeyEvent.ACTION_UP && (code == KeyEvent.KEYCODE_MENU || code == KeyEvent.KEYCODE_INFO)) { menu(a); return true; }
            return false;
        });
        return col;
    }

    void launch(App a) {
        if (a.pkg.startsWith("input:")) { Akcje.run(this, a.pkg); return; }
        HomeWatcher.allow(a.pkg);
        try { startActivity(a.launch); } catch (Exception e) { android.widget.Toast.makeText(this, "Nie można uruchomić: " + a.label, android.widget.Toast.LENGTH_SHORT).show(); }
    }

    void put(String map, String key, String val) { Konfig.put(this, map, key, val); buildRows(); }

    void inputMenu(App a) {
        String id = a.pkg.substring(6);
        focusPkg = a.pkg;
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(a.label)
                .setItems(new String[]{"Zmień nazwę", "Ukryj to wejście"}, (d, i) -> {
                    if (i == 1) { put("inputHidden", id, "1"); return; }
                    EditText e = new EditText(this);
                    e.setHint(a.label);
                    e.setSingleLine(true);
                    new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Nazwa wejścia").setView(e)
                            .setPositiveButton("Zapisz", (x, y) -> { String n = e.getText().toString().trim(); put("inputNames", id, n.isEmpty() ? null : n); })
                            .setNeutralButton("Domyślna", (x, y) -> put("inputNames", id, null)).show();
                }).show();
    }

    void menu(App a) {
        if (a.pkg.startsWith("input:")) { inputMenu(a); return; }
        List<String> fav = favs();
        boolean isFav = fav.contains(a.pkg);
        List<String> opts = new ArrayList<>();
        List<Runnable> acts = new ArrayList<>();
        int i = fav.indexOf(a.pkg);
        if (isFav) {
            if (i > 0) { opts.add("◀  Przesuń w lewo"); acts.add(() -> { Collections.swap(fav, i, i - 1); saveFavs(fav); focusPkg = a.pkg; buildRows(); }); }
            if (i < fav.size() - 1) { opts.add("Przesuń w prawo  ▶"); acts.add(() -> { Collections.swap(fav, i, i + 1); saveFavs(fav); focusPkg = a.pkg; buildRows(); }); }
            opts.add("Usuń z ulubionych"); acts.add(() -> { fav.remove(a.pkg); saveFavs(fav); focusPkg = a.pkg; buildRows(); });
        } else {
            opts.add("Dodaj do ulubionych"); acts.add(() -> { fav.add(a.pkg); saveFavs(fav); focusPkg = a.pkg; buildRows(); });
        }
        if (!a.pkg.equals(SETTINGS)) {
            opts.add("Informacje o aplikacji");
            acts.add(() -> startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + a.pkg)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)));
        }
        opts.add("Zmień tapetę"); acts.add(() -> { prefs.edit().putLong("wallAt", 0).apply(); startVideo(); });
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(a.label)
                .setItems(opts.toArray(new String[0]), (d, which) -> acts.get(which).run())
                .show();
    }

    // ---------- zegar ----------
    final Runnable tick = new Runnable() {
        @Override public void run() {
            Date now = new Date();
            clock.setText(new SimpleDateFormat("HH:mm", PL).format(now));
            String d = new SimpleDateFormat("EEEE, d MMMM", PL).format(now);
            date.setText(d.substring(0, 1).toUpperCase(PL) + d.substring(1));
            if (resumed && (mp == null || System.currentTimeMillis() - prefs.getLong("wallAt", 0) > WALL_PERIOD)) startVideo();
            h.postDelayed(this, 60000 - (System.currentTimeMillis() % 60000) + 50);
        }
    };

    // ---------- tapeta wideo ----------
    /** Nowa losowa tapeta (inna niż ostatnia), zapamiętana z czasem wyboru. */
    String pickWall() {
        List<File> l = Tapety.all(this);
        if (l.isEmpty()) return null;
        String last = prefs.getString("wall", "");
        if (l.size() > 1) l.removeIf(x -> x.getAbsolutePath().equals(last));
        String p = l.get(new Random().nextInt(l.size())).getAbsolutePath();
        prefs.edit().putString("wall", p).putLong("wallAt", System.currentTimeMillis()).apply();
        return p;
    }

    /** Ta sama tapeta co ostatnio, chyba że minęło 12 h, plik zniknął albo to pierwszy start launchera. */
    String wantedWall() {
        String p = prefs.getString("wall", null);
        boolean fresh = System.currentTimeMillis() - prefs.getLong("wallAt", 0) < WALL_PERIOD;
        if (!firstShow && fresh && p != null && new File(p).exists()) return p;
        firstShow = false;
        return pickWall();
    }

    boolean firstShow = true;

    void startVideo() {
        if (surface == null || !resumed) return;
        String p = wantedWall();
        if (p == null) return;
        if (p.equals(curWall) && mp != null) return;
        stopVideo();
        curWall = p;
        String n = new File(p).getName().replaceAll("\\.[^.]+$", "").replace('-', ' ');
        wallName.setText(n);
        try {
            MediaPlayer m = new MediaPlayer();
            mp = m;
            m.setDataSource(p);
            m.setSurface(surface);
            m.setLooping(true);
            m.setVolume(0f, 0f);
            m.setOnPreparedListener(x -> {
                if (mp != x) return;
                fit(x.getVideoWidth(), x.getVideoHeight());
                x.start();
            });
            m.setOnInfoListener((x, what, extra) -> {
                if (what == MediaPlayer.MEDIA_INFO_VIDEO_RENDERING_START) video.animate().alpha(1f).setDuration(900).start();
                return false;
            });
            m.setOnErrorListener((x, a, b) -> { stopVideo(); return true; });
            m.prepareAsync();
        } catch (Exception e) {
            stopVideo();
        }
    }

    void fit(int vw, int vh) {
        float W = video.getWidth(), H = video.getHeight();
        if (vw == 0 || vh == 0 || W == 0) return;
        float s = Math.max(W / vw, H / vh);
        Matrix m = new Matrix();
        m.setScale(vw * s / W, vh * s / H, W / 2, H / 2);
        video.setTransform(m);
    }

    void stopVideo() {
        video.setAlpha(0f);
        if (mp != null) {
            try { mp.release(); } catch (Exception ignored) { }
            mp = null;
        }
        curWall = null;
    }

    @Override public void onSurfaceTextureAvailable(SurfaceTexture st, int w, int hh) { surface = new Surface(st); startVideo(); }
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture st, int w, int hh) { if (mp != null) fit(mp.getVideoWidth(), mp.getVideoHeight()); }
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture st) {
        stopVideo();
        if (surface != null) { surface.release(); surface = null; }
        return true;
    }
    @Override public void onSurfaceTextureUpdated(SurfaceTexture st) { }

    // ---------- cykl życia ----------
    @Override protected void onResume() {
        super.onResume();
        resumed = true;
        HomeWatcher.homeShown();
        startVideo();
    }

    @Override protected void onPause() {
        super.onPause();
        resumed = false;
        stopVideo();   // zwolnij dekoder od razu: Plex/SmartTube potrzebują go do filmu
    }

    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        // HOME na ekranie głównym: wróć na początek rzędu ulubionych
        favScroll.smoothScrollTo(0, 0);
        appScroll.smoothScrollTo(0, 0);
        inScroll.smoothScrollTo(0, 0);
        if (favRow.getChildCount() > 0) favRow.getChildAt(0).requestFocus();
    }

    @Override public void onBackPressed() { /* ekran główny: nic */ }

    @Override protected void onDestroy() {
        unregisterReceiver(pkgReceiver);
        if (tvIn != null) tvIn.unregisterCallback(inputs);
        h.removeCallbacksAndMessages(null);
        super.onDestroy();
    }
}
