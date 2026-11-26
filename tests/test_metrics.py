from app.observability.metrics import Counter, Histogram, OperationLog, Operation, Registry


def test_counter_and_label_escaping():
    reg = Registry()
    c = reg.register(Counter("x_total", "ajuda", ("path",)))
    c.inc(path='a"b\\c')
    c.inc(2, path='a"b\\c')
    text = reg.render()
    assert '# TYPE x_total counter' in text
    assert 'x_total{path="a\\"b\\\\c"} 3' in text


def test_histogram_buckets_are_cumulative():
    reg = Registry()
    h = reg.register(Histogram("d_seconds", "ajuda", (), buckets=(0.1, 1.0)))
    for v in (0.05, 0.5, 5):
        h.observe(v)
    lines = reg.render().splitlines()
    assert 'd_seconds_bucket{le="0.1"} 1' in lines
    assert 'd_seconds_bucket{le="1"} 2' in lines
    assert 'd_seconds_bucket{le="+Inf"} 3' in lines
    assert "d_seconds_count 3" in lines


def test_operation_log_is_bounded_and_filtered():
    log = OperationLog(3)
    for i in range(5):
        log.add(Operation("t", f"r{i}", "p" if i % 2 else "q", "ok", "00", float(i)))
    recent = log.recent()
    assert [o["request_id"] for o in recent] == ["r4", "r3", "r2"]
    assert all(o["program"] == "q" for o in log.recent(program="q"))
