"""Opt-in, bounded execution bridge to the existing Rust graph-view binary.

The installed native binary is a *local developer artifact*, not an isolated
sandbox, credential boundary, hosted worker or authenticated telemetry source.
There is deliberately no fallback to Python when the native command fails:
an error must be visible rather than silently changing graph semantics.
"""
from __future__ import annotations

import atexit
import hashlib
import json
import os
from pathlib import Path
import select
import stat
import subprocess
from threading import BoundedSemaphore, Lock
import time
import weakref

MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
MAX_BINARY_BYTES = 256 * 1024 * 1024  # debug builds carry their symbols; release builds are a few MB
MAX_CONCURRENT = 2
TIMEOUT_SECONDS = 5.0
COMMANDS = frozenset({"summary", "page", "neighborhood", "node", "incident", "suggest-links",
                      "context", "contexts", "explain", "search", "change-impact", "decide", "guardrail"})
CONTEXT_COMMANDS = frozenset({"context", "contexts", "explain", "search", "change-impact"})  # read a bundle: {"state", "business", ...}
KINDS = {
    "summary": "LOCAL_CONTROL_ROOM_SUMMARY",
    "page": "BOUNDED_GRAPH_PAGE",
    "neighborhood": "BOUNDED_GRAPH_NEIGHBORHOOD",
    "node": "BOUNDED_NODE_DETAIL",
    "incident": "UNATTESTED_INCIDENT_INVESTIGATION",
    "suggest-links": "LINK_SUGGESTIONS",
    "context": "ENTITY_CONTEXT",
    "contexts": "ENTITY_CONTEXT_BATCH",
    "explain": "RELATIONSHIP_EXPLANATION",
    "search": "ENTITY_SEARCH",
    "change-impact": "CHANGE_IMPACT",
    "decide": "DECISION_COMMIT",
    "guardrail": "GUARDRAIL_DECISION",
}

_ORIG_SUBPROCESS_RUN = subprocess.run
_ACTIVE_POOLS: list[tuple[list, Lock]] = []


class NativeViewError(RuntimeError):
    """Read-only native projection is unavailable or violates its contract."""


def no_duplicates(pairs):
    value = {}
    for key, entry in pairs:
        if key in value:
            raise NativeViewError("native JSON response contains duplicate fields")
        value[key] = entry
    return value


ENGINE_DIR_ENV = "ONTOLOGYEX_ENGINE_DIR"
MAX_DISCOVERY_OUTPUT = 16 * 1024 * 1024
DISCOVERY_TIMEOUT_SECONDS = 60.0
# Native subprocesses never inherit the server's tokens, credentials, or session environment.
CLEAN_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}


def engine_binary(name: str) -> Path:
    """Where the Rust binary `name` lives: $ONTOLOGYEX_ENGINE_DIR, the installed
    skill's bin/ (see fetch_engine.py), then this checkout's release or debug build."""
    configured = os.environ.get(ENGINE_DIR_ENV)
    if configured:
        return Path(configured) / name
    here = Path(__file__).resolve()
    candidates = [here.parents[1] / "bin" / name]
    if len(here.parents) > 2:
        target = here.parents[2] / "engine" / "target"
        candidates += [target / "release" / name, target / "debug" / name]
    return next((c for c in candidates if c.exists()), candidates[-1])


def checked_binary(binary: Path) -> Path:
    """A regular, executable, bounded file that is not a symlink."""
    if binary.is_symlink():
        raise NativeViewError("native binary symlink not allowed")
    try:
        st = os.stat(binary, follow_symlinks=False)
    except OSError as exc:
        raise NativeViewError(
            f"Rust binary missing: build the engine or run fetch_engine.py ({binary.name})"
        ) from exc
    if not (stat.S_ISREG(st.st_mode) and 0 < st.st_size <= MAX_BINARY_BYTES
            and os.access(binary, os.X_OK)):
        raise NativeViewError("invalid or non-executable Rust binary")
    return binary


def discovery_engine(choice: str) -> str:
    """"python" or "rust". `auto` picks Rust when ontologyex-discover is installed
    (it is byte-identical and faster); a broken install still fails loudly later."""
    if choice not in ("auto", "python", "rust"):
        raise NativeViewError("unsupported discovery engine")
    if choice != "auto":
        return choice
    try:
        checked_binary(engine_binary("ontologyex-discover"))
        return "rust"
    except NativeViewError:
        return "python"


