package pl.hyzi.plextv;

import android.content.Intent;
import android.net.Uri;
import android.os.Build;

import androidx.media3.common.AudioAttributes;
import androidx.media3.common.C;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MediaMetadata;
import androidx.media3.common.Player;
import androidx.media3.common.Timeline;
import androidx.media3.exoplayer.DefaultRenderersFactory;
import androidx.media3.exoplayer.ExoPlayer;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/** Odtwarzacz muzyki (wątek główny). Kolejką i raportami do Plexa zarządza server.py. */
public class Music {
    static ExoPlayer p;

    static boolean active() { return p != null; }

    static ExoPlayer player() {
        if (p == null) {
            DefaultRenderersFactory rf = new DefaultRenderersFactory(PlexApp.inst)
                    .setExtensionRendererMode(DefaultRenderersFactory.EXTENSION_RENDERER_MODE_ON);
            p = new ExoPlayer.Builder(PlexApp.inst, rf)
                    .setAudioAttributes(new AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build(), true)
                    .setHandleAudioBecomingNoisy(true)
                    .setWakeMode(C.WAKE_MODE_NETWORK)
                    .build();
            p.setPauseAtEndOfMediaItems(Wylacznik.atEnd);
            final ExoPlayer me = p;
            p.addListener(new Player.Listener() {
                @Override public void onPlayWhenReadyChanged(boolean pwr, int reason) { Wylacznik.musicPausedAtEnd(me, reason); }
            });
            Intent i = new Intent(PlexApp.inst, MusicService.class);
            try {
                if (Build.VERSION.SDK_INT >= 26) PlexApp.inst.startForegroundService(i);
                else PlexApp.inst.startService(i);
            } catch (Exception ignored) { }
        }
        return p;
    }

    static List<MediaItem> items(String json) throws Exception {
        JSONArray a = new JSONArray(json);
        List<MediaItem> out = new ArrayList<>();
        for (int i = 0; i < a.length(); i++) {
            JSONObject t = a.getJSONObject(i);
            MediaMetadata.Builder md = new MediaMetadata.Builder().setTitle(t.optString("title")).setArtist(t.optString("artist"))
                    .setAlbumTitle(t.optString("album"));
            if (!t.isNull("art")) md.setArtworkUri(Uri.parse(t.getString("art")));
            out.add(new MediaItem.Builder().setUri(t.getString("url")).setMediaId(t.getString("id")).setMediaMetadata(md.build()).build());
        }
        return out;
    }

    static void play(String json, int start) throws Exception {
        if (PlayerActivity.current != null) PlayerActivity.current.stopAndFinish();
        ExoPlayer x = player();
        x.setMediaItems(items(json), start, 0);
        x.setShuffleModeEnabled(false);
        x.prepare();
        x.play();
        MusicService.update();
    }

    static void add(String json, boolean next) throws Exception {
        ExoPlayer x = player();
        List<MediaItem> it = items(json);
        if (next && x.getMediaItemCount() > 0) x.addMediaItems(x.getCurrentMediaItemIndex() + 1, it);
        else x.addMediaItems(it);
        if (x.getPlaybackState() == Player.STATE_ENDED || x.getPlaybackState() == Player.STATE_IDLE) { x.prepare(); x.play(); }
    }

    static void stop() {
        if (p == null) return;
        p.stop();
        p.release();
        p = null;
        PlexApp.inst.stopService(new Intent(PlexApp.inst, MusicService.class));
    }

    static void ctl(String cmd, String arg) {
        if (p == null) return;
        switch (cmd) {
            case "pause": p.setPlayWhenReady(!p.getPlayWhenReady()); if (p.getPlaybackState() == Player.STATE_ENDED) { p.seekTo(0, 0); p.play(); } break;
            case "next": if (p.hasNextMediaItem()) p.seekToNextMediaItem(); break;
            case "prev":
                if (p.getCurrentPosition() > 4000 || !p.hasPreviousMediaItem()) p.seekTo(0);
                else p.seekToPreviousMediaItem();
                break;
            case "seek": p.seekTo(Math.max(0, p.getCurrentPosition() + (long) (Double.parseDouble(arg) * 1000))); break;
            case "jump": p.seekTo(Integer.parseInt(arg), 0); p.play(); break;
            case "shuffle": p.setShuffleModeEnabled("1".equals(arg)); break;
            case "sleep": Wylacznik.set(Integer.parseInt(arg)); break;
            case "repeat":
                int r = p.getRepeatMode();
                p.setRepeatMode(r == Player.REPEAT_MODE_OFF ? Player.REPEAT_MODE_ALL : r == Player.REPEAT_MODE_ALL ? Player.REPEAT_MODE_ONE : Player.REPEAT_MODE_OFF);
                break;
        }
        MusicService.update();
    }

    static String state(int queue) throws Exception {
        JSONObject o = new JSONObject();
        if (p == null) return o.put("active", false).toString();
        int st = p.getPlaybackState();
        int idx = p.getCurrentMediaItemIndex();
        o.put("active", true);
        o.put("pos", p.getMediaItemCount() > 0 ? idx : -1);
        o.put("time", p.getCurrentPosition() / 1000.0);
        o.put("paused", !p.getPlayWhenReady());
        o.put("idle", st == Player.STATE_ENDED || st == Player.STATE_IDLE || p.getMediaItemCount() == 0);
        int r = p.getRepeatMode();
        o.put("repeat", r == Player.REPEAT_MODE_ONE ? "one" : r == Player.REPEAT_MODE_ALL ? "all" : "off");
        o.put("count", p.getMediaItemCount());
        o.put("sleep", Wylacznik.opis());
        MediaItem cur = p.getCurrentMediaItem();
        if (cur != null) o.put("cur", cur.mediaId);
        long d = p.getDuration();
        o.put("dur", d == C.TIME_UNSET ? 0 : d);
        if (queue > 0 && cur != null) {
            JSONArray q = new JSONArray();
            Timeline tl = p.getCurrentTimeline();
            int i = idx;
            for (int k = 0; k < queue && i != C.INDEX_UNSET; k++) {
                q.put(new JSONArray().put(i).put(p.getMediaItemAt(i).mediaId));
                i = tl.getNextWindowIndex(i, Player.REPEAT_MODE_OFF, p.getShuffleModeEnabled());
            }
            o.put("queue", q);
        }
        return o.toString();
    }
}
