#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Gregor Koporec
set -euo pipefail
cd "$(dirname "$0")/.."
command -v docker >/dev/null || { echo "Docker is required for the Cntlm suite" >&2; exit 2; }
docker version --format '{{.Server.Version}}' >/dev/null
project="cntlm-test-$$"
compose=(docker compose -p "$project" -f tests/cntlm/compose.yml)
cleanup() { "${compose[@]}" down --volumes; }
trap cleanup EXIT
"${compose[@]}" build
"${compose[@]}" run --rm suite "$@"
