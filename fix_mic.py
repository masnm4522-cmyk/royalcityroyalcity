# -*- coding: utf-8 -*-
# Fix: the launcher declares RECORD_AUDIO in the manifest but never ASKS for it at runtime,
# so Android keeps the microphone as "Not allowed" and the game's voice chat can't open the mic.
# Run from repo root (the folder that contains "apk"), AFTER fix_ip.py.
P = "apk/app/src/main/java/ru/red_catqueen/brilliantlauncher/fragment/HomeFragment.java"
s = open(P, encoding="utf-8", errors="surrogateescape", newline="").read()
nl = "\r\n" if "\r\n" in s else "\n"

# 1) Ask for the microphone right before the game starts
old = "startActivity(gameIntent);"
assert s.count(old) == 1, "startActivity(gameIntent); not found exactly once (run fix_ip.py first?)"
new = ("if (android.os.Build.VERSION.SDK_INT >= 23 && getContext() != null\n"
       "                        && androidx.core.content.ContextCompat.checkSelfPermission(getContext(), android.Manifest.permission.RECORD_AUDIO)\n"
       "                        != android.content.pm.PackageManager.PERMISSION_GRANTED) {\n"
       "                    pendingGameIntent = gameIntent;\n"
       "                    requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO}, 7001);\n"
       "                } else {\n"
       "                    startActivity(gameIntent);\n"
       "                }").replace("\n", nl)
s = s.replace(old, new, 1)

# 2) Field + callback: start the game after the user answers (allowed or not)
helper = ("    private Intent pendingGameIntent = null;\n\n"
          "    @Override\n"
          "    public void onRequestPermissionsResult(int requestCode, @androidx.annotation.NonNull String[] permissions, @androidx.annotation.NonNull int[] grantResults) {\n"
          "        super.onRequestPermissionsResult(requestCode, permissions, grantResults);\n"
          "        if (requestCode == 7001) {\n"
          "            Intent i = pendingGameIntent;\n"
          "            pendingGameIntent = null;\n"
          "            if (i != null) startActivity(i);\n"
          "        }\n"
          "    }\n\n").replace("\n", nl)
marker = "public void StartGameIntent()"
assert s.count(marker) == 1, "StartGameIntent not found exactly once"
s = s.replace(marker, helper + marker, 1)
open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
print("OK: microphone permission is now requested before the game starts")
