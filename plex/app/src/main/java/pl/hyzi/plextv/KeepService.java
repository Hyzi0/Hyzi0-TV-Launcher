package pl.hyzi.plextv;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

/** Usługa pierwszoplanowa: trzyma proces przy życiu, gdy pobieramy filmy albo gra muzyka. */
public class KeepService extends Service {
    static final String CH = "plextv";

    static Notification note(Service s, String text) {
        NotificationManager nm = s.getSystemService(NotificationManager.class);
        if (nm.getNotificationChannel(CH) == null)
            nm.createNotificationChannel(new NotificationChannel(CH, "Hyzi0 Plex", NotificationManager.IMPORTANCE_LOW));
        return new Notification.Builder(s, CH).setContentTitle("Hyzi0 Plex").setContentText(text)
                .setSmallIcon(android.R.drawable.stat_sys_download).setOngoing(true).build();
    }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(1, note(this, "Pobieranie filmów…"), ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            else startForeground(1, note(this, "Pobieranie filmów…"));
        } catch (Exception e) { stopSelf(); }
        return START_NOT_STICKY;
    }

    @Override public IBinder onBind(Intent i) { return null; }
}