def native_discover(repo: Path, binary: Path | None = None) -> dict:
    """`discover_repo.discover(repo)` computed by `ontologyex-discover` (byte-identical output)."""
    import discover_repo

    binary = checked_binary(Path(binary) if binary is not None else engine_binary("ontologyex-discover"))
    try:
        process = subprocess.run([str(binary), "--repo", str(repo)], stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=DISCOVERY_TIMEOUT_SECONDS, check=False, env=CLEAN_ENV)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NativeViewError("native discovery unavailable or timed out") from exc
    if len(process.stdout) > MAX_DISCOVERY_OUTPUT:
        raise NativeViewError("native discovery output byte budget exceeded")
    try:
        result = json.loads(process.stdout.decode("utf-8"), object_pairs_hook=no_duplicates)
    except (UnicodeError, ValueError, TypeError) as exc:
        raise NativeViewError("native discovery returned invalid JSON") from exc
    if process.returncode == 1 and type(result) is dict and result.get("status") == "ERROR":
        raise discover_repo.DiscoveryError(str(result.get("error", "discovery failed")))
    if (process.returncode != 0 or type(result) is not dict
            or result.get("kind") != "UNREVIEWED_BUSINESS_DISCOVERY_PREVIEW"
            or result.get("execution_authorized") is not False):
        raise NativeViewError("native discovery violates trust contract")
    return result


SURFACE_TIMEOUT_SECONDS = 180.0


def native_surface(repo: Path, files: list[str], binary: Path | None = None) -> dict:
    """What the code in `files` declares, read from syntax trees by `ontologyex-discover surface`
    (Python, JavaScript/TypeScript and Go); code_surface.py places the facts and reads the other files."""
    binary = checked_binary(Path(binary) if binary is not None else engine_binary("ontologyex-discover"))
    request = json.dumps({"repo": str(repo), "files": files}).encode()
    try:
        process = subprocess.run([str(binary), "surface"], input=request, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=SURFACE_TIMEOUT_SECONDS, check=False, env=CLEAN_ENV)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise NativeViewError("native code surface unavailable or timed out") from exc
    if len(process.stdout) > MAX_DISCOVERY_OUTPUT:
        raise NativeViewError("native code surface output byte budget exceeded")
    try:
        result = json.loads(process.stdout.decode("utf-8"), object_pairs_hook=no_duplicates) if process.stdout else None
    except (UnicodeError, ValueError, TypeError) as exc:
        raise NativeViewError("native code surface returned invalid JSON") from exc
    if (process.returncode != 0 or type(result) is not dict or result.get("kind") != "ONTOLOGYEX_CODE_SURFACE_FACTS"
            or type(result.get("files")) is not dict or type(result.get("not_parsed")) is not list):
        # An ontologyex-discover from before the surface command prints its usage and exits 2.
        raise NativeViewError("this ontologyex-discover cannot read code surfaces (update it with fetch_engine.py)")
    return result


class PreparedGraph:
    """Pre-serialized, content-addressed graph or bundle snapshot for repeated queries."""
    __slots__ = ("payload", "sha256", "state_unauth", "bundle_unauth", "bindings_len")

    def __init__(self, record: dict):
        if type(record) is not dict:
            raise NativeViewError("native input cannot authorize execution")
        self.state_unauth = record.get("execution_authorized") is False
        inner = record.get("state")
        self.bundle_unauth = type(inner) is dict and inner.get("execution_authorized") is False
        bindings = record.get("bindings")
        self.bindings_len = len(bindings) if type(bindings) is list else 0
        try:
            payload = json.dumps(
                record, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError, RecursionError) as exc:
            raise NativeViewError("unable to serialize source-backed graph") from exc
        if len(payload) > MAX_INPUT_BYTES:
            raise NativeViewError("native graph input byte budget exceeded")
        self.payload = payload
        self.sha256 = hashlib.sha256(payload).hexdigest()


