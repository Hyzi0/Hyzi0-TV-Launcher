package pl.hyzi.launcher;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageInstaller;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Kreator: aplikacje → tapety → przycisk HOME → logowanie. Każdy krok można pominąć i wrócić do niego z Ustawień.
 * Ten sam kod działa w dwóch aplikacjach: w małym instalatorze (pl.hyzi.instalator — tylko krok z aplikacjami,
 * instaluje też samo Hyzi0 TV) i w Hyzi0 TV (cała reszta).
 */
public class Instalator extends Activity {
    static final int START = 0, APPS = 1, ALLOW = 2, INSTALL = 3, WALLS = 4, HOME = 5, LOGIN = 6, DONE = 7;

    final Handler h = new Handler(Looper.getMainLooper());
    final Set<String> chosen = new LinkedHashSet<>();
    final List<Pobieranie.Pakiet> queue = new ArrayList<>();
    final Map<String, String> state = new HashMap<>();
    final Map<String, TextView> stateViews = new HashMap<>();
    static final String TV = "pl.hyzi.launcher", BOOT = "pl.hyzi.instalator";
    static final Pobieranie.Pakiet HYZI = new Pobieranie.Pakiet(TV, "Hyzi0 TV", "ekran główny", "", null, "hyzi0-tv.apk", true);
    /** Czy to samodzielny instalator? */
    boolean boot;
    float dens;
    Typeface semi, reg;
    LinearLayout col;
    int step;
    boolean single, updating, working;
    int at;

