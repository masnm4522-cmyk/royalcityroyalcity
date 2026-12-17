# -*- coding: utf-8 -*-
# Adds an in-app "game crash report" dialog to the launcher (run from repo root, after unzip).
import os

PKG_DIR = "apk/app/src/main/java/ru/red_catqueen/brilliantlauncher/"

JAVA = r'''package ru.red_catqueen.brilliantlauncher.other;

import android.annotation.TargetApi;
import android.app.Activity;
import android.app.ActivityManager;
import android.app.ApplicationExitInfo;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.DialogInterface;
import android.graphics.Typeface;
import android.os.Build;
import android.util.TypedValue;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import androidx.appcompat.app.AlertDialog;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Date;
import java.util.List;
import java.util.Locale;

public class CrashReporter {
    private static final String JAVA_CRASH_FILE = "last_java_crash.txt";
    private static final String PREFS = "crash_reporter";
    private static boolean installed = false;

    public static void install(Context context) {
        if (installed) {
            return;
        }
        installed = true;
        final Context app = context.getApplicationContext();
        final Thread.UncaughtExceptionHandler previous = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler(new Thread.UncaughtExceptionHandler() {
            @Override
            public void uncaughtException(Thread thread, Throwable throwable) {
                try {
                    StringWriter sw = new StringWriter();
                    throwable.printStackTrace(new PrintWriter(sw));
                    FileOutputStream out = new FileOutputStream(new File(app.getFilesDir(), JAVA_CRASH_FILE));
                    out.write(sw.toString().getBytes("UTF-8"));
                    out.close();
                } catch (Throwable ignored) {
                }
                if (previous != null) {
                    previous.uncaughtException(thread, throwable);
                }
            }
        });
    }

    public static void showIfAny(Activity activity) {
        try {
            if (activity == null || activity.isFinishing()) {
                return;
            }
            StringBuilder sb = new StringBuilder();
            File f = new File(activity.getFilesDir(), JAVA_CRASH_FILE);
            if (f.exists()) {
                sb.append("=== Java crash ===\n");
                sb.append(new String(readAll(new FileInputStream(f), 20000), "UTF-8"));
                sb.append("\n");
                f.delete();
            }
            if (Build.VERSION.SDK_INT >= 30) {
                appendExitInfo(activity, sb);
            }
            if (sb.length() == 0) {
                return;
            }
            show(activity, sb.toString());
        } catch (Throwable ignored) {
        }
    }

    @TargetApi(30)
    private static void appendExitInfo(Activity activity, StringBuilder sb) {
        try {
            ActivityManager am = (ActivityManager) activity.getSystemService(Context.ACTIVITY_SERVICE);
            List<ApplicationExitInfo> list = am.getHistoricalProcessExitReasons(activity.getPackageName(), 0, 1);
            if (list == null || list.isEmpty()) {
                return;
            }
            ApplicationExitInfo info = list.get(0);
            long last = activity.getSharedPreferences(PREFS, 0).getLong("last_ts", 0L);
            if (info.getTimestamp() <= last) {
                return;
            }
            activity.getSharedPreferences(PREFS, 0).edit().putLong("last_ts", info.getTimestamp()).apply();
            int r = info.getReason();
            String name;
            if (r == ApplicationExitInfo.REASON_EXIT_SELF) {
                name = "EXIT_SELF (app called exit)";
            } else if (r == ApplicationExitInfo.REASON_SIGNALED) {
                name = "SIGNALED (killed by signal)";
            } else if (r == ApplicationExitInfo.REASON_LOW_MEMORY) {
                name = "LOW_MEMORY";
            } else if (r == ApplicationExitInfo.REASON_CRASH) {
                name = "CRASH (java)";
            } else if (r == ApplicationExitInfo.REASON_CRASH_NATIVE) {
                name = "CRASH_NATIVE";
            } else if (r == ApplicationExitInfo.REASON_ANR) {
                name = "ANR";
            } else if (r == ApplicationExitInfo.REASON_INITIALIZATION_FAILURE) {
                name = "INITIALIZATION_FAILURE";
            } else {
                return;
            }
            sb.append("=== Last exit ===\n");
            sb.append("reason: ").append(name).append("\n");
            sb.append("status: ").append(info.getStatus()).append("\n");
            sb.append("description: ").append(info.getDescription()).append("\n");
            sb.append("time: ").append(new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date(info.getTimestamp()))).append("\n");
            sb.append("device: ").append(Build.MANUFACTURER).append(" ").append(Build.MODEL);
            sb.append(" / Android ").append(Build.VERSION.RELEASE).append(" (SDK ").append(Build.VERSION.SDK_INT).append(")\n");
            sb.append("abis: ").append(Arrays.toString(Build.SUPPORTED_ABIS)).append("\n");
            try {
                InputStream in = info.getTraceInputStream();
                if (in != null) {
                    List<String> lines = extractStrings(readAll(in, 400000));
                    sb.append("--- trace ---\n");
                    for (String line : lines) {
                        sb.append(line).append("\n");
                    }
                }
            } catch (Throwable ignored) {
            }
        } catch (Throwable ignored) {
        }
    }

    private static byte[] readAll(InputStream in, int max) throws Exception {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0 && bos.size() < max) {
            bos.write(buf, 0, n);
        }
        in.close();
        return bos.toByteArray();
    }

    private static List<String> extractStrings(byte[] data) {
        String[] keys = {".so", "dlopen", "abort", "signal", "sig", "samp", "gtasa", "error", "fail", "cannot", "not found", "fatal", "assert", "libc"};
        List<String> out = new ArrayList<String>();
        StringBuilder cur = new StringBuilder();
        for (int i = 0; i <= data.length; i++) {
            int b = i < data.length ? (data[i] & 0xff) : 0;
            if (b >= 32 && b < 127) {
                cur.append((char) b);
            } else {
                if (cur.length() >= 6) {
                    String s = cur.toString();
                    String low = s.toLowerCase(Locale.US);
                    for (String k : keys) {
                        if (low.contains(k)) {
                            if (s.length() > 160) {
                                s = s.substring(0, 160);
                            }
                            if (!out.contains(s)) {
                                out.add(s);
                            }
                            break;
                        }
                    }
                }
                cur.setLength(0);
            }
            if (out.size() >= 40) {
                break;
            }
        }
        return out;
    }

    private static void show(final Activity activity, final String text) {
        TextView tv = new TextView(activity);
        tv.setText(text);
        tv.setTextIsSelectable(true);
        tv.setTypeface(Typeface.MONOSPACE);
        tv.setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f);
        tv.setPadding(32, 24, 32, 24);
        ScrollView sv = new ScrollView(activity);
        sv.addView(tv);
        new AlertDialog.Builder(activity)
                .setTitle("گزارش کرش بازی")
                .setView(sv)
                .setPositiveButton("کپی", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                        cm.setPrimaryClip(ClipData.newPlainText("crash", text));
                        Toast.makeText(activity, "کپی شد", Toast.LENGTH_SHORT).show();
                    }
                })
                .setNegativeButton("بستن", null)
                .show();
    }
}
'''

with open(PKG_DIR + "other/CrashReporter.java", "w", encoding="utf-8", newline="") as f:
    f.write(JAVA)

p = PKG_DIR + "activity/MainActivity.java"
s = open(p, encoding="utf-8", errors="surrogateescape").read()
marker = "super.onCreate(savedInstanceState);"
assert s.count(marker) == 1, "onCreate marker not found exactly once"
inject = marker + """
        ru.red_catqueen.brilliantlauncher.other.CrashReporter.install(this);
        new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(new Runnable() {
            @Override
            public void run() {
                ru.red_catqueen.brilliantlauncher.other.CrashReporter.showIfAny(MainActivity.this);
            }
        }, 1500);"""
s = s.replace(marker, inject, 1)
open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
print("crash viewer added")
