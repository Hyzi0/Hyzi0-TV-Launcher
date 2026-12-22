package pl.hyzi.plextv;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.SurfaceView;
import android.view.View;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.Format;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.PlaybackException;
import androidx.media3.common.Player;
import androidx.media3.common.TrackSelectionOverride;
import androidx.media3.common.Tracks;
import androidx.media3.common.VideoSize;
import androidx.media3.common.text.CueGroup;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.exoplayer.ExoPlayer;
import androidx.media3.exoplayer.trackselection.DefaultTrackSelector;
import androidx.media3.ui.AspectRatioFrameLayout;
import androidx.media3.ui.CaptionStyleCompat;
import androidx.media3.ui.SubtitleView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * Odtwarzacz filmów (Media3/ExoPlayer, sprzętowe DV/HEVC, FFmpeg dla TrueHD) z OSD w stylu aplikacji.
 * Pilot: OK = pauza, ◀▶ = przewijanie z podglądem (BIF), ▼ = przyciski (napisy, dźwięk, następny),
 * Wstecz = schowaj OSD / zakończ. Postęp idzie do server.py (/api/player/progress).
 */
public class PlayerActivity extends Activity implements Player.Listener {
    static PlayerActivity current;
    static final int ACCENT = 0xffe5a00d;
    static final Locale PL = new Locale("pl", "PL");

    final Handler h = new Handler(Looper.getMainLooper());
    final ExecutorService io = Executors.newSingleThreadExecutor();
    final ExecutorService thumbs = Executors.newSingleThreadExecutor();
    float dens;
    Typeface semi, reg;

    ExoPlayer player;
    DefaultTrackSelector ts;
    AspectRatioFrameLayout frame;
    SubtitleView subsView;
    ProgressBar spinner;
    View osd;
    TextView tTitle, tSub, tClock, tPos, tRemain, tEnds, tBadges, tMsg;
    SeekBarView bar;
    ImageView thumb;
    LinearLayout btnRow;
    TextView skipBtn;
    List<TextView> btns = new ArrayList<>();
    List<Runnable> btnActs = new ArrayList<>();

    JSONObject d;            // opis z server.py (play_desc / offline_desc)
    boolean tracksApplied;
    boolean osdShown, inButtons;
    int btnFocus;
    long pending = -1;       // przewijanie: docelowa pozycja (ms) przed zatwierdzeniem
    int seekRepeat;
    String skipKind;         // "intro" | "next" | null
    long lastReport;
    int thumbWanted = -1, thumbShown = -1;
    boolean thumbBusy;

    int dp(float v) { return Math.round(v * dens); }

