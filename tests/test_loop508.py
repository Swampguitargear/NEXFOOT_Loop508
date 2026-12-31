"""Runs the firmware's own session code (DAW mode with the Loop 508 additions) on a PC, with the hardware stubbed.

  python tests/test_loop508.py   (needs a C compiler, $CC or cc)
"""
import os
import re
import subprocess
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "apps/spp_and_le/examples/trans_data"
FUNCTIONS = """md400_daw_app_valid md400_daw_send_cc md400_daw_send_note md400_daw_pads_off md400_daw_combo_index md400_daw_gesture
md400_daw_reset_gestures md400_daw_enter md400_daw_leave md400_daw_host_lost md400_daw_host_alive md400_daw_host_touch
md400_daw_timer_tick md400_loop508_on md400_loop508_load md400_loop508_save_now md400_loop508_wait md400_loop508_view_get
md400_daw_edit_key md400_edit_key_event md400_daw_nb_mode md400_daw_nb_update md400_edit_key_short_timeout
md400_edit_key_release_short md400_edit_key_scan""".split()
HEAD = r"""
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#ifdef _MSC_VER
#define __attribute__(x)
#endif
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef int16_t s16;
#define BIT(n) (1u << (n))
static u32 now; static u8 sent[4096][2]; static int sents;
static u8 vm[256][32]; static int vm_len[256]; static int saves;
static u32 sys_timer_get_ms(void) { return now; }
static int syscfg_read(int id, void *d, int n) { if (vm_len[id] != n) return -1; memcpy(d, vm[id], n); return n; }
static int syscfg_write(int id, const void *d, int n) { memcpy(vm[id], d, n); vm_len[id] = n; saves++; return n; }
static void md400_send_usb_short(const u8 *m, u8 n) { (void)n; sent[sents][0] = m[1]; sent[sents++][1] = m[2]; }
static void ble_midi_tx_write_drop_on_full(const u8 *m, u8 n) { (void)m; (void)n; }
static u8 md400_ms32_get_encoder_value(u8 e) { (void)e; return 64; }
static u8 md400_board_power_is_softoff(void) { return 0; }
static u8 view_active, view_waiting, view_loop508, normal_ui, raw_key;
static void md400_display_daw_set_active(u8 a) { if (view_active != a) view_waiting = 0; view_active = a; }
static void md400_display_daw_set_waiting(u8 w) { view_waiting = w; }
static void md400_display_loop508_set(u8 on) { view_loop508 = on; }
static u8 md400_display_daw_can_cutoff(void) { return 0; }
static void md400_display_daw_reset(void) {}
static void md400_display_daw_app_name(const char *t) { (void)t; }
static u8 md400_display_daw_set_text(u8 f, const u8 *t, u8 n) { (void)t; (void)n; return f < 10; }
static u8 md400_display_daw_set_card(u8 c, u8 m, u16 k, u8 f) { (void)m; (void)k; (void)f; return c >= 1 && c <= 4; }
static void md400_display_daw_set_accent(u16 c) { (void)c; }
static void md400_led_sync(void) {}
static void md400_sync_ms32_encoder_runtime_values(void) {}
static void md400_ui_display_sync(void) { normal_ui++; }
static void md400_put_u14(u8 *p, u16 v) { p[0] = v & 127; p[1] = (v >> 7) & 127; }
static u8 md400_edit_key_raw_pressed(void) { return raw_key; }
static void (*timeout)(void *); static u32 timeout_at;
static u16 sys_timeout_add(void *p, void (*f)(void *), u32 ms) { (void)p; timeout = f; timeout_at = now + ms; return 1; }
static void sys_timeout_del(u16 t) { (void)t; timeout = 0; }
#define printf(...) ((void)0)
static struct { u8 source; } md400_nb_origin;
"""
MAIN = r"""
#undef printf
static int failed;
#define IS(got, want) do { int g_ = (int)(got), w_ = (int)(want); if (g_ != w_) { printf("line %d: %s is %d, expected %d\n", __LINE__, #got, g_, w_); failed = 1; } } while (0)
static int msgs; static u8 msg_kind;
static int md400_persist_submit(u8 m, u8 a, u8 b) { (void)a; (void)b; msgs++; msg_kind = m; if (m == MD400_PERSIST_MSG_LOOP508) md400_loop508_save_now(); return 0; }
static void md400_foot_mode_set(u8 m) { md400_foot_mode = m; }
static void md400_ui_event(u8 e) { if (e == MD400_EVENT_EDIT_DOUBLE) md400_foot_mode = md400_foot_mode == MD400_FOOT_MODE_MIDI ? MD400_FOOT_MODE_PEDAL : MD400_FOOT_MODE_MIDI; }
static void run(u32 ms) { u32 end = now + ms; while (now < end) { now += MD400_EDIT_KEY_SCAN_MS; md400_edit_key_scan(0);
    if (timeout && now >= timeout_at) { void (*f)(void *) = timeout; timeout = 0; f(0); }
    if (now % MD400_DAW_TICK_MS < MD400_EDIT_KEY_SCAN_MS) md400_daw_timer_tick(0); } }
static void press(u32 ms) { raw_key = 1; run(ms); raw_key = 0; run(60); }
static u8 reply[32], size;
static int mode(u8 on, u8 host) { u8 p[2]; p[0] = on; p[1] = host; memset(reply, 9, sizeof(reply)); return md400_daw_nb_mode(p, 2, reply, &size); }
static int update(u8 op, u8 a) { u8 p[2]; p[0] = op; p[1] = a; return md400_daw_nb_update(p, 2, reply, &size); }
static int count(u8 cc, u8 value) { int i, n = 0; for (i = 0; i < sents; ++i) n += sent[i][0] == cc && sent[i][1] == value; sents = 0; return n; }
static void alive(u32 ms) { u32 i; for (i = 0; i < ms; i += 1000) { update(3, 0); run(1000); } }
int main(void)
{
    /* Starts waiting, silent */
    md400_loop508_load(); md400_loop508_wait();
    IS(view_active, 1); IS(view_waiting, 1); IS(view_loop508, 1); sents = 0;
    md400_daw_gesture(MD400_EVENT_ENCODER_PRESS, 1); md400_daw_gesture(MD400_EVENT_ENCODER_RELEASE, 1); press(100); run(1000);
    IS(sents, 0); IS(update(3, 1), 0); IS(reply[0], 0);
    /* The app opens */
    IS(mode(1, 5), 0); IS(reply[0], 1); IS(size, 9); IS(reply[8], 0); IS(count(127, 127), 1); IS(view_waiting, 0); IS(view_loop508, 1);
    md400_daw_gesture(MD400_EVENT_ENCODER_PRESS, 2); IS(count(21, 127), 1); md400_daw_gesture(MD400_EVENT_ENCODER_RELEASE, 2); IS(count(21, 0), 1);
    alive(30000); IS(md400_loop508_on(), 1); IS(view_waiting, 0); sents = 0;
    /* EDIT answers at once, twice in a row too; the half is kept */
    raw_key = 1; run(100); raw_key = 0; run(80); IS(count(46, 127), 1); /* sooner than a double press could end */ press(60); IS(count(46, 127), 1); IS(md400_loop508_on(), 1);
    IS(update(6, 1), 0); IS(md400_loop508_half, 1); IS(saves, 1); IS(update(6, 1), 0); IS(saves, 1); IS(update(6, 2), MD400_NB_STATUS_BAD_VALUE);
    md400_loop508_half = 0; md400_loop508_load(); IS(md400_loop508_half, 1); IS(mode(1, 5), 0); IS(reply[8], 1);
    /* The app closes, or disappears: waiting again */
    sents = 0; IS(mode(0, 0), 0); IS(count(127, 1), 1); IS(view_waiting, 1); IS(view_active, 1); IS(mode(1, 5), 0); IS(view_waiting, 0);
    run(12000); IS(view_waiting, 1); IS(mode(1, 5), 0); sents = 0;
    /* Hold EDIT for 3 seconds: normal modes; the app cannot pull it back */
    raw_key = 1; run(2800); IS(view_active, 1); run(400); raw_key = 0; run(400); IS(view_active, 0); IS(count(127, 0), 1);
    alive(5000); IS(view_active, 0);
    /* Double-press EDIT: MIDI, PEDAL, Loop 508, live as the app is still there */
    press(60); press(60); run(400); IS(md400_foot_mode, MD400_FOOT_MODE_PEDAL); IS(view_active, 0); update(3, 0);
    press(60); press(60); run(400); IS(view_active, 1); IS(view_waiting, 0); IS(count(127, 127), 1);
    /* The same without the app: waiting, and it says so */
    raw_key = 1; run(3200); raw_key = 0; run(15000); IS(view_active, 0); sents = 0;
    if (md400_foot_mode != MD400_FOOT_MODE_PEDAL) { press(60); press(60); run(400); }
    press(60); press(60); run(400); IS(view_active, 1); IS(view_waiting, 1); IS(md400_foot_mode, MD400_FOOT_MODE_MIDI); IS(count(127, 1), 1);
    /* Other DAW hosts still work, with the cards; op 06 is not theirs */
    IS(mode(1, 0), 0); IS(view_loop508, 0); IS(view_waiting, 0); IS(update(6, 0), MD400_NB_STATUS_BAD_VALUE);
    IS(mode(1, 1), MD400_NB_STATUS_UNSUPPORTED); IS(mode(1, 7), MD400_NB_STATUS_UNSUPPORTED);
    run(12000); IS(view_active, 0); IS(mode(1, 5), 0); IS(view_loop508, 1); IS(view_active, 1);
    vm[MD400_VM_LOOP508_ID][1] = 7; md400_loop508_half = 0; md400_loop508_load(); IS(md400_loop508_half, 0); /* damaged */
    if (!failed) printf("Loop 508 session: all passed\n");
    return failed;
}
"""


