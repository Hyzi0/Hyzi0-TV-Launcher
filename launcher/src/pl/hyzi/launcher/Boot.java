package pl.hyzi.launcher;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.provider.Settings;

/** Po aktualizacji / starcie systemu: przywróć usługę HOME (Android wyłącza ją przy aktualizacji pakietu). */
public class Boot extends BroadcastReceiver {
    static final String SVC = "pl.hyzi.launcher/pl.hyzi.launcher.HomeWatcher";

    static boolean watcherOn(Context c) {
        String cur = Settings.Secure.getString(c.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        return HomeWatcher.inst != null || cur != null && (cur.contains(SVC) || cur.contains("pl.hyzi.launcher/.HomeWatcher"));
    }

    static void ensureWatcher(Context c) {
        if (c.checkSelfPermission("android.permission.WRITE_SECURE_SETTINGS") != PackageManager.PERMISSION_GRANTED) return;
        String cur = Settings.Secure.getString(c.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        if (watcherOn(c)) return;
        String v = (cur == null || cur.isEmpty()) ? SVC : cur + ":" + SVC;
        Settings.Secure.putString(c.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES, v);
        Settings.Secure.putInt(c.getContentResolver(), Settings.Secure.ACCESSIBILITY_ENABLED, 1);
    }

    @Override public void onReceive(Context c, Intent i) {
        ensureWatcher(c);
        if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(i.getAction()))
            c.startActivity(new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }
}
