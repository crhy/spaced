/* xrec: passive X protocol recorder for the panel applet investigation.
 *
 * Records, from every client: ConfigureWindow, ReparentWindow, MapWindow,
 * UnmapWindow, ChangeWindowAttributes requests, RandR requests, and the
 * ConfigureNotify / ReparentNotify events the server delivers.  It never
 * sends input and never changes a window.  Each line carries the client's
 * resource base and its process name (from X-Resource).
 *
 * Build: gcc -O2 -Wall -o xrec xrec.c -lXtst -lXRes -lX11
 * Run:   DISPLAY=:0 ./xrec [watch-xid ...] > log
 *        With watch ids, events are logged only for those windows; requests
 *        are always logged.
 */
#include <X11/Xlib.h>
#include <X11/Xproto.h>
#include <X11/extensions/record.h>
#include <X11/extensions/XRes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <signal.h>

static Display *ctrl;
static int randr_major = -1;
static unsigned long watch[64];
static int nwatch;

struct client { XID base; int pid; char comm[32]; };
static struct client clients[512];
static int nclients;

static void now(char *buf, size_t n)
{
    struct timespec ts; struct tm tm;
    clock_gettime(CLOCK_REALTIME, &ts);
    localtime_r(&ts.tv_sec, &tm);
    snprintf(buf, n, "%02d:%02d:%02d.%03ld", tm.tm_hour, tm.tm_min, tm.tm_sec, ts.tv_nsec / 1000000);
}

static void refresh_clients(void)
{
    XResClientIdSpec spec = { None, XRES_CLIENT_ID_PID_MASK };
    long n = 0; XResClientIdValue *vals = NULL;
    nclients = 0;
    if (XResQueryClientIds(ctrl, 1, &spec, &n, &vals) != Success) return;
    for (long i = 0; i < n && nclients < 512; i++) {
        if (vals[i].spec.mask != XRES_CLIENT_ID_PID_MASK) continue;
        struct client *c = &clients[nclients++];
        c->base = vals[i].spec.client & 0xffe00000UL;
        c->pid = XResGetClientPid(&vals[i]);
        snprintf(c->comm, sizeof c->comm, "?");
        char path[64]; snprintf(path, sizeof path, "/proc/%d/comm", c->pid);
        FILE *f = fopen(path, "r");
        if (f) { if (fgets(c->comm, sizeof c->comm, f)) c->comm[strcspn(c->comm, "\n")] = 0; fclose(f); }
    }
    XResClientIdsDestroy(n, vals);
}

static const char *who(XID base)
{
    static char buf[64];
    for (int pass = 0; pass < 2; pass++) {
        for (int i = 0; i < nclients; i++)
            if (clients[i].base == (base & 0xffe00000UL)) {
                snprintf(buf, sizeof buf, "%s[%d]@%lx", clients[i].comm, clients[i].pid, (unsigned long)clients[i].base);
                return buf;
            }
        if (pass == 0) refresh_clients();
    }
    snprintf(buf, sizeof buf, "client-%#lx", base);
    return buf;
}

static int watched(unsigned long w)
{
    if (nwatch == 0) return 1;
    for (int i = 0; i < nwatch; i++) if (watch[i] == w) return 1;
    return 0;
}

static const char *rr_minor(int m)
{
    static const char *names[] = {
        [0]="QueryVersion", [2]="SetScreenConfig", [4]="SelectInput", [5]="GetScreenInfo",
        [6]="GetScreenSizeRange", [7]="SetScreenSize", [8]="GetScreenResources", [9]="GetOutputInfo",
        [10]="ListOutputProperties", [11]="QueryOutputProperty", [12]="ConfigureOutputProperty",
        [13]="ChangeOutputProperty", [14]="DeleteOutputProperty", [15]="GetOutputProperty",
        [16]="CreateMode", [17]="DestroyMode", [18]="AddOutputMode", [19]="DeleteOutputMode",
        [20]="GetCrtcInfo", [21]="SetCrtcConfig", [22]="GetCrtcGammaSize", [23]="GetCrtcGamma",
        [24]="SetCrtcGamma", [25]="GetScreenResourcesCurrent", [26]="SetCrtcTransform",
        [27]="GetCrtcTransform", [28]="GetPanning", [29]="SetPanning", [30]="SetOutputPrimary",
        [31]="GetOutputPrimary", [32]="GetProviders", [42]="GetMonitors", [43]="SetMonitor", [44]="DeleteMonitor",
    };
    if (m >= 0 && m < (int)(sizeof names / sizeof names[0]) && names[m]) return names[m];
    return "?";
}

