# -*- coding: utf-8 -*-
# Native fixes for libsamp (run inside native/libs, i.e. the folder that contains "jni").
import re, sys
ROOT = sys.argv[1] if len(sys.argv) > 1 else "jni"

def rd(p):  return open(p, encoding="utf-8", errors="surrogateescape", newline="").read()
def wr(p, s): open(p, "w", encoding="utf-8", errors="surrogateescape", newline="").write(s)

# ---------- 1) voice chat: m_pPlayer is NULL when the microphone is not allowed ----------
p = ROOT + "/voice/CVoiceChatClient.cpp"
s = rd(p)
old = "if (m_pPlayer->recorderRecord && m_bCouldRecord)"
assert s.count(old) == 1, "voice Process() check not found"
s = s.replace(old, "if (m_bCouldRecord && m_pPlayer && m_pPlayer->recorderRecord)", 1)

old = "m_bCouldRecord = true;"
assert s.count(old) >= 1
s = s.replace(old, "m_bCouldRecord = true;\n\tm_pPlayer = nullptr;\n\tm_pEncoder = nullptr;\n\tm_bRecording = false;", 1)
wr(p, s)
print("voice chat null-pointer guard: OK")

# ---------- 2) crash handlers: write the log BEFORE calling the old (system) handler ----------
p = ROOT + "/main.cpp"
s = rd(p)
total = 0
for name in ("handler", "handler1", "handler2", "handler3"):
    m = re.search(r'void %s\(int signum, siginfo_t\s*\*\s*info, void\*\s*contextPtr\)\s*\{' % name, s)
    assert m, name + " not found"
    start = m.end()
    # end of function: next "\nvoid " at column 0
    nxt = s.find("\nvoid ", start)
    body = s[start:nxt]
    blk = re.search(r'\r?\n[ \t]*if \((act\d?_old)\.sa_sigaction\)\s*\{\s*\1\.sa_sigaction\(signum, info, contextPtr\);\s*\}', body)
    assert blk, name + ": old-handler block not found"
    call = blk.group(0)
    body2 = body.replace(call, "", 1)
    assert body2.count("exit(0);") == 1, name + ": exit(0) not found once"
    body2 = body2.replace("exit(0);", call.strip() + "\n\t\texit(0);", 1)
    s = s[:start] + body2 + s[nxt:]
    total += 1
wr(p, s)
print("crash handlers reordered:", total)
