package pl.hyzi.launcher;

import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.drawable.Drawable;

import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** Zainstalowane aplikacje, które da się uruchomić. */
class Aplikacje {
    static final String GTV = "com.google.android.apps.tv.launcherx", ATV = "com.google.android.tvlauncher";
    static final Set<String> HIDDEN = new HashSet<>(Arrays.asList("pl.hyzi.launcher", "pl.hyzi.instalator", GTV, ATV, "com.google.android.apps.tv.dreamx"));

    static class App { String pkg, label, sub; Intent launch; Drawable banner, icon; }

    static Map<String, App> all(Context c) {
        PackageManager pm = c.getPackageManager();
        Map<String, App> out = new LinkedHashMap<>();
        for (String cat : new String[]{Intent.CATEGORY_LEANBACK_LAUNCHER, Intent.CATEGORY_LAUNCHER}) {
            for (ResolveInfo ri : pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(cat), 0)) {
                String p = ri.activityInfo.packageName;
                if (out.containsKey(p) || HIDDEN.contains(p)) continue;
                App a = new App();
                a.pkg = p;
                a.label = String.valueOf(ri.loadLabel(pm));
                a.launch = new Intent(Intent.ACTION_MAIN).addCategory(cat)
                        .setClassName(p, ri.activityInfo.name)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
                a.banner = ri.activityInfo.loadBanner(pm);
                if (a.banner == null) a.banner = ri.activityInfo.applicationInfo.loadBanner(pm);
                a.icon = ri.loadIcon(pm);
                out.put(p, a);
            }
        }
        return out;
    }

    static Intent launch(Context c, String pkg) {
        Intent i = c.getPackageManager().getLeanbackLaunchIntentForPackage(pkg);
        if (i == null) i = c.getPackageManager().getLaunchIntentForPackage(pkg);
        return i == null ? null : i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
    }

    static String label(Context c, String pkg) {
        try {
            PackageManager pm = c.getPackageManager();
            return String.valueOf(pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0)));
        } catch (Exception e) { return pkg; }
    }

    /** -1 = niezainstalowana. */
    static int version(Context c, String pkg) {
        try { return c.getPackageManager().getPackageInfo(pkg, 0).versionCode; } catch (Exception e) { return -1; }
    }

    /** Google TV wyłączony / zawieszony przez użytkownika (np. przez adb)? */
    static String googleTv(Context c) {
        for (String p : new String[]{GTV, ATV}) {
            try {
                ApplicationInfo i = c.getPackageManager().getApplicationInfo(p, 0);
                if (i.enabled && (i.flags & ApplicationInfo.FLAG_SUSPENDED) == 0) return p;
            } catch (Exception ignored) { }
        }
        return null;
    }
}
