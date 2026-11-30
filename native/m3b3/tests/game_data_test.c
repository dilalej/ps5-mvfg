/* game_data_test.c - host test of game_data_dir.h (where the game's own /data is, issues #76 and #79).
 * Builds fake sandbox trees in a temporary directory; needs no PS5 SDK. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "../game_data_dir.h"

static int fails;

static void check(int cond, const char *what) {
    if (!cond) {
        printf("FAIL: %s\n", what);
        fails++;
    }
}

int main(void) {
    const char *const tmp = getenv("TMPDIR");
    /* Room for root (up to 511 bytes) plus the longest suffix below, so gcc's -Wformat-truncation is not
     * triggered by a path that cannot be truncated in practice either. */
    char root[512], sb[768], p[832], q[832], out[832];
    struct stat st;
    snprintf(root, sizeof(root), "%sgame-data-XXXXXX", tmp && *tmp ? tmp : "/tmp/");
    if (!mkdtemp(root)) {
        perror("mkdtemp");
        return 2;
    }

    /* 1. the game is not up: nothing is decided, and the caller keeps /data */
    snprintf(sb, sizeof(sb), "%s/none", root);
    check(game_data_pick(sb, out, sizeof(out)) == GAME_DATA_NOT_READY, "no sandbox: pick is not ready");
    check(game_data_link(sb) == GAME_DATA_NO_SANDBOX, "no sandbox: link says there is no sandbox");

    /* 2. a sandbox with download0 and no data: the game's /data is the sandbox's download0 */
    snprintf(sb, sizeof(sb), "%s/PPSA38500_000", root);
    mkdir(sb, 0777);
    snprintf(p, sizeof(p), "%s/download0", sb);
    mkdir(p, 0777);
    check(game_data_pick(sb, out, sizeof(out)) == GAME_DATA_PICKED, "download0 only: pick decided");
    check(strcmp(out, p) == 0, "download0 only: pick is the sandbox's download0");

    /* the link is created once, and pick still says download0: the link is ours, not a real /data */
    check(game_data_link(sb) == GAME_DATA_LINKED, "download0 only: link created");
    check(game_data_link(sb) == GAME_DATA_PRESENT, "download0 only: the second call finds the link");
    snprintf(q, sizeof(q), "%s/data", sb);
    check(lstat(q, &st) == 0 && S_ISLNK(st.st_mode), "download0 only: data is a link");
    check(game_data_pick(sb, out, sizeof(out)) == GAME_DATA_PICKED, "after the link: pick decided");
    check(strcmp(out, p) == 0, "after the link: pick is still the sandbox's download0");

    /* and a folder written through the game's /data lands in download0 */
    snprintf(q, sizeof(q), "%s/data/ps5-lsfg", sb);
    check(mkdir(q, 0777) == 0, "after the link: mkdir through /data");
    snprintf(q, sizeof(q), "%s/download0/ps5-lsfg", sb);
    check(stat(q, &st) == 0 && S_ISDIR(st.st_mode), "after the link: the folder is in download0");

    /* 3. a sandbox with a real data directory (a HEN binds it): /data stays /data and nothing is linked */
    snprintf(sb, sizeof(sb), "%s/with-data_000", root);
    mkdir(sb, 0777);
    snprintf(p, sizeof(p), "%s/download0", sb);
    mkdir(p, 0777);
    snprintf(p, sizeof(p), "%s/data", sb);
    mkdir(p, 0777);
    check(game_data_pick(sb, out, sizeof(out)) == GAME_DATA_PICKED, "real data: pick decided");
    check(strcmp(out, "/data") == 0, "real data: pick is /data");
    check(game_data_link(sb) == GAME_DATA_PRESENT, "real data: nothing to link");

    /* 4. a data link that is not ours (points elsewhere): treat it as a real /data, do not touch it */
    snprintf(sb, sizeof(sb), "%s/foreign-link_000", root);
    mkdir(sb, 0777);
    snprintf(p, sizeof(p), "%s/download0", sb);
    mkdir(p, 0777);
    snprintf(p, sizeof(p), "%s/app0", sb);
    mkdir(p, 0777);
    snprintf(p, sizeof(p), "%s/data", sb);
    check(symlink("app0", p) == 0, "foreign link: created");
    check(game_data_pick(sb, out, sizeof(out)) == GAME_DATA_PICKED, "foreign link: pick decided");
    check(strcmp(out, "/data") == 0, "foreign link: pick is /data");
    check(game_data_link(sb) == GAME_DATA_PRESENT, "foreign link: not replaced");

    /* 5. a sandbox with neither data nor download0: /data, and nothing to link */
    snprintf(sb, sizeof(sb), "%s/empty_000", root);
    mkdir(sb, 0777);
    check(game_data_pick(sb, out, sizeof(out)) == GAME_DATA_PICKED, "empty sandbox: pick decided");
    check(strcmp(out, "/data") == 0, "empty sandbox: pick is /data");
    check(game_data_link(sb) == GAME_DATA_NO_DOWNLOAD0, "empty sandbox: nothing to link");

    printf("%s\n", fails ? "game_data_test: FAILED" : "game_data_test: all checks passed");
    return fails ? 1 : 0;
}
