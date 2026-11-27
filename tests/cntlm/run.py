# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Gregor Koporec
"""Isolated real-GSS reproduction. No host configuration or credentials."""
import argparse
import base64
import concurrent.futures
import contextlib
import ctypes
import hashlib
import http.client
import http.server
import json
import os
from pathlib import Path
import select
import shutil
import socket
import subprocess
import tempfile
import threading
import time


class Buffer(ctypes.Structure):
    _fields_ = [("length", ctypes.c_size_t), ("value", ctypes.c_void_p)]


class Acceptor:
    def __init__(self):
        self.lib = ctypes.CDLL("libgssapi_krb5.so.2")
        self.lib.gss_accept_sec_context.argtypes = [
            ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_void_p, ctypes.POINTER(Buffer), ctypes.c_void_p,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(Buffer),
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ]
        self.lib.gss_accept_sec_context.restype = ctypes.c_uint32
        self.lib.gss_delete_sec_context.argtypes = [
            ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_void_p,
        ]
        self.lib.gss_release_buffer.argtypes = [
            ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(Buffer),
        ]

    def accepts(self, authorization):
        if not authorization or not authorization.lower().startswith("negotiate "):
            return False
        raw = base64.b64decode(authorization.split(" ", 1)[1], validate=True)
        data = ctypes.create_string_buffer(raw)
        incoming = Buffer(len(raw), ctypes.cast(data, ctypes.c_void_p))
        outgoing = Buffer()
        ctx = ctypes.c_void_p()
        minor = ctypes.c_uint32()
        try:
            major = self.lib.gss_accept_sec_context(
                ctypes.byref(minor), ctypes.byref(ctx), None,
                ctypes.byref(incoming), None, None, None,
                ctypes.byref(outgoing), None, None, None,
            )
            return major == 0
        finally:
            self.lib.gss_release_buffer(ctypes.byref(minor), ctypes.byref(outgoing))
            if ctx.value:
                self.lib.gss_delete_sec_context(ctypes.byref(minor), ctypes.byref(ctx), None)


PRELOAD = ""
BLOCK = bytes(range(256)) * 256
MANIFEST = b'{"schemaVersion":2,"layers":[]}'


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, acceptor=None):
        super().__init__(("127.0.0.1", port), Handler)
        self.acceptor = acceptor
        self.accepted = 0
        self.rejected = 0
        self.lock = threading.Lock()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def send_response(self, code, message=None):
        self.status_code = code
        super().send_response(code, message)

    def end_headers(self):
        # A real parent proxy keeps connections open; Cntlm only caches them then.
        if self.command == "GET" and self.status_code != 407:
            self.send_header("Proxy-Connection", "keep-alive")
        super().end_headers()

    def authorized(self):
        if self.server.acceptor is None:
            return True
        accepted = self.server.acceptor.accepts(self.headers.get("Proxy-Authorization"))
        with self.server.lock:
            if accepted:
                self.server.accepted += 1
            else:
                self.server.rejected += 1
        if not accepted:
            self.send_response(407)
            self.send_header("Proxy-Authenticate", "Negotiate")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
        return accepted

    def do_GET(self):
        if not self.authorized():
            return
        if "/redirect" in self.path:
            self.send_response(307)
            self.send_header("Location", "http://origin.invalid/v2/test/blobs/sha256:test")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if "/manifests/" in self.path:
            self.send_response(200)
            self.send_header("Content-Length", str(len(MANIFEST)))
            self.end_headers()
            self.wfile.write(MANIFEST)
            return
        size = 32 * 1024 * 1024 if "/large" in self.path else len(BLOCK)
        offset = 0
        status = 200
        if self.headers.get("Range") == "bytes=1024-2047":
            offset, size, status = 1024, 1024, 206
        self.send_response(status)
        self.send_header("Content-Length", str(size))
        if status == 206:
            self.send_header("Content-Range", f"bytes 1024-2047/{len(BLOCK)}")
        self.end_headers()
        try:
            while size:
                chunk = BLOCK[offset:offset + min(size, len(BLOCK) - offset)]
                self.wfile.write(chunk)
                size -= len(chunk)
                offset = 0
        except (BrokenPipeError, ConnectionResetError):
            # Expected when the process under investigation crashes.
            self.close_connection = True

    def do_CONNECT(self):
        if not self.authorized():
            return
        with socket.create_connection(("127.0.0.1", 18082), timeout=10) as upstream:
            self.send_response(200)
            self.end_headers()
            self.close_connection = True
            while True:
                ready, _, _ = select.select([self.connection, upstream], [], [], 10)
                if not ready:
                    return
                for source in ready:
                    data = source.recv(65536)
                    if not data:
                        return
                    target = upstream if source is self.connection else self.connection
                    target.sendall(data)


