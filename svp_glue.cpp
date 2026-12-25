// SampVoice (SampVoice Plus mobile SDK) <-> RoyalCity client
#include <dlfcn.h>
#include <string.h>
#include "main.h"
#include "game/game.h"
#include "net/netgame.h"
#include "vendor/imgui/imgui.h"
#pragma pack(push, 8)          // the module is built with -fpack-struct=1, the SDK is not
#include "svplus_mobile.h"
#pragma pack(pop)

extern CGame* pGame;
extern CNetGame* pNetGame;
void Log(const char*, ...);

#define SVP_FUNCS(X) X(svp_get_api_version) X(svp_create) X(svp_frame) X(svp_set_connected) \
    X(svp_build_join_rpc) X(svp_on_control_packet) X(svp_get_keys) X(svp_set_key_state)
#define DECL(n) static decltype(&n) p_##n = nullptr;
SVP_FUNCS(DECL)

static svp_session_t* g_svp = nullptr;
static bool g_joined = false;
static bool g_held[256];

static void cb_send(void*, const uint8_t* b, uint32_t n)
{
    if (pNetGame && pNetGame->GetRakClient())
        pNetGame->GetRakClient()->Send((const char*)b, (int)n, HIGH_PRIORITY, RELIABLE, 0);
}
static int32_t cb_camera(void*, float pos[3], float front[3], float up[3])
{
    if (!pGame || !pGame->GetCamera()) return 0;
    MATRIX4X4 m;
    pGame->GetCamera()->GetMatrix(&m);
    pos[0] = m.pos.X;  pos[1] = m.pos.Y;  pos[2] = m.pos.Z;
    front[0] = m.up.X; front[1] = m.up.Y; front[2] = m.up.Z;   // GTA: "up" row = forward
    up[0] = m.at.X;    up[1] = m.at.Y;    up[2] = m.at.Z;      // "at" row = world up
    return 1;
}
static int32_t ped_pos(CPlayerPed* ped, float pos[3])
{
    if (!ped) return 0;
    MATRIX4X4 m;
    ped->GetMatrix(&m);
    pos[0] = m.pos.X; pos[1] = m.pos.Y; pos[2] = m.pos.Z;
    return 1;
}
static int32_t cb_local(void*, float pos[3])
{
    if (!pNetGame || !pNetGame->GetPlayerPool() || !pNetGame->GetPlayerPool()->GetLocalPlayer()) return 0;
    return ped_pos(pNetGame->GetPlayerPool()->GetLocalPlayer()->GetPlayerPed(), pos);
}
static int32_t cb_player(void*, uint16_t id, float pos[3])
{
    if (!pNetGame || !pNetGame->GetPlayerPool()) return 0;
    CRemotePlayer* p = pNetGame->GetPlayerPool()->GetAt(id);
    return p ? ped_pos(p->GetPlayerPed(), pos) : 0;
}
static int32_t cb_vehicle(void*, uint16_t id, float pos[3])
{
    if (!pNetGame || !pNetGame->GetVehiclePool() || id >= MAX_VEHICLES) return 0;
    CVehicle* v = pNetGame->GetVehiclePool()->GetAt(id);
    if (!v) return 0;
    MATRIX4X4 m;
    v->GetMatrix(&m);
    pos[0] = m.pos.X; pos[1] = m.pos.Y; pos[2] = m.pos.Z;
    return 1;
}
static void* cb_bass(void*, const char* name)
{
    static void* h = dlopen("/data/data/com.brilliant.cr/lib/libbass.so", RTLD_NOW);
    return h ? dlsym(h, name) : nullptr;
}
static void cb_log(void*, int32_t, const char* msg) { Log("[svp] %s", msg); }

static bool SvpInit()
{
    static bool tried = false;
    if (tried) return g_svp != nullptr;
    tried = true;
    void* so = dlopen("libsvplus_mobile.so", RTLD_NOW);
    if (!so) { Log("[svp] load failed: %s", dlerror()); return false; }
#define LOAD(n) p_##n = (decltype(p_##n))dlsym(so, #n); if (!p_##n) { Log("[svp] missing " #n); return false; }
    SVP_FUNCS(LOAD)
    if (p_svp_get_api_version() != SVP_API_VERSION) { Log("[svp] wrong SDK version"); return false; }

    static svp_host_t host;
    memset(&host, 0, sizeof(host));
    host.struct_size = sizeof(host);
    host.send_control = cb_send;
    host.get_camera = cb_camera;
    host.get_local_ped_position = cb_local;
    host.get_player_position = cb_player;
    host.get_vehicle_position = cb_vehicle;
    host.get_bass_proc = cb_bass;
    host.log = cb_log;

    svp_config_t cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.struct_size = sizeof(cfg);
    cfg.sound_enable = 1;
    cfg.sound_volume = 100;
    cfg.local_volume = 100;
    cfg.global_volume = 100;
    cfg.micro_enable = 1;
    cfg.micro_gain = 100;
    cfg.micro_noise_suppress = 1;
    cfg.talk_mode = SVP_TALK_MODE_PUSH_TO_TALK;
    cfg.loud_guard = 1;
    cfg.voice_activation_sensitivity = 50;
    if (p_svp_create(&host, &cfg, &g_svp) != SVP_OK) { g_svp = nullptr; Log("[svp] create failed"); }
    return g_svp != nullptr;
}

