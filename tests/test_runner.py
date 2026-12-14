import stat
import sys
import threading
from decimal import Decimal

import pytest

from app.cobol.copybook import RecordError
from app.cobol.runner import (
    CobolExecutionError,
    CobolProtocolError,
    CobolRunner,
    CobolTimeoutError,
    CobolUnavailableError,
)
from app.config import load_settings
from tests.conftest import make_env


def _fake_env(tmp_path, **overrides):
    """Ambiente com diretório de binários SEMPRE temporário (nunca toca cobol/bin)."""
    return make_env(tmp_path, LB_COBOL_BIN_DIR=str(tmp_path / "fakebin"), **overrides)


def _script(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def test_custinq_found(runner):
    result = runner.call("custinq", {"cust_id": 1})
    assert result.ok and result.count == 1
    assert result.records[0]["name"] == "Ana Beatriz Souza"
    assert result.records[0]["balance"] == Decimal("15230.50")


def test_custinq_not_found_is_business_status_not_exception(runner):
    result = runner.call("custinq", {"cust_id": 999999})
    assert result.status == "04" and result.records == []


def test_custlist_pagination_and_filter(runner):
    page = runner.call("custlist", {"offset": 0, "limit": 5, "status": ""})
    assert page.count == 5 and page.total == 12
    last = runner.call("custlist", {"offset": 10, "limit": 5, "status": ""})
    assert last.count == 2
    inactive = runner.call("custlist", {"offset": 0, "limit": 0, "status": "I"})
    assert inactive.total == 2 and {r["status"] for r in inactive.records} == {"I"}


def test_custlist_limit_over_100_rejected_by_cobol(runner):
    # PIC 9(3) aceita 101: a regra de negócio é do COBOL
    result = runner.call("custlist", {"offset": 0, "limit": 101, "status": ""})
    assert result.status == "08"


def test_custadd_creates_and_rejects_duplicate(runner):
    payload = {"name": "Roberta Menezes", "document": "98765432100", "email": "r@example.com", "balance": Decimal("10.5")}
    created = runner.call("custadd", payload)
    assert created.ok and created.records[0]["id"] == 13
    assert runner.call("custinq", {"cust_id": 13}).records[0]["name"] == "Roberta Menezes"
    duplicate = runner.call("custadd", payload)
    assert duplicate.status == "12"


def test_custadd_business_validation(runner):
    base = {"name": "X", "document": "1", "email": "a@b.co", "balance": Decimal("0")}
    assert runner.call("custadd", {**base, "email": "sem-arroba"}).status == "08"
    assert runner.call("custadd", {**base, "balance": Decimal("-1")}).status == "08"
    assert runner.call("custadd", {**base, "name": ""}).status == "08"


def test_concurrent_writes_do_not_collide(runner):
    ids, errors = [], []

    def worker(n):
        try:
            res = runner.call(
                "custadd",
                {"name": f"Cliente {n}", "document": f"{n:011d}", "email": f"c{n}@example.com", "balance": Decimal("1")},
            )
            ids.append(res.records[0]["id"])
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(1, 9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert sorted(ids) == list(range(13, 21))


def test_loancalc_price_table(runner):
    result = runner.call("loancalc", {"principal": Decimal("25000"), "annual_rate": Decimal("12"), "months": 36})
    rec = result.records[0]
    assert rec["installment"] == Decimal("830.36")
    assert rec["total_paid"] == Decimal("29892.96")
    assert rec["total_interest"] == Decimal("4892.96")
    assert rec["monthly_rate"] == Decimal("0.01000000")


def test_loancalc_zero_rate_and_validation(runner):
    zero = runner.call("loancalc", {"principal": Decimal("1200"), "annual_rate": Decimal("0"), "months": 12})
    assert zero.records[0]["installment"] == Decimal("100.00")
    assert runner.call("loancalc", {"principal": Decimal("100"), "annual_rate": Decimal("1"), "months": 0}).status == "08"
    assert runner.call("loancalc", {"principal": Decimal("100"), "annual_rate": Decimal("1"), "months": 361}).status == "08"


def test_request_that_does_not_fit_layout_raises_record_error(runner):
    with pytest.raises(RecordError):
        runner.call("custadd", {"name": "N" * 31, "document": "1", "email": "a@b.co", "balance": Decimal("0")})
    with pytest.raises(RecordError):
        runner.call("custadd", {"name": "Linha\nInjetada", "document": "1", "email": "a@b.co", "balance": Decimal("0")})


def test_missing_binary_is_unavailable(tmp_path, telemetry):
    settings = load_settings(make_env(tmp_path, LB_COBOL_BIN_DIR=str(tmp_path / "nada")))
    with pytest.raises(CobolUnavailableError):
        CobolRunner(settings, telemetry).call("custinq", {"cust_id": 1})
    assert telemetry.cobol_calls.value(program="custinq", outcome="unavailable") == 1


def test_timeout_kills_slow_program(tmp_path, telemetry):
    settings = load_settings(_fake_env(tmp_path, LB_COBOL_TIMEOUT_SECONDS="0.3"))
    _script(settings.cobol_bin_dir / "custinq", "import time; time.sleep(5)")
    with pytest.raises(CobolTimeoutError):
        CobolRunner(settings, telemetry).call("custinq", {"cust_id": 1})
    assert telemetry.operations.recent()[0]["outcome"] == "timeout"


def test_nonzero_exit_code_is_execution_error(tmp_path, telemetry):
    settings = load_settings(_fake_env(tmp_path))
    _script(settings.cobol_bin_dir / "custinq", "import sys; sys.stderr.write('boom'); sys.exit(12)")
    with pytest.raises(CobolExecutionError) as info:
        CobolRunner(settings, telemetry).call("custinq", {"cust_id": 1})
    assert info.value.returncode == 12 and "boom" in info.value.stderr


@pytest.mark.parametrize("output", ["", "lixo sem formato\n", "00OK" + " " * 56 + "0001000001\n"])
def test_garbage_output_is_protocol_error(tmp_path, telemetry, output):
    settings = load_settings(_fake_env(tmp_path))
    _script(settings.cobol_bin_dir / "custinq", f"import sys; sys.stdout.write({output!r})")
    with pytest.raises(CobolProtocolError):
        CobolRunner(settings, telemetry).call("custinq", {"cust_id": 1})


def test_ready_checks(runner, settings):
    assert all(runner.check_ready().values())
    settings.customer_file.unlink()
    assert runner.check_ready()["data:customers"] is False


def test_telemetry_records_calls(runner, telemetry):
    runner.call("custinq", {"cust_id": 1})
    runner.call("custinq", {"cust_id": 424242})
    assert telemetry.cobol_calls.value(program="custinq", outcome="ok") == 1
    assert telemetry.cobol_calls.value(program="custinq", outcome="business_error") == 1
    assert telemetry.operations.summary()["programs"]["custinq"]["calls"] == 2


def test_custdoc_by_document(runner):
    found = runner.call("custdoc", {"document": "11144477735"})
    assert found.ok and found.records[0]["name"] == "Ana Beatriz Souza"
    cnpj = runner.call("custdoc", {"document": "11222333000181"})
    assert cnpj.ok and cnpj.records[0]["id"] == 4
    assert runner.call("custdoc", {"document": "00000000000"}).status == "04"
    assert runner.call("custdoc", {"document": "123"}).status == "08"


def test_huge_cobol_output_is_capped(tmp_path, telemetry):
    settings = load_settings(_fake_env(tmp_path))
    _script(
        settings.cobol_bin_dir / "custinq",
        "import sys\nwhile True:\n    sys.stdout.write('x' * 65536)\n    sys.stdout.flush()",
    )
    with pytest.raises(CobolProtocolError, match="limite de captura"):
        CobolRunner(settings, telemetry).call("custinq", {"cust_id": 1})


def test_busy_outcome_is_distinct(tmp_path, telemetry):
    settings = load_settings(
        _fake_env(tmp_path, LB_MAX_CONCURRENCY="1", LB_QUEUE_TIMEOUT_SECONDS="0")
    )
    _script(settings.cobol_bin_dir / "custinq", "import time; time.sleep(2)")
    runner = CobolRunner(settings, telemetry)
    errors = []
    worker = threading.Thread(
        target=lambda: _swallow(errors, runner), daemon=True
    )
    worker.start()
    threading.Event().wait(0.3)
    with pytest.raises(Exception) as info:
        runner.call("custinq", {"cust_id": 1})
    assert type(info.value).__name__ == "CobolBusyError"
    assert telemetry.cobol_calls.value(program="custinq", outcome="busy") == 1
    worker.join(timeout=5)


def _swallow(errors, runner):
    try:
        runner.call("custinq", {"cust_id": 1})
    except Exception as exc:  # noqa: BLE001 - só registra para o teste
        errors.append(exc)


def test_total_smaller_than_count_is_protocol_error(tmp_path, telemetry):
    settings = load_settings(_fake_env(tmp_path))
    header = "00" + "OK".ljust(60) + "0001" + "000000"
    _script(
        settings.cobol_bin_dir / "custinq",
        f"import sys; sys.stdout.write({header!r} + chr(10))",
    )
    with pytest.raises(CobolProtocolError, match="total"):
        CobolRunner(settings, telemetry).call("custinq", {"cust_id": 1})


def test_reference_custadd_does_not_corrupt_file_without_final_newline(tmp_path):
    from pathlib import Path

    from app.cobol.copybook import load_copybook
    from tests.reference_cobol import custadd

    root = Path(__file__).resolve().parents[1]
    data = tmp_path / "customers.dat"
    data.write_bytes((root / "cobol/data/customers.dat").read_bytes().rstrip(b"\n"))
    req = load_copybook(root / "cobol/copybooks/REQ-CUSTADD.cpy", prefix="REQ-")
    out = custadd(
        req.encode(
            {"name": "Novo Cliente", "document": "12345678901",
             "email": "n@example.com", "balance": Decimal(0)}
        ),
        data,
    )
    assert out[0][:2] == b"00"
    lines = [line for line in data.read_bytes().split(b"\n") if line]
    assert len(lines) == 13 and all(len(line) == 101 for line in lines)
