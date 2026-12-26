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

# ---------- 8) IKChain_c::Update on a broken chain ----------
# crash_log_5edd07.log: SIGSEGV fault 0x0 at libGTASA+0x462888 = IKChain_c::Update(float): `ldr r0, [entries + (count-1)*4]`
# with entries == NULL (count == 1). An inverse-kinematics chain (look-at / arm IK of a ped) that was never fully set up or
# was freed is still being updated, here right after getting into somebody else's car. Skip such chains.
p = ROOT + "/game/hooks.cpp"
s = rd(p)
crlf = "\r\n" in s
s = s.replace("\r\n", "\n")
marker = "void MainMenu_OnStartSAMP()"
assert s.count(marker) == 1, "MainMenu_OnStartSAMP not found"
defs = (
    "void (*IKChain_Update)(uintptr_t thiz, float dt);\n"
    "void IKChain_Update_hook(uintptr_t thiz, float dt)\n"
    "{\n"
    "\tif (!thiz) return;\n"
    "\tif (*(uintptr_t*)(thiz + 0x8) == 0) return;   // no ped / anim data\n"
    "\tif (*(uintptr_t*)(thiz + 0x10) == 0) return;  // entries array is NULL (this crash)\n"
    "\tif (*(int*)(thiz + 0xC) <= 0) return;         // no entries\n"
    "\tIKChain_Update(thiz, dt);\n"
    "}\n\n"
)
s = s.replace(marker, defs + marker, 1)
anchor = "SetUpHook(g_libGTASA+0x533184, (uintptr_t)CFont_GetNextSpace_hook, (uintptr_t*)&CFont_GetNextSpace);"
assert s.count(anchor) == 1, "GetNextSpace hook line not found (patch 4 must run first)"
s = s.replace(anchor, anchor + "\n\tSetUpHook(g_libGTASA+0x462858, (uintptr_t)IKChain_Update_hook, (uintptr_t*)&IKChain_Update);", 1)
wr(p, s.replace("\n", "\r\n") if crlf else s)
print("IKChain_c::Update guard: OK")

# ---------- 9) voice: auto-detect the voice-server port ----------
# The client only tried (game port + 2). Now it tries ~40 ports around the game port at the same time
# (one ENet host, many peers), keeps the first one that answers and reuses it for reconnects.
p = ROOT + "/voice/CENetClient.cpp"
s = rd(p)
crlf = "\r\n" in s
s = s.replace("\r\n", "\n")
old = "\t\t10 /* only allow 1 outgoing connection */,"
assert s.count(old) == 1, "enet_host_create peer count not found"
s = s.replace(old, "\t\t48 /* peers: voice port auto-detect tries many ports at once */,", 1)
fn_re = re.compile(r'bool CENetClient::Connect\(const char\* szHost, enet_uint16 port, uint32_t playerId\)\s*\{.*?\n\}', re.S)
assert len(fn_re.findall(s)) == 1, "CENetClient::Connect not found once"
new_fn = r'''static int g_iVoiceGoodPort = 0;   // port that answered last time
static int g_iVoiceFailCount = 0;

bool CENetClient::Connect(const char* szHost, enet_uint16 port, uint32_t playerId)
{
	m_bConnected = false;
	m_LastError = E_OK;
	ENetEvent event;

	ENetAddress base;
	enet_address_set_host(&base, szHost);

	// candidate ports: last working one, the default (game port + 2), then a range around the game port
	enet_uint16 cand[48];
	ENetPeer* peers[48];
	int n = 0;
	auto addPort = [&](int p) {
		if (p <= 0 || p > 65535 || n >= 48) return;
		for (int i = 0; i < n; i++) if (cand[i] == p) return;
		cand[n++] = (enet_uint16)p;
	};
	if (g_iVoiceGoodPort) addPort(g_iVoiceGoodPort);
	addPort(port);
	if (!g_iVoiceGoodPort && g_iVoiceFailCount < 5)
	{
		int game = (int)port - 2;
		for (int d = 1; d <= 30; d++) addPort(game + d);
		for (int d = 1; d <= 10; d++) addPort(game - d);
	}

	for (int i = 0; i < n; i++)
	{
		ENetAddress address = base;
		address.port = cand[i];
		peers[i] = enet_host_connect(m_pClient, &address, 255, playerId);
	}

	/* Wait up to 5 seconds for any of the attempts to succeed. */
	ENetPeer* pConnected = nullptr;
	for (int t = 0; t < 100 && !pConnected; t++)
	{
		while (enet_host_service(m_pClient, &event, 50) > 0)
		{
			if (event.type == ENET_EVENT_TYPE_CONNECT)
			{
				pConnected = event.peer;
				break;
			}
			if (event.type == ENET_EVENT_TYPE_RECEIVE)
			{
				enet_packet_destroy(event.packet);
			}
		}
	}

	for (int i = 0; i < n; i++)
	{
		if (peers[i] && peers[i] != pConnected)
		{
			enet_peer_reset(peers[i]);
		}
	}

	if (pConnected)
	{
		m_pPeer = pConnected;
		m_bConnected = true;
		g_iVoiceGoodPort = (int)pConnected->address.port;
		g_iVoiceFailCount = 0;
		Log("Voice server found on port %d", g_iVoiceGoodPort);
		enet_host_flush(m_pClient);
		return true;
	}

	g_iVoiceFailCount++;
	Log("Could not connect to voice-server");
	m_pPeer = nullptr;
	m_bConnected = false;
	return false;
}'''
s = fn_re.sub(lambda m: new_fn, s, count=1)
wr(p, s.replace("\n", "\r\n") if crlf else s)
print("voice port auto-detect: OK")