static void cb(XPointer priv, XRecordInterceptData *d)
{
    char t[32];
    if (d->category == XRecordStartOfData || d->category == XRecordEndOfData) { XRecordFreeData(d); return; }
    now(t, sizeof t);
    unsigned char *p = d->data;
    if (d->category == XRecordClientStarted) {
        refresh_clients();
        printf("%s srv=%lu CLIENT-START %#lx %s\n", t, d->server_time, d->id_base, who(d->id_base));
    } else if (d->category == XRecordClientDied) {
        printf("%s srv=%lu CLIENT-DIED %#lx %s\n", t, d->server_time, d->id_base, who(d->id_base));
        for (int i = 0; i < nclients; i++)
            if (clients[i].base == (d->id_base & 0xffe00000UL)) clients[i] = clients[--nclients];
    } else if (d->category == XRecordFromClient) {
        int op = p[0];
        if (op == X_ConfigureWindow) {
            xConfigureWindowReq *r = (xConfigureWindowReq *)p;
            unsigned long w = r->window; unsigned mask = r->mask;
            CARD32 *v = (CARD32 *)(r + 1);
            char vals[160] = ""; int k = 0;
            static const char *nm[] = {"x","y","w","h","bw","sib","stack"};
            for (int b = 0; b < 7; b++) if (mask & (1u << b)) {
                char one[32]; int val = (b < 2) ? (int)(INT16)v[k] : (int)v[k];
                if (b == 5) snprintf(one, sizeof one, " %s=%#x", nm[b], (unsigned)v[k]);
                else snprintf(one, sizeof one, " %s=%d", nm[b], val);
                strncat(vals, one, sizeof vals - strlen(vals) - 1); k++;
            }
            printf("%s srv=%lu REQ ConfigureWindow win=%#lx%s by %s\n", t, d->server_time, w, vals, who(d->id_base));
        } else if (op == X_ReparentWindow) {
            xReparentWindowReq *r = (xReparentWindowReq *)p;
            printf("%s srv=%lu REQ ReparentWindow win=%#lx parent=%#lx at %d,%d by %s\n", t, d->server_time,
                   (unsigned long)r->window, (unsigned long)r->parent, r->x, r->y, who(d->id_base));
        } else if (op == X_MapWindow || op == X_UnmapWindow) {
            xResourceReq *r = (xResourceReq *)p;
            if (watched(r->id))
                printf("%s srv=%lu REQ %s win=%#lx by %s\n", t, d->server_time, op == X_MapWindow ? "MapWindow" : "UnmapWindow",
                       (unsigned long)r->id, who(d->id_base));
        } else if (op == X_ChangeWindowAttributes) {
            xChangeWindowAttributesReq *r = (xChangeWindowAttributesReq *)p;
            if (watched(r->window) && (r->valueMask & (CWOverrideRedirect | CWEventMask)))
                printf("%s srv=%lu REQ ChangeWindowAttributes win=%#lx mask=%#lx by %s\n", t, d->server_time,
                       (unsigned long)r->window, (unsigned long)r->valueMask, who(d->id_base));
        } else if (op == randr_major) {
            int minor = p[1];
            if (minor == 7) {
                CARD16 *s = (CARD16 *)(p + 8);
                printf("%s srv=%lu REQ RandR SetScreenSize %ux%u by %s\n", t, d->server_time, s[0], s[1], who(d->id_base));
            } else if (minor == 21) {
                CARD32 *q = (CARD32 *)(p + 4);
                INT16 *xy = (INT16 *)(p + 16);
                CARD32 mode = *(CARD32 *)(p + 20);
                int nout = ((((CARD16 *)p)[1]) * 4 - 28) / 4;
                printf("%s srv=%lu REQ RandR SetCrtcConfig crtc=%#x at %d,%d mode=%#x outputs=%d by %s\n", t, d->server_time,
                       (unsigned)q[0], xy[0], xy[1], (unsigned)mode, nout, who(d->id_base));
            } else if (minor != 9 && minor != 20 && minor != 15 && minor != 10 && minor != 11 && minor != 22 && minor != 23) {
                printf("%s srv=%lu REQ RandR %s by %s\n", t, d->server_time, rr_minor(minor), who(d->id_base));
            }
        }
    } else if (d->category == XRecordFromServer) {
        int type = p[0] & 0x7f; int synthetic = p[0] & 0x80;
        if (type == ConfigureNotify) {
            xEvent *e = (xEvent *)p;
            unsigned long ev = e->u.configureNotify.event, w = e->u.configureNotify.window;
            if (watched(w) && ev == w)
                printf("%s srv=%lu EVT ConfigureNotify%s win=%#lx %ux%u%+d%+d to %s\n", t, d->server_time,
                       synthetic ? "(synthetic)" : "", w, e->u.configureNotify.width, e->u.configureNotify.height,
                       e->u.configureNotify.x, e->u.configureNotify.y, who(d->id_base));
        } else if (type == ReparentNotify) {
            xEvent *e = (xEvent *)p;
            unsigned long ev = e->u.reparent.event, w = e->u.reparent.window;
            if (watched(w) && ev == w)
                printf("%s srv=%lu EVT ReparentNotify win=%#lx parent=%#lx to %s\n", t, d->server_time, w,
                       (unsigned long)e->u.reparent.parent, who(d->id_base));
        } else if (randr_major >= 0 && type >= 64 && type < 128) {
            /* RandR events: printed once per delivery; base is queried at start */
            extern int randr_event_base;
            if (type == randr_event_base)
                printf("%s srv=%lu EVT RRScreenChangeNotify %ux%u to %s\n", t, d->server_time,
                       ((CARD16 *)p)[12], ((CARD16 *)p)[13], who(d->id_base));
        }
    }
    fflush(stdout);
    XRecordFreeData(d);
}