def command(args, **kwargs):
    result = subprocess.run(args, check=True, capture_output=True, text=True, **kwargs)
    return result.stdout.strip()


def wait_port(port, process):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"process exited before readiness: {process.returncode}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError(f"port {port} not ready")


@contextlib.contextmanager
def process(args, log, env=None):
    with log.open("w") as output:
        child = subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT, env=env)
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)


def setup_realm(root, kdc_tcp=False):
    config = root / "krb5.conf"
    tcp_line = " udp_preference_limit = 1\n" if kdc_tcp else ""
    config.write_text(f"""[libdefaults]
 default_realm = TEST.INVALID
 dns_lookup_kdc = false
 dns_lookup_realm = false
 rdns = false
 dns_canonicalize_hostname = false
{tcp_line}[domain_realm]
 localhost = TEST.INVALID
[kdcdefaults]
 kdc_ports = 18088
 kdc_tcp_ports = 18088
[realms]
 TEST.INVALID = {{
  kdc = 127.0.0.1:18088
  database_name = {root}/principal
  key_stash_file = {root}/stash
  acl_file = {root}/acl
 }}
""")
    os.environ.update(KRB5_CONFIG=str(config), KRB5_KDC_PROFILE=str(config),
                      KRB5CCNAME=f"FILE:{root}/ccache", KRB5_KTNAME=str(root / "server.keytab"))
    command(["kdb5_util", "create", "-s", "-P", "local-test-master"])
    for principal in ["tester", "HTTP/localhost"]:
        command(["kadmin.local", "-q", f"addprinc -randkey {principal}"])
    command(["kadmin.local", "-q", f"ktadd -k {root}/client.keytab tester"])
    command(["kadmin.local", "-q", f"ktadd -k {root}/server.keytab HTTP/localhost"])


def request(path, *, direct=False, connect=False, ranged=False, connection=None):
    own = connection is None
    client = connection or http.client.HTTPConnection("127.0.0.1", 18080, timeout=15)
    if connect:
        client.set_tunnel("origin.invalid", 18082)
    headers = {"Proxy-Connection": "keep-alive"}
    if ranged:
        headers["Range"] = "bytes=1024-2047"
    target = path if connect else (
        f"http://127.0.0.1:18082{path}" if direct else f"http://origin.invalid{path}")
    try:
        client.request("GET", target, headers=headers)
        response = client.getresponse()
        expected_status = 206 if ranged else 307 if "/redirect" in path else 200
        if response.status != expected_status:
            raise AssertionError(f"{path}: HTTP {response.status}, expected {expected_status}")
        digest = hashlib.sha256()
        count = 0
        while chunk := response.read(65536):
            digest.update(chunk)
            count += len(chunk)
        if "/redirect" in path:
            assert response.getheader("Location") == "http://origin.invalid/v2/test/blobs/sha256:test"
            expected = b""
        elif "/manifests/" in path:
            expected = MANIFEST
        elif ranged:
            expected = BLOCK[1024:2048]
        else:
            expected = BLOCK
        total = 32 * 1024 * 1024 if "/large" in path else len(expected)
        expected_hash = hashlib.sha256()
        for _ in range(total // len(expected) if expected else 0):
            expected_hash.update(expected)
        assert count == total and digest.digest() == expected_hash.digest(), f"{path}: payload mismatch"
    finally:
        if own:
            client.close()


def workload(concurrency, requests):
    deadline = time.monotonic() + 300
    completed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(request, "/large" if i % 100 == 0 else
                               "/v2/test/blobs/sha256:test") for i in range(requests)]
        for future in concurrent.futures.as_completed(futures, timeout=300):
            future.result()
            completed += 1
            if time.monotonic() > deadline:
                raise TimeoutError("workload profile exceeded 300 seconds")
    return completed


class Flaky:
    """An upstream proxy whose listening socket can be taken down and restored."""

    def __init__(self, port, acceptor):
        self.port, self.acceptor = port, acceptor

    def start(self):
        self.server = Server(self.port, self.acceptor)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