void SvpDisconnect()
{
    if (g_svp) p_svp_set_connected(g_svp, 0);
    g_joined = false;
    memset(g_held, 0, sizeof(g_held));
}

// adds the SampVoice trailer to RPC ClientJoin
void SvpJoin(RakNet::BitStream& bs, const char* host, int port)
{
    SvpDisconnect();
    if (!SvpInit()) return;
    static uint8_t out[1024];
    uint32_t len = 0;
    int32_t off = -1;
    if (p_svp_build_join_rpc(g_svp, host, 0, (uint16_t)port, (const uint8_t*)bs.GetData(),
            (uint32_t)bs.GetNumberOfBitsUsed(), out, sizeof(out), &len, &off) != SVP_OK) return;
    bs.Reset();
    bs.Write((const char*)out, (int)len);
    g_joined = true;
    p_svp_set_connected(g_svp, 1);
}

bool SvpPacket(const uint8_t* data, uint32_t size)
{
    if (!g_joined || !size || data[0] != 222) return false;
    uint8_t used = 0;
    return p_svp_on_control_packet(g_svp, data, size, &used) == SVP_OK && used;
}

void SvpFrame() { if (g_svp) p_svp_frame(g_svp); }

// one button per key the server registered: tap = talk, tap again = stop
void SvpDrawButtons()
{
    if (!g_svp || !g_joined) return;
    uint8_t keys[16];
    uint32_t n = 0;
    uint64_t gen = 0;
    if (p_svp_get_keys(g_svp, keys, sizeof(keys), &n, &gen) != SVP_OK || !n) return;
    if (n > sizeof(keys)) n = sizeof(keys);

    ImGuiIO& io = ImGui::GetIO();
    float size = io.DisplaySize.y * 0.12f;
    ImGui::SetNextWindowPos(ImVec2(io.DisplaySize.x - size * 1.4f, io.DisplaySize.y * 0.36f));
    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0, 0, 0, 0));
    ImGui::Begin("##svp", nullptr, ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoResize |
        ImGuiWindowFlags_AlwaysAutoResize);
    for (uint32_t i = 0; i < n; i++)
    {
        uint8_t k = keys[i];
        char id[16];
        snprintf(id, sizeof(id), "##mic%d", k);
        if (ImGui::InvisibleButton(id, ImVec2(size, size)))
        {
            g_held[k] = !g_held[k];
            p_svp_set_key_state(g_svp, k, g_held[k] ? 1 : 0);
        }

        // round button with a microphone: white = off, red = talking
        ImVec2 p0 = ImGui::GetItemRectMin();
        ImVec2 c(p0.x + size * 0.5f, p0.y + size * 0.5f);
        float s = size;
        ImDrawList* dl = ImGui::GetWindowDrawList();
        ImU32 back = g_held[k] ? IM_COL32(210, 30, 30, 255) : IM_COL32(255, 255, 255, 255);
        ImU32 ink = g_held[k] ? IM_COL32(255, 255, 255, 255) : IM_COL32(0, 0, 0, 255);
        dl->AddCircleFilled(c, s * 0.48f, IM_COL32(0, 0, 0, 255), 40);
        dl->AddCircleFilled(c, s * 0.43f, back, 40);
        // capsule
        dl->AddRectFilled(ImVec2(c.x - s * 0.10f, c.y - s * 0.27f), ImVec2(c.x + s * 0.10f, c.y + s * 0.05f), ink, s * 0.10f);
        // holder, stem and base
        dl->PathArcTo(ImVec2(c.x, c.y - s * 0.04f), s * 0.17f, 0.0f, 3.14159f, 20);
        dl->PathStroke(ink, false, s * 0.045f);
        dl->AddLine(ImVec2(c.x, c.y + s * 0.13f), ImVec2(c.x, c.y + s * 0.23f), ink, s * 0.045f);
        dl->AddLine(ImVec2(c.x - s * 0.11f, c.y + s * 0.23f), ImVec2(c.x + s * 0.11f, c.y + s * 0.23f), ink, s * 0.045f);
        // key letter, so two buttons can be told apart
        if (n > 1 && ((k >= 'A' && k <= 'Z') || (k >= '0' && k <= '9')))
        {
            char letter[2] = { (char)k, 0 };
            dl->AddText(ImVec2(c.x + s * 0.20f, c.y - s * 0.28f), ink, letter);
        }
    }
    ImGui::End();
    ImGui::PopStyleColor();
}