int randr_event_base = -1;

int main(int argc, char **argv)
{
    for (int i = 1; i < argc && nwatch < 64; i++) watch[nwatch++] = strtoul(argv[i], NULL, 0);
    ctrl = XOpenDisplay(NULL);
    Display *data = XOpenDisplay(NULL);
    if (!ctrl || !data) { fprintf(stderr, "cannot open display\n"); return 1; }
    int ev, er;
    if (!XQueryExtension(ctrl, "RANDR", &randr_major, &randr_event_base, &er)) randr_major = -1;
    int maj, min;
    if (!XRecordQueryVersion(ctrl, &maj, &min)) { fprintf(stderr, "no RECORD extension\n"); return 1; }
    (void)ev;
    refresh_clients();

    XRecordRange *r[3];
    int nr = 0;
    r[nr] = XRecordAllocRange();
    r[nr]->core_requests.first = X_ChangeWindowAttributes;   /* 2 */
    r[nr]->core_requests.last = X_ConfigureWindow;            /* 12: includes Reparent/Map/Unmap */
    r[nr]->delivered_events.first = ReparentNotify;           /* 21 */
    r[nr]->delivered_events.last = ConfigureNotify;           /* 22 */
    r[nr]->client_started = True;
    r[nr]->client_died = True;
    nr++;
    if (randr_major >= 0) {
        r[nr] = XRecordAllocRange();
        r[nr]->ext_requests.ext_major.first = randr_major;
        r[nr]->ext_requests.ext_major.last = randr_major;
        r[nr]->ext_requests.ext_minor.first = 0;
        r[nr]->ext_requests.ext_minor.last = 255;
        r[nr]->delivered_events.first = randr_event_base;
        r[nr]->delivered_events.last = randr_event_base;
        nr++;
    }
    XRecordClientSpec spec = XRecordAllClients;
    XRecordContext ctx = XRecordCreateContext(ctrl, XRecordFromServerTime | XRecordFromClientTime | XRecordFromClientSequence,
                                              &spec, 1, r, nr);
    if (!ctx) { fprintf(stderr, "XRecordCreateContext failed\n"); return 1; }
    XSync(ctrl, False);
    char t[32]; now(t, sizeof t);
    printf("%s xrec started, randr major %d event %d, %d watched windows\n", t, randr_major, randr_event_base, nwatch);
    fflush(stdout);
    if (!XRecordEnableContext(data, ctx, cb, NULL)) { fprintf(stderr, "XRecordEnableContext failed\n"); return 1; }
    return 0;
}
