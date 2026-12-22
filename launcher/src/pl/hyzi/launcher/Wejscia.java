package pl.hyzi.launcher;

import android.content.Context;
import android.content.Intent;
import android.media.tv.TvContract;
import android.media.tv.TvInputInfo;
import android.media.tv.TvInputManager;
import android.net.Uri;
import android.util.Log;

import java.util.ArrayList;
import java.util.List;

/** Wejścia telewizora (HDMI, AV, antena…) z systemowego TvInputManager. Przystawki TV zwykle nie mają żadnych. */
class Wejscia {
    static final String TUNER = "#tuner";

    static class Wejscie { String id, label, device; int type; boolean connected; }

    static List<Wejscie> all(Context c, boolean withHidden) {
        List<Wejscie> out = new ArrayList<>();
        TvInputManager m = (TvInputManager) c.getSystemService(Context.TV_INPUT_SERVICE);
        if (m == null) return out;
        List<TvInputInfo> infos;
        try { infos = m.getTvInputList(); } catch (Exception e) { Log.w("Hyzi0TV", "wejścia", e); return out; }
        boolean tuner = false;
        for (TvInputInfo i : infos) {
            if (!i.isPassthroughInput()) {
                // aplikacje też zgłaszają „tunery" (np. podgląd VLC) — antena to tylko wejście systemowe
                boolean system = (i.getServiceInfo().applicationInfo.flags & android.content.pm.ApplicationInfo.FLAG_SYSTEM) != 0;
                if (system && i.getType() == TvInputInfo.TYPE_TUNER) tuner = true;
                continue;
            }
            if (i.getParentId() != null) continue;   // urządzenie CEC: dopisywane niżej do swojego portu
            Wejscie w = new Wejscie();
            w.id = i.getId();
            w.type = i.getType();
            w.label = String.valueOf(i.loadLabel(c));
            try { w.connected = m.getInputState(i.getId()) != TvInputManager.INPUT_STATE_DISCONNECTED; } catch (Exception ignored) { }
            for (TvInputInfo d : infos) if (i.getId().equals(d.getParentId())) w.device = String.valueOf(d.loadLabel(c));
            out.add(w);
        }
        out.sort((a, b) -> {
            boolean ha = a.type == TvInputInfo.TYPE_HDMI, hb = b.type == TvInputInfo.TYPE_HDMI;
            return ha != hb ? (ha ? -1 : 1) : a.label.compareToIgnoreCase(b.label);
        });
        if (tuner && new Intent(Intent.ACTION_VIEW, TvContract.Channels.CONTENT_URI).resolveActivity(c.getPackageManager()) != null) {
            Wejscie w = new Wejscie();
            w.id = TUNER; w.label = "Telewizja"; w.type = TvInputInfo.TYPE_TUNER; w.connected = true;
            out.add(w);
        }
        java.util.Map<String, String> names = Konfig.map(c, "inputNames"), hidden = Konfig.map(c, "inputHidden");
        if (!withHidden) out.removeIf(w -> hidden.containsKey(w.id));
        for (Wejscie w : out) if (names.containsKey(w.id)) { w.label = names.get(w.id); w.device = null; }
        return out;
    }

    static String label(Context c, String id) {
        for (Wejscie w : all(c, true)) if (w.id.equals(id)) return w.label;
        return "wejście (niedostępne)";
    }

    static void open(Context c, String id) {
        Uri u = TUNER.equals(id) ? TvContract.Channels.CONTENT_URI : TvContract.buildChannelUriForPassthroughInput(id);
        Intent i = new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try { c.startActivity(i); return; } catch (Exception e) { Log.i("Hyzi0TV", "brak systemowego podglądu wejść, własny"); }
        if (!TUNER.equals(id))
            c.startActivity(new Intent(c, Podglad.class).putExtra("input", id).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }
}