def function(text, name):
    start = [m for m in re.finditer(r"^(?:static |void |u8 )[^\n;]*\b" + name + r"\([^;{]*\)\s*\{", text, re.M)][0].start()
    return text[start:text.index("\n}\n", start) + 3]


def test():
    text = (SOURCE / "ble_trans.c").read_text(encoding="utf-8").replace("\r\n", "\n")
    bodies = [function(text, n) for n in FUNCTIONS]
    names = set(re.findall(r"\bMD400_[A-Z0-9_]+\b", "\n".join(bodies) + MAIN))
    defines, done = [], set()
    while names - done:  # with the constants they are made of
        name = (names - done).pop()
        done.add(name)
        found = re.search(r"^#define " + name + r"[ \t]+(.+)$", text, re.M)
        if found:
            defines.append(found.group(0))
            names |= set(re.findall(r"\bMD400_[A-Z0-9_]+\b", found.group(1)))
    enums = [m.group(0) for m in re.finditer(r"^(?:typedef )?enum[^{;]*\{[^}]*\}[^;]*;", text, re.M)
             if set(re.findall(r"\bMD400_[A-Z0-9_]+\b", m.group(0))) & names]
    used = "\n".join(bodies) + MAIN
    state = [m.group(0) for m in re.finditer(r"^static (?:volatile )?(?:const )?(?:struct \w+ |\w+ )(\w+)(?:\[\w+\])*(?: = [^;]+)?;", text, re.M)
             if re.search(r"\b" + m.group(1) + r"\b", used) and m.group(1) != "md400_nb_origin"]
    app = re.search(r"^struct md400_daw_app \{.*?^\};", text, re.M | re.S).group(0)
    types = [m.group(0) for m in re.finditer(r"^typedef struct \{[^}]*\} (\w+);", text, re.M) if re.search(r"\b" + m.group(1) + r"\b", "\n".join(state))]
    prototypes = [b[:b.index("{")].rstrip() + ";" for b in bodies]
    extra = ["static int md400_persist_submit(u8 m, u8 a, u8 b);", "static void md400_foot_mode_set(u8 m);",
             "static void md400_ui_event(u8 e);", "u32 md400_usb_rx_limited_count;"]
    code = "\n".join([HEAD, *defines, *enums, app, *types, *state, *prototypes, *extra, *bodies, MAIN])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        (Path(folder) / "t.c").write_text(code, encoding="utf-8")
        exe = Path(folder) / "t.exe"
        subprocess.run([os.environ.get("CC", "cc"), "-Wall", f"-I{SOURCE}", "t.c", "-o", str(exe)], cwd=folder, check=True)
        subprocess.run([str(exe)], cwd=folder, check=True)


if __name__ == "__main__":
    test()