class _ServeWorker:
    """One bounded persistent `ontologyex-view serve` subprocess (POSIX pipes)."""

    def __init__(self, binary: Path):
        self.proc = subprocess.Popen(
            [str(binary), "serve"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=CLEAN_ENV,
            bufsize=0,
        )
        self._buf = bytearray()
        self.cached_sha256: str | None = None

    def close(self) -> None:
        proc = self.proc
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=1.0)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        else:
            try:
                proc.wait(timeout=0.2)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def read_line(self, timeout: float, max_bytes: int) -> bytes:
        assert self.proc.stdout is not None
        fd = self.proc.stdout.fileno()
        deadline = time.monotonic() + timeout
        while True:
            nl = self._buf.find(b"\n")
            if nl != -1:
                if nl > max_bytes:
                    raise NativeViewError("native view output byte budget exceeded")
                line = bytes(self._buf[:nl])
                del self._buf[: nl + 1]
                return line
            if len(self._buf) > max_bytes:
                raise NativeViewError("native view output byte budget exceeded")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired("ontologyex-view", timeout)
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                raise subprocess.TimeoutExpired("ontologyex-view", timeout)
            chunk = os.read(fd, 65536)
            if not chunk:
                raise EOFError("worker closed stdout")
            self._buf.extend(chunk)

    def send_frame(self, header: dict, payload: bytes | None) -> None:
        assert self.proc.stdin is not None
        head_bytes = (json.dumps(header, separators=(",", ":")) + "\n").encode("utf-8")
        if payload is not None:
            self.proc.stdin.write(head_bytes + payload + b"\n")
        else:
            self.proc.stdin.write(head_bytes)
        self.proc.stdin.flush()


def _shutdown_pool(pool: list[_ServeWorker], lock: Lock) -> None:
    with lock:
        workers = list(pool)
        pool.clear()
    for w in workers:
        w.close()


@atexit.register
def _shutdown_all_pools() -> None:
    for pool, lock in list(_ACTIVE_POOLS):
        _shutdown_pool(pool, lock)