# ---------- 10) SampVoice (replaces the launcher's own voice chat) ----------
import os, shutil
shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "svp_glue.cpp"), ROOT + "/svp_glue.cpp")

def edit(path, old, new, count=1):
    p = ROOT + path
    s = rd(p)
    assert s.count(old) == count, "%s: %r found %d times" % (path, old, s.count(old))
    wr(p, s.replace(old, new))

# old voice off: no object, no mic button, no status dot
edit("/net/netrpc.cpp", "pVoice = new CVoiceChatClient();", "pVoice = nullptr;")
edit("/net/netrpc.cpp", "if (g_IsVoiceServer())", "if (pVoice && g_IsVoiceServer())")
p = ROOT + "/gui/gui.cpp"
s = rd(p)
s, n = re.subn(r'(bool g_IsVoiceServer\(\)\s*\{\s*return )true;', r'\1false;', s)
assert n == 1, "g_IsVoiceServer not found"
assert s.count("CDebugInfo::Draw();") == 1
s = s.replace("CDebugInfo::Draw();", "SvpDrawButtons();\n\tCDebugInfo::Draw();")
assert s.count("bool g_IsVoiceServer()") == 1
s = s.replace("bool g_IsVoiceServer()", "void SvpDrawButtons();\nbool g_IsVoiceServer()")
wr(p, s)

p = ROOT + "/net/netgame.cpp"
s = rd(p)
assert s.count("void CNetGame::Process()") == 1
s = s.replace("void CNetGame::Process()",
    "void SvpJoin(RakNet::BitStream& bs, const char* host, int port);\n"
    "bool SvpPacket(const uint8_t* data, uint32_t size);\n"
    "void SvpFrame();\nvoid SvpDisconnect();\n"
    "void CNetGame::Process()")
s, n = re.subn(r'(void CNetGame::Process\(\)\s*\{)', r'\1\n\tSvpFrame();', s)
assert n == 1
s, n = re.subn(r'(packetIdentifier = GetPacketID\(pkt\);)',
    r'\1\n\t\tif (SvpPacket((const uint8_t*)pkt->data, pkt->length)) { m_pRakClient->DeallocatePacket(pkt); continue; }', s)
assert n == 1, "packet loop not found"
assert s.count("m_pRakClient->RPC(&RPC_ClientJoin,") == 1
s = s.replace("m_pRakClient->RPC(&RPC_ClientJoin,", "SvpJoin(bsSend, m_szHostOrIp, m_iPort);\n\tm_pRakClient->RPC(&RPC_ClientJoin,")
for call in ("if(pVoice) pVoice->FullDisconnect();", "if(pVoice) pVoice->Disconnect();"):
    assert s.count(call) == 1, call
    s = s.replace(call, "SvpDisconnect();\n\t" + call)