def chaos_variant(root, binary, label, duration, under_gdb, cold=False):
    """Two parent proxies that alternately refuse connections, so Cntlm switches parents
    while keep-alive connections are cached."""
    config = root / "cntlm.conf"
    config.write_text("""Username tester
Domain TEST.INVALID
Password local-test-only
Proxy localhost:18081
Proxy localhost:18083
NoProxy 127.0.0.1
Listen 127.0.0.1:18080
""")
    args = [str(binary), "-v", "-f", "-a", "gss", "-c", str(config)]
    if under_gdb:
        args = ["gdb", "-batch", "-ex", "handle SIGPIPE nostop noprint pass", "-ex", "run",
                "-ex", "bt 25", "-ex", "info registers rip rsp", "--args"] + args
    acceptor = Acceptor()
    flaky = [Flaky(18081, acceptor), Flaky(18083, acceptor)]
    for proxy in flaky:
        proxy.start()
    stop = threading.Event()
    stats = {"ok": 0, "error": 0}
    result = {"variant": label, "verdict": "pass"}

    def refresh():
        # like the container's cron job: kinit from the keytab replaces the ticket cache,
        # so the next requests have to fetch service tickets from the KDC themselves
        while not stop.is_set():
            subprocess.run(["kinit", "-kt", str(root / "client.keytab"), "tester"],
                           capture_output=True)
            time.sleep(0.05)

    def churn():
        while not stop.is_set():
            for proxy in flaky:
                proxy.stop()
                time.sleep(0.15)
                proxy.start()
                time.sleep(0.3)

    def worker(index):
        while not stop.is_set():
            try:
                if index % 4 == 0:
                    request("/v2/test/blobs/sha256:test", connect=True)
                else:
                    request("/v2/test/blobs/sha256:test")
                stats["ok"] += 1
            except Exception:
                stats["error"] += 1

    log = root / f"{label}.log"
    env = dict(os.environ, LD_PRELOAD=PRELOAD) if PRELOAD else None
    with process(args, log, env) as child:
        try:
            wait_port(18080, child)
            threads = [threading.Thread(target=refresh if cold else churn, daemon=True)] + [
                threading.Thread(target=worker, args=(n,), daemon=True) for n in range(8)]
            for thread in threads:
                thread.start()
            deadline = time.monotonic() + duration
            while time.monotonic() < deadline and child.poll() is None:
                time.sleep(0.1)
        finally:
            stop.set()
            time.sleep(0.5)
        if under_gdb:
            time.sleep(1)
        result["exit"] = child.poll()
    for proxy in flaky:
        with contextlib.suppress(Exception):
            proxy.stop()
    text = log.read_text(errors="replace")
    crashed = "SIGSEGV" in text or "SIGABRT" in text or (
        result["exit"] is not None and result["exit"] != 0 and not under_gdb)
    if crashed:
        result["verdict"] = "crash"
        result["evidence"] = [line for line in text.splitlines()
                              if line.startswith(("#", "Program received", "rip", "rsp"))][:30]
    result.update(stats)
    result["parent_switches"] = text.count("Proxy connect failed")
    result["cache_stores"] = text.count("Storing the connection for reuse")
    result["cache_hits"] = text.count("Found autenticated connection")
    result["gss_tokens_sent"] = text.count("Using Negotiation")
    print(json.dumps(result), flush=True)
    return result


