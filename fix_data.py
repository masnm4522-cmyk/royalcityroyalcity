# -*- coding: utf-8 -*-
# Game data + cache download from our own server, with real percent. Run from repo root.
import re

BASE = "apk/app/src/main/java/ru/red_catqueen/brilliantlauncher/"

GAMEDATA = r'''package ru.red_catqueen.brilliantlauncher.work;

import android.content.Context;
import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.Enumeration;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

import ru.red_catqueen.brilliantlauncher.config.UnzipConfig;

// Plain thread: no 10 minute limit, survives the screen being recreated.
public class GameData {
    private static final String SITE = "https://srsamp.ir/launcher/files/";

    public static volatile int percent = 0;
    public static volatile String message = "";
    public static volatile String detail = "";
    public static volatile boolean done = false;

    private static Thread thread;
    private static Context app;

    public static synchronized void start(Context context) {
        if (thread != null && thread.isAlive()) return;
        app = context.getApplicationContext();
        done = false;
        percent = 0;
        message = "آماده‌سازی";
        detail = "";
        thread = new Thread(GameData::run);
        thread.start();
    }

    private static void run() {
        int version = Math.max(1, UnzipConfig.version_client);
        // remove the copy an older version unpacked into the wrong place (files/data/files)
        File wrong = new File(app.getExternalFilesDir(null), "data");
        delete(new File(wrong, "files"));
        delete(new File(wrong, "cache"));
        new File(wrong, "files.ini").delete();
        while (true) {
            try {
                install("data.zip", "دیتا", true);
                install("cache.zip", "کش", false);
                break;
            } catch (Exception e) {
                Log.e("redcat", "install failed", e);
                message = "خطا، دوباره تلاش می‌شود";
                detail = String.valueOf(e.getMessage());
                try { Thread.sleep(8000); } catch (InterruptedException stop) { return; }
            }
        }
        app.getSharedPreferences("gamedata", Context.MODE_PRIVATE).edit().putInt("version", version).commit();
        try (OutputStream os = new FileOutputStream(new File(app.getExternalFilesDir(null), "data_version.txt"))) {
            os.write(String.valueOf(version).getBytes());
        } catch (IOException e) {
            Log.e("redcat", "version mark failed", e);
        }
        done = true;
    }

    private static void report(int p, String m, String d, boolean force) {
        percent = p;
        message = m;
        detail = d;
    }

    private static String mb(long bytes) {
        return (bytes / 1048576) + " MB";
    }

    private static void install(String name, String title, boolean required) throws IOException {
        Context c = app;
        File zip = new File(c.getExternalCacheDir(), name);
        if (!download(SITE + name, zip, title, required)) return;
        try {
            unzip(zip, c.getExternalFilesDir(null).getParentFile(), title);
        } catch (java.util.zip.ZipException e) {
            zip.delete();            // broken file: download it again
            throw e;
        }
        zip.delete();
    }

    private static boolean download(String address, File out, String title, boolean required) throws IOException {
        long have = out.exists() ? out.length() : 0;
        HttpURLConnection con = (HttpURLConnection) new URL(address).openConnection();
        con.setConnectTimeout(20000);
        con.setReadTimeout(30000);
        con.setRequestProperty("Accept-Encoding", "identity");
        if (have > 0) con.setRequestProperty("Range", "bytes=" + have + "-");
        try {
            int code = con.getResponseCode();
            if (code == 404 && !required) return false;
            if (code == 416) return true;            // already complete
            if (code != 200 && code != 206) throw new IOException("HTTP " + code);
            if (code == 200) have = 0;               // server ignored Range: start over
            String length = con.getHeaderField("Content-Length");
            long total = length == null ? 0 : have + Long.parseLong(length);
            try (InputStream in = con.getInputStream();
                 OutputStream os = new FileOutputStream(out, have > 0)) {
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) {
                    os.write(buf, 0, n);
                    have += n;
                    int percent = total > 0 ? (int) (have * 100 / total) : 0;
                    report(percent, "دانلود " + title, mb(have) + " / " + mb(total), false);
                }
            }
            if (total > 0 && have < total) throw new IOException("incomplete download");
            return true;
        } finally {
            con.disconnect();
        }
    }

    // keep everything from the first "files/" folder, wherever it sits in the zip
    private static String relative(String entry) {
        if (entry.startsWith("files/")) return entry;
        int i = entry.indexOf("/files/");
        return i >= 0 ? entry.substring(i + 1) : null;
    }

    private static void delete(File file) {
        File[] children = file.listFiles();
        if (children != null) for (File child : children) delete(child);
        file.delete();
    }

    private static void unzip(File file, File target, String title) throws IOException {
        try (ZipFile zip = new ZipFile(file)) {
            long total = 0, done = 0;
            for (Enumeration<? extends ZipEntry> e = zip.entries(); e.hasMoreElements(); )
                total += Math.max(0, e.nextElement().getSize());
            String root = target.getCanonicalPath() + File.separator;
            byte[] buf = new byte[65536];
            for (Enumeration<? extends ZipEntry> e = zip.entries(); e.hasMoreElements(); ) {
                ZipEntry entry = e.nextElement();
                if (entry.isDirectory()) continue;
                String path = relative(entry.getName());
                if (path == null) continue;
                File out = new File(target, path);
                if (!out.getCanonicalPath().startsWith(root)) continue;
                File dir = out.getParentFile();
                if (!dir.exists() && !dir.mkdirs()) throw new IOException("mkdir " + dir);
                try (InputStream in = zip.getInputStream(entry); OutputStream os = new FileOutputStream(out)) {
                    int n;
                    while ((n = in.read(buf)) > 0) {
                            os.write(buf, 0, n);
                        done += n;
                        int percent = total > 0 ? (int) (done * 100 / total) : 0;
                        report(percent, "نصب " + title, mb(done) + " / " + mb(total), false);
                    }
                }
            }
            if (done == 0) throw new IOException("no files/ folder in zip");
            report(100, "نصب " + title, mb(total), true);
        }
    }
}
'''

