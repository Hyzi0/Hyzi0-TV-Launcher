package pl.hyzi.launcher;

import android.content.Context;
import android.os.Environment;

import java.io.File;
import java.util.ArrayList;
import java.util.List;

/**
 * Animowane tapety: własne z Filmy(Movies)/Tapety oraz pobrane prosto ze strony Mixkit do katalogu aplikacji.
 * Plików Mixkit nie ma w repozytorium — licencja nie pozwala rozprowadzać ich dalej.
 */
class Tapety {
    static final String[][] MIXKIT = {
            {"1082", "Wybrzeże z góry"}, {"1704", "Jezioro nocą"}, {"18309", "Deszcz na liściach"}, {"18312", "Deszcz na wodzie"},
            {"1954", "Turkusowa zatoka"}, {"2206", "Sosna w kroplach"}, {"2707", "Kominek świąteczny"}, {"2709", "Kominek"},
            {"3311", "Śnieg w lesie"}, {"3350", "Księżyc nad lasem"}, {"4034", "Zorza zielona"}, {"4038", "Zorza niebieska"},
            {"4040", "Góry o zmierzchu"}, {"4078", "Plaża z falami"}, {"4148", "Droga Mleczna"}, {"42342", "Miasto nocą"},
            {"4645", "Palma w słońcu"}, {"4695", "Morze chmur"}, {"50566", "Wodospad"}, {"529", "Leśny strumień"}};
    static final int MB_720 = 105, MB_1080 = 1060;

    static volatile boolean busy;
    static volatile String status = "";

    static File dir(Context c) { return c.getExternalFilesDir("tapety"); }

    static List<File> all(Context c) {
        List<File> out = new ArrayList<>();
        for (File d : new File[]{dir(c), new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_MOVIES), "Tapety")}) {
            File[] fs = d == null ? null : d.listFiles((x, n) -> { String l = n.toLowerCase(); return l.endsWith(".mp4") || l.endsWith(".mkv") || l.endsWith(".webm"); });
            if (fs != null) for (File f : fs) out.add(f);
        }
        return out;
    }

    /** Pobiera brakujące tapety w tle. Zwraca komunikat błędu albo null, gdy ruszyło. */
    static String download(Context ctx, int res) {
        if (busy) return "Tapety już się pobierają";
        Context c = ctx.getApplicationContext();
        File d = dir(c);
        if (d == null) return "Pamięć urządzenia jest niedostępna";
        long need = (res == 720 ? MB_720 : MB_1080) + 300L;
        if (d.getUsableSpace() / 1000000 < need) return "Za mało miejsca (potrzeba ok. " + need + " MB)";
        busy = true;
        status = "Zaczynam…";
        new Thread(() -> {
            int bad = 0;
            for (int i = 0; i < MIXKIT.length; i++) {
                String[] m = MIXKIT[i];
                status = (i + 1) + " z " + MIXKIT.length + ": " + m[1];
                File f = new File(d, m[1] + ".mp4"), mark = new File(d, m[1] + "." + res);
                if (f.exists() && mark.exists()) continue;
                try {
                    Pobieranie.file("https://assets.mixkit.co/videos/" + m[0] + "/" + m[0] + "-" + res + ".mp4", f, null);
                    new File(d, m[1] + ".720").delete();
                    new File(d, m[1] + ".1080").delete();
                    mark.createNewFile();
                } catch (Exception e) { bad++; }
            }
            status = bad == 0 ? "Gotowe" : "Nie pobrano: " + bad + " z " + MIXKIT.length;
            busy = false;
        }, "tapety").start();
        return null;
    }

    static void deleteDownloaded(Context c) {
        File[] fs = dir(c) == null ? null : dir(c).listFiles();
        if (fs != null) for (File f : fs) f.delete();
    }
}
