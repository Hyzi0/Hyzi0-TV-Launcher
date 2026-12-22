package pl.hyzi.launcher;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** Menu ustawień Hyzi0 TV + skrót do ustawień telewizora. */
public class Ustawienia extends Activity {
    /** Gdy Google TV jest wyłączony, główny ekran ustawień nie działa (wymaga go) — otwieramy sekcje bezpośrednio. */
    static final String[][] SEKCJE = {
            {"Sieć i internet", ".connectivity.NetworkActivity"},
            {"Obraz i dźwięk", ".device.displaysound.DisplaySoundActivity"},
            {"Aplikacje", ".device.apps.AppsActivity"},
            {"Piloty i akcesoria (Bluetooth)", ".sei.accessories.AccessoriesActivity"},
            {"Piloty i akcesoria", ".accessories.AddAccessoryActivity"},
            {"Data i godzina", ".system.DateTimeActivity"},
            {"Język", ".system.LanguageActivity"},
            {"Klawiatura", ".inputmethod.KeyboardActivity"},
            {"Ułatwienia dostępu", ".oemlink.AccessibilitySettingsActivity"},
            {"Zabezpieczenia", ".system.SecurityActivity"},
            {"Informacje o urządzeniu", ".about.AboutActivity"},
            {"Opcje programisty", ".system.development.DevelopmentActivity"},
    };
    static final String SECURE = "android.permission.WRITE_SECURE_SETTINGS";

    /** Lista pozycji; anulowanie (Wstecz) wraca poziom wyżej. */
    class Lista {
        final List<String> n = new ArrayList<>();
        final List<Runnable> r = new ArrayList<>();
        Lista add(String s, Runnable a) { n.add(s); r.add(a); return this; }
        void show(String title, Runnable back) {
            if (isFinishing()) return;
            new AlertDialog.Builder(Ustawienia.this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(title)
                    .setItems(n.toArray(new String[0]), (d, i) -> r.get(i).run())
                    .setOnCancelListener(d -> back.run()).show();
        }
    }

    @Override protected void onCreate(Bundle b) { super.onCreate(b); main(); }

    @Override protected void onStop() {
        super.onStop();
        HomeWatcher.capture = null;
        if (!isFinishing()) finish();
    }

    void info(String title, String text, Runnable back) {
        if (isFinishing()) return;
        new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(title).setMessage(text)
                .setPositiveButton("OK", (d, i) -> back.run()).setOnCancelListener(d -> back.run()).show();
    }

    void open(Intent i) {
        try { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (Exception e) { Akcje.toast(this, "Telewizor nie ma takiego ekranu"); }
        finish();
    }

    void main() {
        String gtv = Aplikacje.googleTv(this);
        Lista l = new Lista().add("Ustawienia telewizora", () -> { if (gtv != null) open(new Intent(Settings.ACTION_SETTINGS)); else sections(); })
                .add("Przyciski pilota", this::keys)
                .add("Tapety", this::walls)
                .add("Przycisk HOME: " + (Boot.watcherOn(this) ? "działa" : "wyłączony — włącz"), () -> open(new Intent(this, Instalator.class).putExtra("step", Instalator.HOME)));
        if (!Konfig.map(this, "inputHidden").isEmpty())
            l.add("Pokaż ukryte wejścia", () -> { Konfig.prefs(this).edit().remove("inputHidden").apply(); finish(); });
        if (checkSelfPermission(SECURE) == PackageManager.PERMISSION_GRANTED)
            l.add("Ustaw wygaszacz Hyzi0 TV", () -> {
                Settings.Secure.putString(getContentResolver(), "screensaver_components", "pl.hyzi.launcher/pl.hyzi.launcher.Wygaszacz");
                Settings.Secure.putInt(getContentResolver(), "screensaver_enabled", 1);
                Akcje.toast(this, "Wygaszacz ustawiony");
                main();
            });
        l.add("Instalator aplikacji i logowanie", () -> open(new Intent(this, Instalator.class)));
        l.add("Sprawdź aktualizacje", this::updates);
        if (gtv != null) l.add("Otwórz zwykły Google TV", () -> {
            HomeWatcher.allow(gtv);
            open(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).setPackage(gtv));
        });
        l.show("Ustawienia", this::finish);
    }

    void sections() {
        Lista l = new Lista();
        for (String[] s : SEKCJE) {
            Intent i = new Intent().setComponent(new ComponentName("com.android.tv.settings", "com.android.tv.settings" + s[1]));
            if (i.resolveActivityInfo(getPackageManager(), 0) != null) l.add(s[0], () -> open(i));
        }
        l.show("Ustawienia telewizora", this::main);
    }

    // ---------- przyciski ----------
    void keys() {
        if (HomeWatcher.inst == null) {
            info("Przyciski pilota", "Najpierw włącz „Hyzi0 TV (przycisk HOME)” w ułatwieniach dostępu. Bez tego Android nie przekazuje nam przycisków.",
                    () -> open(new Intent(this, Instalator.class).putExtra("step", Instalator.HOME)));
            return;
        }
        Map<String, String> names = Konfig.map(this, "keyNames");
        Lista l = new Lista().add("＋  Dodaj przycisk", this::capture).add("＋  Podmień aplikację otwieraną przez pilota", this::swap);
        for (Map.Entry<String, String> e : Konfig.map(this, Konfig.KEYS).entrySet()) {
            String k = e.getKey(), n = names.containsKey(k) ? names.get(k) : HomeWatcher.name(Integer.parseInt(k.split(":")[0]));
            l.add(n + "  →  " + Akcje.label(this, e.getValue()), () -> edit(Konfig.KEYS, k, n));
        }
        for (Map.Entry<String, String> e : Konfig.map(this, Konfig.SWAPS).entrySet()) {
            String n = "Zamiast " + Aplikacje.label(this, e.getKey());
            l.add(n + "  →  " + Akcje.label(this, e.getValue()), () -> edit(Konfig.SWAPS, e.getKey(), n));
        }
        l.show("Przyciski pilota", this::main);
    }

