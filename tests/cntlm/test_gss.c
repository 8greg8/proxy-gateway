/* SPDX-License-Identifier: GPL-2.0-or-later
 * Copyright 2026 Gregor Koporec
 */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <gssapi/gssapi.h>
#include "config/config.h"
#include "kerberos.h"

int debug = 0;
static const char *scenario;
static size_t token_length;
static void *allocated_token;
static int releases, deletes;

OM_uint32 __wrap_gss_import_name(OM_uint32 *minor, const gss_buffer_t input,
		const gss_OID type, gss_name_t *name) {
	(void)input;
	(void)type;
	*minor = 0;
	if (!strcmp(scenario, "import-failure"))
		return GSS_S_BAD_NAME;
	*name = (gss_name_t)1;
	return GSS_S_COMPLETE;
}

OM_uint32 __wrap_gss_release_name(OM_uint32 *minor, gss_name_t *name) {
	*minor = 0;
	*name = GSS_C_NO_NAME;
	return GSS_S_COMPLETE;
}

OM_uint32 __wrap_gss_display_status(OM_uint32 *minor, OM_uint32 status,
		int type, const gss_OID mech, OM_uint32 *context, gss_buffer_t output) {
	(void)status;
	(void)type;
	(void)mech;
	*minor = 0;
	*context = 0;
	output->length = 0;
	output->value = NULL;
	return GSS_S_COMPLETE;
}

OM_uint32 __wrap_gss_init_sec_context(OM_uint32 *minor,
		const gss_cred_id_t cred, gss_ctx_id_t *context,
		const gss_name_t target, const gss_OID mech,
		OM_uint32 flags, OM_uint32 lifetime,
		const gss_channel_bindings_t bindings, const gss_buffer_t input,
		gss_OID *actual_mech, gss_buffer_t output,
		OM_uint32 *returned_flags, OM_uint32 *time_rec) {
	(void)cred;
	(void)target;
	(void)mech;
	(void)flags;
	(void)lifetime;
	(void)bindings;
	(void)input;
	(void)actual_mech;
	(void)time_rec;
	*minor = 0;
	*context = (gss_ctx_id_t)1;
	*returned_flags = 0;
	if (!strcmp(scenario, "context-failure"))
		return GSS_S_FAILURE;
	if (!strcmp(scenario, "context-continue"))
		return GSS_S_CONTINUE_NEEDED;
	output->length = token_length;
	output->value = allocated_token = malloc(token_length ? token_length : 1);
	assert(allocated_token);
	memset(output->value, 'x', token_length);
	return GSS_S_COMPLETE;
}

OM_uint32 __wrap_gss_release_buffer(OM_uint32 *minor, gss_buffer_t output) {
	*minor = 0;
	if (output->value) {
		if (output->value != allocated_token) {
			fprintf(stderr, "FAIL: releasing an uninitialized output token\n");
			exit(1);
		}
		free(allocated_token);
		allocated_token = NULL;
		releases++;
	}
	output->length = 0;
	output->value = NULL;
	return GSS_S_COMPLETE;
}

OM_uint32 __wrap_gss_delete_sec_context(OM_uint32 *minor,
		gss_ctx_id_t *context, gss_buffer_t output) {
	(void)output;
	*minor = 0;
	assert(*context != GSS_C_NO_CONTEXT);
	*context = GSS_C_NO_CONTEXT;
	deletes++;
	return GSS_S_COMPLETE;
}

int main(int argc, char **argv) {
	struct {
		unsigned char before[16];
		char buffer[BUFSIZE];
		unsigned char after[16];
	} guarded;
#ifdef VERSAT
	char *heap = malloc(BUFSIZE);
	size_t heap_size = BUFSIZE;
#endif
	struct auth_s credentials;
#ifndef VERSAT
	proxy_t proxy;
#endif
	int rc, expected;
	size_t i;
	assert(argc == 2);
	scenario = argv[1];
	memset(&credentials, 0, sizeof(credentials));
#ifndef VERSAT
	memset(&proxy, 0, sizeof(proxy));
	strcpy(proxy.hostname, "localhost");
#endif
	credentials.haskrb = KRB_CREDENTIAL_AVAILABLE;
	memset(&guarded, 0xa5, sizeof(guarded));
	token_length = !strcmp(scenario, "token-limit") ? 3063 :
		!strcmp(scenario, "token-over-limit") ? 3064 :
		!strcmp(scenario, "token-large") ? 8192 : 32;
#ifdef VERSAT
	/* this tree grows the caller's buffer instead of truncating */
	expected = !strncmp(scenario, "token-", 6);
	rc = acquire_kerberos_token("localhost", &credentials, &heap, &heap_size);
	guarded.buffer[0] = '\0';
	if (heap)
		strncpy(guarded.buffer, heap, sizeof(guarded.buffer) - 1);
	if (expected && rc)
		assert(strlen(heap) == 10 + 4 * ((token_length + 2) / 3));
#else
	expected = !strncmp(scenario, "token-", 6) &&
		strcmp(scenario, "token-over-limit") && strcmp(scenario, "token-large");
	rc = acquire_kerberos_token(&proxy, &credentials, guarded.buffer);
#endif
	assert(rc == expected);
	for (i = 0; i < sizeof(guarded.before); i++) {
		assert(guarded.before[i] == 0xa5);
		assert(guarded.after[i] == 0xa5);
	}
	if (expected) {
		assert(!strncmp(guarded.buffer, "NEGOTIATE ", 10));
#ifndef VERSAT
		assert(strlen(guarded.buffer) == 10 + 4 * ((token_length + 2) / 3));
#endif
	}
	assert(!allocated_token);
	assert(releases == (!strncmp(scenario, "token-", 6) ? 1 : 0));
	assert(deletes == (strcmp(scenario, "import-failure") ? 1 : 0));
	printf("PASS: %s\n", scenario);
	return 0;
}
