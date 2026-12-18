# -*- coding: utf-8 -*-
# Fix: game shows the "Select server" panel (Brilliant RP | Phantom / Cullinan) and never joins the server.
# Cause: HomeFragment started GTASA without "ip"/"port" extras, so libsamp got IP = NULL.
# Run from repo root (the folder that contains "apk"), after unzip.
import re

SERVER_IP = "5.57.34.81"
SERVER_PORT = 7777

P = "apk/app/src/main/java/ru/red_catqueen/brilliantlauncher/fragment/HomeFragment.java"
s = open(P, encoding="utf-8", errors="surrogateescape", newline="").read()

old = "startActivity(new Intent(getActivity(), GTASA.class));"
assert s.count(old) == 1, "GTASA start line not found exactly once (already patched?)"

new = ('Intent gameIntent = new Intent(getActivity(), GTASA.class);\n'
       '                gameIntent.putExtra("ip", "%s");\n'
       '                gameIntent.putExtra("port", %d);\n'
       '                startActivity(gameIntent);') % (SERVER_IP, SERVER_PORT)

nl = "\r\n" if "\r\n" in s else "\n"
new = new.replace("\n", nl)
s = s.replace(old, new, 1)
open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
print("OK: ip/port extras added ->", SERVER_IP, SERVER_PORT)
