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

# ---------- 4) null-safe text measuring ----------
# crash_log_1.log: SIGSEGV fault 0x0 at libGTASA+0x53319A = CFont::GetNextSpace(NULL), called from
# CFont::GetStringWidth (libGTASA+0x5340B9). Some HUD/text code hands the font a NULL string.
# Hook both so a NULL string measures as empty instead of killing the game.
p = ROOT + "/game/hooks.cpp"
s = rd(p)
nl = "\r\n" if "\r\n" in s else "\n"
marker = "void MainMenu_OnStartSAMP()"
assert s.count(marker) == 1, "MainMenu_OnStartSAMP not found"
defs = (
    "float (*CFont_GetStringWidth)(uint16_t*, uint8_t, uint8_t, uint8_t);\n"
    "float CFont_GetStringWidth_hook(uint16_t* str, uint8_t a, uint8_t b, uint8_t c)\n"
    "{\n"
    "\tif(!str) return 0.0f;\n"
    "\treturn CFont_GetStringWidth(str, a, b, c);\n"
    "}\n\n"
    "uint16_t* (*CFont_GetNextSpace)(uint16_t*);\n"
    "uint16_t* CFont_GetNextSpace_hook(uint16_t* str)\n"
    "{\n"
    "\tif(!str) return str;\n"
    "\treturn CFont_GetNextSpace(str);\n"
    "}\n\n"
).replace("\n", nl)
s = s.replace(marker, defs + marker, 1)
anchor = "SetUpHook(g_libGTASA+0x4D3864, (uintptr_t)CText_Get_hook, (uintptr_t*)&CText_Get);"
assert s.count(anchor) == 1, "CText_Get SetUpHook not found"
hooks = (anchor + "\n"
    "\tSetUpHook(g_libGTASA+0x5340A4, (uintptr_t)CFont_GetStringWidth_hook, (uintptr_t*)&CFont_GetStringWidth);\n"
    "\tSetUpHook(g_libGTASA+0x533184, (uintptr_t)CFont_GetNextSpace_hook, (uintptr_t*)&CFont_GetNextSpace);").replace("\n", nl)
s = s.replace(anchor, hooks, 1)
wr(p, s)
print("null-safe CFont hooks: OK")

# ---------- 5) "doors: 255" must NOT lock the vehicle ----------
# SA-MP sends 255 (= -1, UNSET) for every param the script never set. CVehicle::SetDoorState() treated any
# non-zero value as "locked", so on this client every vehicle was locked (hooks.cpp: m_bDoorsLocked -> can't enter).
# Real SA-MP: 0 = unlocked, 1 = locked, -1/255 = leave unchanged. Same for lights/engine.
p = ROOT + "/net/scriptrpc.cpp"
s = rd(p)
st = s.index("void ScrVehicleParamsEx(RPCParameters* rpcParams)")
en = s.index("void ScrHaveSomeMoney", st)
body = s[st:en]
for call, var in (("SetDoorState(doors);", "doors"), ("SetEngineState(engine);", "engine"), ("SetLightsState(lights);", "lights")):
    assert body.count(call) == 1, call + " not found once"
    line_re = re.compile(r'([ \t]*)(pNetGame->GetVehiclePool\(\)->GetAt\(VehicleId\)->' + re.escape(call) + ')')
    assert line_re.search(body), call
    body = line_re.sub(lambda m: m.group(1) + "if (" + var + " <= 1) " + m.group(2), body, count=1)
s = s[:st] + body + s[en:]
wr(p, s)
print("vehicle params: 255 (unset) no longer locks doors: OK")

# ---------- 6) side panel: Tab first + arrow only; everything else appears when the arrow is pressed ----------
# Always visible:  [Tab] [>>]      After pressing the arrow:  [Alt] [F] [2] [H] [Y] [N] (+ G / L.Ctrl near a vehicle)
# F = KEY_SECONDARY_ATTACK (Enter/F), 2 = KEY_SUBMISSION (engine key), H = KEY_CTRL_BACK. Same keys as PC SA-MP.
# Tab opens the scoreboard (player list + count); tap outside it to close (existing scoreboard behaviour).
p = ROOT + "/scoreboard.cpp"
s = rd(p)
crlf = "\r\n" in s
s = s.replace("\r\n", "\n")
anchor = "void CScoreBoard::Toggle()"
assert s.count(anchor) == 1, "CScoreBoard::Toggle not found"
s = s.replace(anchor, "uint32_t g_dwScoreBoardClosedTick = 0;\n\n" + anchor, 1)
old = "    else\n    {\n        // Unfreeze player"
assert s.count(old) == 1, "scoreboard close branch not found"
s = s.replace(old, "    else\n    {\n        g_dwScoreBoardClosedTick = GetTickCount();\n        // Unfreeze player", 1)
wr(p, s.replace("\n", "\r\n") if crlf else s)

p = ROOT + "/gui/gui.cpp"
s = rd(p)
crlf = "\r\n" in s
s = s.replace("\r\n", "\n")
old = "extern CScoreBoard* pScoreBoard;"
assert s.count(old) == 1, "extern pScoreBoard not found once"
s = s.replace(old, old + "\nextern uint32_t g_dwScoreBoardClosedTick;", 1)

