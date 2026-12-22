package pl.hyzi.launcher;

import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

/** Co może zrobić przycisk pilota: "app:pakiet", "input:id", "home", "settings", "wall", "none". */
class Akcje {
    static String label(Context c, String a) {
        if (a.startsWith("app:")) return Aplikacje.label(c, a.substring(4));
        if (a.startsWith("input:")) return "Wejście: " + Wejscia.label(c, a.substring(6));
        switch (a) {
            case "home": return "Ekran główny Hyzi0 TV";
            case "settings": return "Ustawienia";
            case "wall": return "Zmiana tapety";
            default: return "Nic (przycisk wyłączony)";
        }
    }

    static void run(Context c, String a) {
        try {
            if (a.startsWith("app:")) {
                Intent i = Aplikacje.launch(c, a.substring(4));
                if (i == null) { toast(c, "Aplikacja z tego przycisku nie jest zainstalowana"); return; }
                HomeWatcher.allow(a.substring(4));
                c.startActivity(i);
            } else if (a.startsWith("input:")) Wejscia.open(c, a.substring(6));
            else if (a.equals("home")) c.startActivity(home(c));
            else if (a.equals("settings")) c.startActivity(new Intent(c, Ustawienia.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            else if (a.equals("wall")) { Konfig.prefs(c).edit().putLong("wallAt", 0).apply(); c.startActivity(home(c)); }
        } catch (Exception e) { toast(c, "Nie udało się: " + label(c, a)); }
    }

    static Intent home(Context c) {
        return new Intent(c, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT | Intent.FLAG_ACTIVITY_NO_ANIMATION);
    }

    /** Lista wszystkich możliwych akcji do wyboru. */
    static void choose(Context c, String title, Consumer<String> ok, Runnable cancel) {
        List<String> l = new ArrayList<>();
        List<Aplikacje.App> apps = new ArrayList<>(Aplikacje.all(c).values());
        apps.sort((x, y) -> x.label.compareToIgnoreCase(y.label));
        for (Aplikacje.App a : apps) l.add("app:" + a.pkg);
        for (Wejscia.Wejscie w : Wejscia.all(c, true)) l.add("input:" + w.id);
        l.add("home"); l.add("settings"); l.add("wall"); l.add("none");
        String[] n = new String[l.size()];
        for (int i = 0; i < n.length; i++) n[i] = label(c, l.get(i));
        new AlertDialog.Builder(c, android.R.style.Theme_DeviceDefault_Dialog_Alert).setTitle(title)
                .setItems(n, (d, i) -> ok.accept(l.get(i))).setOnCancelListener(d -> cancel.run()).show();
    }

    static void toast(Context c, String s) { Toast.makeText(c, s, Toast.LENGTH_LONG).show(); }
}