wr(p, s)
print("SampVoice mobile SDK: OK")

# ---------- 11) Royal City name + nicknames with [ ] ----------
for path, old, new in (("/net/netgame.cpp", "Brilliant Mobile Started..", "Royal City Started.."),
                       ("/net/netrpc.cpp", "Brilliant Mobile", "Royal City")):
    edit(path, old, new)
# the settings reader treated [ ] inside a value as a new section
edit("/vendor/ini/config.cpp", "switch(c) {",
     "if (state == Value && (c == '[' || c == ']')) {\n"
     "            for(;spaces > 0; spaces--) buf[position++] = ' ';\n"
     "            buf[position++] = c;\n"
     "            continue;\n"
     "        }\n"
     "        switch(c) {")
print("Royal City name + [ ] nicknames: OK")

# ---------- 12) MoveObject / StopObject (doors, gates, elevators) ----------
def sub1(path, pattern, repl):
    p = ROOT + path
    s, n = re.subn(pattern, lambda m: repl(m), rd(p), count=1)
    assert n == 1, "%s: %s not found" % (path, pattern)
    wr(p, s)

sub1("/game/object.h", r"void InstantRotate\(float x, float y, float z\);",
     lambda m: m.group(0) + "\n\tvoid StartMove(VECTOR from, VECTOR to, float speed, VECTOR rot);\n"
                            "\tVECTOR m_vecCur, m_vecTo, m_vecCurRot, m_vecRotStep;")
sub1("/game/object.cpp", r"void CObject::InstantRotate\(float x, float y, float z\)\s*\{",
     lambda m: m.group(0) + "\n\tm_vecCurRot.X = x; m_vecCurRot.Y = y; m_vecCurRot.Z = z;")
sub1("/game/object.cpp", r"void CObject::SetPos\(float x, float y, float z\)\s*\{",
     lambda m: m.group(0) + "\n\tm_byteMoving = 0;")
sub1("/game/object.cpp", r"void CObject::Process\(float fElapsedTime\)\s*\{",
     lambda m: m.group(0) + r'''
	if ((m_byteMoving & 1) && GamePool_Object_GetAt(m_dwGTAId))
	{
		float dx = m_vecTo.X - m_vecCur.X, dy = m_vecTo.Y - m_vecCur.Y, dz = m_vecTo.Z - m_vecCur.Z;
		float left = (float)sqrt(dx * dx + dy * dy + dz * dz);
		float step = m_fMoveSpeed * fElapsedTime;
		float k = (left <= step || left < 0.001f) ? 1.0f : step / left;
		m_vecCur.X += dx * k; m_vecCur.Y += dy * k; m_vecCur.Z += dz * k;
		ScriptCommand(&put_object_at, m_dwGTAId, m_vecCur.X, m_vecCur.Y, m_vecCur.Z);
		InstantRotate(m_vecCurRot.X + m_vecRotStep.X * k, m_vecCurRot.Y + m_vecRotStep.Y * k,
			m_vecCurRot.Z + m_vecRotStep.Z * k);
		m_vecRotStep.X *= 1.0f - k; m_vecRotStep.Y *= 1.0f - k; m_vecRotStep.Z *= 1.0f - k;
		if (k >= 1.0f) m_byteMoving = 0;
	}
''')
sub1("/game/object.cpp", r"void CObject::MoveTo\(float X, float Y, float Z, float speed\)",
     lambda m: r'''static float ShortTurn(float from, float to)
{
	float d = fmodf(to - from, 360.0f);
	if (d > 180.0f) d -= 360.0f;
	if (d < -180.0f) d += 360.0f;
	return d;
}

void CObject::StartMove(VECTOR from, VECTOR to, float speed, VECTOR rot)
{
	SetPos(from.X, from.Y, from.Z);
	m_vecCur = from;
	m_vecTo = to;
	m_fMoveSpeed = speed;
	m_vecRotStep.X = m_vecRotStep.Y = m_vecRotStep.Z = 0.0f;
	if (rot.X > -999.0f)	// -1000 = keep rotation
	{
		m_vecRotStep.X = ShortTurn(m_vecCurRot.X, rot.X);
		m_vecRotStep.Y = ShortTurn(m_vecCurRot.Y, rot.Y);
		m_vecRotStep.Z = ShortTurn(m_vecCurRot.Z, rot.Z);
	}
	m_byteMoving = 1;
}

''' + m.group(0))