a0 = s.index('if (ImGui::Button(m_bKeysStatus ? "<<" : ">>", vecButSize))')
b0 = s.index("ImGui::End();", a0)
orig = s[a0:b0]
alt_start = orig.index('if (ImGui::Button("Alt", vecButSize))')
veh_start = orig.index("CVehiclePool* pVehiclePool = pNetGame->GetVehiclePool();")
veh_end = orig.index("if (m_bKeysStatus)", veh_start)
alt_raw = orig[alt_start:veh_start]
alt = alt_raw[:alt_raw.rindex("ImGui::SameLine();")].rstrip()
veh = orig[veh_start:veh_end].rstrip()
assert "HandlePassengerEntryEx" in veh and "KEY_WALK" in alt

block = (
    '// Tab is always first, the arrow second; everything else only after the arrow is pressed\n'
    '\t\tif (ImGui::Button("Tab", vecButSize))\n'
    '\t\t{\n'
    '\t\t\tif (pScoreBoard && !pScoreBoard->m_bToggle && GetTickCount() - g_dwScoreBoardClosedTick > 500 &&\n'
    '\t\t\t\tpNetGame->GetPlayerPool() && pNetGame->GetPlayerPool()->GetLocalPlayer())\n'
    '\t\t\t\tpScoreBoard->Toggle();\n'
    '\t\t}\n'
    '\n'
    '\t\tImGui::SameLine();\n'
    '\t\tif (ImGui::Button(m_bKeysStatus ? "<<" : ">>", vecButSize))\n'
    '\t\t\tm_bKeysStatus = !m_bKeysStatus;\n'
    '\n'
    '\t\tif (m_bKeysStatus)\n'
    '\t\t{\n'
    '\t\t\tImGui::SameLine();\n'
    '\t\t\t' + alt + '\n'
    '\n'
    '\t\t\tImGui::SameLine();\n'
    '\t\t\tif (ImGui::Button("F", vecButSize)) LocalPlayerKeys.bKeys[ePadKeys::KEY_SECONDARY_ATTACK] = true;\n'
    '\t\t\tImGui::SameLine();\n'
    '\t\t\tif (ImGui::Button("2", vecButSize)) LocalPlayerKeys.bKeys[ePadKeys::KEY_SUBMISSION] = true;\n'
    '\t\t\tImGui::SameLine();\n'
    '\t\t\tif (ImGui::Button("H", vecButSize)) LocalPlayerKeys.bKeys[ePadKeys::KEY_CTRL_BACK] = true;\n'
    '\t\t\tImGui::SameLine();\n'
    '\t\t\tif (ImGui::Button("Y", vecButSize)) LocalPlayerKeys.bKeys[ePadKeys::KEY_YES] = true;\n'
    '\t\t\tImGui::SameLine();\n'
    '\t\t\tif (ImGui::Button("N", vecButSize)) LocalPlayerKeys.bKeys[ePadKeys::KEY_NO] = true;\n'
    '\n'
    '\t\t\tImGui::SameLine();\n'
    '\t\t\t' + veh + '\n'
    '\t\t}\n'
    '\t\t'
)
s = s[:a0] + block + s[b0:]
wr(p, s.replace("\n", "\r\n") if crlf else s)

# 6c) on foot: send immediately when F / 2 / H / Y / N / Alt were pressed,
#     and make SendOnKeyFullSyncData() really send (it only consumed the key and sent nothing)
p = ROOT + "/net/localplayer.cpp"
s = rd(p)
old = "LocalPlayerKeys.bKeys[ePadKeys::KEY_CTRL_BACK])"
assert s.count(old) == 1, "immediate-send condition not found once"
s = s.replace(old, "LocalPlayerKeys.bKeys[ePadKeys::KEY_CTRL_BACK] || LocalPlayerKeys.bKeys[ePadKeys::KEY_SECONDARY_ATTACK] || LocalPlayerKeys.bKeys[ePadKeys::KEY_SUBMISSION])", 1)
fn_re = re.compile(r'void CLocalPlayer::SendOnKeyFullSyncData\(\)\s*\{.*?\r?\n\}', re.S)
assert len(fn_re.findall(s)) == 1, "SendOnKeyFullSyncData not found once"
s = fn_re.sub("void CLocalPlayer::SendOnKeyFullSyncData()" + nl + "{" + nl + "\tSendOnFootFullSyncData();" + nl + "}", s, count=1)
wr(p, s)
print("side panel F / 2 / H + key sending fix: OK")


# ---------- 7) CFont::PrintString(NULL) ----------
# crash_log_a953f3.log: SIGSEGV fault 0x0 at libGTASA+0x5353BA = CFont::PrintString(x, y, NULL), called from libsamp's own
# CFont__PrintString_hook. The HUD prints a vehicle name / label whose text is NULL (GXT table missing) the moment you
# get on a vehicle -> the game closes. Skip NULL strings, and never let CText::Get hand out NULL.
p = ROOT + "/game/hooks.cpp"
s = rd(p)
crlf = "\r\n" in s
s = s.replace("\r\n", "\n")
old = "void CFont__PrintString_hook(float x, float y, uint16_t* text)\n{\n"
assert s.count(old) == 1, "PrintString hook not found once"
s = s.replace(old, old + "\tif (!text) return;\n", 1)
old = "\treturn CText_Get(thiz, text);\n}"
assert s.count(old) == 1, "CText_Get hook return not found once"
s = s.replace(old,
    "\tuint16_t* pRes = CText_Get(thiz, text);\n"
    "\tif (!pRes)\n"
    "\t{\n"
    "\t\tstatic uint16_t s_gxtEmpty[4] = { 0, 0, 0, 0 };\n"
    "\t\treturn s_gxtEmpty;\n"
    "\t}\n"
    "\treturn pRes;\n}", 1)
wr(p, s.replace("\n", "\r\n") if crlf else s)
print("PrintString/CText::Get NULL guards: OK")
