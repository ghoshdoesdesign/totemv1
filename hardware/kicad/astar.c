/* Grid A* for finish_routes.py (called through ctypes).
 * Cells are indexed l * ny * nx + y * nx + x. Moves: the 8 neighbours on a layer (diagonals only
 * when both orthogonal cells are passable), and a through via to any other layer.
 * Build: gcc -O2 -shared -fPIC -o libastar.so astar.c -lm
 */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct { float f; int i; } item;
static item *heap; static long hn, hcap;
static void push(float f, int i) {
    if (hn == hcap) { hcap = hcap ? hcap * 2 : 1 << 16; heap = realloc(heap, hcap * sizeof(item)); }
    long k = hn++;
    while (k > 0) { long p = (k - 1) / 2; if (heap[p].f <= f) break; heap[k] = heap[p]; k = p; }
    heap[k].f = f; heap[k].i = i;
}
static item pop(void) {
    item top = heap[0], last = heap[--hn];
    long k = 0;
    for (;;) {
        long c = 2 * k + 1; if (c >= hn) break;
        if (c + 1 < hn && heap[c + 1].f < heap[c].f) c++;
        if (heap[c].f >= last.f) break;
        heap[k] = heap[c]; k = c;
    }
    heap[k] = last; return top;
}

/* octile distance from every cell to the nearest goal cell (any layer), two-pass chamfer */
static void distmap(int ny, int nx, const uint8_t *anyg, float *d) {
    const float D = 1.41421356f, INF = 1e9f;
    for (int i = 0; i < ny * nx; i++) d[i] = anyg[i] ? 0 : INF;
    for (int y = 0; y < ny; y++) for (int x = 0; x < nx; x++) {
        float v = d[y * nx + x];
        if (x > 0) v = fminf(v, d[y * nx + x - 1] + 1);
        if (y > 0) {
            v = fminf(v, d[(y - 1) * nx + x] + 1);
            if (x > 0) v = fminf(v, d[(y - 1) * nx + x - 1] + D);
            if (x < nx - 1) v = fminf(v, d[(y - 1) * nx + x + 1] + D);
        }
        d[y * nx + x] = v;
    }
    for (int y = ny - 1; y >= 0; y--) for (int x = nx - 1; x >= 0; x--) {
        float v = d[y * nx + x];
        if (x < nx - 1) v = fminf(v, d[y * nx + x + 1] + 1);
        if (y < ny - 1) {
            v = fminf(v, d[(y + 1) * nx + x] + 1);
            if (x > 0) v = fminf(v, d[(y + 1) * nx + x - 1] + D);
            if (x < nx - 1) v = fminf(v, d[(y + 1) * nx + x + 1] + D);
        }
        d[y * nx + x] = v;
    }
}

/* returns the number of path cells written to path (0: none found); *via_end = 1 when the path
 * ends with a via down to a plane; *expanded = cells expanded */
int astar(int nl, int ny, int nx, const uint8_t *pas, const float *pen, const uint8_t *goal,
          const uint8_t *plane_goal, const uint8_t *via_ok, const float *via_pen, const uint8_t *src,
          float via_cost, long max_exp, int *path, int cap, int *via_end, long *expanded) {
    long N = (long)nl * ny * nx, A = (long)ny * nx;
    float *g = malloc(N * sizeof(float)); int *prev = malloc(N * sizeof(int));
    uint8_t *anyg = calloc(A, 1); float *h = malloc(A * sizeof(float));
    for (long i = 0; i < N; i++) { g[i] = INFINITY; prev[i] = -1; if (goal[i]) anyg[i % A] = 1; }
    for (long i = 0; i < A; i++) if (plane_goal[i]) anyg[i] = 1;
    distmap(ny, nx, anyg, h);
    hn = 0;
    for (long i = 0; i < N; i++) if (src[i]) { g[i] = 0; push(h[i % A], (int)i); }
    static const int dx[8] = {1, -1, 0, 0, 1, 1, -1, -1}, dy[8] = {0, 0, 1, -1, 1, -1, 1, -1};
    long n = 0; int found = -1; *via_end = 0;
    while (hn > 0 && n < max_exp) {
        item it = pop(); int i = it.i;
        float gc = g[i];
        if (it.f > gc + h[i % A] + 1e-3f) continue;          /* stale */
        n++;
        int l = i / A, r = i % A, y = r / nx, x = r % nx;
        if (gc > 0 && goal[i]) { found = i; break; }
        if (gc > 0 && plane_goal[r]) { found = i; *via_end = 1; break; }
        for (int k = 0; k < 8; k++) {
            int X = x + dx[k], Y = y + dy[k];
            if (X < 0 || Y < 0 || X >= nx || Y >= ny) continue;
            long j = (long)l * A + (long)Y * nx + X;
            int isg = goal[j];
            if (!isg && !pas[j]) continue;
            if (k >= 4 && !isg && !(pas[(long)l * A + (long)y * nx + X] && pas[(long)l * A + (long)Y * nx + x])) continue;
            float ng = gc + (k >= 4 ? 1.41421356f : 1.0f) + (isg ? 0 : pen[j]);
            if (ng < g[j]) { g[j] = ng; prev[j] = i; push(ng + h[j % A], (int)j); }
        }
        if (via_ok[r]) for (int l2 = 0; l2 < nl; l2++) {
            if (l2 == l) continue;
            long j = (long)l2 * A + r;
            if (!goal[j] && !pas[j]) continue;
            float ng = gc + via_cost + via_pen[r] + pen[j];
            if (ng < g[j]) { g[j] = ng; prev[j] = i; push(ng + h[r], (int)j); }
        }
    }
    *expanded = n;
    int len = 0;
    if (found >= 0) {
        for (int c = found; c >= 0 && len < cap; c = prev[c]) path[len++] = c;
        for (int a = 0, b = len - 1; a < b; a++, b--) { int t = path[a]; path[a] = path[b]; path[b] = t; }
    }
    free(g); free(prev); free(anyg); free(h);
    return len;
}