def variant(root, binary, label, requests, serialized=False):
    config = root / "cntlm.conf"
    config.write_text("""Username tester
Domain TEST.INVALID
Password local-test-only
Proxy localhost:18081
NoProxy 127.0.0.1
Listen 127.0.0.1:18080
""")
    args = [str(binary), "-f", "-a", "gss", "-c", str(config)]
    if serialized:
        args.append("-s")
    result = {"variant": label, "requests": 0, "failures": 0, "verdict": "fail"}
    with process(args, root / f"{label}.log") as child:
        try:
            wait_port(18080, child)
            request("/v2/test/manifests/latest", direct=True)
            request("/v2/test/manifests/latest")
            request("/v2/test/blobs/sha256:test", connect=True)
            request("/redirect")
            request("/v2/test/blobs/sha256:test", ranged=True)
            if not serialized:
                with contextlib.closing(http.client.HTTPConnection(
                        "127.0.0.1", 18080, timeout=15)) as keepalive:
                    for _ in range(3):
                        request("/v2/test/manifests/latest", connection=keepalive)
            for concurrency in ([1] if serialized else [1, 8, 32]):
                result["requests"] += workload(concurrency, requests)
            if child.poll() is not None:
                raise RuntimeError(f"Cntlm exited: {child.returncode}")
            status = Path(f"/proc/{child.pid}/status").read_text()
            result["memory"] = [line for line in status.splitlines()
                                if line.startswith(("VmSize:", "VmRSS:"))]
            result["verdict"] = "pass"
        except (OSError, http.client.HTTPException, AssertionError, RuntimeError,
                TimeoutError) as error:
            result["failures"] += 1
            result["error"] = str(error)
            time.sleep(0.2)
        result["exit"] = child.poll()
        if child.returncode is not None and child.returncode < 0:
            result["signal"] = -child.returncode
    print(json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["reproduce", "regression", "chaos", "cold"], default="regression")
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--binary", type=Path, default=Path("/candidate/cntlm"))
    parser.add_argument("--duration", type=int, default=20)
    parser.add_argument("--gdb", action="store_true")
    parser.add_argument("--kdc-tcp", action="store_true")
    parser.add_argument("--preload", default="", help="LD_PRELOAD library for the Cntlm process only")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--only", default="", help="cold mode: comma separated subset of baseline,versat")
    parser.add_argument("--stacks", default="", help="comma separated extra worker stack sizes in KiB (cold mode)")
    parser.add_argument("--focused", action="store_true", help="run deterministic GSS failure tests only")
    args = parser.parse_args()
    global PRELOAD
    PRELOAD = args.preload
    if args.requests < 1:
        parser.error("--requests must be positive")
    if args.focused:
        failures = 0
        for case in ["import-failure", "context-failure", "context-continue",
                     "token-small", "token-limit", "token-over-limit", "token-large"]:
            result = subprocess.run([str(args.binary.parent / "test_gss"), case],
                                    capture_output=True, text=True)
            print(json.dumps({"case": case, "exit": result.returncode,
                              "output": (result.stdout + result.stderr).strip()}), flush=True)
            failures += result.returncode != 0
        raise SystemExit(1 if failures else 0)
    print(json.dumps({"architecture": command(["uname", "-m"]),
                      "alpine": Path("/etc/alpine-release").read_text().strip(),
                      "packages": command(["apk", "list", "--installed", "musl", "krb5-libs"])}))
    with tempfile.TemporaryDirectory(prefix="cntlm-tests-") as temp:
        root = Path(temp)
        setup_realm(root, args.kdc_tcp)
        with process(["krb5kdc", "-n"], root / "kdc.log") as kdc:
            wait_port(18088, kdc)
            command(["kinit", "-kt", str(root / "client.keytab"), "tester"])
            origin = Server(18082)
            upstream = Server(18081, Acceptor())
            for server in [origin, upstream]:
                threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                if args.mode == "cold":
                    upstream.shutdown()
                    upstream.server_close()
                    runs = [("baseline", Path("/baseline/cntlm")), ("versat", Path("/versat/cntlm"))]
                    if args.only:
                        runs = [r for r in runs if r[0] in args.only.split(",")]
                    for kib in [int(v) for v in args.stacks.split(",") if v]:
                        build = root / f"stack-{kib}"
                        shutil.copytree("/baseline", build)
                        main_c = build / "main.c"
                        main_c.write_text(main_c.read_text().replace(
                            "#define STACK_SIZE\tsizeof(void *)*8*1024",
                            f"#define STACK_SIZE {kib * 1024}"))
                        command(["make", "-B", "FLAGS=-g -fno-omit-frame-pointer -fstack-usage"], cwd=build)
                        runs.append((f"stack{kib}k", build / "cntlm"))
                    for name, path in runs:
                        for repeat in range(args.runs):
                            chaos_variant(root, path, f"cold-{name}{'-preload' if PRELOAD else ''}-{repeat}", args.duration,
                                          args.gdb, cold=True)
                elif args.mode == "chaos":
                    upstream.shutdown()
                    upstream.server_close()
                    for repeat in range(3):
                        chaos_variant(root, args.binary, f"chaos-{repeat}", args.duration, args.gdb)
                elif args.mode == "regression":
                    result = variant(root, args.binary, "candidate", args.requests)
                    if result["verdict"] != "pass" or upstream.accepted == 0:
                        raise SystemExit("FAIL: runtime regression or no validated real GSS token")
                else:
                    for repeat in range(3):
                        variant(root, Path("/baseline/cntlm"), f"baseline-{repeat}", args.requests)
                    variant(root, Path("/baseline/cntlm"), "serialized", args.requests, True)
                    for size in [65536, 131072, 262144, 524288, 1048576, 2097152]:
                        build = root / f"stack-{size}"
                        shutil.copytree("/baseline", build)
                        main_c = build / "main.c"
                        main_c.write_text(main_c.read_text().replace(
                            "#define STACK_SIZE\tsizeof(void *)*8*1024",
                            f"#define STACK_SIZE {size}"))
                        command(["make", "-B", "FLAGS=-g -fno-omit-frame-pointer -fstack-usage"], cwd=build)
                        for repeat in range(3):
                            variant(root, build / "cntlm", f"stack-{size}-{repeat}", args.requests)
                print(json.dumps({"validated_gss_tokens": upstream.accepted,
                                  "rejected_authentication": upstream.rejected}), flush=True)
            finally:
                for server in [origin, upstream]:
                    server.shutdown()
                    server.server_close()


if __name__ == "__main__":
    main()
