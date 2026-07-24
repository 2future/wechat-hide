#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <libgen.h>
#include <sys/stat.h>

static void join3(char *out, size_t n, const char *a, const char *b, const char *c) {
    snprintf(out, n, "%s/%s/%s", a, b, c);
}

static int exists_file(const char *path) {
    struct stat st;
    return stat(path, &st) == 0 && S_ISREG(st.st_mode);
}

static void alert(const char *msg) {
    char cmd[2048];
    /* Keep message simple for osascript quoting */
    snprintf(
        cmd,
        sizeof(cmd),
        "osascript -e 'display dialog \"%s\" buttons {\"OK\"} default button 1 with title \"WeChat Hide\" with icon stop'",
        msg
    );
    system(cmd);
}

int main(int argc, char **argv) {
    char exe[PATH_MAX];
    uint32_t size = sizeof(exe);
    if (_NSGetExecutablePath(exe, &size) != 0) {
        alert("Cannot resolve app path.");
        return 1;
    }

    /* Resolve symlinks */
    char resolved[PATH_MAX];
    if (realpath(exe, resolved) == NULL) {
        strncpy(resolved, exe, sizeof(resolved) - 1);
        resolved[sizeof(resolved) - 1] = '\0';
    }

    /* .../WeChat Hide.app/Contents/MacOS/WeChatHide -> project root = ../../.. */
    char tmp[PATH_MAX];
    strncpy(tmp, resolved, sizeof(tmp) - 1);
    tmp[sizeof(tmp) - 1] = '\0';

    char *macos = dirname(tmp);          /* MacOS */
    char contents_buf[PATH_MAX];
    strncpy(contents_buf, macos, sizeof(contents_buf) - 1);
    char *contents = dirname(contents_buf); /* Contents */
    char app_buf[PATH_MAX];
    strncpy(app_buf, contents, sizeof(app_buf) - 1);
    char *app = dirname(app_buf);        /* *.app */
    char root_buf[PATH_MAX];
    strncpy(root_buf, app, sizeof(root_buf) - 1);
    char *root = dirname(root_buf);      /* project root */

    if (chdir(root) != 0) {
        alert("Cannot open project folder. Keep WeChat Hide.app inside the wechat-hide folder.");
        return 1;
    }

    char python[PATH_MAX];
    join3(python, sizeof(python), root, ".venv", "bin/python");
    if (!exists_file(python)) {
        strncpy(python, "/usr/bin/python3", sizeof(python) - 1);
    }

    char logfile[PATH_MAX];
    join3(logfile, sizeof(logfile), root, "data", "app.log");
    char mkdir_cmd[PATH_MAX + 32];
    snprintf(mkdir_cmd, sizeof(mkdir_cmd), "mkdir -p \"%s/data\"", root);
    system(mkdir_cmd);

    /* Redirect stdout/stderr to log for diagnosis */
    freopen(logfile, "a", stdout);
    freopen(logfile, "a", stderr);
    printf("\n==== launch %s ====\nroot=%s\npython=%s\n", __DATE__, root, python);
    fflush(stdout);

    char *args_exec[] = {python, "-m", "wechat_hide", "gui", NULL};
    execv(python, args_exec);

    alert("Failed to start Python. See data/app.log");
    return 127;
}
