package pl.hyzi.plextv;

import android.app.Application;
import android.content.res.AssetManager;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;

/** Start procesu: Python + serwer aplikacji na 127.0.0.1:8765. */
public class PlexApp extends Application {
    static PlexApp inst;
    static final String BASE = "http://127.0.0.1:8765";

    /** Karta SD (wymienna), jeśli jest — inaczej pamięć wewnętrzna. */
    File storageRoot() {
        File best = getExternalFilesDir(null);
        for (File f : getExternalFilesDirs(null)) {
            try {
                if (f != null && android.os.Environment.isExternalStorageRemovable(f)
                        && android.os.Environment.MEDIA_MOUNTED.equals(android.os.Environment.getExternalStorageState(f))) best = f;
            } catch (Exception ignored) { }
        }
        return best;
    }

    @Override public void onCreate() {
        super.onCreate();
        inst = this;
        File stat = new File(getFilesDir(), "static");
        copyAssets("static", stat);
        File conf = new File(getFilesDir(), "conf");
        File tmp = new File(getCacheDir(), "tmp");
        File dl = new File(storageRoot(), "downloads");
        conf.mkdirs(); tmp.mkdirs(); dl.mkdirs();
        if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
        Python py = Python.getInstance();
        PyObject env = py.getModule("os").get("environ");
        env.callAttr("__setitem__", "PLEXTV_NAME", android.os.Build.MODEL);
        env.callAttr("__setitem__", "PLEXTV_STATIC", stat.getAbsolutePath());
        env.callAttr("__setitem__", "PLEXTV_CONF", conf.getAbsolutePath());
        env.callAttr("__setitem__", "PLEXTV_TMP", tmp.getAbsolutePath());
        env.callAttr("__setitem__", "PLEXTV_DL", dl.getAbsolutePath());
        Thread t = new Thread(() -> {
            try {
                Python.getInstance().getModule("server").callAttr("main");
            } catch (Throwable e) {
                Log.e("PlexTV", "serwer padł", e);
            }
        }, "plex-server");
        t.setDaemon(true);
        t.start();
    }

    void copyAssets(String from, File to) {
        AssetManager am = getAssets();
        try {
            String[] list = am.list(from);
            to.mkdirs();
            for (String n : list) {
                String src = from + "/" + n;
                String[] sub = am.list(src);
                if (sub != null && sub.length > 0) { copyAssets(src, new File(to, n)); continue; }
                try (InputStream in = am.open(src); OutputStream out = new FileOutputStream(new File(to, n))) {
                    byte[] b = new byte[65536];
                    int r;
                    while ((r = in.read(b)) > 0) out.write(b, 0, r);
                }
            }
        } catch (Exception e) {
            Log.e("PlexTV", "assets", e);
        }
    }
}