sub1("/net/scriptrpc.cpp", r"void ScrSetObjectRotation\(RPCParameters\* rpcParams\)",
     lambda m: r'''static int RPC_MoveObjectId = 99;
static int RPC_StopObjectId = 122;

void ScrMoveObject(RPCParameters* rpcParams)
{
	RakNet::BitStream bs((unsigned char*)rpcParams->input, (rpcParams->numberOfBitsOfData / 8) + 1, false);
	uint16_t id;
	VECTOR from, to, rot;
	float speed;
	bs.Read(id);
	bs.Read((char*)&from, sizeof(VECTOR));
	bs.Read((char*)&to, sizeof(VECTOR));
	bs.Read(speed);
	bs.Read((char*)&rot, sizeof(VECTOR));
	CObject* pObject = pNetGame->GetObjectPool()->GetAt(id);
	if (pObject) pObject->StartMove(from, to, speed, rot);
}

void ScrStopObject(RPCParameters* rpcParams)
{
	RakNet::BitStream bs((unsigned char*)rpcParams->input, (rpcParams->numberOfBitsOfData / 8) + 1, false);
	uint16_t id;
	bs.Read(id);
	CObject* pObject = pNetGame->GetObjectPool()->GetAt(id);
	if (pObject) pObject->m_byteMoving = 0;
}

''' + m.group(0))
sub1("/net/scriptrpc.cpp", r"pRakClient->RegisterAsRemoteProcedureCall\(&RPC_ScrSetObjectRotation, ScrSetObjectRotation\);",
     lambda m: m.group(0) + "\n\tpRakClient->RegisterAsRemoteProcedureCall(&RPC_MoveObjectId, ScrMoveObject);"
                            "\n\tpRakClient->RegisterAsRemoteProcedureCall(&RPC_StopObjectId, ScrStopObject);")
sub1("/net/scriptrpc.cpp", r"pRakClient->UnregisterAsRemoteProcedureCall\(&RPC_ScrSetObjectRotation\);",
     lambda m: m.group(0) + "\n\tpRakClient->UnregisterAsRemoteProcedureCall(&RPC_MoveObjectId);"
                            "\n\tpRakClient->UnregisterAsRemoteProcedureCall(&RPC_StopObjectId);")
print("MoveObject / StopObject: OK")

# ---------- 14) passenger: no kick on exit, and a boarding button ----------
# while getting out the seat is unknown (-1 -> 255) and the server kicks for that
edit("/net/localplayer.cpp", "psSync.byteSeatFlags = m_pPlayerPed->GetVehicleSeatID();",
     "psSync.byteSeatFlags = m_pPlayerPed->GetVehicleSeatID();\n"
     "	if (psSync.byteSeatFlags < 1 || psSync.byteSeatFlags > 7) return;")

