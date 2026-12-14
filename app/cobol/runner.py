"""Execução das rotinas COBOL como processos (stdin/stdout de largura fixa)."""

from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from app.cobol.copybook import Layout, RecordError, load_copybook
from app.cobol.programs import HEADER_COPYBOOK, HEADER_PREFIX, PROGRAMS, ProgramSpec
from app.config import Settings
from app.observability.context import get_request_id
from app.observability.metrics import (
    OUTCOME_BUSINESS_ERROR,
    OUTCOME_BUSY,
    OUTCOME_FAILED,
    OUTCOME_OK,
    OUTCOME_TIMEOUT,
    OUTCOME_UNAVAILABLE,
    Telemetry,
)

try:  # fcntl só existe em Unix; o fallback cobre desenvolvimento em outros SOs
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger("legacybridge.cobol")

#: Status permitidos no cabeçalho (RESPHDR.cpy). Qualquer outro valor quebra o contrato.
KNOWN_STATUS = {"00", "04", "08", "12", "99"}

#: Tetos de captura da saída da rotina. Uma rotina defeituosa imprimindo sem
#: parar não pode encher a memória da API: ao passar do teto, o processo é
#: morto e a chamada falha como erro de protocolo.
MAX_STDOUT_BYTES = 1_048_576
MAX_STDERR_BYTES = 65_536


class CobolError(Exception):
    """Falha técnica ao executar uma rotina COBOL."""

    outcome = OUTCOME_FAILED


class CobolUnavailableError(CobolError):
    outcome = OUTCOME_UNAVAILABLE


class CobolBusyError(CobolError):
    outcome = OUTCOME_BUSY


class CobolTimeoutError(CobolError):
    outcome = OUTCOME_TIMEOUT


class CobolExecutionError(CobolError):
    def __init__(self, program: str, returncode: int, stderr: str, stdout: str = "") -> None:
        detail = f" - {stdout.strip()[:120]}" if stdout.strip() else ""
        super().__init__(f"{program} terminou com código {returncode}{detail}")
        self.returncode = returncode
        self.stderr = stderr


class CobolProtocolError(CobolError):
    """A saída da rotina não respeita o contrato (cabeçalho + registros)."""


@dataclass
class CobolResult:
    program: str
    status: str
    message: str
    count: int
    total: int
    records: list[dict[str, Any]] = field(default_factory=list)
    duration_ms: float = 0.0

    @property
    def ok(self) -> bool:
        return self.status == "00"


