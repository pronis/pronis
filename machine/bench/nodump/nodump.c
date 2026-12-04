/* Preloaded into every program in the sandbox (sandbox.py builds it into nodump.so).
 *
 * A crash inside still reaches the kernel's core_pattern, which on a desktop hands it to
 * systemd-coredump and then to KDE's DrKonqi; no core-size limit stops that. A process that
 * is not dumpable when it dies is never handed over, but one made non-dumpable from the start
 * cannot be read by gdb, which agents use to debug their own crashes. So the flag is set only
 * as a fatal signal arrives, then the signal is delivered as before: the program still dies
 * of it and its parent still sees it.
 *
 * Not covered: a program that installs its own handler for these signals, a stack overflow
 * on a thread other than the main one (no alternate stack there), a static binary.
 */
#define _GNU_SOURCE
#include <signal.h>
#include <stddef.h>
#include <sys/prctl.h>

static const int fatal[] = {SIGABRT, SIGBUS, SIGFPE, SIGILL, SIGQUIT, SIGSEGV, SIGSYS, SIGXCPU, SIGXFSZ};

static void on_fatal(int sig) {
	prctl(PR_SET_DUMPABLE, 0, 0, 0, 0);
	signal(sig, SIG_DFL);
	raise(sig); /* blocked while this handler runs, so delivered as it returns */
}

__attribute__((constructor)) static void install(void) {
	/* The main thread's stack overflow arrives as SIGSEGV with no stack left to run on. */
	static char stack[64 * 1024];
	stack_t alt = {.ss_sp = stack, .ss_size = sizeof stack};
	sigaltstack(&alt, NULL);
	struct sigaction sa = {.sa_handler = on_fatal, .sa_flags = SA_ONSTACK};
	sigemptyset(&sa.sa_mask);
	for (size_t i = 0; i < sizeof fatal / sizeof *fatal; i++) {
		struct sigaction old;
		if (sigaction(fatal[i], NULL, &old) == 0 && old.sa_handler == SIG_DFL)
			sigaction(fatal[i], &sa, NULL);
	}
}
