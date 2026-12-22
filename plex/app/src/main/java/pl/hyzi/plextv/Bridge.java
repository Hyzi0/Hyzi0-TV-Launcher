package pl.hyzi.plextv;

import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.widget.Toast;

import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** Wywoływane z Pythona (server.py): odtwarzacz, muzyka, usługi w tle. */
public class Bridge {
    static final Handler main = new Handler(Looper.getMainLooper());

    static <T> T onMain(Callable<T> c) throws Exception {
        if (Looper.myLooper() == Looper.getMainLooper()) return c.call();
        FutureTask<T> f = new FutureTask<>(c);
        main.post(f);
        return f.get(10, TimeUnit.SECONDS);
    }

    static Context ctx() {
        Context a = MainActivity.current;
        return a != null ? a : PlexApp.inst;
    }

    // ---------- wideo ----------
    public static void play(String desc) {
        main.post(() -> {
            Context c = ctx();
            Intent i = new Intent(c, PlayerActivity.class).putExtra("desc", desc);
            if (!(c instanceof android.app.Activity)) i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (PlayerActivity.current != null) PlayerActivity.current.load(desc);
            else c.startActivity(i);
        });
    }

    public static void stopVideo() {
        main.post(() -> { if (PlayerActivity.current != null) PlayerActivity.current.stopAndFinish(); });
    }

    public static boolean isVideoPlaying() { return PlayerActivity.current != null; }

    public static void quit() {
        main.post(() -> { if (MainActivity.current != null) MainActivity.current.finishAndRemoveTask(); });
    }

    public static void toast(String s) {
        main.post(() -> Toast.makeText(PlexApp.inst, s, Toast.LENGTH_LONG).show());
    }

    // ---------- pobieranie: usługa pierwszoplanowa, żeby Android nie ubił procesu ----------
    static boolean dlOn;

    public static void downloading(boolean on) {
        if (on == dlOn) return;
        dlOn = on;
        main.post(() -> {
            Intent i = new Intent(PlexApp.inst, KeepService.class).putExtra("kind", "dl");
            try {
                if (on) {
                    if (Build.VERSION.SDK_INT >= 26) PlexApp.inst.startForegroundService(i);
                    else PlexApp.inst.startService(i);
                } else PlexApp.inst.stopService(i);
            } catch (Exception e) { dlOn = false; }
        });
    }

    // ---------- muzyka ----------
    public static boolean musicActive() throws Exception { return onMain(Music::active); }
    public static void musicPlay(String json, int start) throws Exception { onMain(() -> { Music.play(json, start); return null; }); }
    public static void musicAdd(String json, boolean next) throws Exception { onMain(() -> { Music.add(json, next); return null; }); }
    public static void musicStop() throws Exception { onMain(() -> { Music.stop(); return null; }); }
    public static void musicCtl(String cmd, String arg) throws Exception { onMain(() -> { Music.ctl(cmd, arg); return null; }); }
    public static String musicState(int queue) throws Exception { return onMain(() -> Music.state(queue)); }
}
