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

# ---- MainActivity: if the app process was restarted (static config is empty), go through Splash again ----
p = "apk/app/src/main/java/ru/red_catqueen/brilliantlauncher/activity/MainActivity.java"
s = read(p)
marker = "super.onCreate(savedInstanceState);"
assert s.count(marker) == 1, "MainActivity onCreate marker not found exactly once"
guard = marker + """
        if (ru.red_catqueen.brilliantlauncher.config.UnzipConfig.FileHashSamp == null) {
            startActivity(new android.content.Intent(this, SplashActivity.class));
            finish();
            return;
        }"""
s = s.replace(marker, guard, 1)
write(p, s)
print("restart guard added")

# ---- HomeFragment: if game data is missing, download + install it automatically when "Play" is pressed ----
p = BASE + "HomeFragment.java"
s = read(p)

helper = """    private boolean isGameDataInstalled() {
        try {
            File base = new File(Environment.getExternalStorageDirectory() + "/Android/data/" + UnzipConfig.game_app_name + "/files/");
            return new File(base, "texdb").isDirectory() && new File(base, "data").isDirectory() && new File(base, "audio").isDirectory();
        } catch (Exception e) {
            return false;
        }
    }

"""
pat_start_game = re.compile(r'public void StartGameIntent\(\)\s*\{')
assert len(pat_start_game.findall(s)) == 1, "StartGameIntent not found exactly once"
s = pat_start_game.sub(lambda m: helper + m.group(0), s, count=1)

pat_cb = re.compile(r'public void StartCallBackGame\(\)\s*\{')
assert len(pat_cb.findall(s)) == 1, "StartCallBackGame not found exactly once"
auto = """public void StartCallBackGame() {
        if (!isGameDataInstalled()) {
            float storageSize0 = new CheckSpaceStorage().megabytesAvailable();
            float sizeLite0 = UnzipConfig.SpaceAvailable;
            if (storageSize0 < sizeLite0) {
                new MaterialDialog.Builder(getContext())
                        .title(R.string.space_title)
                        .content(getString(R.string.space_body)
                                .replace("%n%", String.valueOf((int) sizeLite0))
                                .replace("%a%", String.valueOf((int) storageSize0)))
                        .cancelable(false)
                        .positiveText(R.string.ok)
                        .onPositive((materialDialog, dialogAction) -> materialDialog.dismiss()).show();
                return;
            }
            UnzipConfig.LoadType = 5;
            startActivity(new Intent(getContext(), LoadActivity.class));
            if (getActivity() != null) getActivity().finish();
            return;
        }"""
s = pat_cb.sub(lambda m: auto, s, count=1)
write(p, s)
print("auto data install added")

print("save patched:", n1, "| load patched:", n2, "| home patched:", n3)
if not (n1 == 1 and n2 == 1 and n3 == 1):
    raise SystemExit("PATCH FAILED")
