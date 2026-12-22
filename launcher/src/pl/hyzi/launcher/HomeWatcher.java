package pl.hyzi.launcher;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.SystemClock;
import android.util.Log;
import android.view.KeyEvent;
import android.view.accessibility.AccessibilityEvent;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.BiConsumer;

/**
 * 1) Google TV nie pozwala zmienić ekranu głównego: gdy pojawi się jego launcher, przełącz na Hyzi0 TV.
 * 2) Przyciski pilota ustawione przez użytkownika (Ustawienia → Przyciski pilota).
 * 3) Podmiana aplikacji: niektóre piloty otwierają Netflix/YouTube z pominięciem usług, więc podmieniamy ją po starcie.
 * Usługa widzi tylko, jaka aplikacja się otworzyła i jaki przycisk wciśnięto. Nie czyta ekranu, niczego nie zapisuje i nie wysyła.
 */
public class HomeWatcher extends AccessibilityService implements SharedPreferences.OnSharedPreferenceChangeListener {
    /** Te przyciski muszą zawsze działać normalnie. */
    static final Set<Integer> PROTECTED = new HashSet<>(Arrays.asList(
            KeyEvent.KEYCODE_DPAD_UP, KeyEvent.KEYCODE_DPAD_DOWN, KeyEvent.KEYCODE_DPAD_LEFT, KeyEvent.KEYCODE_DPAD_RIGHT,
            KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_BACK, KeyEvent.KEYCODE_HOME, KeyEvent.KEYCODE_POWER,
            KeyEvent.KEYCODE_VOLUME_UP, KeyEvent.KEYCODE_VOLUME_DOWN, KeyEvent.KEYCODE_VOLUME_MUTE, KeyEvent.KEYCODE_MUTE));

    static HomeWatcher inst;
    /** Ustawiane na czas „naciśnij przycisk na pilocie": dostaje (klucz, nazwa); klucz null = przycisk chroniony. */
    static BiConsumer<String, String> capture;
    private static String allowed;
    private static long allowedAt;

    Map<String, String> keys, swaps;
    private int swallow = -1;

    /** Aplikacja świadomie otwarta przez użytkownika: nie podmieniaj jej, póki nie wróci na ekran główny. */
    static void allow(String pkg) { allowed = pkg; allowedAt = SystemClock.elapsedRealtime(); }
    static void homeShown() { if (SystemClock.elapsedRealtime() - allowedAt > 3000) allowed = null; }

    @Override protected void onServiceConnected() {
        inst = this;
        Konfig.migrate(this);
        Konfig.prefs(this).registerOnSharedPreferenceChangeListener(this);
        reload();
    }

    @Override public boolean onUnbind(Intent i) {
        inst = null;
        Konfig.prefs(this).unregisterOnSharedPreferenceChangeListener(this);
        return super.onUnbind(i);
    }

    @Override public void onSharedPreferenceChanged(SharedPreferences p, String k) {
        if (Konfig.KEYS.equals(k) || Konfig.SWAPS.equals(k)) reload();
    }

    void reload() {
        keys = Konfig.map(this, Konfig.KEYS);
        swaps = Konfig.map(this, Konfig.SWAPS);
        AccessibilityServiceInfo i = getServiceInfo();
        if (i == null) return;
        List<String> p = new ArrayList<>(Arrays.asList("android", Aplikacje.GTV, Aplikacje.ATV));
        p.addAll(swaps.keySet());
        i.packageNames = p.toArray(new String[0]);
        setServiceInfo(i);
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent e) {
        if (e.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED || e.getPackageName() == null || swaps == null) return;
        String pkg = e.getPackageName().toString();
        if (pkg.equals(allowed)) return;
        String a = swaps.get(pkg);
        if (a != null) {
            Log.i("Hyzi0TV", "podmiana " + pkg + " -> " + a);
            if (a.equals("none")) goHome(); else Akcje.run(this, a);
            return;
        }
        // Google TV zawieszony (pm suspend): zamiast okienka „aplikacja zawieszona" wróć do Hyzi0 TV.
        if (pkg.equals("android")) {
            if (String.valueOf(e.getText()).contains("Google TV") && Aplikacje.googleTv(this) == null) {
                performGlobalAction(GLOBAL_ACTION_BACK);
                goHome();
            }
            return;
        }
        String cls = String.valueOf(e.getClassName());
        if (pkg.equals(Aplikacje.GTV) && !cls.contains("HomeActivity") && !cls.contains("FrameLayout")) return;
        if (pkg.equals(Aplikacje.GTV) || pkg.equals(Aplikacje.ATV)) goHome();
    }

    void goHome() { startActivity(Akcje.home(this)); }

    @Override protected boolean onKeyEvent(KeyEvent e) {
        int k = e.getKeyCode();
        boolean down = e.getAction() == KeyEvent.ACTION_DOWN;
        if (capture != null && down && k != KeyEvent.KEYCODE_BACK && k != KeyEvent.KEYCODE_HOME) {
            BiConsumer<String, String> c = capture;
            if (PROTECTED.contains(k)) c.accept(null, null);
            else { capture = null; c.accept(k + ":" + e.getScanCode(), name(k)); }
            swallow = k;
            return true;
        }
        if (k == swallow) { if (!down) swallow = -1; return true; }
        if (k == KeyEvent.KEYCODE_HOME) {
            if (!down) goHome();
            return true;
        }
        String a = keys == null || PROTECTED.contains(k) ? null : keys.get(k + ":" + e.getScanCode());
        // przycisk ustawień obsługuje normalnie Google TV; gdy jest wyłączony, robimy to sami
        if (a == null && k == KeyEvent.KEYCODE_SETTINGS && Aplikacje.googleTv(this) == null) a = "settings";
        if (a == null) return false;
        if (down && e.getRepeatCount() == 0) Akcje.run(this, a);
        return true;
    }

    static String name(int k) {
        switch (k) {
            case KeyEvent.KEYCODE_PROG_RED: return "Czerwony";
            case KeyEvent.KEYCODE_PROG_GREEN: return "Zielony";
            case KeyEvent.KEYCODE_PROG_YELLOW: return "Żółty";
            case KeyEvent.KEYCODE_PROG_BLUE: return "Niebieski";
            case KeyEvent.KEYCODE_TV_INPUT: return "Źródło";
            case KeyEvent.KEYCODE_SETTINGS: return "Ustawienia";
            case KeyEvent.KEYCODE_GUIDE: return "Program TV";
            case KeyEvent.KEYCODE_ASSIST: case KeyEvent.KEYCODE_VOICE_ASSIST: return "Mikrofon";
            case KeyEvent.KEYCODE_UNKNOWN: return "Przycisk specjalny";
        }
        String s = KeyEvent.keyCodeToString(k).replace("KEYCODE_", "").replace('_', ' ').toLowerCase();
        return s.isEmpty() ? "przycisk" : s.substring(0, 1).toUpperCase() + s.substring(1);
    }

    @Override public void onInterrupt() { }
}
