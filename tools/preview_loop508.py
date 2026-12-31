"""Draw the Loop 508 screens on a PC, with the firmware's own drawing code and font.

  python tools/preview_loop508.py OUTPUT_FOLDER   (needs Pillow and a C compiler, $CC or cc)
"""
import os
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image

SOURCE = Path(__file__).resolve().parents[1] / "apps/spp_and_le/examples/trans_data"
HEAD = """#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#ifdef _MSC_VER
#define __attribute__(x)
#endif
typedef uint8_t u8; typedef uint16_t u16;
#define BIT(n) (1u << (n))
#define MD400_LCD_HEIGHT 176
#define MD400_LCD_HW_SPI_ENABLE 1
static u8 md400_lcd_font_mixed_case; static u16 screen[320 * 176]; static int outside, bad; static long painted;
static void md400_lcd_fill_rect(int x, int y, int w, int h, u16 c)
{ int i, j; if (w < 1 || h < 1) outside++; painted += w * h; for (j = y; j < y + h; ++j) for (i = x; i < x + w; ++i)
  if (i < 0 || i > 319 || j < 0 || j > 175) outside++; else screen[j * 320 + i] = c; }
static const u8 *md400_lcd_font5x7(char ch);
static void md400_lcd_blit_glyph(u16 x, u16 y, char ch, u8 scale, u16 fg, u16 bg)
{ const u8 *r = md400_lcd_font5x7(ch); int i, j; for (j = 0; j < 7; ++j) for (i = 0; i < 5; ++i)
  md400_lcd_fill_rect(x + i * scale, y + j * scale, scale, scale, r[j] & BIT(4 - i) ? fg : bg); }
"""
MAIN = r"""
#define L5_FILL md400_lcd_fill_rect
#define L5_TEXT md400_daw_draw_text
#include "md400_loop508_view.h"
#define RED 0xf9c7
#define YELLOW 0xfe46
#define GREEN 0x370f
#define SILVER 0xb5b7
#define EMPTY 0x52ab
static l5_view_t v; static l5_drawn_t d;
static void show(const char *file)
{
    static l5_drawn_t fresh; static u16 kept[320 * 176]; int i; FILE *f;
    l5_paint(&d, &v);
    /* Updating in place must look the same as a full repaint. */
    memcpy(kept, screen, sizeof(screen)); memset(screen, 0x55, sizeof(screen)); memset(&fresh, 0, sizeof(fresh));
    l5_paint(&fresh, &v);
    if (memcmp(kept, screen, sizeof(screen))) { if (!bad) printf("%s: partial repaint differs\n", file); bad = 1; }
    memcpy(screen, kept, sizeof(screen));
    if (!*file) return;
    f = fopen(file, "wb"); fprintf(f, "P6 320 176 255\n");
    for (i = 0; i < 320 * 176; ++i) { u16 c = screen[i];
        fputc((c >> 11) * 255 / 31, f); fputc(((c >> 5) & 63) * 255 / 63, f); fputc((c & 31) * 255 / 31, f); }
    fclose(f);
}
static void track(int t, const char *state, u16 color, int meter, int lit)
{ memset(v.state[t], 0, sizeof(v.state[t])); strcpy(v.state[t], state); v.color[t] = color; v.meter[t] = (u8)meter; v.lit[t] = (u8)lit; }
int main(void)
{
    static const char *const states[] = {"EMPTY", "REC", "PLAY", "DUB", "STOP", "WAIT", "OFF"};
    static const u16 colors[] = {EMPTY, RED, GREEN, YELLOW, SILVER, RED, 0x2104};
    int i, k;
    memset(screen, 0x55, sizeof(screen));
    v.dots = 3; v.waiting = 1; show("screen-waiting.ppm");
    v.waiting = 0; for (i = 0; i < 4; ++i) track(i, "EMPTY", EMPTY, 0, 0);
    show("screen-empty.ppm");
    track(0, "PLAY", GREEN, 80, 1); track(1, "REC", RED, 127, 1); track(2, "DUB", YELLOW, 40, 1); track(3, "STOP", SILVER, 0, 0);
    show("screen-looping.ppm");
    painted = 0; v.meter[0] = 84; l5_paint(&d, &v); if (painted > 60) { printf("one step repaints %ld pixels\n", painted); bad = 1; }
    v.half = 1; show("screen-half.ppm");
    v.leaving = 1; show("screen-leaving.ppm"); v.leaving = 0;
    srand(1);
    for (i = 0; i < 4000; ++i) { /* every order of states, checked but not kept */
        k = rand() % 7; track(rand() % 4, states[k], colors[k], rand() % 128, rand() % 2);
        if (rand() % 20 == 0) v.half ^= 1;
        if (rand() % 30 == 0) v.waiting ^= 1;
        if (rand() % 30 == 0) v.leaving ^= 1;
        v.dots = (u8)(rand() % 4); v.red = (u8)(rand() % 2);
        show("");
    }
    if (outside) printf("%d pixels outside the screen\n", outside);
    return bad || outside;
}
"""


def function(text, name):
    start = re.search(r"^static [^\n;]*\b" + name + r"\([^;{]*\)\s*\{", text, re.M).start()
    return text[start:text.index("\n}\n", start) + 3]


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    text = (SOURCE / "md400_display.c").read_text(encoding="utf-8")
    parts = [function(text, n) for n in ("md400_lcd_font5x7", "md400_daw_draw_descender", "md400_daw_draw_text")]
    (out / "preview.c").write_text(HEAD + "\n".join(parts) + MAIN, encoding="utf-8")
    exe = out / "preview.exe"
    subprocess.run([os.environ.get("CC", "cc"), "-Wall", f"-I{SOURCE}", "preview.c", "-o", str(exe)], cwd=out, check=True)
    subprocess.run([str(exe)], cwd=out, check=True)
    for ppm in sorted(out.glob("*.ppm")):
        Image.open(ppm).save(ppm.with_suffix(".png"), optimize=True)
        ppm.unlink()


if __name__ == "__main__":
    main()