    void edit(String kind, String key, String name) {
        new Lista().add("Zmień funkcję", () -> pick(kind, key, name))
                .add("Usuń (przywróć zwykłe działanie)", () -> { Konfig.put(this, kind, key, null); keys(); })
                .show(name, this::keys);
    }

    void pick(String kind, String key, String name) {
        Akcje.choose(this, name + " ma otwierać:", a -> {
            if (a.equals("app:" + key)) { Akcje.toast(this, "To ta sama aplikacja"); keys(); return; }
            Konfig.put(this, kind, key, a);
            if (kind.equals(Konfig.KEYS)) Konfig.put(this, "keyNames", key, name);
            keys();
        }, this::keys);
    }

    void capture() {
        AlertDialog d = new AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle("Naciśnij przycisk na pilocie")
                .setMessage("Wciśnij przycisk, który chcesz zmienić, np. Netflix albo kolorowy.\n\n"
                        + "Jeśli zamiast tego otworzy się aplikacja albo nic się nie stanie, telewizor obsługuje ten przycisk sam. "
                        + "Wtedy użyj „Podmień aplikację otwieraną przez pilota”.\n\nWstecz = anuluj")
                .setOnCancelListener(x -> { HomeWatcher.capture = null; keys(); }).create();
        HomeWatcher.capture = (k, n) -> {
            if (k == null) { Akcje.toast(this, "Tego przycisku nie można zmienić (nawigacja, głośność, zasilanie)"); return; }
            d.dismiss();
            pick(Konfig.KEYS, k, n);
        };
        d.show();
    }

    void swap() {
        List<Aplikacje.App> apps = new ArrayList<>(Aplikacje.all(this).values());
        apps.sort((x, y) -> x.label.compareToIgnoreCase(y.label));
        Lista l = new Lista();
        for (Aplikacje.App a : apps) l.add(a.label, () -> pick(Konfig.SWAPS, a.pkg, "Zamiast " + a.label));
        l.show("Którą aplikację otwiera teraz przycisk?", this::keys);
    }

    // ---------- tapety ----------
    void walls() {
        Lista l = new Lista().add("Zmień tapetę teraz", () -> { Akcje.run(this, "wall"); finish(); });
        if (Tapety.busy) l.add("Pobieranie: " + Tapety.status, this::walls);
        else {
            l.add("Pobierz 20 tapet, 720p (ok. " + Tapety.MB_720 + " MB)", () -> dl(720));
            l.add("Pobierz 20 tapet, 1080p (ok. 1 GB)", () -> dl(1080));
        }
        l.add("Własne tapety — jak dodać?", () -> {
            String p = Build.VERSION.SDK_INT >= 33 ? Manifest.permission.READ_MEDIA_VIDEO : Manifest.permission.READ_EXTERNAL_STORAGE;
            if (checkSelfPermission(p) != PackageManager.PERMISSION_GRANTED) requestPermissions(new String[]{p}, 1);   // potrzebne tylko do cudzych plików
            else ownWalls();
        });
        if (!Tapety.busy) l.add("Usuń pobrane tapety", () -> { Tapety.deleteDownloaded(this); Akcje.toast(this, "Usunięto pobrane tapety"); walls(); });
        l.show("Tapety", this::main);
    }

    void ownWalls() {
        info("Własne tapety", "Wgraj pliki .mp4 do folderu Movies/Tapety w pamięci telewizora, np. z pendrive’a menedżerem plików.", this::walls);
    }

    @Override public void onRequestPermissionsResult(int c, String[] p, int[] r) {
        if (r.length > 0 && r[0] == PackageManager.PERMISSION_GRANTED) ownWalls();
        else info("Własne tapety", "Bez zgody na dostęp do filmów Hyzi0 TV nie zobaczy Twoich plików.", this::walls);
    }

    void dl(int res) {
        String e = Tapety.download(this, res);
        Akcje.toast(this, e != null ? e : "Pobieram w tle");
        walls();
    }

    // ---------- aktualizacje ----------
    void updates() {
        Akcje.toast(this, "Sprawdzam…");
        new Thread(() -> {
            String msg = null;
            ArrayList<String> up = new ArrayList<>();
            try {
                JSONObject o = new JSONObject(Pobieranie.text(Zrodlo.BASE + "wersje.json"));
                for (String p : new String[]{"pl.hyzi.plextv", "pl.hyzi.launcher"}) {
                    int have = Aplikacje.version(this, p);
                    if (have >= 0 && o.optInt(p) > have) up.add(p);
                }
            } catch (Exception e) { msg = "Nie udało się sprawdzić: " + e.getMessage(); }
            String m = msg != null ? msg : up.isEmpty() ? "Masz najnowszą wersję." : null;
            runOnUiThread(() -> {
                if (isFinishing()) return;
                if (m != null) info("Aktualizacje", m, this::main);
                else open(new Intent(this, Instalator.class).putStringArrayListExtra("update", up));
            });
        }).start();
    }
}