BUTTON = r"""static void DrawPassengerButton()
{
	if (!pNetGame || !pNetGame->GetPlayerPool() || !pNetGame->GetVehiclePool()) return;
	CLocalPlayer* pLocal = pNetGame->GetPlayerPool()->GetLocalPlayer();
	if (!pLocal || !pLocal->GetPlayerPed()) return;
	if (pLocal->GetPlayerPed()->IsInVehicle() || pLocal->GetPlayerPed()->IsAPassenger()) return;
	CVehiclePool* pPool = pNetGame->GetVehiclePool();
	VEHICLEID id = pPool->FindNearestToLocalPlayerPed();
	if (id >= MAX_VEHICLES || !pPool->GetSlotState(id) || !pPool->GetAt(id)) return;
	if (pPool->GetAt(id)->GetDistanceFromLocalPlayerPed() >= 4.0f) return;

	ImGuiIO& io = ImGui::GetIO();
	float s = io.DisplaySize.y * 0.12f;
	ImGui::SetNextWindowPos(ImVec2(io.DisplaySize.x * 0.80f, io.DisplaySize.y * 0.58f));
	ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0, 0, 0, 0));
	ImGui::Begin("##passenger", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize |
		ImGuiWindowFlags_AlwaysAutoResize);
	if (ImGui::InvisibleButton("##seat", ImVec2(s, s))) pLocal->HandlePassengerEntryEx();
	ImVec2 p = ImGui::GetItemRectMin();
	ImVec2 c(p.x + s * 0.5f, p.y + s * 0.5f);
	ImDrawList* dl = ImGui::GetWindowDrawList();
	ImU32 white = IM_COL32(255, 255, 255, 255), black = IM_COL32(0, 0, 0, 255);
	dl->AddCircleFilled(c, s * 0.48f, black, 40);
	dl->AddCircleFilled(c, s * 0.43f, white, 40);
	// seated passenger: head, back, legs and the seat
	dl->AddCircleFilled(ImVec2(c.x - s * 0.06f, c.y - s * 0.22f), s * 0.085f, black, 20);
	dl->AddLine(ImVec2(c.x - s * 0.08f, c.y - s * 0.09f), ImVec2(c.x - s * 0.04f, c.y + s * 0.11f), black, s * 0.11f);
	dl->AddLine(ImVec2(c.x - s * 0.04f, c.y + s * 0.11f), ImVec2(c.x + s * 0.15f, c.y + s * 0.11f), black, s * 0.09f);
	dl->AddLine(ImVec2(c.x + s * 0.15f, c.y + s * 0.11f), ImVec2(c.x + s * 0.19f, c.y + s * 0.27f), black, s * 0.08f);
	dl->AddLine(ImVec2(c.x - s * 0.20f, c.y - s * 0.12f), ImVec2(c.x - s * 0.15f, c.y + s * 0.21f), black, s * 0.06f);
	dl->AddLine(ImVec2(c.x - s * 0.15f, c.y + s * 0.21f), ImVec2(c.x + s * 0.07f, c.y + s * 0.21f), black, s * 0.06f);
	ImGui::End();
	ImGui::PopStyleColor();
}

"""
edit("/gui/gui.cpp", "void SvpDrawButtons();\n", BUTTON + "void SvpDrawButtons();\n")
edit("/gui/gui.cpp", "SvpDrawButtons();\n\tCDebugInfo::Draw();", "SvpDrawButtons();\n\tDrawPassengerButton();\n\tCDebugInfo::Draw();")
print("passenger button + exit fix: OK")

# ---------- 15) parked vehicles stay where the server put them ----------
# The empty vehicle fell / slid while its area was not loaded. Keep it at its spot
# until somebody uses it; after that keep it where it was last left.
edit("/net/netrpc.cpp", "void WorldVehicleAdd(RPCParameters *rpcParams)",
     "float g_vehRest[MAX_VEHICLES][4];\nbool g_vehUsed[MAX_VEHICLES];\nvoid WorldVehicleAdd(RPCParameters *rpcParams)")
edit("/net/netrpc.cpp", "bsData.Read((char *)&NewVehicle,sizeof(NEW_VEHICLE));",
     "bsData.Read((char *)&NewVehicle,sizeof(NEW_VEHICLE));\n"
     "	if (NewVehicle.VehicleID < MAX_VEHICLES)\n"
     "	{\n"
     "		float* r = g_vehRest[NewVehicle.VehicleID];\n"
     "		r[0] = NewVehicle.vecPos.X; r[1] = NewVehicle.vecPos.Y; r[2] = NewVehicle.vecPos.Z;\n"
     "		r[3] = NewVehicle.fRotation;\n"
     "		g_vehUsed[NewVehicle.VehicleID] = false;\n"
     "	}")