class NativeView:
    def __init__(self, binary: Path | None = None):
        self.binary = checked_binary(Path(binary) if binary is not None else engine_binary("ontologyex-view"))
        self._slots = BoundedSemaphore(MAX_CONCURRENT)
        self._pool: list[_ServeWorker] = []
        self._pool_lock = Lock()
        self._serve_supported: bool | None = True if os.name == "posix" else False
        _ACTIVE_POOLS.append((self._pool, self._pool_lock))
        self._finalizer = weakref.finalize(self, _shutdown_pool, self._pool, self._pool_lock)

    def close(self) -> None:
        _shutdown_pool(self._pool, self._pool_lock)

    def prepare(self, full: dict) -> PreparedGraph:
        """Pre-encode an immutable graph or control-room bundle once for multiple queries."""
        return PreparedGraph(full)

    def _checkout_worker(self) -> _ServeWorker | None:
        with self._pool_lock:
            while self._pool:
                w = self._pool.pop()
                if w.proc.poll() is None:
                    return w
                w.close()
        try:
            worker = _ServeWorker(self.binary)
            banner_raw = worker.read_line(timeout=1.5, max_bytes=4096)
            banner = json.loads(banner_raw.decode("utf-8"), object_pairs_hook=no_duplicates)
            if (type(banner) is dict and banner.get("kind") == "ONTOLOGYEX_VIEW_READY"
                    and banner.get("execution_authorized") is False):
                return worker
        except (OSError, EOFError, ValueError, TypeError, NativeViewError, subprocess.TimeoutExpired):
            try:
                worker.close()  # type: ignore[possibly-undefined]
            except Exception:
                pass
        # Binary does not speak `serve` (e.g. older engine release): use one-shot invocations.
        self._serve_supported = False
        return None

    def _return_worker(self, worker: _ServeWorker) -> None:
        with self._pool_lock:
            if len(self._pool) < MAX_CONCURRENT and worker.proc.poll() is None:
                self._pool.append(worker)
                return
        worker.close()

    def _parse_json(self, raw: bytes) -> dict:
        if len(raw) > MAX_OUTPUT_BYTES:
            raise NativeViewError("native view output byte budget exceeded")
        try:
            return json.loads(
                raw.decode("utf-8"), object_pairs_hook=no_duplicates,
                parse_constant=lambda _: (_ for _ in ()).throw(
                    NativeViewError("nonfinite native JSON value")),
            )
        except (UnicodeError, ValueError, TypeError) as exc:
            raise NativeViewError("native view returned invalid JSON") from exc

    def _query_oneshot(self, payload: bytes, command: str, args: tuple[str, ...]) -> dict:
        try:
            # The server's GitHub token, credentials and session environment are
            # NEVER inherited by a native view subprocess. No shell is used.
            process = subprocess.run(
                [str(self.binary), command, *args],
                input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=TIMEOUT_SECONDS, check=False, env=CLEAN_ENV,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise NativeViewError("native view process unavailable or timed out") from exc
        if process.returncode != 0:
            # Never reflect raw command stderr into the browser: it could
            # contain source names, paths or information from a broken binary.
            raise NativeViewError("native view rejected source/query")
        return self._parse_json(process.stdout)

    def _query_serve(self, worker: _ServeWorker, prepared: PreparedGraph,
                     command: str, args: tuple[str, ...]) -> dict:
        send_payload = worker.cached_sha256 != prepared.sha256
        for _attempt in range(2):
            header = {
                "command": command,
                "args": list(args),
                "sha256": prepared.sha256,
                "payload_bytes": len(prepared.payload) if send_payload else 0,
            }
            worker.send_frame(header, prepared.payload if send_payload else None)
            raw_line = worker.read_line(timeout=TIMEOUT_SECONDS, max_bytes=MAX_OUTPUT_BYTES + 256)
            envelope = self._parse_json(raw_line)
            if type(envelope) is not dict:
                raise NativeViewError("native view returned invalid JSON")
            if envelope.get("ok") is True and "result" in envelope:
                worker.cached_sha256 = prepared.sha256
                result = envelope["result"]
                if type(result) is not dict:
                    raise NativeViewError("native response violates trust contract")
                return result
            if envelope.get("cache_miss") is True and not send_payload:
                send_payload = True
                continue
            worker.cached_sha256 = prepared.sha256 if send_payload else worker.cached_sha256
            raise NativeViewError("native view rejected source/query")
        raise NativeViewError("native view rejected source/query")

    def contexts(self, full: dict | PreparedGraph, entity_ids: list[str] | tuple[str, ...]) -> list[dict]:
        """Batch entity context query over one prepared or raw bundle."""
        ids = tuple(entity_ids)
        if not (1 <= len(ids) <= 256):
            raise NativeViewError("invalid native view arguments")
        batch = self.execute(full, "contexts", *ids)
        return batch["contexts"]

    def execute(self, full: dict | PreparedGraph, command: str, *args: str,
                observation_rows: list[dict] | None = None) -> dict:
        if command not in COMMANDS or any(type(arg) is not str for arg in args):
            raise NativeViewError("invalid native view invocation")
        if command == "contexts":
            args_ok = 1 <= len(args) <= 256 and all(0 < len(arg) <= 1024 for arg in args)
        else:
            expected_args = {"summary": 0, "page": 3, "neighborhood": 2,
                             "node": 1, "incident": 1, "suggest-links": 0,
                             "context": 1, "explain": 2, "search": 1, "change-impact": 0,
                             "decide": 0, "guardrail": 0}
            args_ok = len(args) == expected_args[command] and not any(
                len(arg) > 1024 or (not arg and (command != "page" or i != 1))
                for i, arg in enumerate(args)
            )
        if not args_ok:
            raise NativeViewError("invalid native view arguments")

        if isinstance(full, PreparedGraph):
            if command == "incident":
                raise NativeViewError("incident requires raw graph dict with observation rows")
            if observation_rows is not None:
                raise NativeViewError("unexpected observations for graph view")
            authorized_ok = full.bundle_unauth if command in CONTEXT_COMMANDS else full.state_unauth
            if not authorized_ok:
                raise NativeViewError("native input cannot authorize execution")
            prepared = full
        else:
            if type(full) is not dict:
                raise NativeViewError("native input cannot authorize execution")
            subject = full.get("state") if command in CONTEXT_COMMANDS else full
            if type(subject) is not dict or subject.get("execution_authorized") is not False:
                raise NativeViewError("native input cannot authorize execution")
            if command == "incident":
                if type(observation_rows) is not list or len(observation_rows) > 4096:
                    raise NativeViewError("invalid or oversized incident rows")
                input_record = {"full": full, "rows": observation_rows}
            else:
                if observation_rows is not None:
                    raise NativeViewError("unexpected observations for graph view")
                input_record = full
            prepared = PreparedGraph(input_record)
            if command == "suggest-links":
                bindings = full.get("bindings", [])
                prepared.bindings_len = len(bindings) if type(bindings) is list else 0

        if not self._slots.acquire(blocking=False):
            raise NativeViewError("native graph query concurrency limit reached")
        try:
            use_oneshot = (command in ("decide", "guardrail")
                           or subprocess.run is not _ORIG_SUBPROCESS_RUN
                           or self._serve_supported is False)
            worker = None if use_oneshot else self._checkout_worker()
            if worker is None:
                result = self._query_oneshot(prepared.payload, command, args)
            else:
                keep_worker = False
                try:
                    result = self._query_serve(worker, prepared, command, args)
                    keep_worker = True
                except NativeViewError as exc:
                    if "rejected source/query" in str(exc):
                        keep_worker = True
                    raise
                except (OSError, EOFError, subprocess.TimeoutExpired) as exc:
                    raise NativeViewError("native view process unavailable or timed out") from exc
                finally:
                    if keep_worker:
                        self._return_worker(worker)
                    else:
                        worker.close()
        finally:
            self._slots.release()

        if (type(result) is not dict or result.get("kind") != KINDS[command]
                or result.get("execution_authorized") is not False):
            raise NativeViewError("native response violates trust contract")
        if command in {"page", "neighborhood"}:
            nodes, edges = result.get("nodes"), result.get("edges")
            if (type(nodes) is not list or type(edges) is not list
                    or len(nodes) > 90 or len(edges) > 300
                    or type(result.get("summary")) is not dict
                    or result["summary"].get("execution_authorized") is not False):
                raise NativeViewError("native graph projection budget violated")
        elif command == "node":
            edges = result.get("edges")
            if type(edges) is not list or len(edges) > 40:
                raise NativeViewError("native detail budget violated")
        elif command == "incident":
            timeline = result.get("timeline")
            exposed = result.get("possible_dependents")
            direct = result.get("direct_relationships")
            history = result.get("source_history")
            if (type(timeline) is not list or len(timeline) > 32
                    or type(exposed) is not list or len(exposed) > 40
                    or type(direct) is not list or len(direct) > 40
                    or type(history) is not list or len(history) > 8
                    or result.get("root_cause") != "UNDETERMINED"
                    or result.get("observation_semantics") !=
                      "SOURCE_REPORTED_NOT_AUTHENTICATED_OR_VERIFIED"):
                raise NativeViewError("native incident safety contract violated")
        elif command == "suggest-links":
            rows = result.get("suggestions")
            if (type(rows) is not list or len(rows) > 5 * prepared.bindings_len
                    or result.get("auto_applied") != 0
                    or any(type(r) is not dict or r.get("status") != "PROPOSED" for r in rows)):
                raise NativeViewError("native suggestions violate the confirmation contract")
        elif command in CONTEXT_COMMANDS:  # bounded answers about entities, never the whole graph
            if command == "context":
                ok = (type(result.get("relationships")) is list and len(result["relationships"]) <= 200
                      and type(result.get("relied_on_by")) is list and len(result["relied_on_by"]) <= 100)
            elif command == "contexts":
                items = result.get("contexts")
                ok = (type(items) is list and len(items) == len(args)
                      and all(type(c) is dict and c.get("kind") == "ENTITY_CONTEXT"
                              and c.get("execution_authorized") is False
                              and type(c.get("relationships")) is list and len(c["relationships"]) <= 200
                              and type(c.get("relied_on_by")) is list and len(c["relied_on_by"]) <= 100
                              and "nodes" not in c and "edges" not in c
                              for c in items))
            elif command == "explain":
                ok = type(result.get("paths")) is list and len(result["paths"]) <= 10
            elif command == "change-impact":
                ok = (type(result.get("touched")) is list and len(result["touched"]) <= 500
                      and type(result.get("impacted")) is list and len(result["impacted"]) <= 100)
            else:
                ok = type(result.get("results")) is list and len(result["results"]) <= 25
            if not ok or "nodes" in result or "edges" in result:
                raise NativeViewError("native entity answer budget violated")
        elif command == "guardrail":
            if result.get("decision") not in ("deny", "ask", "none"):
                raise NativeViewError("native guardrail response violates non-allow decision contract")
        elif "nodes" in result or "edges" in result or "source_evidence" in result:
            raise NativeViewError("native summary contains full graph")
        return result