    final BroadcastReceiver result = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            int s = i.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
            if (s == PackageInstaller.STATUS_PENDING_USER_ACTION) {
                Intent ask = i.getParcelableExtra(Intent.EXTRA_INTENT);
                if (ask != null) startActivity(ask);
                return;
            }
            if (!working || at >= queue.size()) return;
            Pobieranie.Pakiet p = queue.get(at);
            if (s == PackageInstaller.STATUS_SUCCESS) finished(p, "✓ zainstalowano");
            else if (s == PackageInstaller.STATUS_FAILURE_ABORTED) finished(p, "pominięto");
            else if (s == PackageInstaller.STATUS_FAILURE_CONFLICT)
                finished(p, "✗ jest już inna wersja tej aplikacji — odinstaluj ją i spróbuj ponownie");
            else if (s == PackageInstaller.STATUS_FAILURE_STORAGE) finished(p, "✗ za mało miejsca");
            else finished(p, "✗ " + i.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE));
        }
    };

    int dp(float v) { return Math.round(v * dens); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        boot = getPackageName().equals(BOOT);
        dens = getResources().getDisplayMetrics().density;
        semi = Typeface.createFromAsset(getAssets(), "semibold.ttf");
        reg = Typeface.createFromAsset(getAssets(), "regular.ttf");
        IntentFilter f = new IntentFilter(Pobieranie.ACTION);
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(result, f, Context.RECEIVER_NOT_EXPORTED);
        else registerReceiver(result, f, getPackageName() + ".WEWNETRZNE", null);

        ScrollView sc = new ScrollView(this);
        sc.setFillViewport(true);
        sc.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR, new int[]{0xff1a1a24, 0xff0b0b0d}));
        col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setGravity(Gravity.CENTER_VERTICAL);
        col.setPadding(dp(120), dp(28), dp(120), dp(28));
        sc.addView(col);
        setContentView(sc);

        for (Pobieranie.Pakiet p : Pobieranie.KATALOG) if (p.suggested && Aplikacje.version(this, p.pkg) < 0) chosen.add(p.pkg);
        List<String> up = getIntent().getStringArrayListExtra("update");
        if (up != null) {
            updating = true;
            for (String u : up) {
                for (Pobieranie.Pakiet p : Pobieranie.KATALOG) if (p.pkg.equals(u)) queue.add(p);
                if (u.equals(getPackageName())) queue.add(HYZI);
            }
            show(canInstall() ? INSTALL : ALLOW);
            return;
        }
        single = getIntent().hasExtra("step");
        if (b == null) { show(getIntent().getIntExtra("step", START)); return; }
        // Android potrafi ubić aplikację po zmianie zgody: odtwórz wybór i wróć w to samo miejsce
        chosen.clear();
        chosen.addAll(b.getStringArrayList("chosen"));
        fillQueue();
        int s = b.getInt("step");
        show(s == INSTALL || s == ALLOW && queue.isEmpty() ? APPS : s);
    }

    @Override protected void onSaveInstanceState(Bundle b) { super.onSaveInstanceState(b); b.putInt("step", step); b.putStringArrayList("chosen", new ArrayList<>(chosen)); }

    void fillQueue() {
        queue.clear();
        state.clear();
        if (boot) queue.add(HYZI);
        for (Pobieranie.Pakiet p : Pobieranie.KATALOG) if (chosen.contains(p.pkg)) queue.add(p);
    }

    @Override protected void onResume() {
        super.onResume();
        // powrót z ustawień systemu: idź dalej, jeśli zgoda już jest
        if (step == ALLOW && canInstall()) show(INSTALL);
        else if (step == HOME) show(HOME);
    }

    @Override protected void onDestroy() {
        working = false;
        h.removeCallbacksAndMessages(null);
        unregisterReceiver(result);
        super.onDestroy();
    }

    @Override public void onBackPressed() {
        if (working) return;
        if (single || updating || step == START) { close(); return; }
        show(step == INSTALL || step == ALLOW ? APPS : step == WALLS ? APPS : step - 1);
    }

    void close() {
        if (boot) {
            Intent i = Aplikacje.launch(this, TV);
            if (i != null) startActivity(i);
            finish();
            return;
        }
        Konfig.prefs(this).edit().putBoolean(Konfig.SETUP, true).apply();
        startActivity(Akcje.home(this));
        finish();
    }

    boolean canInstall() { return getPackageManager().canRequestPackageInstalls(); }

    // ---------- elementy ekranu ----------
    TextView text(String s, float sp, Typeface tf, int color, int top) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(sp);
        t.setTypeface(tf);
        t.setTextColor(color);
        t.setPadding(0, dp(top), 0, 0);
        col.addView(t);
        return t;
    }

    void head(String title, String desc) {
        h.removeCallbacksAndMessages(null);
        col.removeAllViews();
        text(title, 30, semi, 0xffffffff, 0);
        text(desc, 16, reg, 0xccffffff, 8).setLineSpacing(0, 1.15f);
        text("", 6, reg, 0, 0);
    }

    TextView button(String s, Runnable r) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(16);
        t.setTypeface(semi);
        t.setPadding(dp(18), dp(10), dp(18), dp(10));
        t.setFocusable(true);
        t.setFocusableInTouchMode(true);
        t.setClickable(true);
        t.setOnFocusChangeListener((v, on) -> paint(t, on));
        paint(t, false);
        t.setOnClickListener(v -> r.run());
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, -2);
        lp.setMargins(0, dp(6), 0, 0);
        col.addView(t, lp);
        return t;
    }

    void paint(TextView t, boolean on) {
        GradientDrawable g = new GradientDrawable();
        g.setCornerRadius(dp(10));
        g.setColor(on ? 0xffffffff : 0x22ffffff);
        t.setBackground(g);
        t.setTextColor(on ? 0xff101014 : 0xffffffff);
    }

    void focus(View v) { v.post(v::requestFocus); }

    // ---------- kroki ----------
    /** Po aplikacjach: instalator oddaje sterowanie Hyzi0 TV, kreator idzie do tapet. */
    void afterApps() { if (boot) close(); else show(WALLS); }

    void next(int s) { if (single) close(); else show(s); }

    void show(int s) {
        step = s;
        switch (s) {
            case APPS: apps(); break;
            case ALLOW: allow(); break;
            case INSTALL: install(); break;
            case WALLS: walls(); break;
            case HOME: home(); break;
            case LOGIN: login(); break;
            case DONE: done(); break;
            default:
                boolean apps = boot || Aplikacje.version(this, BOOT) < 0;
                if (!apps) head("Aplikacje gotowe, zostało parę kroków", "Teraz tapety, przycisk HOME i logowanie na Twoje konta. Każdy krok można pominąć.");
                else head("Witaj w Hyzi0 TV", "Ten kreator przygotuje Twój telewizor: zainstaluje aplikacje, pobierze animowane tapety i ustawi ekran główny bez reklam.\n\n"
                        + "Do Plexa, SmartTube i Immicha zalogujesz się na końcu własnymi kontami. Każdy krok można pominąć.");
                focus(button("Zaczynamy", () -> show(apps ? APPS : WALLS)));
                if (!boot) button("Pomiń kreator", this::close);
        }
    }

    void apps() {
        head("Aplikacje", (boot ? "Hyzi0 TV zainstaluje się zawsze. Zaznacz, co dodać. " : "Zaznacz, co zainstalować. ") + "SmartTube i Immich pobierają się prosto od swoich autorów (GitHub).");
        View first = null;
        for (Pobieranie.Pakiet p : Pobieranie.KATALOG) {
            boolean have = Aplikacje.version(this, p.pkg) >= 0;
            TextView[] t = new TextView[1];
            Runnable label = () -> t[0].setText((chosen.contains(p.pkg) ? "☑  " : "☐  ") + p.name + " — " + p.desc + (have ? "  (jest; zaznacz = zaktualizuj)" : ""));
            t[0] = button("", () -> { if (!chosen.remove(p.pkg)) chosen.add(p.pkg); label.run(); });
            label.run();
            if (first == null) first = t[0];
        }
        TextView go = button("Dalej", () -> {
            fillQueue();
            if (queue.isEmpty()) afterApps(); else show(canInstall() ? INSTALL : ALLOW);
        });
        focus(chosen.isEmpty() && !boot ? first : go);
    }

    void allow() {
        head("Zgoda na instalowanie", "Android wymaga zgody, żeby ta aplikacja mogła instalować inne.\n\nNa następnym ekranie włącz „" + getApplicationInfo().loadLabel(getPackageManager()) + "”, a potem wciśnij Wstecz.");
        focus(button("Otwórz ustawienia", () -> {
            Uri me = Uri.parse("package:" + getPackageName());
            for (Intent i : new Intent[]{new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, me), new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES),
                    new Intent(Settings.ACTION_SECURITY_SETTINGS), new Intent(Settings.ACTION_SETTINGS)})
                try { startActivity(i); return; } catch (Exception ignored) { }
        }));
        if (!boot) button("Pomiń", () -> { if (updating) close(); else show(WALLS); });
    }

    void install() {
        head(updating ? "Aktualizacja" : "Instalowanie", "Przy każdej aplikacji telewizor zapyta o zgodę. Wybierz „Zainstaluj”.");
        stateViews.clear();
        for (Pobieranie.Pakiet p : queue) stateViews.put(p.pkg, text(line(p), 18, reg, 0xffffffff, 10));
        at = 0;
        working = true;
        one();
    }

    String line(Pobieranie.Pakiet p) { String s = state.get(p.pkg); return p.name + ":  " + (s == null ? "czeka" : s); }

    void set(Pobieranie.Pakiet p, String s) {
        state.put(p.pkg, s);
        TextView t = stateViews.get(p.pkg);
        if (t != null) t.setText(line(p));
    }

    void one() {
        if (!working) return;
        if (at >= queue.size()) { summary(); return; }
        Pobieranie.Pakiet p = queue.get(at);
        if (state.getOrDefault(p.pkg, "").startsWith("✓")) { at++; one(); return; }
        set(p, "łączę…");
        new Thread(() -> {
            try {
                File f = Pobieranie.apk(this, p, n -> runOnUiThread(() -> set(p, "pobieranie " + n + "%")));
                runOnUiThread(() -> set(p, "instalowanie…"));
                if (working) Pobieranie.install(this, p.pkg, f);
            } catch (Exception e) { runOnUiThread(() -> finished(p, "✗ " + (e.getMessage() == null ? "błąd" : e.getMessage()))); }
        }).start();
    }

    void finished(Pobieranie.Pakiet p, String s) {
        if (!working) return;
        set(p, s);
        at++;
        one();
    }

    void summary() {
        working = false;
        boolean bad = false;
        for (Pobieranie.Pakiet p : queue) if (!state.get(p.pkg).startsWith("✓")) bad = true;
        text("", 6, reg, 0, 0);
        TextView go = button(updating ? "Zamknij" : boot ? "Otwórz Hyzi0 TV" : "Dalej", () -> {
            if (updating) close();
            else if (boot && Aplikacje.version(this, TV) < 0) Akcje.toast(this, "Hyzi0 TV jeszcze się nie zainstalowało — spróbuj ponownie");
            else afterApps();
        });
        if (bad) button("Spróbuj ponownie", this::install);
        for (Pobieranie.Pakiet p : queue) if (state.get(p.pkg).startsWith("✓")) chosen.remove(p.pkg);
        focus(go);
    }

    void walls() {
        head("Animowane tapety", "20 spokojnych filmów (morze, zorza, kominek, las…) z serwisu Mixkit. Zmieniają się same co 12 godzin i działają też w wygaszaczu.");
        if (Tapety.busy) {
            TextView t = text("", 16, semi, 0xffffffff, 4);
            Runnable r = new Runnable() { @Override public void run() { t.setText("Pobieranie w tle — " + Tapety.status); h.postDelayed(this, 700); } };
            r.run();
            focus(button("Dalej", () -> next(HOME)));
            return;
        }
        focus(button("Pobierz w 720p — ok. " + Tapety.MB_720 + " MB (polecane)", () -> wall(720)));
        button("Pobierz w 1080p — ok. 1 GB", () -> wall(1080));
        button("Pomiń", () -> next(HOME));
    }

    void wall(int res) {
        String e = Tapety.download(this, res);
        if (e != null) Akcje.toast(this, e);
        show(WALLS);
    }

    void home() {
        if (Boot.watcherOn(this)) {
            head("Przycisk HOME", "✓ Włączone. Przycisk HOME otwiera Hyzi0 TV, a przyciski pilota można zmieniać w Ustawieniach.");
            focus(button("Dalej", () -> next(LOGIN)));
            return;
        }
        head("Przycisk HOME", "Google TV nie pozwala po prostu zmienić ekranu głównego. Hyzi0 TV robi to przez usługę ułatwień dostępu. "
                + "Widzi ona tylko, która aplikacja się otworzyła i jaki przycisk wciśnięto. Nie czyta ekranu i nic nie wysyła.\n\n"
                + "Otwórz ustawienia, na samym dole listy wejdź w „Hyzi0 TV (przycisk HOME)”, włącz i wróć przyciskiem Wstecz. "
                + "Android pokaże ostrzeżenie o zbieraniu tekstu. Wyświetla je przy każdej takiej usłudze.");
        focus(button("Otwórz ułatwienia dostępu", () -> {
            for (String a : new String[]{Settings.ACTION_ACCESSIBILITY_SETTINGS, Settings.ACTION_SETTINGS})
                try { startActivity(new Intent(a)); return; } catch (Exception ignored) { }
        }));
        button("Pomiń", () -> next(LOGIN));
        text("Przełącznik sam wraca na „wyłączone”? Android blokuje usługi aplikacji zainstalowanych z pliku. Zainstaluj Hyzi0 TV przez instalator. Pomoc: github.com/Hyzi0/Hyzi0-TV-Launcher", 13, reg, 0x99ffffff, 12);
    }

    void login() {
        head("Zaloguj się", "Otwórz każdą aplikację i zaloguj się na swoje konto. Potem wróć tu przyciskiem Wstecz.");
        View first = null;
        for (Pobieranie.Pakiet p : Pobieranie.KATALOG) {
            if (Aplikacje.version(this, p.pkg) < 0) continue;
            View v = button("Otwórz " + p.name, () -> {
                Intent i = Aplikacje.launch(this, p.pkg);
                // bez NEW_TASK, żeby Wstecz wracało do kreatora
                if (i != null) try { startActivity(i.setFlags(0)); } catch (Exception e) { Akcje.run(this, "app:" + p.pkg); }
            });
            text(p.login, 13, reg, 0x99ffffff, 3);
            if (first == null) first = v;
        }
        View go = button("Dalej", () -> next(DONE));
        focus(first != null ? first : go);
    }

    void done() {
        head("Gotowe!", "• Przytrzymaj OK na kaflu, żeby dodać go do ulubionych, przesunąć albo zmienić tapetę.\n"
                + "• Na dole są wejścia telewizora (HDMI itd.), jeśli telewizor je udostępnia.\n"
                + "• W Ustawieniach zmienisz działanie przycisków pilota i wrócisz do tego kreatora.");
        focus(button("Przejdź do Hyzi0 TV", this::close));
        if (Aplikacje.version(this, BOOT) >= 0)
            button("Usuń instalator (już niepotrzebny)", () -> startActivity(new Intent(Intent.ACTION_DELETE, Uri.parse("package:" + BOOT))));
    }
}