HOLD = r"""extern float g_vehRest[MAX_VEHICLES][4];
extern bool g_vehUsed[MAX_VEHICLES];
static void HoldParkedVehicle(CVehicle* pVehicle, int id)
{
	if (!pVehicle || !pVehicle->m_pVehicle || !GamePool_Vehicle_GetAt(pVehicle->m_dwGTAId)) return;
	int model = pVehicle->m_pVehicle->entity.nModelIndex;
	switch (model)	// trailers and trains move without a driver
	{
		case 435: case 450: case 584: case 591: case 606: case 607: case 608: case 610: case 611:
		case 449: case 537: case 538: case 569: case 570: case 590: return;
	}
	bool occupied = pVehicle->m_pVehicle->pDriver != 0;
	for (int i = 0; i < 7; i++)
		if (pVehicle->m_pVehicle->pPassengers[i]) occupied = true;

	float dist = pVehicle->GetDistanceFromLocalPlayerPed();
	CLocalPlayer* pLocal = pNetGame->GetPlayerPool()->GetLocalPlayer();
	bool bumped = pLocal && pLocal->GetPlayerPed() && pLocal->GetPlayerPed()->IsInVehicle() && dist < 7.0f;

	MATRIX4X4 m;
	pVehicle->GetMatrix(&m);
	float* r = g_vehRest[id];
	if (occupied || bumped) g_vehUsed[id] = true;
	if (occupied || (g_vehUsed[id] && dist < 50.0f))
	{
		r[0] = m.pos.X; r[1] = m.pos.Y; r[2] = m.pos.Z;
		r[3] = (float)atan2(-m.up.X, m.up.Y) * 57.29578f;
		return;
	}

	bool loaded = dist < 40.0f;	// near: let the wheels settle on the ground
	float dx = m.pos.X - r[0], dy = m.pos.Y - r[1], dz = m.pos.Z - r[2];
	bool broken = !g_vehUsed[id] && (dz < -0.45f || m.at.Z < 0.90f);	// half underground or tipped
	if (dx * dx + dy * dy > 0.25f || dz > 1.5f || dz < -1.5f || broken)
	{
		pVehicle->TeleportTo(r[0], r[1], r[2] + (broken ? 0.4f : 0.0f));
		ScriptCommand(&set_car_z_angle, pVehicle->m_dwGTAId, r[3]);
	}
	VECTOR v;
	pVehicle->GetMoveSpeedVector(&v);
	v.X = 0.0f; v.Y = 0.0f;
	if (!loaded) v.Z = 0.0f;
	pVehicle->SetMoveSpeedVector(v);
	v.Z = 0.0f;
	pVehicle->SetTurnSpeedVector(v);
}

"""
edit("/net/vehiclepool.cpp", "void CVehiclePool::Process()", HOLD + "void CVehiclePool::Process()")
p = ROOT + "/net/vehiclepool.cpp"
s = rd(p)
head, tail = s.split("void CVehiclePool::Process()", 1)
assert tail.count("pVehicle = m_pVehicles[x];") >= 1
tail = tail.replace("pVehicle = m_pVehicles[x];", "pVehicle = m_pVehicles[x];\n			HoldParkedVehicle(pVehicle, x);", 1)
wr(p, head + "void CVehiclePool::Process()" + tail)
if '#include <math.h>' not in rd(p):
    wr(p, "#include <math.h>\n" + rd(p))

# the server moving a vehicle moves its parking spot too
edit("/net/scriptrpc.cpp", "void ScrSetVehiclePos(RPCParameters *rpcParams)",
     "extern float g_vehRest[MAX_VEHICLES][4];\nextern bool g_vehUsed[MAX_VEHICLES];\nvoid ScrSetVehiclePos(RPCParameters *rpcParams)")
edit("/net/scriptrpc.cpp", "pNetGame->GetVehiclePool()->GetAt(VehicleId)->TeleportTo(fX, fY, fZ);",
     "{\n"
     "			g_vehRest[VehicleId][0] = fX; g_vehRest[VehicleId][1] = fY; g_vehRest[VehicleId][2] = fZ;\n"
     "			g_vehUsed[VehicleId] = false;\n"
     "			pNetGame->GetVehiclePool()->GetAt(VehicleId)->TeleportTo(fX, fY, fZ);\n"
     "		}")
edit("/net/scriptrpc.cpp", "bsData.Read(fZAngle);\n", "bsData.Read(fZAngle);\n	if (VehicleId < MAX_VEHICLES) g_vehRest[VehicleId][3] = fZAngle;\n")
# another player driving it
edit("/net/remoteplayer.cpp", "void CRemotePlayer::StoreInCarFullSyncData(INCAR_SYNC_DATA *picSync, uint32_t dwTime)\n{",
     "extern bool g_vehUsed[MAX_VEHICLES];\nvoid CRemotePlayer::StoreInCarFullSyncData(INCAR_SYNC_DATA *picSync, uint32_t dwTime)\n{\n"
     "	if (picSync->VehicleID < MAX_VEHICLES) g_vehUsed[picSync->VehicleID] = true;")
