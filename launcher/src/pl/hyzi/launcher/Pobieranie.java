package pl.hyzi.launcher;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.function.IntConsumer;

/** Pobieranie plików i instalowanie APK przez systemowy instalator (Android zawsze pyta użytkownika o zgodę). */
class Pobieranie {
    static final String ACTION = "pl.hyzi.launcher.INSTALL";

    static class Pakiet {
        final String pkg, name, desc, login, github, asset;
        final boolean suggested;
        Pakiet(String pkg, String name, String desc, String login, String github, String asset, boolean suggested) {
            this.pkg = pkg; this.name = name; this.desc = desc; this.login = login; this.github = github; this.asset = asset; this.suggested = suggested;
        }
    }

    /** github = null: plik z wydań Hyzi0 TV. Pozostałe idą prosto z oficjalnych wydań ich autorów. {abi} = procesor. */
    static final Pakiet[] KATALOG = {
            new Pakiet("pl.hyzi.plextv", "Hyzi0 Plex", "Filmy, seriale i muzyka z serwera Plex",
                    "Na telefonie wejdź na plex.tv/link i wpisz kod z telewizora", null, "hyzi0-plex.apk", true),
            new Pakiet("org.smarttube.stable", "SmartTube", "YouTube bez reklam",
                    "Ustawienia → Konta → Zaloguj, potem kod na yt.be/activate", "yuliskov/SmartTube", "SmartTube_stable_[^_]+_{abi}\\.apk", true),
            new Pakiet("nl.giejay.android.tv.immich", "Immich", "Twoje zdjęcia z serwera Immich",
                    "Podaj adres swojego serwera i zaloguj się na swoje konto", "giejay/Immich-Android-TV", "ImmichTV-.*\\.apk", true),
    };

    static HttpURLConnection open(String url) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setRequestProperty("User-Agent", "Hyzi0-TV");
        int r = c.getResponseCode();
        if (r != 200) { c.disconnect(); throw new IOException(r == 404 ? "nie znaleziono pliku (404)" : "serwer odpowiedział " + r); }
        return c;
    }

    static String text(String url) throws IOException {
        try (InputStream in = open(url).getInputStream()) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[16384];
            for (int n; (n = in.read(b)) > 0; ) o.write(b, 0, n);
            return o.toString("UTF-8");
        }
    }

    static void file(String url, File to, IntConsumer progress) throws IOException {
        File tmp = new File(to.getPath() + ".part");
        HttpURLConnection c = open(url);
        long len = c.getContentLengthLong(), got = 0;
        int last = -1;
        try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(tmp)) {
            byte[] b = new byte[65536];
            for (int n; (n = in.read(b)) > 0; ) {
                out.write(b, 0, n);
                got += n;
                int p = len > 0 ? (int) (100 * got / len) : 0;
                if (progress != null && p != last) progress.accept(last = p);
            }
        } catch (IOException e) { tmp.delete(); throw e; }
        if (len > 0 && got != len) { tmp.delete(); throw new IOException("przerwane pobieranie"); }
        if (!tmp.renameTo(to)) { tmp.delete(); throw new IOException("nie można zapisać pliku"); }
    }

    static String url(Pakiet p) throws Exception {
        if (p.github == null) return Zrodlo.BASE + p.asset;
        JSONArray as = new JSONObject(text("https://api.github.com/repos/" + p.github + "/releases/latest")).getJSONArray("assets");
        String[] abis = new String[Build.SUPPORTED_ABIS.length + 1];
        System.arraycopy(Build.SUPPORTED_ABIS, 0, abis, 0, abis.length - 1);
        abis[abis.length - 1] = "universal";
        for (String abi : abis)
            for (int i = 0; i < as.length(); i++)
                if (as.getJSONObject(i).getString("name").matches(p.asset.replace("{abi}", abi)))
                    return as.getJSONObject(i).getString("browser_download_url");
        throw new IOException("brak pliku dla tego urządzenia");
    }

    /** Pobiera i sprawdza, czy to na pewno ta aplikacja. */
    static File apk(Context c, Pakiet p, IntConsumer progress) throws Exception {
        File f = new File(c.getCacheDir(), p.pkg + ".apk");
        file(url(p), f, progress);
        PackageInfo i = c.getPackageManager().getPackageArchiveInfo(f.getPath(), 0);
        if (i == null || !p.pkg.equals(i.packageName)) { f.delete(); throw new IOException("pobrany plik nie jest aplikacją " + p.name); }
        return f;
    }

    /** Wynik przychodzi jako broadcast ACTION. */
    static void install(Context c, String pkg, File f) throws IOException {
        PackageInstaller pi = c.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams sp = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        sp.setAppPackageName(pkg);
        sp.setSize(f.length());
        int id = pi.createSession(sp);
        try (PackageInstaller.Session s = pi.openSession(id)) {
            try (InputStream in = new FileInputStream(f); OutputStream out = s.openWrite("base.apk", 0, f.length())) {
                byte[] b = new byte[65536];
                for (int n; (n = in.read(b)) > 0; ) out.write(b, 0, n);
                s.fsync(out);
            }
            int fl = PendingIntent.FLAG_UPDATE_CURRENT | (Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0);
            s.commit(PendingIntent.getBroadcast(c, id, new Intent(ACTION).setPackage(c.getPackageName()), fl).getIntentSender());
        } catch (IOException | RuntimeException e) {
            try { pi.abandonSession(id); } catch (Exception ignored) { }
            throw e;
        }
        f.delete();
    }
}