UI = r'''
    private void installData() {
        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        ImageView bar = findViewById(R.id.imageView8);
        TextView percentText = findViewById(R.id.textView15);
        TextView messageText = findViewById(R.id.textView14);
        TextView detailText = findViewById(R.id.textView16);
        ru.red_catqueen.brilliantlauncher.work.GameData.start(this);
        android.os.Handler handler = new android.os.Handler(android.os.Looper.getMainLooper());
        handler.post(new Runnable() {
            @Override
            public void run() {
                if (isFinishing() || isDestroyed()) return;
                int percent = ru.red_catqueen.brilliantlauncher.work.GameData.percent;
                messageText.setText(ru.red_catqueen.brilliantlauncher.work.GameData.message);
                detailText.setText(ru.red_catqueen.brilliantlauncher.work.GameData.detail);
                percentText.setText(percent + "%");
                new ProgressBar().setProgress(LoadActivity.this, bar, percent);
                if (ru.red_catqueen.brilliantlauncher.work.GameData.done) {
                    UnzipConfig.LoadType = 0;
                    Toasty.success(LoadActivity.this, "بازی نصب شد", Toasty.LENGTH_LONG).show();
                    startActivity(new Intent(LoadActivity.this, SplashActivity.class));
                    finish();
                    return;
                }
                handler.postDelayed(this, 300);
            }
        });
    }
'''

open(BASE + "work/GameData.java", "w", encoding="utf-8").write(GAMEDATA)

p = BASE + "activity/LoadActivity.java"
s = open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
s, n = re.subn(r"(public void GetGameCacheConfig\(\)\s*\{)",
               lambda m: UI.lstrip("\n") + "\n    " + m.group(1) + "\n        if (UnzipConfig.LoadType == 5) {\n            installData();\n            return;\n        }", s)
assert n == 1, "GetGameCacheConfig not found"
open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)

p = BASE + "fragment/HomeFragment.java"
s = open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
check = '''
        // new data version on the server -> download it before playing
        int installed = getContext().getSharedPreferences("gamedata", 0).getInt("version", 0);
        try (java.io.BufferedReader r = new java.io.BufferedReader(new java.io.FileReader(
                new File(getContext().getExternalFilesDir(null), "data_version.txt")))) {
            installed = Math.max(installed, Integer.parseInt(r.readLine().trim()));
        } catch (Exception ignored) {
        }
        if (UnzipConfig.version_client > installed) {
            Toasty.info(getContext(), "دیتا: سرور " + UnzipConfig.version_client + " / گوشی " + installed, Toasty.LENGTH_LONG).show();
            UnzipConfig.LoadType = 5;
            startActivity(new Intent(getContext(), LoadActivity.class));
            getActivity().finish();
            return;
        }
'''
s, n = re.subn(r'(public void StartCallBackGame\(\)\s*\{)', lambda m: m.group(1) + check, s)
assert n == 1, "StartCallBackGame not found"
open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
print("OK: data download patch")
