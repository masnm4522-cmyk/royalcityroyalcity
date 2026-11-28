# -*- coding: utf-8 -*-
# Fixes: nickname not saved / not loaded in the launcher (run from repo root).
import re

BASE = "apk/app/src/main/java/ru/red_catqueen/brilliantlauncher/fragment/"

def read(p):
    return open(p, encoding="utf-8", errors="surrogateescape").read()

def write(p, s):
    open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)

INI = '''new File(Environment.getExternalStorageDirectory() + "/Android/data/" + UnzipConfig.game_app_name + "/files/SAMP/settings.ini")'''

# ---- SettingsFragment: save (create file if missing) + load name separately ----
p = BASE + "SettingsFragment.java"
s = read(p)

pat_save = re.compile(r'Wini ws = new Wini\(new File\(.+?\)\);\s*ws\.put\("client", "name", nickname\.getText\(\)\);')
new_save = '''File iniFile = ''' + INI + ''';
                    if (iniFile.getParentFile() != null) iniFile.getParentFile().mkdirs();
                    if (!iniFile.exists()) iniFile.createNewFile();
                    Wini ws = new Wini(iniFile);
                    ws.put("client", "name", nickname.getText().toString());'''
s, n1 = pat_save.subn(lambda m: new_save, s, count=1)

marker = "nickname.addTextChangedListener(new TextWatcher() {"
load_block = '''try {
            File iniLoad = ''' + INI + ''';
            if (iniLoad.exists()) {
                Wini wn = new Wini(iniLoad);
                String savedName = wn.get("client", "name", String.class);
                if (savedName != null) nickname.setText(savedName);
            }
        } catch (Exception e) {
            e.printStackTrace();
        }

        '''
n2 = s.count(marker)
s = s.replace(marker, load_block + marker, 1)
write(p, s)

# ---- HomeFragment: null-safe name check ----
p = BASE + "HomeFragment.java"
s = read(p)
s, n3 = re.subn(r'if \(nickname_ini\.equals\(""\)\)', 'if (nickname_ini == null || nickname_ini.trim().isEmpty())', s, count=1)
write(p, s)

print("save patched:", n1, "| load patched:", n2, "| home patched:", n3)
if not (n1 == 1 and n2 == 1 and n3 == 1):
    raise SystemExit("PATCH FAILED")
