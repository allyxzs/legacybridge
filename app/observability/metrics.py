"""Métricas no formato de texto do Prometheus (sem dependências externas)."""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

DEFAULT_BUCKETS: tuple[float, ...] = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(names: tuple[str, ...], values: tuple[str, ...], extra: str = "") -> str:
    pairs = [f'{n}="{_escape(v)}"' for n, v in zip(names, values, strict=True)]
    if extra:
        pairs.append(extra)
    return "{" + ",".join(pairs) + "}" if pairs else ""


class _Metric:
    kind = ""

    def __init__(self, name: str, help_text: str, labelnames: Iterable[str] = ()) -> None:
        self.name = name
        self.help = help_text
        self.labelnames = tuple(labelnames)
        self._lock = threading.Lock()

    def _key(self, labels: dict[str, str]) -> tuple[str, ...]:
        if set(labels) != set(self.labelnames):
            raise ValueError(f"{self.name}: esperado labels {self.labelnames}, recebido {tuple(labels)}")
        return tuple(str(labels[n]) for n in self.labelnames)

    def header(self) -> list[str]:
        return [f"# HELP {self.name} {self.help}", f"# TYPE {self.name} {self.kind}"]

    def render(self) -> list[str]:  # pragma: no cover - interface
        raise NotImplementedError


