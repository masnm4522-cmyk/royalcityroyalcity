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

# ---------- 3) vehicle pool: 110 -> 255 (max possible with a 1-byte immediate) ----------
# libGTASA's vehicle pool holds only 110 vehicles. This server streams 150-290 vehicles around the spawn,
# CPool::New() returns NULL when the pool is full and CEntity::CEntity() then writes to NULL+0x14
# (crash_log: SIGSEGV fault 0x14, libGTASA+0x3AB970, caller libGTASA+0x390D61).
p = ROOT + "/game/patches.cpp"
s = rd(p)
marker = "// Object pool (old: 350, new: 2992)"
assert s.count(marker) == 1, "object pool marker not found"
nl = "\r\n" if "\r\n" in s else "\n"
veh = (
    "// Vehicle pool (old: 110, new: 255)\n"
    "\tWriteMemory(g_libGTASA + 0x3AF324, (uintptr_t)\"\\x41\\xF6\\xD8\\x50\\xC0\\xF2\\x0A\\x00\", 8); // MOVW R0, #0x1DD8 | MOVT R0, #0xA (255 * 0xA28)\n"
    "\tWriteMemory(g_libGTASA + 0x3AF332, (uintptr_t)\"\\xFF\\x20\", 2); // MOVS R0, #0xFF\n"
    "\tWriteMemory(g_libGTASA + 0x3AF338, (uintptr_t)\"\\xFF\\x22\", 2); // MOVS R2, #0xFF\n"
    "\tWriteMemory(g_libGTASA + 0x3AF364, (uintptr_t)\"\\xFF\\x2B\", 2); // CMP  R3, #0xFF\n"
    "\n\t"
).replace("\n", nl)
s = s.replace(marker, veh + marker, 1)
wr(p, s)
print("vehicle pool 110 -> 255: OK")