print("parked vehicles stay in place: OK")

# ---------- 16) gold theme instead of blue ----------
THEME = r"""ImGui::StyleColorsDark();
	for (int c = 0; c < ImGuiCol_COUNT; c++)
	{
		ImVec4& v = style.Colors[c];
		if (v.z > v.x + 0.08f && v.z >= v.y)	// every blue shade -> gold, same brightness
		{
			float k = v.z;
			v = ImVec4(k * 0.86f, k * 0.65f, k * 0.12f, v.w);
		}
	}"""
edit("/gui/gui.cpp", "ImGui::StyleColorsDark();", THEME)

# ---------- 17) loading screen: ROYAL CITY letters fly together, gold bar ----------
LETTERS = r"""// stroke letters on a 4x6 grid
static void DrawLetter(ImDrawList* dl, char c, float x, float y, float u, ImU32 col, float t)
{
	static const char* R = "06 00,00 30 41 42 33 03,13 46";
	static const char* O = "10 30 41 45 36 16 05 01 10";
	static const char* Y = "00 23 40,23 26";
	static const char* A = "06 02 20 42 46,04 44";
	static const char* L = "00 06 46";
	static const char* C = "41 30 10 01 05 16 36 45";
	static const char* I = "10 30,20 26,16 36";
	static const char* T = "00 40,20 26";
	const char* p = c == 'R' ? R : c == 'O' ? O : c == 'Y' ? Y : c == 'A' ? A :
		c == 'L' ? L : c == 'C' ? C : c == 'I' ? I : T;
	ImVec2 last;
	bool have = false;
	while (*p)
	{
		if (*p == ',') { have = false; p++; continue; }
		if (*p == ' ') { p++; continue; }
		ImVec2 point(x + (p[0] - '0') * u, y + (p[1] - '0') * u);
		if (have) dl->AddLine(last, point, col, t);
		dl->AddCircleFilled(point, t * 0.5f, col, 10);
		last = point;
		have = true;
		p += 2;
	}
}

static void DrawRoyalCity(float percent)
{
	const char* word = "ROYAL CITY";
	ImGuiIO& io = ImGui::GetIO();
	float w = io.DisplaySize.x, h = io.DisplaySize.y;
	float u = w * 0.62f / (10 * 5.6f);
	float x0 = w * 0.5f - (9 * 5.6f * u + 4 * u) * 0.5f, y0 = h * 0.42f - 3 * u;
	ImDrawList* dl = ImGui::GetBackgroundDrawList();
	int letter = 0;
	for (int i = 0; word[i]; i++)
	{
		if (word[i] == ' ') continue;
		float k = (percent - letter * 9.0f) / 12.0f;	// one after another, done at ~84%
		if (k > 1.0f) k = 1.0f;
		if (k > 0.0f)
		{
			float left = (1.0f - k) * (1.0f - k);
			float dx = (letter % 2 ? 1.0f : -1.0f) * left * w * 0.35f;
			float dy = (letter % 3 == 0 ? -1.0f : 1.0f) * left * h * 0.45f;
			int alpha = (int)(255 * k);
			float x = x0 + i * 5.6f * u + dx, y = y0 + dy;
			DrawLetter(dl, word[i], x, y, u, IM_COL32(120, 85, 15, alpha), u * 1.5f);
			DrawLetter(dl, word[i], x, y, u, IM_COL32(232, 190, 70, alpha), u * 1.0f);
			DrawLetter(dl, word[i], x, y - u * 0.18f, u, IM_COL32(255, 236, 165, alpha), u * 0.3f);
		}
		letter++;
	}
}

"""
edit("/game/splashscreen.cpp", "void RenderSplashScreen()\n{\n\tRenderSplash();",
     LETTERS + "void RenderSplashScreen()\n{\n\tRenderSplash();")
edit("/game/splashscreen.cpp", "ImGui::NewFrame();\n",
     "ImGui::NewFrame();\n	DrawRoyalCity(*(float*)(g_libGTASA + 0x8F08C0));\n")
