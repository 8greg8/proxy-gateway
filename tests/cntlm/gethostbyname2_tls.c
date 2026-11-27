/* SPDX-License-Identifier: GPL-2.0-or-later
 * Copyright 2026 Gregor Koporec
 *
 * Test-only LD_PRELOAD shim. musl's gethostbyname2() keeps one static result pointer and
 * frees/reallocates it without a lock, so concurrent callers (MIT Kerberos calls it from
 * every worker thread that needs a service ticket) can double free it. This version keeps
 * the result in thread-local storage; it is used to show that this race causes the crash.
 * libkrb5support imports gethostbyname(), which musl implements as a call to its own
 * gethostbyname2(), so both symbols have to be replaced.
 */
#define _GNU_SOURCE
#include <netdb.h>
#include <sys/socket.h>
#include <stddef.h>

struct hostent *gethostbyname2(const char *name, int af) {
	static __thread struct hostent entry;
	static __thread char buffer[8192];
	struct hostent *result = NULL;
	int error = 0;

	if (gethostbyname2_r(name, af, &entry, buffer, sizeof(buffer), &result, &error)) {
		h_errno = error;
		return NULL;
	}
	return result;
}

struct hostent *gethostbyname(const char *name) {
	return gethostbyname2(name, AF_INET);
}
