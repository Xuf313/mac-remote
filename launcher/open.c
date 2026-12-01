#include <fcntl.h>
#include <limits.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

static int run_quietly(char *const arguments[]) {
    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_init(&actions);
    posix_spawn_file_actions_addopen(&actions, STDOUT_FILENO, "/dev/null", O_WRONLY, 0);
    posix_spawn_file_actions_addopen(&actions, STDERR_FILENO, "/dev/null", O_WRONLY, 0);
    pid_t process = 0;
    int spawn_error = posix_spawn(&process, arguments[0], &actions, NULL, arguments, environ);
    posix_spawn_file_actions_destroy(&actions);
    if (spawn_error != 0) {
        return -1;
    }
    int status = 0;
    if (waitpid(process, &status, 0) < 0) {
        return -1;
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : -1;
}

int main(void) {
    const char *home = getenv("HOME");
    if (home == NULL) {
        return 1;
    }
    char agent[PATH_MAX];
    char domain[64];
    char service[128];
    snprintf(agent, sizeof agent, "%s/Library/LaunchAgents/com.mac-remote.server.plist", home);
    snprintf(domain, sizeof domain, "gui/%d", (int)getuid());
    snprintf(service, sizeof service, "%s/com.mac-remote.server", domain);
    if (access(agent, R_OK) != 0) {
        fprintf(stderr, "Mac Remote is not installed. Run its installer first.\n");
        return 1;
    }
    char *print[] = {"/bin/launchctl", "print", service, NULL};
    if (run_quietly(print) != 0) {
        char *bootstrap[] = {"/bin/launchctl", "bootstrap", domain, agent, NULL};
        return run_quietly(bootstrap) == 0 ? 0 : 1;
    }
    char *kickstart[] = {"/bin/launchctl", "kickstart", service, NULL};
    run_quietly(kickstart);
    return 0;
}
