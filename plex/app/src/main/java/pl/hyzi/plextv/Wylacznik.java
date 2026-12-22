package pl.hyzi.plextv;

import android.os.Handler;
import android.os.Looper;

import androidx.media3.common.Player;

import java.util.Locale;

/**
 * Wyłącznik czasowy wspólny dla filmów i muzyki.
 * Tryb "minuty": po czasie ścisza przez ostatnie 20 s i zatrzymuje (film: zapisuje pozycję i zamyka odtwarzacz).
 * Tryb "koniec": film — nie przechodzi do następnego odcinka; muzyka — pauza po bieżącym utworze.
 */
public class Wylacznik {
    static final Handler h = new Handler(Looper.getMainLooper());
    static final long FADE = 20_000;
    static long deadline;      // ms (elapsedRealtime-like via uptime), 0 = wyłączony
    static boolean atEnd;      // "po tym odcinku / utworze"

    static final String[] NAZWY = {"Wyłączony", "15 min", "30 min", "45 min", "1 godz.", "1,5 godz.", "Po tym odcinku / utworze"};
    static final int[] MINUTY = {0, 15, 30, 45, 60, 90, -1};

    static long now() { return android.os.SystemClock.elapsedRealtime(); }

    static boolean on() { return deadline > 0 || atEnd; }

    /** Indeks opcji z NAZWY. */
    static void set(int opt) {
        h.removeCallbacks(tick);
        restoreVolume();
        deadline = 0;
        atEnd = false;
        int m = MINUTY[Math.max(0, Math.min(MINUTY.length - 1, opt))];
        if (m > 0) { deadline = now() + m * 60_000L; h.post(tick); }
        else if (m < 0) atEnd = true;
        if (Music.p != null) Music.p.setPauseAtEndOfMediaItems(atEnd);
    }

    static void clear() { set(0); }

    /** Krótki opis do przycisku, np. "29 min" / "po odcinku" / "". */
    static String opis() {
        if (atEnd) return "po tym";
        if (deadline <= 0) return "";
        long left = Math.max(0, deadline - now());
        if (left < 60_000) return (left / 1000) + " s";
        return String.format(Locale.ROOT, "%d min", (left + 59_999) / 60_000);
    }

    static long pozostalo() { return deadline > 0 ? Math.max(0, deadline - now()) : (atEnd ? -1 : 0); }

    static final Runnable tick = new Runnable() {
        @Override public void run() {
            if (deadline <= 0) return;
            long left = deadline - now();
            if (left <= 0) { fire(); return; }
            if (left < FADE) setVolume(left / (float) FADE);
            h.postDelayed(this, left < FADE ? 250 : 1000);
        }
    };

    static void setVolume(float v) {
        PlayerActivity a = PlayerActivity.current;
        if (a != null && a.player != null) a.player.setVolume(v);
        if (Music.p != null) Music.p.setVolume(v);
    }

    static void restoreVolume() { setVolume(1f); }

    /** Czas minął (albo skończył się odcinek w trybie "po tym"): zatrzymaj wszystko. */
    static void fire() {
        deadline = 0;
        atEnd = false;
        PlayerActivity a = PlayerActivity.current;
        if (a != null) a.sleepNow();
        if (Music.p != null) {
            Music.p.setPauseAtEndOfMediaItems(false);
            Music.p.pause();
            MusicService.update();
        }
        h.postDelayed(Wylacznik::restoreVolume, 500);
    }

    /** Muzyka: wywoływane, gdy ExoPlayer sam zatrzymał się na końcu utworu (pauseAtEndOfMediaItems). */
    static void musicPausedAtEnd(androidx.media3.exoplayer.ExoPlayer p, int reason) {
        if (atEnd && reason == Player.PLAY_WHEN_READY_CHANGE_REASON_END_OF_MEDIA_ITEM) {
            atEnd = false;
            p.setPauseAtEndOfMediaItems(false);
        }
    }
}
