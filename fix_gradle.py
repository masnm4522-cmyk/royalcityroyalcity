# -*- coding: utf-8 -*-
# Fix: Linux build fails with "Could not start ...\libs\compile.cmd" (task :app:compileLibs).
# The original project compiled native libs with a Windows .cmd script that is not in the repo.
# The ready-made .so files are already in app/src/main/jniLibs, so we just disable that step.
import re

P = "apk/app/src/main/build.gradle".replace("src/main/", "")
s = open(P, encoding="utf-8", errors="surrogateescape", newline="").read()

# 1) don't run compileLibs before build / don't copy libs from the missing folder afterwards
s, n1 = re.subn(r'^[ \t]*preBuild\.dependsOn compileLibs[ \t]*\r?\n', '', s, flags=re.M)
s, n2 = re.subn(r'^[ \t]*compileLibs\.finalizedBy\(copyLibBrilliant\)[ \t]*\r?\n', '', s, flags=re.M)

# 2) drop the Windows-path "copy result" step that runs after assemble
pat = re.compile(r'\r?\n[ \t]*variant\.assembleProvider\.configure \{ assemble ->.*?\r?\n[ \t]*\}[ \t]*(?=\r?\n\})', re.S)
s, n3 = pat.subn('', s)

open(P, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)
print("compileLibs dependency removed:", n1, n2, "| assemble copy step removed:", n3)
assert n1 == 1 and n2 == 1, "expected lines not found"