edit("/game/splashscreen.cpp", "color_scheme = 1;", "color_scheme = 0;")
edit("/game/splashscreen.cpp", "{ COLOR_BLACK,\tCOLOR_WHITE },", "{ COLOR_BLACK,	0xFF37AFD4 },")	# gold (ABGR)
edit("/game/splashscreen.cpp", "if (splashTexture)", "if (false)")
edit("/game/splashscreen.cpp", "rect.x2 = (RsGlobal->maximumWidth * 0.95f) * mult;",
     "rect.x2 = RsGlobal->maximumWidth * (0.05f + 0.90f * mult);")

# ---------- 18) no Russian text in game ----------
p = ROOT + "/CLocalisation.cpp"
s = rd(p)
texts = ["Connecting to the server...", "Joining the game", "The server closed the connection, join again",
         "Some files were modified, reinstall the client", "unused", "You are banned from this server",
         "Lost connection to the server, reconnecting...", "Network problem, reconnecting...", "The server is full"]
s, n = re.subn(r"(m_szMessages\[[^\n]*=\s*\{)[^}]*\}",
               lambda m: m.group(1) + "\n" + ",\n".join('\t"%s"' % t for t in texts) + "\n}", s)
assert n == 1, "message table not found"
# an old language file in the game data must not bring Russian back
s, n = re.subn(r"(void CLocalisation::Initialise\(const char\* szFile\)\s*\{)", r"\1\n\treturn;", s)
assert n == 1
wr(p, s)

def english(path, lines):
    p = ROOT + path
    raw = open(p, "rb").read()
    found = []
    def swap(m):
        found.append(1)
        return m.group(1) + b'"' + lines[min(len(found), len(lines)) - 1].encode() + b'"'
    raw = re.sub(rb'(Add(?:Debug|Info)Message\()"[^"\n]*[\x80-\xff][^"\n]*"', swap, raw)
    assert len(found) == len(lines), "%s: %d russian messages" % (path, len(found))
    open(p, "wb").write(raw)

english("/net/netgame.cpp", ["Wrong server password!"])
english("/net/netrpc.cpp", ["The server is restarting, please wait..", "CONNECTION CLOSED: bad nickname",
                            "A nickname is 3 to 20 characters", "Use only: a-z, A-Z, 0-9 _ [ ] ( )",
                            "Leave the game and change your name in the launcher"])
english("/game/hooks.cpp", ["Voice chat disconnected", "Voice chat disconnected"])
english("/voice/CVoiceChatClient.cpp", ["Voice chat disconnected"])

# ---------- 19) SetPlayerVelocity (was ignored) ----------
sub1("/net/scriptrpc.cpp", r"void ScrSetObjectRotation\(RPCParameters\* rpcParams\)",
     lambda m: r"""void ScrSetPlayerVelocity(RPCParameters* rpcParams)
{
	RakNet::BitStream bs((unsigned char*)rpcParams->input, (rpcParams->numberOfBitsOfData / 8) + 1, false);
	VECTOR v;
	bs.Read((char*)&v, sizeof(VECTOR));
	CLocalPlayer* pLocal = pNetGame->GetPlayerPool()->GetLocalPlayer();
	if (pLocal && pLocal->GetPlayerPed()) pLocal->GetPlayerPed()->SetMoveSpeedVector(v);
}

""" + m.group(0))
sub1("/net/scriptrpc.cpp", r"pRakClient->RegisterAsRemoteProcedureCall\(&RPC_ScrSetObjectRotation, ScrSetObjectRotation\);",
     lambda m: m.group(0) + "\n\tpRakClient->RegisterAsRemoteProcedureCall(&RPC_ScrSetPlayerVelocity, ScrSetPlayerVelocity);")
sub1("/net/scriptrpc.cpp", r"pRakClient->UnregisterAsRemoteProcedureCall\(&RPC_ScrSetObjectRotation\);",
     lambda m: m.group(0) + "\n\tpRakClient->UnregisterAsRemoteProcedureCall(&RPC_ScrSetPlayerVelocity);")
print("gold theme, loading screen, english texts, velocity: OK")
