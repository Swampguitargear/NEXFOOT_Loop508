/* The Loop 508 screen, 320 x 176: one ring of 32 lights per footswitch, like the app's round buttons.
 *
 * The includer defines L5_FILL(x, y, w, h, color) and L5_TEXT(x, y, text, length, scale, ink, background).
 * tools/preview_loop508.py draws the same code on a PC. The firmware paints from a task with a very small
 * stack: keep locals few and calls shallow. Only what changed is painted. */
#ifndef MD400_LOOP508_VIEW_H
#define MD400_LOOP508_VIEW_H
#include <stdint.h>
#include <string.h>

#define L5_BLACK 0x0000
#define L5_WHITE 0xffff
#define L5_GRAY  0x8410
#define L5_RED   0xf9e7
#define L5_DARK  0x18e3 /* an unlit light */
#define L5_LIGHTS 32
#define L5_RING_Y 84
#define L5_STATE_Y 142
#define L5_STATE 5 /* characters of a state: REC, DUB, PLAY, STOP, EMPTY, WAIT, OFF */

typedef struct {
    uint8_t waiting; /* the app is not there */
    uint8_t half;    /* 0: tracks 1-4, 1: tracks 5-8 */
    uint8_t leaving; /* EDIT is being held */
    uint8_t dots, red; /* battery */
    char state[4][L5_STATE + 1];
    uint16_t color[4];
    uint8_t meter[4]; /* 0-127 */
    uint8_t lit[4];
} l5_view_t;

typedef struct {
    uint8_t valid, lights[4];
    l5_view_t v;
} l5_drawn_t;

/* Clockwise from the top, 32 px from the centre */
static const int8_t l5_x[L5_LIGHTS] = {0, 6, 12, 18, 23, 27, 30, 31, 32, 31, 30, 27, 23, 18, 12, 6,
    0, -6, -12, -18, -23, -27, -30, -31, -32, -31, -30, -27, -23, -18, -12, -6};

static uint16_t l5_dim(uint16_t color)
{
    return (uint16_t)((color >> 2) & 0x39e7); /* a quarter of each part */
}

/* How many lights are on. A loop that plays always shows at least one. */
static uint8_t l5_lights(uint8_t meter)
{
    return meter ? (uint8_t)(1 + (meter * (L5_LIGHTS - 1)) / 127) : 0;
}

static __attribute__((noinline)) void l5_dot(uint8_t column, uint8_t i, uint16_t color)
{
    static uint16_t x, y;

    x = (uint16_t)(column * 80 + 40 + l5_x[i]);
    y = (uint16_t)(L5_RING_Y + l5_x[(i + 24) % L5_LIGHTS]); /* sine from cosine */
    L5_FILL(x - 1, y - 2, 3, 5, color);
    L5_FILL(x - 2, y - 1, 1, 3, color);
    L5_FILL(x + 2, y - 1, 1, 3, color);
}

static __attribute__((noinline)) void l5_track(l5_drawn_t *d, const l5_view_t *v, uint8_t t)
{
    static uint8_t i, n, all, now;
    static char text[L5_STATE];
    static uint16_t color;

    color = v->waiting ? L5_GRAY : v->color[t];
    now = v->waiting ? 0 : l5_lights(v->meter[t]);
    all = !d->valid || d->v.waiting != v->waiting || d->v.color[t] != v->color[t] || d->v.lit[t] != v->lit[t];
    for (i = 0; i < L5_LIGHTS; ++i) {
        if (all || (i < now) != (i < d->lights[t])) {
            l5_dot(t, i, i >= now ? (v->waiting ? L5_DARK : l5_dim(color)) : v->lit[t] ? color : l5_dim(color));
        }
    }
    d->lights[t] = now;
    if (all || d->v.half != v->half) {
        text[0] = (char)('1' + t + 4 * v->half);
        L5_TEXT((uint16_t)(t * 80 + 40 - 12), L5_RING_Y - 17, text, 1, 5,
                v->waiting ? L5_GRAY : v->lit[t] ? color : L5_WHITE, L5_BLACK);
    }
    if (v->waiting) return;
    if (all || memcmp(d->v.state[t], v->state[t], L5_STATE)) {
        for (n = 0; n < L5_STATE && v->state[t][n]; ++n) text[n] = v->state[t][n];
        L5_FILL((uint16_t)(t * 80 + 2), L5_STATE_Y, 76, 14, L5_BLACK);
        if (n) L5_TEXT((uint16_t)(t * 80 + 2 + (76 - (n * 12 - 2)) / 2), L5_STATE_Y, text, n, 2, color, L5_BLACK);
    }
}

static __attribute__((noinline)) void l5_paint(l5_drawn_t *d, const l5_view_t *v)
{
    static uint8_t i;

    if (!d->valid) L5_FILL(0, 0, 320, 176, L5_BLACK);
    if (!d->valid || d->v.leaving != v->leaving) {
        L5_TEXT(8, 6, v->leaving ? "KEEP HOLDING" : "LOOP 508    ", 12, 2, v->leaving ? L5_WHITE : L5_RED, L5_BLACK);
    }
    if (!d->valid || d->v.half != v->half) L5_TEXT(232, 6, v->half ? "5-8" : "1-4", 3, 2, L5_WHITE, L5_BLACK);
    if (!d->valid || d->v.dots != v->dots || d->v.red != v->red) {
        for (i = 0; i < 3; ++i) L5_FILL((uint16_t)(286 + i * 10), 9, 7, 9, i < v->dots ? (v->red ? L5_RED : L5_WHITE) : L5_BLACK);
    }
    if (!d->valid) L5_FILL(0, 27, 320, 1, L5_DARK);
    if (d->valid && d->v.waiting != v->waiting) L5_FILL(0, L5_STATE_Y, 320, 14, L5_BLACK);
    if (v->waiting && (!d->valid || !d->v.waiting)) {
        L5_TEXT(23, L5_STATE_Y, "OPEN LOOP 508 ON THE PC", 23, 2, L5_GRAY, L5_BLACK);
    }
    for (i = 0; i < 4; ++i) l5_track(d, v, i);
    memcpy(&d->v, v, sizeof(d->v));
    d->valid = 1;
}
#endif
