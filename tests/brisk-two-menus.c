/*
 * Two Brisk Menus in one panel process (Spaced issue #595).
 *
 * The panel hosts one Brisk Menu per Menu button, and each Menu fills itself
 * from its own apps backend. The backend used to keep one global instance
 * between them, so both loads filled the second Menu and the first stayed
 * empty until the panel was restarted. This harness builds two apps backends
 * in a single process - one per Menu - reloads both through a desktop-file
 * change, removes one, and demands the remaining Menu stays full and keeps
 * updating. It fails on the package before
 * patches/brisk-menu/0004-per-instance-apps-backend.patch.
 */

#define _GNU_SOURCE

#include <stdio.h>
#include <unistd.h>

#include "util.h"
#include "backend/apps/apps-backend.h"

DEF_AUTOFREE(gchar, g_free)

struct Counters {
        int sections;
        int items;
};

static void count_section(__brisk_unused__ BriskBackend *backend, __brisk_unused__ BriskSection *section,
                          gpointer v)
{
        ((struct Counters *)v)->sections++;
}

static void count_item(__brisk_unused__ BriskBackend *backend, __brisk_unused__ BriskItem *item,
                       gpointer v)
{
        ((struct Counters *)v)->items++;
}

static gboolean quit_loop(gpointer v)
{
        g_main_loop_quit((GMainLoop *)v);
        return G_SOURCE_REMOVE;
}

static void run_ms(guint ms)
{
        GMainLoop *loop = g_main_loop_new(NULL, FALSE);
        g_timeout_add(ms, quit_loop, loop);
        g_main_loop_run(loop);
        g_main_loop_unref(loop);
}

static void fail(const char *what)
{
        fprintf(stderr, "TWO-MENUS FAIL: %s\n", what);
        exit(1);
}

static gchar *desktop_path(const char *name)
{
        return g_build_filename(g_get_home_dir(), ".local", "share", "applications", name, NULL);
}

static void write_desktop(const char *name)
{
        autofree(gchar) *path = desktop_path(name);
        if (!g_file_set_contents(path,
                                 "[Desktop Entry]\n"
                                 "Type=Application\n"
                                 "Name=Brisk Two Menus\n"
                                 "Exec=/bin/true\n",
                                 -1, NULL)) {
                fail("could not write a desktop file");
        }
}

static void remove_desktop(const char *name)
{
        autofree(gchar) *path = desktop_path(name);
        unlink(path);
}

int main(void)
{
        /* One apps backend per Menu, exactly as the panel hosts one Menu
         * button per backend. */
        BriskBackend *first = brisk_apps_backend_new();
        BriskBackend *second = brisk_apps_backend_new();
        if (!first || !second) {
                fail("could not build two apps backends");
        }

        struct Counters c1 = { 0 }, c2 = { 0 };
        g_signal_connect(first, "section-added", G_CALLBACK(count_section), &c1);
        g_signal_connect(first, "item-added", G_CALLBACK(count_item), &c1);
        g_signal_connect(second, "section-added", G_CALLBACK(count_section), &c2);
        g_signal_connect(second, "item-added", G_CALLBACK(count_item), &c2);

        brisk_backend_load(first);
        brisk_backend_load(second);
        run_ms(2500);

        /* A desktop-file change reloads both Menus after the 2 s debounce. */
        write_desktop("brisk-two-menus-1.desktop");
        run_ms(3500);
        printf("two menus: first sections=%d items=%d, second sections=%d items=%d\n",
               c1.sections, c1.items, c2.sections, c2.items);
        if (c1.sections < 2 || c2.sections < 2) {
                fail("one Menu is empty beside the other");
        }
        if (c1.items < 1 || c2.items < 1) {
                fail("a Menu holds no applications");
        }

        /* Removing the second Menu must leave the first full. */
        g_object_unref(second);
        run_ms(500);
        if (c1.sections < 2) {
                fail("the remaining Menu emptied when the other was removed");
        }

        /* The remaining Menu must keep updating, without touching the freed one. */
        int items_before = c1.items;
        write_desktop("brisk-two-menus-2.desktop");
        run_ms(3500);
        if (c1.items <= items_before) {
                fail("the remaining Menu stopped updating after a removal");
        }
        remove_desktop("brisk-two-menus-2.desktop");
        run_ms(3500);
        if (c1.sections < 2) {
                fail("the remaining Menu emptied after its desktop file was removed");
        }

        g_object_unref(first);
        run_ms(300);
        printf("TWO-MENUS OK\n");
        return 0;
}