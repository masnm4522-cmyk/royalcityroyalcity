# -*- coding: utf-8 -*-
# Royal City look (gold/black), no Brilliant name, free nicknames. Run from repo root, last fix step.
import glob, os, re, zipfile

M = "apk/app/src/main/"
zipfile.ZipFile("brand.zip").extractall(M + "res")

def rd(p): return open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
def wr(p, s): open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)

for p in glob.glob(M + "res/**/*.xml", recursive=True) + glob.glob(M + "java/**/*.java", recursive=True):
    s = old = rd(p)
    s = re.sub("(?i)#30ACFF", "#D4AF37", s)
    s = re.sub("(?i)#060D13", "#0B0907", s)
    for name in ("Brilliant Mobile", "Brilliant RolePlay", "Brilliant Roleplay", "BRILLIANT ROLEPLAY", "Brilliant RP"):
        s = s.replace(name, "Royal City")
    if s != old: wr(p, s)

def sub(p, pattern, new):
    s, n = re.subn(pattern, new, rd(p))
    assert n >= 1, "%s: %s not found" % (p, pattern)
    wr(p, s)

sub(M + "res/values/ic_launcher_background.xml", r"#[0-9A-Fa-f]{6}", "#080706")
for p in glob.glob(M + "res/values*/strings.xml"):
    wr(p, re.sub(r'(<string name="app_name">)[^<]*(</string>)', r"\1Royal City\2", rd(p)))
sub(M + "java/ru/red_catqueen/brilliantlauncher/activity/MainActivity.java", r"R\.drawable\.gif_load\b", "R.drawable.gif_bg_main")
sub("apk/app/build.gradle", r'(versionName\s+)"[^"]*"', r'\1"1.0"')
# nickname: letters, digits and the symbols SA-MP accepts, up to 20
sub(M + "res/layout/settings_view_one.xml", r'android:digits="[^"]*"',
    'android:digits="qwertyuiopasdfghjklzxcvbnmQWERTYUIOPASDFGHJKLZXCVBNM0123456789_[]()$@.="\\n        android:maxLength="20"')
print("OK: Royal City branding")
