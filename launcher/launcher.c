#include <errno.h>
#include <limits.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#endif

extern char **environ;

static pid_t server_process = 0;

static void forward_signal(int signal_number) {
    if (server_process > 0) {
        kill(server_process, signal_number);
    }
}

static int executable_path(char *buffer, size_t size) {
#ifdef __APPLE__
    uint32_t length = (uint32_t)size;
    return _NSGetExecutablePath(buffer, &length) == 0 ? 0 : -1;
#else
    ssize_t length = readlink("/proc/self/exe", buffer, size - 1);
    if (length < 0) {
        return -1;
    }
    buffer[length] = '\0';
    return 0;
#endif
}

int main(void) {
    char executable[PATH_MAX];
    char project[PATH_MAX];
    char python[PATH_MAX + 32];
    char server[PATH_MAX + 32];

    if (executable_path(executable, sizeof executable) != 0 || realpath(executable, project) == NULL) {
        fprintf(stderr, "Mac Remote: cannot find its own location\n");
        return 1;
    }
    for (int level = 0; level < 4; level++) {
        char *separator = strrchr(project, '/');
        if (separator == NULL) {
            fprintf(stderr, "Mac Remote: unexpected location %s\n", executable);
            return 1;
        }
        *separator = '\0';
    }
    snprintf(python, sizeof python, "%s/.venv/bin/python3", project);
    snprintf(server, sizeof server, "%s/server.py", project);

    signal(SIGTERM, forward_signal);
    signal(SIGINT, forward_signal);
    signal(SIGHUP, forward_signal);

    char *arguments[] = {python, server, NULL};
    int spawn_error = posix_spawn(&server_process, python, NULL, NULL, arguments, environ);
    if (spawn_error != 0) {
        fprintf(stderr, "Mac Remote: cannot start %s: %s\n", python, strerror(spawn_error));
        return 1;
    }

    int status = 0;
    while (waitpid(server_process, &status, 0) < 0) {
        if (errno != EINTR) {
            return 1;
        }
    }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