class Counter(_Metric):
    kind = "counter"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._values: dict[tuple[str, ...], float] = {}

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        key = self._key(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount

    def value(self, **labels: str) -> float:
        with self._lock:
            return self._values.get(self._key(labels), 0.0)

    def render(self) -> list[str]:
        with self._lock:
            items = sorted(self._values.items())
        return [f"{self.name}{_labels(self.labelnames, k)} {_fmt(v)}" for k, v in items]


class Gauge(_Metric):
    kind = "gauge"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._values: dict[tuple[str, ...], float] = {}

    def set(self, value: float, **labels: str) -> None:
        with self._lock:
            self._values[self._key(labels)] = value

    def inc(self, amount: float = 1.0, **labels: str) -> None:
        key = self._key(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount

    def dec(self, amount: float = 1.0, **labels: str) -> None:
        self.inc(-amount, **labels)

    def render(self) -> list[str]:
        with self._lock:
            items = sorted(self._values.items())
        return [f"{self.name}{_labels(self.labelnames, k)} {_fmt(v)}" for k, v in items]


class Histogram(_Metric):
    kind = "histogram"

    def __init__(
        self,
        name: str,
        help_text: str,
        labelnames: Iterable[str] = (),
        buckets: tuple[float, ...] = DEFAULT_BUCKETS,
    ) -> None:
        super().__init__(name, help_text, labelnames)
        self.buckets = tuple(sorted(buckets))
        self._data: dict[tuple[str, ...], tuple[list[int], float, int]] = {}

    def observe(self, value: float, **labels: str) -> None:
        key = self._key(labels)
        with self._lock:
            counts, total, n = self._data.get(key, ([0] * len(self.buckets), 0.0, 0))
            for i, bound in enumerate(self.buckets):
                if value <= bound:
                    counts[i] += 1
            self._data[key] = (counts, total + value, n + 1)

    def render(self) -> list[str]:
        with self._lock:
            items = sorted((k, (list(c), s, n)) for k, (c, s, n) in self._data.items())
        lines: list[str] = []
        for key, (counts, total, n) in items:
            for bound, cnt in zip(self.buckets, counts, strict=True):
                le = f'le="{_fmt(bound)}"'
                lines.append(f"{self.name}_bucket{_labels(self.labelnames, key, le)} {cnt}")
            inf = 'le="+Inf"'
            lines.append(f"{self.name}_bucket{_labels(self.labelnames, key, inf)} {n}")
            lines.append(f"{self.name}_sum{_labels(self.labelnames, key)} {_fmt(total)}")
            lines.append(f"{self.name}_count{_labels(self.labelnames, key)} {n}")
        return lines


def _fmt(value: float) -> str:
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    if float(value).is_integer():
        return str(int(value))
    return repr(float(value))


class Registry:
    def __init__(self) -> None:
        self._metrics: list[_Metric] = []

    def register(self, metric: _Metric) -> _Metric:
        self._metrics.append(metric)
        return metric

    def render(self) -> str:
        lines: list[str] = []
        for metric in self._metrics:
            body = metric.render()
            lines.extend(metric.header())
            lines.extend(body)
        return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# Registro de operações (últimas N chamadas ao COBOL)
# --------------------------------------------------------------------------- #

OUTCOME_OK = "ok"
OUTCOME_BUSINESS_ERROR = "business_error"
OUTCOME_FAILED = "failed"
OUTCOME_TIMEOUT = "timeout"
OUTCOME_UNAVAILABLE = "unavailable"
OUTCOME_BUSY = "busy"


@dataclass(frozen=True)
class Operation:
    timestamp: str
    request_id: str
    program: str
    outcome: str
    cobol_status: str | None
    duration_ms: float
    error: str | None = None


class OperationLog:
    """Buffer circular thread-safe com as operações mais recentes."""

    def __init__(self, capacity: int = 500) -> None:
        self._items: deque[Operation] = deque(maxlen=max(1, capacity))
        self._lock = threading.Lock()

    def add(self, op: Operation) -> None:
        with self._lock:
            self._items.append(op)

    def recent(
        self, limit: int = 50, program: str | None = None, outcome: str | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._items)
        if program:
            items = [i for i in items if i.program == program]
        if outcome:
            items = [i for i in items if i.outcome == outcome]
        return [asdict(i) for i in reversed(items)][:limit]

    def summary(self) -> dict[str, Any]:
        with self._lock:
            items = list(self._items)
        per_program: dict[str, dict[str, Any]] = {}
        for op in items:
            stats = per_program.setdefault(op.program, {"calls": 0, "durations": [], "outcomes": {}})
            stats["calls"] += 1
            stats["durations"].append(op.duration_ms)
            stats["outcomes"][op.outcome] = stats["outcomes"].get(op.outcome, 0) + 1
        programs = {}
        for name, stats in sorted(per_program.items()):
            durations = sorted(stats["durations"])
            p95 = durations[min(len(durations) - 1, math.ceil(0.95 * len(durations)) - 1)]
            programs[name] = {
                "calls": stats["calls"],
                "avg_ms": round(sum(durations) / len(durations), 3),
                "p95_ms": round(p95, 3),
                "max_ms": round(durations[-1], 3),
                "outcomes": stats["outcomes"],
            }
        return {"window_size": len(items), "programs": programs}


class Telemetry:
    """Agrupa as métricas Prometheus e o registro de operações da aplicação."""

    def __init__(self, operations_capacity: int = 500, version: str = "0") -> None:
        self.started_at = time.time()
        self.registry = Registry()
        self.operations = OperationLog(operations_capacity)

        self.http_requests = self.registry.register(
            Counter("legacybridge_http_requests_total", "Requisições HTTP atendidas.", ("method", "path", "status"))
        )
        self.http_duration = self.registry.register(
            Histogram("legacybridge_http_request_duration_seconds", "Duração das requisições HTTP.", ("method", "path"))
        )
        self.cobol_calls = self.registry.register(
            Counter("legacybridge_cobol_calls_total", "Chamadas a rotinas COBOL.", ("program", "outcome"))
        )
        self.cobol_duration = self.registry.register(
            Histogram("legacybridge_cobol_duration_seconds", "Duração das rotinas COBOL.", ("program",))
        )
        self.cobol_inflight = self.registry.register(
            Gauge("legacybridge_cobol_inflight", "Rotinas COBOL em execução agora.")
        )
        self.auth_failures = self.registry.register(
            Counter("legacybridge_auth_failures_total", "Falhas de autenticação/autorização.", ("reason",))
        )
        build = self.registry.register(
            Gauge("legacybridge_build_info", "Versão da aplicação.", ("version",))
        )
        build.set(1, version=version)
        self.uptime = self.registry.register(Gauge("legacybridge_uptime_seconds", "Segundos desde o início."))

    def record_cobol(
        self,
        *,
        program: str,
        outcome: str,
        duration_s: float,
        request_id: str,
        cobol_status: str | None = None,
        error: str | None = None,
    ) -> None:
        self.cobol_calls.inc(program=program, outcome=outcome)
        self.cobol_duration.observe(duration_s, program=program)
        self.operations.add(
            Operation(
                timestamp=datetime.now(UTC).isoformat(timespec="milliseconds"),
                request_id=request_id,
                program=program,
                outcome=outcome,
                cobol_status=cobol_status,
                duration_ms=round(duration_s * 1000, 3),
                error=error,
            )
        )

    def render_metrics(self) -> str:
        self.uptime.set(round(time.time() - self.started_at, 3))
        return self.registry.render()
