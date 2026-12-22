package pl.hyzi.launcher;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Map;

/** Ustawienia zapisane w telewizorze. W kodzie nie ma żadnych danych konkretnej osoby. */
class Konfig {
    static final String KEYS = "keys", SWAPS = "swaps", SETUP = "setup";

    static SharedPreferences prefs(Context c) { return c.getSharedPreferences("start", Context.MODE_PRIVATE); }

    /** Instalacje sprzed kreatora: nie pokazuj go i zachowaj dotychczasowe działanie przycisków Netflix/YouTube. */
    static void migrate(Context c) {
        SharedPreferences p = prefs(c);
        if (p.contains(SETUP) || !(p.contains("favs") || p.contains("wallAt"))) return;
        Map<String, String> k = new LinkedHashMap<>();
        k.put("265:75", "app:pl.hyzi.plextv");
        k.put("148:64", "app:org.smarttube.stable");
        Map<String, String> s = new LinkedHashMap<>();
        s.put("com.netflix.ninja", "app:pl.hyzi.plextv");
        s.put("com.google.android.youtube.tv", "app:org.smarttube.stable");
        save(c, KEYS, k);
        save(c, SWAPS, s);
        p.edit().putBoolean(SETUP, true).apply();
    }

    static Map<String, String> map(Context c, String name) {
        Map<String, String> out = new LinkedHashMap<>();
        try {
            JSONObject o = new JSONObject(prefs(c).getString(name, "{}"));
            for (Iterator<String> it = o.keys(); it.hasNext(); ) { String k = it.next(); out.put(k, o.getString(k)); }
        } catch (Exception ignored) { }
        return out;
    }

    static void save(Context c, String name, Map<String, String> m) {
        prefs(c).edit().putString(name, new JSONObject(m).toString()).apply();
    }

    static void put(Context c, String name, String key, String val) {
        Map<String, String> m = map(c, name);
        if (val == null) m.remove(key); else m.put(key, val);
        save(c, name, m);
    }
}
