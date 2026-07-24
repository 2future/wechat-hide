#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <libgen.h>
#include <sys/stat.h>

static int exists_file(const char *path) {
    struct stat st;
    return stat(path, &st) == 0 && S_ISREG(st.st_mode);
}

static void alert(const char *msg) {
    char cmd[2048];
    snprintf(
        cmd,
        sizeof(cmd),
        "osascript -e 'display dialog \"%s\" buttons {\"OK\"} default button 1 with title \"WeChat Hide\" with icon stop'",
        msg
    );
    system(cmd);
}

int main(int argc, char **argv) {
    (void)argc;
    (void)argv;

    char exe[PATH_MAX];
    uint32_t size = sizeof(exe);
    if (_NSGetExecutablePath(exe, &size) != 0) {
        alert("Cannot resolve app path.");
        return 1;
    }

    char resolved[PATH_MAX];
    if (realpath(exe, resolved) == NULL) {
        strncpy(resolved, exe, sizeof(resolved) - 1);
        resolved[sizeof(resolved) - 1] = '\0';
    }

    /* .../WeChatHide.app/Contents/MacOS/WeChatHide -> project root = ../../.. */
    char tmp[PATH_MAX];
    strncpy(tmp, resolved, sizeof(tmp) - 1);
    tmp[sizeof(tmp) - 1] = '\0';

    char *macos = dirname(tmp);
    char contents_buf[PATH_MAX];
    strncpy(contents_buf, macos, sizeof(contents_buf) - 1);
    char *contents = dirname(contents_buf);
    char app_buf[PATH_MAX];
    strncpy(app_buf, contents, sizeof(app_buf) - 1);
    char *app = dirname(app_buf);
    char root_buf[PATH_MAX];
    strncpy(root_buf, app, sizeof(root_buf) - 1);
    char *root = dirname(root_buf);

    if (chdir(root) != 0) {
        alert("Cannot open project folder. Keep WeChatHide.app inside the wechat-hide folder.");
        return 1;
    }

    char bootstrap[PATH_MAX];
    snprintf(bootstrap, sizeof(bootstrap), "%s/bootstrap.sh", root);
    if (!exists_file(bootstrap)) {
        alert("Missing bootstrap.sh in project folder.");
        return 1;
    }

    char logfile[PATH_MAX];
    snprintf(logfile, sizeof(logfile), "%s/data/app.log", root);
    system("mkdir -p data");
    freopen(logfile, "a", stdout);
    freopen(logfile, "a", stderr);
    printf("\n==== app launch via bootstrap.sh ====\nroot=%s\n", root);
    fflush(stdout);

    /* Auto-install deps then run GUI */
    execl("/bin/bash", "bash", bootstrap, "run", (char *)NULL);
    alert("Failed to start bootstrap.sh");
    return 127;
}