class CobolRunner:
    def __init__(self, settings: Settings, telemetry: Telemetry) -> None:
        self.settings = settings
        self.telemetry = telemetry
        self._slots = threading.BoundedSemaphore(settings.max_concurrency)
        self._thread_lock = threading.Lock()  # fallback quando fcntl não existe
        self._layouts: dict[tuple[str, str], Layout] = {}
        self._layouts_lock = threading.Lock()
        self._header = self._layout(HEADER_COPYBOOK, HEADER_PREFIX)

    # ------------------------------------------------------------------ #
    def _layout(self, copybook: str, prefix: str) -> Layout:
        key = (copybook, prefix)
        with self._layouts_lock:
            if key not in self._layouts:
                self._layouts[key] = load_copybook(self.settings.copybook_dir / copybook, prefix=prefix)
            return self._layouts[key]

    def layouts_for(self, program: str) -> tuple[Layout, Layout | None]:
        spec = PROGRAMS[program]
        request = self._layout(spec.request_copybook, spec.request_prefix)
        detail = self._layout(spec.detail_copybook, spec.detail_prefix) if spec.detail_copybook else None
        return request, detail

    def binary_path(self, program: str) -> os.PathLike[str]:
        return self.settings.cobol_bin_dir / PROGRAMS[program].name

    def check_ready(self) -> dict[str, Any]:
        """Verificações usadas pelo endpoint /ready."""
        checks: dict[str, Any] = {}
        for name in PROGRAMS:
            path = self.binary_path(name)
            checks[f"binary:{name}"] = os.path.isfile(path) and os.access(path, os.X_OK)
        for name in PROGRAMS:
            try:
                self.layouts_for(name)
                checks[f"copybook:{name}"] = True
            except (OSError, ValueError):
                checks[f"copybook:{name}"] = False
        data_file = self.settings.customer_file
        checks["data:customers"] = os.path.isfile(data_file) and os.access(data_file, os.R_OK)
        return checks

    # ------------------------------------------------------------------ #
    @contextlib.contextmanager
    def _write_lock(self) -> Iterator[None]:
        if fcntl is None:  # pragma: no cover
            with self._thread_lock:
                yield
            return
        lock_path = self.settings.customer_file.parent / (self.settings.customer_file.name + ".lock")
        try:
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(lock_path, "a+b")  # noqa: SIM115 - fechado pelo with abaixo
        except OSError as exc:
            raise CobolUnavailableError(f"não foi possível travar o arquivo de dados: {exc}") from exc
        with handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _env(self) -> dict[str, str]:
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "LB_CUSTOMER_FILE": str(self.settings.customer_file),
            "LANG": "C.UTF-8",
        }
        for passthrough in ("LD_LIBRARY_PATH", "COB_LIBRARY_PATH", "COB_RUNTIME_CONFIG", "PYTHONPATH"):
            if passthrough in os.environ:
                env[passthrough] = os.environ[passthrough]
        return env

    # ------------------------------------------------------------------ #
    def call(self, program: str, request: dict[str, Any]) -> CobolResult:
        """Executa ``program`` com ``request`` e devolve o resultado decodificado.

        Levanta :class:`RecordError` se o pedido não couber no layout (erro do
        chamador) e subclasses de :class:`CobolError` para falhas técnicas.
        """
        spec: ProgramSpec = PROGRAMS[program]
        request_layout, detail_layout = self.layouts_for(program)
        payload = request_layout.encode(request) + b"\n"  # RecordError -> 422

        request_id = get_request_id()
        started = time.perf_counter()
        outcome, cobol_status, error = OUTCOME_FAILED, None, None
        self.telemetry.cobol_inflight.inc()
        try:
            result = self._execute(spec, payload, detail_layout)
            cobol_status = result.status
            outcome = OUTCOME_OK if result.ok else (
                OUTCOME_BUSINESS_ERROR if result.status in {"04", "08", "12"} else OUTCOME_FAILED
            )
            if outcome == OUTCOME_FAILED:
                error = f"status {result.status}: {result.message}"
            result.duration_ms = round((time.perf_counter() - started) * 1000, 3)
            return result
        except CobolError as exc:
            outcome, error = exc.outcome, f"{type(exc).__name__}: {exc}"
            raise
        except Exception as exc:
            outcome, error = OUTCOME_FAILED, f"{type(exc).__name__}: {exc}"
            raise
        finally:
            duration = time.perf_counter() - started
            self.telemetry.cobol_inflight.dec()
            self.telemetry.record_cobol(
                program=program,
                outcome=outcome,
                duration_s=duration,
                request_id=request_id,
                cobol_status=cobol_status,
                error=error,
            )
            log = logger.info if outcome in (OUTCOME_OK, OUTCOME_BUSINESS_ERROR) else logger.error
            log(
                "cobol_call",
                extra={
                    "program": program,
                    "outcome": outcome,
                    "cobol_status": cobol_status,
                    "duration_ms": round(duration * 1000, 3),
                    "error": error,
                },
            )

    def _execute(self, spec: ProgramSpec, payload: bytes, detail_layout: Layout | None) -> CobolResult:
        if not self._slots.acquire(timeout=self.settings.queue_timeout_seconds):
            raise CobolBusyError("limite de execuções COBOL simultâneas atingido")
        try:
            lock = self._write_lock() if spec.writes else contextlib.nullcontext()
            with lock:
                returncode, stdout, stderr = self._run_capped(spec, payload)
        finally:
            self._slots.release()

        if returncode != 0:
            # O COBOL ainda imprime um cabeçalho com status 99; registramos o detalhe técnico.
            stdout_head = stdout.decode("utf-8", errors="replace")[:200]
            raise CobolExecutionError(
                spec.name, returncode, stderr.decode("utf-8", errors="replace")[:500], stdout_head
            )
        return self._parse_output(spec.name, stdout, detail_layout)

    def _run_capped(self, spec: ProgramSpec, payload: bytes) -> tuple[int, bytes, bytes]:
        """Executa a rotina capturando stdout/stderr com teto de bytes."""
        try:
            proc = subprocess.Popen(  # caminho fixo do catálogo, sem shell
                [str(self.binary_path(spec.name))],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=self._env(),
                cwd=str(self.settings.base_dir),
            )
        except (FileNotFoundError, PermissionError) as exc:
            raise CobolUnavailableError(f"executável {spec.name} indisponível: {exc}") from exc

        captured: dict[str, bytes] = {}
        overflow: list[str] = []

        def drain(stream: Any, key: str, cap: int) -> None:
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = stream.read1(65_536)
                if not chunk:
                    break
                total += len(chunk)
                if total > cap:
                    overflow.append(key)
                    proc.kill()
                    break
                chunks.append(chunk)
            captured[key] = b"".join(chunks)

        readers = [
            threading.Thread(target=drain, args=(proc.stdout, "stdout", MAX_STDOUT_BYTES), daemon=True),
            threading.Thread(target=drain, args=(proc.stderr, "stderr", MAX_STDERR_BYTES), daemon=True),
        ]
        for reader in readers:
            reader.start()
        try:
            assert proc.stdin is not None
            try:
                proc.stdin.write(payload)
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass  # a rotina morreu antes de ler; o erro aparece no retorno
            proc.wait(timeout=self.settings.cobol_timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.wait()
            raise CobolTimeoutError(
                f"{spec.name} excedeu {self.settings.cobol_timeout_seconds}s"
            ) from exc
        finally:
            for reader in readers:
                reader.join(timeout=2)
        if overflow:
            raise CobolProtocolError(
                f"{spec.name}: saída excedeu o limite de captura ({overflow[0]})"
            )
        return proc.returncode, captured.get("stdout", b""), captured.get("stderr", b"")

    def _parse_output(self, program: str, stdout: bytes, detail_layout: Layout | None) -> CobolResult:
        lines = [ln.rstrip(b"\r") for ln in stdout.split(b"\n") if ln.strip()]
        if not lines:
            raise CobolProtocolError(f"{program}: saída vazia")
        try:
            header = self._header.decode(lines[0])
            details = [detail_layout.decode(ln) for ln in lines[1:]] if detail_layout else []
        except RecordError as exc:
            raise CobolProtocolError(f"{program}: registro inválido na saída ({exc})") from exc

        status = str(header["status"])
        if status not in KNOWN_STATUS:
            raise CobolProtocolError(f"{program}: status desconhecido {status!r} no cabeçalho")
        if header["total"] < header["count"]:
            raise CobolProtocolError(
                f"{program}: total ({header['total']}) menor que count ({header['count']}) no cabeçalho"
            )
        if status == "00":
            if len(details) != header["count"]:
                raise CobolProtocolError(
                    f"{program}: cabeçalho anuncia {header['count']} registro(s), recebeu {len(details)}"
                )
        elif details:
            raise CobolProtocolError(f"{program}: status {status} não deveria trazer registros")
        return CobolResult(
            program=program,
            status=status,
            message=str(header["message"]),
            count=int(header["count"]),
            total=int(header["total"]),
            records=details,
        )
