package pl.hyzi.plextv;

import android.app.Notification;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

import androidx.media3.common.MediaItem;

/** Muzyka gra dalej, gdy wyjdziesz z aplikacji (usługa pierwszoplanowa). */
public class MusicService extends Service {
    static MusicService inst;

    static void update() {
        if (inst == null || Music.p == null) return;
        MediaItem m = Music.p.getCurrentMediaItem();
        String t = m == null ? "Muzyka" : m.mediaMetadata.title + " · " + m.mediaMetadata.artist;
        inst.getSystemService(NotificationManager.class).notify(2, note(t));
    }

    static Notification note(String text) {
        Notification n = KeepService.note(inst, text);
        n.icon = android.R.drawable.ic_media_play;
        return n;
    }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        inst = this;
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(2, note("Muzyka"), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
            else startForeground(2, note("Muzyka"));
        } catch (Exception e) { stopSelf(); }
        return START_NOT_STICKY;
    }

    @Override public void onDestroy() { inst = null; super.onDestroy(); }

    @Override public IBinder onBind(Intent i) { return null; }
}