    // ---------- cykl życia ----------
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        current = this;
        dens = getResources().getDisplayMetrics().density;
        semi = Typeface.create("sans-serif-medium", Typeface.NORMAL);
        reg = Typeface.create("sans-serif", Typeface.NORMAL);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON | WindowManager.LayoutParams.FLAG_FULLSCREEN);
        buildUi();
        DefaultRenderersFactory rf = new DefaultRenderersFactory(this)
                .setExtensionRendererMode(DefaultRenderersFactory.EXTENSION_RENDERER_MODE_ON)
                .setEnableDecoderFallback(true);
        ts = new DefaultTrackSelector(this);
        player = new ExoPlayer.Builder(this, rf).setTrackSelector(ts)
                .setAudioAttributes(new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(), true)
                .setHandleAudioBecomingNoisy(true)
                .build();
        player.setVideoSurfaceView(findSurface());
        player.addListener(this);
        load(getIntent().getStringExtra("desc"));
        h.post(tick);
    }

    SurfaceView surface;
    SurfaceView findSurface() { return surface; }

    @Override protected void onPause() {
        super.onPause();
        if (player != null && player.isPlaying()) player.pause();
        report("paused");
    }

    @Override protected void onDestroy() {
        if (current == this) current = null;
        h.removeCallbacksAndMessages(null);
        if (player != null) { report("stopped"); player.release(); player = null; }
        io.shutdown();
        thumbs.shutdownNow();
        super.onDestroy();
    }

    void stopAndFinish() {
        report("stopped");
        if (player != null) player.stop();
        finish();
    }

    // ---------- ładowanie pozycji ----------
    void load(String json) {
        try {
            if (d != null && player != null) report("stopped");
            d = new JSONObject(json);
        } catch (Exception e) {
            finish();
            return;
        }
        tracksApplied = false;
        skipKind = null;
        thumbShown = thumbWanted = -1;
        thumb.setVisibility(View.GONE);
        List<MediaItem.SubtitleConfiguration> ext = new ArrayList<>();
        JSONArray subs = d.optJSONArray("subs");
        for (int i = 0; subs != null && i < subs.length(); i++) {
            JSONObject s = subs.optJSONObject(i);
            String u = s.optString("url", null);
            if (u == null || u.equals("null") || u.isEmpty()) continue;
            String codec = s.optString("codec", "srt").toLowerCase(Locale.ROOT);
            String mime = codec.equals("ass") || codec.equals("ssa") ? MimeTypes.TEXT_SSA
                    : codec.equals("vtt") || codec.equals("webvtt") ? MimeTypes.TEXT_VTT : MimeTypes.APPLICATION_SUBRIP;
            if (codec.equals("pgs") || codec.equals("vobsub")) continue;
            ext.add(new MediaItem.SubtitleConfiguration.Builder(Uri.parse(u)).setMimeType(mime)
                    .setId("plex-" + s.optLong("id")).setLabel(s.optString("title")).setLanguage(s.optString("lang", null)).build());
        }
        MediaItem item = new MediaItem.Builder().setUri(d.optString("url")).setSubtitleConfigurations(ext).build();
        player.setMediaItem(item, d.optLong("offset", 0));
        player.prepare();
        player.play();
        tTitle.setText(d.optString("title"));
        String se = d.optString("se", ""), sub = d.optString("sub", "");
        tSub.setText(se.isEmpty() ? sub : sub.isEmpty() ? se : se + " · " + sub);
        JSONArray bd = d.optJSONArray("badges");
        StringBuilder sb = new StringBuilder();
        for (int i = 0; bd != null && i < bd.length(); i++) sb.append(i > 0 ? "   ·   " : "").append(bd.optString(i));
        tBadges.setText(sb);
        List<Long> ch = new ArrayList<>();
        JSONArray cj = d.optJSONArray("chapters");
        for (int i = 0; cj != null && i < cj.length(); i++) ch.add(cj.optLong(i));
        bar.chapters = ch;
        buildButtons();
        showOsd(true);
        lastReport = 0;
    }

    // ---------- ścieżki ----------
    @Override public void onTracksChanged(Tracks tracks) {
        if (tracksApplied || tracks.getGroups().isEmpty()) return;
        tracksApplied = true;
        JSONArray a = d.optJSONArray("audio");
        int ai = selectedIndex(a);
        if (ai >= 0) selectAudio(ai, false);
        JSONArray s = d.optJSONArray("subs");
        int si = selectedIndex(s);
        selectSub(si, false);
    }

    static int selectedIndex(JSONArray a) {
        for (int i = 0; a != null && i < a.length(); i++) if (a.optJSONObject(i).optBoolean("selected")) return i;
        return -1;
    }

    List<Tracks.Group> groups(int type) {
        List<Tracks.Group> out = new ArrayList<>();
        for (Tracks.Group g : player.getCurrentTracks().getGroups()) if (g.getType() == type) out.add(g);
        return out;
    }

    /** n-ta ścieżka audio z Plexa = n-ta ścieżka audio w kontenerze (ta sama kolejność). */
    void selectAudio(int n, boolean persist) {
        List<Tracks.Group> g = groups(C.TRACK_TYPE_AUDIO);
        if (n < 0 || n >= g.size()) return;
        player.setTrackSelectionParameters(player.getTrackSelectionParameters().buildUpon()
                .setOverrideForType(new TrackSelectionOverride(g.get(n).getMediaTrackGroup(), 0)).build());
        JSONArray a = d.optJSONArray("audio");
        for (int i = 0; i < a.length(); i++) try { a.getJSONObject(i).put("selected", i == n); } catch (Exception ignored) { }
        if (persist) persistStreams("audio", a.optJSONObject(n).optLong("id"));
    }

    /** -1 = wyłączone. Zewnętrzne napisy rozpoznajemy po id "plex-<id>", wbudowane po kolejności. */
    void selectSub(int n, boolean persist) {
        JSONArray s = d.optJSONArray("subs");
        Tracks.Group target = null;
        if (n >= 0 && s != null && n < s.length()) {
            JSONObject sj = s.optJSONObject(n);
            List<Tracks.Group> g = groups(C.TRACK_TYPE_TEXT);
            String url = sj.optString("url", "");
            if (!url.isEmpty() && !url.equals("null")) {
                String id = "plex-" + sj.optLong("id");
                for (Tracks.Group x : g) { Format f = x.getTrackFormat(0); if (f.id != null && f.id.contains(id)) target = x; }
            } else {
                int k = 0;
                for (int i = 0; i < n; i++) { String u = s.optJSONObject(i).optString("url", ""); if (u.isEmpty() || u.equals("null")) k++; }
                List<Tracks.Group> emb = new ArrayList<>();
                for (Tracks.Group x : g) { Format f = x.getTrackFormat(0); if (f.id == null || !f.id.contains("plex-")) emb.add(x); }
                if (k < emb.size()) target = emb.get(k);
            }
        }
        if (target == null) {
            player.setTrackSelectionParameters(player.getTrackSelectionParameters().buildUpon()
                    .clearOverridesOfType(C.TRACK_TYPE_TEXT).setTrackTypeDisabled(C.TRACK_TYPE_TEXT, true).build());
        } else {
            player.setTrackSelectionParameters(player.getTrackSelectionParameters().buildUpon()
                    .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, false)
                    .setOverrideForType(new TrackSelectionOverride(target.getMediaTrackGroup(), 0)).build());
        }
        for (int i = 0; s != null && i < s.length(); i++) try { s.getJSONObject(i).put("selected", i == n); } catch (Exception ignored) { }
        if (persist) persistStreams("sub", n >= 0 && target != null ? s.optJSONObject(n).optLong("id") : 0);
    }

    void persistStreams(String kind, long id) {
        Object part = d.opt("part");
        post("/api/streams", "{\"id\":" + JSONObject.quote(d.optString("id")) + ",\"part\":" + JSONObject.quote(String.valueOf(part)) + ",\"" + kind + "\":" + id + "}");
    }

    void pickSubs() {
        JSONArray s = d.optJSONArray("subs");
        List<String> names = new ArrayList<>();
        names.add("Wyłączone");
        int sel = 0;
        for (int i = 0; s != null && i < s.length(); i++) {
            JSONObject o = s.optJSONObject(i);
            String det = o.optString("detail", "");
            names.add(o.optString("title") + (det.isEmpty() || det.equals("null") ? "" : "  ·  " + det));
            if (o.optBoolean("selected")) sel = i + 1;
        }
        dialog("Napisy", names, sel, w -> { selectSub(w - 1, true); msg(w == 0 ? "Napisy wyłączone" : "Napisy: " + names.get(w)); });
    }

    void pickAudio() {
        JSONArray a = d.optJSONArray("audio");
        if (a == null || a.length() == 0) return;
        List<String> names = new ArrayList<>();
        int sel = 0;
        for (int i = 0; i < a.length(); i++) {
            JSONObject o = a.optJSONObject(i);
            String det = o.optString("detail", "");
            names.add(o.optString("title") + (det.isEmpty() || det.equals("null") ? "" : "  ·  " + det));
            if (o.optBoolean("selected")) sel = i;
        }
        dialog("Dźwięk", names, sel, w -> { selectAudio(w, true); msg("Dźwięk: " + names.get(w)); });
    }

    interface IntAct { void run(int i); }

    void dialog(String title, List<String> items, int sel, IntAct act) {
        AlertDialog dlg = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
                .setTitle(title)
                .setSingleChoiceItems(items.toArray(new String[0]), sel, (di, w) -> { di.dismiss(); act.run(w); })
                .create();
        dlg.show();
    }

    // ---------- kolejka (następny / poprzedni odcinek) ----------
    boolean hasQueue() { return !d.optBoolean("offline") && !d.isNull("pq") && "episode".equals(d.optString("type")); }

    void neighbour(int step) {
        if (!hasQueue()) return;
        msg(step > 0 ? "Następny odcinek…" : "Poprzedni odcinek…");
        String path = "/api/player/next?pq=" + d.opt("pq") + "&id=" + d.optString("id") + "&step=" + step;
        io.execute(() -> {
            String r = get(path);
            h.post(() -> {
                try {
                    if (r != null && new JSONObject(r).has("url")) load(r);
                    else if (step > 0) stopAndFinish();
                } catch (Exception e) { if (step > 0) stopAndFinish(); }
            });
        });
    }

    // ---------- zdarzenia odtwarzacza ----------
    @Override public void onPlaybackStateChanged(int st) {
        spinner.setVisibility(st == Player.STATE_BUFFERING ? View.VISIBLE : View.GONE);
        if (st == Player.STATE_ENDED) {
            report("stopped");
            if (Wylacznik.atEnd) { Wylacznik.fire(); return; }
            if (hasQueue()) neighbour(1);
            else finish();
        }
    }

    @Override public void onIsPlayingChanged(boolean playing) {
        report(playing ? "playing" : "paused");
        if (!playing) showOsd(false);
        else scheduleHide();
    }

    @Override public void onVideoSizeChanged(VideoSize v) {
        if (v.width > 0 && v.height > 0) frame.setAspectRatio(v.width * v.pixelWidthHeightRatio / v.height);
    }

    @Override public void onCues(CueGroup cues) { subsView.setCues(cues.cues); }

    @Override public void onPlayerError(PlaybackException e) {
        msg("Błąd odtwarzania: " + e.getErrorCodeName());
        h.postDelayed(this::finish, 5000);
    }

    // ---------- raport postępu ----------
    void report(String state) {
        if (d == null || player == null) return;
        long t = player.getCurrentPosition(), dur = player.getDuration();
        if (dur == C.TIME_UNSET || dur <= 0) dur = d.optLong("duration");
        if (t <= 0 && !"stopped".equals(state)) return;
        try {
            JSONObject o = new JSONObject().put("id", d.optString("id")).put("t", t).put("dur", dur).put("state", state)
                    .put("offline", d.optBoolean("offline")).put("pq", d.opt("pq"));
            if ("periodic".equals(state)) o.put("state", "playing").put("periodic", true);
            post("/api/player/progress", o.toString());
        } catch (Exception ignored) { }
        lastReport = System.currentTimeMillis();
    }

    final Runnable tick = new Runnable() {
        @Override public void run() {
            if (player == null) return;
            long pos = player.getCurrentPosition(), dur = dur();
            if (player.isPlaying() && System.currentTimeMillis() - lastReport > 10000)
                report(d.optBoolean("offline") ? "periodic" : "playing");
            updateMarkers(pos);
            if (osdShown) updateOsd();
            h.postDelayed(this, 500);
        }
    };

    long dur() {
        long v = player.getDuration();
        return v == C.TIME_UNSET || v <= 0 ? d.optLong("duration") : v;
    }

    void updateMarkers(long pos) {
        String kind = null;
        JSONArray m = d.optJSONArray("markers");
        for (int i = 0; m != null && i < m.length(); i++) {
            JSONObject x = m.optJSONObject(i);
            long s = x.optLong("start"), e = x.optLong("end");
            if (pos >= s && pos < e - 1000) {
                if ("intro".equals(x.optString("type"))) kind = "intro";
                else if ("credits".equals(x.optString("type")) && hasQueue()) kind = "next";
            }
        }
        if (kind == null && hasQueue() && dur() > 0 && dur() - pos < 30000 && dur() - pos > 0 && m != null && m.length() == 0) kind = "next";
        if (!TextUtils.equals(kind, skipKind)) {
            skipKind = kind;
            if (kind == null) skipBtn.setVisibility(View.GONE);
            else {
                skipBtn.setText(kind.equals("intro") ? "Pomiń czołówkę" : "Następny odcinek  ▶");
                skipBtn.setVisibility(View.VISIBLE);
            }
        }
    }

    void doSkip() {
        if ("intro".equals(skipKind)) {
            JSONArray m = d.optJSONArray("markers");
            long pos = player.getCurrentPosition();
            for (int i = 0; m != null && i < m.length(); i++) {
                JSONObject x = m.optJSONObject(i);
                if ("intro".equals(x.optString("type")) && pos >= x.optLong("start") && pos < x.optLong("end")) player.seekTo(x.optLong("end"));
            }
        } else if ("next".equals(skipKind)) neighbour(1);
        skipKind = null;
        skipBtn.setVisibility(View.GONE);
    }

    // ---------- klawisze ----------
    @Override public boolean dispatchKeyEvent(KeyEvent e) {
        int k = e.getKeyCode();
        if (k == KeyEvent.KEYCODE_VOLUME_UP || k == KeyEvent.KEYCODE_VOLUME_DOWN || k == KeyEvent.KEYCODE_VOLUME_MUTE) return super.dispatchKeyEvent(e);
        if (e.getAction() == KeyEvent.ACTION_UP) {
            if (k == KeyEvent.KEYCODE_DPAD_LEFT || k == KeyEvent.KEYCODE_DPAD_RIGHT) seekRepeat = 0;
            return true;
        }
        if (e.getAction() != KeyEvent.ACTION_DOWN) return true;
        switch (k) {
            case KeyEvent.KEYCODE_DPAD_CENTER: case KeyEvent.KEYCODE_ENTER: case KeyEvent.KEYCODE_NUMPAD_ENTER:
                if (e.getRepeatCount() > 0) return true;
                if (pending >= 0) { commitSeek(); return true; }
                if (osdShown && inButtons) { btnActs.get(btnFocus).run(); scheduleHide(); return true; }
                if (!osdShown && skipKind != null) { doSkip(); return true; }
                togglePause();
                return true;
            case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE: case KeyEvent.KEYCODE_MEDIA_PLAY: case KeyEvent.KEYCODE_MEDIA_PAUSE: case KeyEvent.KEYCODE_SPACE:
                togglePause();
                return true;
            case KeyEvent.KEYCODE_DPAD_LEFT: case KeyEvent.KEYCODE_DPAD_RIGHT: case KeyEvent.KEYCODE_MEDIA_REWIND: case KeyEvent.KEYCODE_MEDIA_FAST_FORWARD: {
                boolean fwd = k == KeyEvent.KEYCODE_DPAD_RIGHT || k == KeyEvent.KEYCODE_MEDIA_FAST_FORWARD;
                if (osdShown && inButtons) { moveBtn(fwd ? 1 : -1); scheduleHide(); return true; }
                scrub(fwd);
                return true;
            }
            case KeyEvent.KEYCODE_DPAD_DOWN:
                if (!osdShown) { showOsd(true); return true; }
                if (!inButtons) { inButtons = true; paintBtns(); }
                scheduleHide();
                return true;
            case KeyEvent.KEYCODE_DPAD_UP:
                if (osdShown && inButtons) { inButtons = false; paintBtns(); }
                else if (!osdShown && skipKind != null) { doSkip(); return true; }
                showOsd(true);
                return true;
            case KeyEvent.KEYCODE_MENU: case KeyEvent.KEYCODE_INFO: case KeyEvent.KEYCODE_CAPTIONS:
                pickSubs();
                return true;
            case KeyEvent.KEYCODE_MEDIA_NEXT: case KeyEvent.KEYCODE_CHANNEL_UP: neighbour(1); return true;
            case KeyEvent.KEYCODE_MEDIA_PREVIOUS: case KeyEvent.KEYCODE_CHANNEL_DOWN: neighbour(-1); return true;
            case KeyEvent.KEYCODE_BACK: case KeyEvent.KEYCODE_ESCAPE: case KeyEvent.KEYCODE_MEDIA_STOP:
                if (pending >= 0) { pending = -1; h.removeCallbacks(commit); thumb.setVisibility(View.GONE); updateOsd(); return true; }
                if (osdShown && k != KeyEvent.KEYCODE_MEDIA_STOP) { hideOsd(); return true; }
                stopAndFinish();
                return true;
        }
        return true;
    }

    void togglePause() {
        if (player.getPlaybackState() == Player.STATE_ENDED) { player.seekTo(0); player.play(); return; }
        if (player.isPlaying()) { player.pause(); showOsd(false); }
        else { player.play(); showOsd(true); }
    }

    final Runnable commit = this::commitSeek;

    void scrub(boolean fwd) {
        seekRepeat++;
        long step = seekRepeat > 20 ? 120000 : seekRepeat > 8 ? 60000 : seekRepeat > 3 ? 30000 : 10000;
        long base = pending >= 0 ? pending : player.getCurrentPosition();
        pending = Math.max(0, Math.min(dur() - 2000, base + (fwd ? step : -step)));
        showOsd(false);
        updateOsd();
        requestThumb(pending);
        h.removeCallbacks(commit);
        h.postDelayed(commit, 1100);
    }

    void commitSeek() {
        h.removeCallbacks(commit);
        if (pending < 0) return;
        player.seekTo(pending);
        pending = -1;
        thumb.setVisibility(View.GONE);
        updateOsd();
        scheduleHide();
    }

    // ---------- miniatury przewijania ----------
    void requestThumb(long t) {
        String bif = d.optString("bif", "");
        if (bif.isEmpty() || bif.equals("null")) return;
        int idx = (int) (t / 2000);
        thumbWanted = idx;
        if (thumbBusy) return;
        thumbBusy = true;
        final long tt = t;
        thumbs.execute(() -> {
            Bitmap bm = null;
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(PlexApp.BASE + bif + "&t=" + tt).openConnection();
                c.setReadTimeout(20000);
                try (InputStream in = c.getInputStream()) { bm = BitmapFactory.decodeStream(in); }
            } catch (Exception ignored) { }
            final Bitmap fb = bm;
            h.post(() -> {
                thumbBusy = false;
                if (fb != null && pending >= 0) { thumb.setImageBitmap(fb); thumb.setVisibility(View.VISIBLE); placeThumb(); thumbShown = idx; }
                if (pending >= 0 && thumbWanted != idx) requestThumb(pending);
            });
        });
    }

    void placeThumb() {
        float frac = dur() > 0 ? (float) pending / dur() : 0;
        float x = bar.getLeft() + bar.padX + frac * (bar.getWidth() - 2 * bar.padX) - thumb.getWidth() / 2f;
        x = Math.max(dp(24), Math.min(((View) thumb.getParent()).getWidth() - thumb.getWidth() - dp(24), x));
        thumb.setTranslationX(x);
    }

    // ---------- OSD ----------
    final Runnable hide = this::hideOsd;

    void showOsd(boolean autoHide) {
        if (!osdShown) {
            osdShown = true;
            osd.animate().alpha(1f).setDuration(180).start();
            inButtons = false;
            paintBtns();
        }
        updateOsd();
        h.removeCallbacks(hide);
        if (autoHide && player != null && player.isPlaying()) h.postDelayed(hide, 5000);
    }

    void scheduleHide() {
        h.removeCallbacks(hide);
        if (player != null && player.isPlaying() && pending < 0) h.postDelayed(hide, 5000);
    }

    void hideOsd() {
        if (pending >= 0 || (player != null && !player.isPlaying())) return;
        osdShown = false;
        inButtons = false;
        osd.animate().alpha(0f).setDuration(250).start();
    }

    void updateOsd() {
        if (player == null) return;
        refreshSleepBtn();
        long dur = dur(), pos = pending >= 0 ? pending : player.getCurrentPosition();
        bar.dur = dur;
        bar.pos = pos;
        bar.buffered = player.getBufferedPosition();
        bar.scrubbing = pending >= 0;
        bar.invalidate();
        tPos.setText(fmt(pos));
        tRemain.setText("-" + fmt(Math.max(0, dur - pos)));
        tEnds.setText("Koniec o " + new SimpleDateFormat("HH:mm", PL).format(new Date(System.currentTimeMillis() + Math.max(0, dur - pos))));
        tClock.setText(new SimpleDateFormat("HH:mm", PL).format(new Date()));
        if (pending >= 0 && thumb.getVisibility() == View.VISIBLE) placeThumb();
    }

    static String fmt(long ms) {
        long s = ms / 1000;
        return s >= 3600 ? String.format(Locale.ROOT, "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60) : String.format(Locale.ROOT, "%d:%02d", s / 60, s % 60);
    }

    void buildButtons() {
        btnRow.removeAllViews();
        btns.clear();
        btnActs.clear();
        addBtn("Napisy", this::pickSubs);
        addBtn("Dźwięk", this::pickAudio);
        addBtn("Od początku", () -> { player.seekTo(0); player.play(); });
        addBtn(sleepLabel(), this::pickSleep);
        if (hasQueue()) {
            addBtn("Poprzedni", () -> neighbour(-1));
            addBtn("Następny", () -> neighbour(1));
        }
        btnFocus = 0;
        paintBtns();
    }

    // ---------- wyłącznik czasowy ----------
    TextView sleepBtn;

    String sleepLabel() {
        String o = Wylacznik.opis();
        return o.isEmpty() ? "Wyłącznik" : "Wyłącznik: " + o;
    }

    void pickSleep() {
        java.util.List<String> names = new ArrayList<>(Arrays.asList(Wylacznik.NAZWY));
        names.set(names.size() - 1, "episode".equals(d.optString("type")) ? "Po tym odcinku" : "Po tym filmie");
        int sel = Wylacznik.atEnd ? names.size() - 1 : 0;
        dialog("Wyłącznik czasowy", names, Wylacznik.on() ? sel : 0, w -> {
            Wylacznik.set(w);
            msg(w == 0 ? "Wyłącznik wyłączony" : "Wyłącznik: " + names.get(w).toLowerCase(Locale.ROOT));
            refreshSleepBtn();
        });
    }

    void refreshSleepBtn() { if (sleepBtn != null) sleepBtn.setText(sleepLabel()); }

    /** Wyłącznik zadziałał: zapisz pozycję i zamknij odtwarzacz (wygaszacz i uśpienie zrobią resztę). */
    void sleepNow() {
        if (player != null) player.pause();
        stopAndFinish();
    }

    void addBtn(String label, Runnable act) {
        TextView t = text(16, semi, Color.WHITE);
        t.setText(label);
        t.setPadding(dp(18), dp(8), dp(18), dp(8));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
        lp.setMargins(0, 0, dp(10), 0);
        btnRow.addView(t, lp);
        btns.add(t);
        btnActs.add(act);
        if (label.startsWith("Wyłącznik")) sleepBtn = t;
    }

    void moveBtn(int dir) { btnFocus = Math.max(0, Math.min(btns.size() - 1, btnFocus + dir)); paintBtns(); }

    void paintBtns() {
        for (int i = 0; i < btns.size(); i++) {
            boolean f = inButtons && i == btnFocus;
            GradientDrawable g = new GradientDrawable();
            g.setCornerRadius(dp(20));
            g.setColor(f ? Color.WHITE : 0x33ffffff);
            btns.get(i).setBackground(g);
            btns.get(i).setTextColor(f ? Color.BLACK : Color.WHITE);
        }
    }

    final Runnable msgHide = () -> tMsg.animate().alpha(0f).setDuration(300).start();

    void msg(String s) {
        tMsg.setText(s);
        tMsg.animate().alpha(1f).setDuration(150).start();
        h.removeCallbacks(msgHide);
        h.postDelayed(msgHide, 2500);
    }

    // ---------- UI ----------
    TextView text(float sp, Typeface tf, int color) {
        TextView t = new TextView(this);
        t.setTextSize(sp);
        t.setTypeface(tf);
        t.setTextColor(color);
        t.setIncludeFontPadding(false);
        return t;
    }

    void buildUi() {
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        frame = new AspectRatioFrameLayout(this);
        surface = new SurfaceView(this);
        frame.addView(surface, new FrameLayout.LayoutParams(-1, -1));
        root.addView(frame, new FrameLayout.LayoutParams(-1, -1, Gravity.CENTER));

        subsView = new SubtitleView(this);
        subsView.setStyle(new CaptionStyleCompat(Color.WHITE, Color.TRANSPARENT, Color.TRANSPARENT,
                CaptionStyleCompat.EDGE_TYPE_OUTLINE, Color.BLACK, Typeface.create("sans-serif-medium", Typeface.NORMAL)));
        subsView.setFractionalTextSize(SubtitleView.DEFAULT_TEXT_SIZE_FRACTION * 1.12f);
        subsView.setApplyEmbeddedFontSizes(false);
        subsView.setBottomPaddingFraction(0.07f);
        root.addView(subsView, new FrameLayout.LayoutParams(-1, -1));

        spinner = new ProgressBar(this);
        spinner.setIndeterminate(true);
        root.addView(spinner, new FrameLayout.LayoutParams(dp(56), dp(56), Gravity.CENTER));

        // ---- OSD ----
        FrameLayout o = new FrameLayout(this);
        osd = o;
        View top = new View(this);
        top.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{0xcc000000, 0x00000000}));
        o.addView(top, new FrameLayout.LayoutParams(-1, dp(150), Gravity.TOP));
        View bot = new View(this);
        bot.setBackground(new GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP, new int[]{0xee000000, 0xaa000000, 0x00000000}));
        o.addView(bot, new FrameLayout.LayoutParams(-1, dp(230), Gravity.BOTTOM));

        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.VERTICAL);
        tTitle = text(26, semi, Color.WHITE);
        tSub = text(15, reg, 0xddffffff);
        tSub.setPadding(0, dp(6), 0, 0);
        head.addView(tTitle);
        head.addView(tSub);
        FrameLayout.LayoutParams hl = new FrameLayout.LayoutParams(-1, -2, Gravity.TOP);
        hl.setMargins(dp(48), dp(30), dp(160), 0);
        o.addView(head, hl);
        tClock = text(24, semi, Color.WHITE);
        FrameLayout.LayoutParams cl = new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.END);
        cl.setMargins(0, dp(30), dp(48), 0);
        o.addView(tClock, cl);

        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        tBadges = text(12, semi, 0xbbffffff);
        tBadges.setPadding(dp(4), 0, 0, dp(6));
        panel.addView(tBadges);
        bar = new SeekBarView(this);
        panel.addView(bar, new LinearLayout.LayoutParams(-1, dp(30)));
        LinearLayout times = new LinearLayout(this);
        tPos = text(14, semi, Color.WHITE);
        tEnds = text(13, reg, 0xaaffffff);
        tEnds.setGravity(Gravity.CENTER);
        tRemain = text(14, semi, Color.WHITE);
        times.addView(tPos, new LinearLayout.LayoutParams(0, -2, 1));
        times.addView(tEnds, new LinearLayout.LayoutParams(0, -2, 2));
        tRemain.setGravity(Gravity.END);
        times.addView(tRemain, new LinearLayout.LayoutParams(0, -2, 1));
        times.setPadding(dp(4), dp(2), dp(4), dp(14));
        panel.addView(times);
        btnRow = new LinearLayout(this);
        panel.addView(btnRow);
        FrameLayout.LayoutParams pl = new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM);
        pl.setMargins(dp(44), 0, dp(44), dp(26));
        o.addView(panel, pl);

        thumb = new ImageView(this);
        thumb.setScaleType(ImageView.ScaleType.FIT_CENTER);
        thumb.setBackgroundColor(Color.BLACK);
        thumb.setVisibility(View.GONE);
        thumb.setClipToOutline(true);
        GradientDrawable tb = new GradientDrawable();
        tb.setCornerRadius(dp(8));
        tb.setStroke(dp(2), Color.WHITE);
        tb.setColor(Color.BLACK);
        thumb.setBackground(tb);
        thumb.setPadding(dp(2), dp(2), dp(2), dp(2));
        FrameLayout.LayoutParams tl = new FrameLayout.LayoutParams(dp(220), dp(124), Gravity.BOTTOM | Gravity.START);
        tl.setMargins(0, 0, 0, dp(150));
        o.addView(thumb, tl);
        o.setAlpha(0f);
        root.addView(o, new FrameLayout.LayoutParams(-1, -1));

        skipBtn = text(17, semi, Color.BLACK);
        GradientDrawable sb = new GradientDrawable();
        sb.setCornerRadius(dp(24));
        sb.setColor(Color.WHITE);
        skipBtn.setBackground(sb);
        skipBtn.setPadding(dp(22), dp(11), dp(22), dp(11));
        skipBtn.setVisibility(View.GONE);
        skipBtn.setElevation(dp(6));
        FrameLayout.LayoutParams sl = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.END);
        sl.setMargins(0, 0, dp(48), dp(170));
        root.addView(skipBtn, sl);

        tMsg = text(17, semi, Color.WHITE);
        GradientDrawable mb = new GradientDrawable();
        mb.setCornerRadius(dp(10));
        mb.setColor(0xcc111111);
        tMsg.setBackground(mb);
        tMsg.setPadding(dp(18), dp(10), dp(18), dp(10));
        tMsg.setAlpha(0f);
        FrameLayout.LayoutParams ml = new FrameLayout.LayoutParams(-2, -2, Gravity.TOP | Gravity.CENTER_HORIZONTAL);
        ml.setMargins(0, dp(110), 0, 0);
        root.addView(tMsg, ml);

        setContentView(root);
        root.setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
    }

    /** Pasek postępu: bufor, rozdziały, pozycja / punkt przewijania. */
    static class SeekBarView extends View {
        long dur, pos, buffered;
        boolean scrubbing;
        List<Long> chapters = new ArrayList<>();
        final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        final float padX, hgt;

        SeekBarView(Context c) {
            super(c);
            float dn = c.getResources().getDisplayMetrics().density;
            padX = 8 * dn;
            hgt = 5 * dn;
        }

        @Override protected void onDraw(Canvas c) {
            float w = getWidth() - 2 * padX, cy = getHeight() / 2f, x0 = padX;
            float hh = scrubbing ? hgt * 1.4f : hgt;
            p.setColor(0x44ffffff);
            c.drawRoundRect(new RectF(x0, cy - hh / 2, x0 + w, cy + hh / 2), hh, hh, p);
            if (dur <= 0) return;
            p.setColor(0x66ffffff);
            c.drawRoundRect(new RectF(x0, cy - hh / 2, x0 + w * Math.min(1f, (float) buffered / dur), cy + hh / 2), hh, hh, p);
            p.setColor(ACCENT);
            float px = x0 + w * Math.min(1f, (float) pos / dur);
            c.drawRoundRect(new RectF(x0, cy - hh / 2, px, cy + hh / 2), hh, hh, p);
            p.setColor(0xaa000000);
            for (long ch : chapters) if (ch > 0) { float cx = x0 + w * ch / dur; c.drawRect(cx - 1.5f, cy - hh / 2, cx + 1.5f, cy + hh / 2, p); }
            p.setColor(Color.WHITE);
            c.drawCircle(px, cy, scrubbing ? hgt * 1.9f : hgt * 1.4f, p);
        }
    }

    // ---------- HTTP do server.py ----------
    void post(String path, String body) {
        io.execute(() -> {
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(PlexApp.BASE + path).openConnection();
                c.setRequestMethod("POST");
                c.setDoOutput(true);
                c.setConnectTimeout(3000);
                c.setReadTimeout(15000);
                c.setRequestProperty("Content-Type", "application/json");
                try (OutputStream os = c.getOutputStream()) { os.write(body.getBytes("UTF-8")); }
                c.getResponseCode();
                c.disconnect();
            } catch (Exception ignored) { }
        });
    }

    static String get(String path) {
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(PlexApp.BASE + path).openConnection();
            c.setReadTimeout(20000);
            if (c.getResponseCode() != 200) return null;
            try (InputStream in = c.getInputStream()) {
                java.io.ByteArrayOutputStream b = new java.io.ByteArrayOutputStream();
                byte[] buf = new byte[16384];
                int r;
                while ((r = in.read(buf)) > 0) b.write(buf, 0, r);
                return b.toString("UTF-8");
            }
        } catch (Exception e) {
            return null;
        }
    }
}
