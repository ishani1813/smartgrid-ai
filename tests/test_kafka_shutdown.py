"""Unit tests for graceful Kafka worker shutdown paths.

All broker and database interactions are replaced with in-memory fakes.
"""
import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]


def load_worker(relative_path, module_name, monkeypatch):
    # Stub the Kafka client at import time: these tests exercise worker
    # shutdown control flow, not kafka-python's compatibility with Python.
    fake_kafka = types.ModuleType("kafka")
    fake_kafka.KafkaConsumer = object
    fake_kafka.KafkaProducer = object
    monkeypatch.setitem(sys.modules, "kafka", fake_kafka)

    path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def install_signal_capture(monkeypatch, module):
    handlers = {}
    monkeypatch.setattr(
        module.signal,
        "signal",
        lambda signum, handler: handlers.__setitem__(signum, handler),
    )
    return handlers


def test_db_writer_drains_pending_batch_on_sigterm(monkeypatch):
    worker = load_worker(
        "kafka/consumers/db_writer.py", "db_writer_shutdown_test", monkeypatch
    )
    handlers = install_signal_capture(monkeypatch, worker)

    class FakeConnection:
        closed = False

        def close(self):
            self.closed = True

    class FakeConsumer:
        closed = False
        polled = False

        def poll(self, **_kwargs):
            self.polled = True
            handlers[worker.signal.SIGTERM](worker.signal.SIGTERM, None)
            record = SimpleNamespace(
                value={
                    "meter_id": "MTR-0001",
                    "region": "north",
                    "consumption_kwh": 2.4,
                    "voltage": 230.0,
                    "ts": "2026-01-01T00:00:00+00:00",
                }
            )
            return {0: [record]}

        def close(self):
            self.closed = True

    conn = FakeConnection()
    consumer = FakeConsumer()
    persisted = []

    def fake_persist(_conn, _consumer, readings, alerts):
        persisted.append((list(readings), list(alerts)))
        readings.clear()
        alerts.clear()

    monkeypatch.setattr(worker, "connect_db", lambda: conn)
    monkeypatch.setattr(worker, "build_consumer", lambda: consumer)
    monkeypatch.setattr(worker, "persist_batch", fake_persist)
    monkeypatch.setattr(worker, "BATCH_FLUSH_SECONDS", 99999)

    worker.main()

    assert consumer.polled
    assert len(persisted) == 1
    assert persisted[0][0] == [
        ("MTR-0001", "north", "2026-01-01T00:00:00+00:00", 2.4, 230.0, False)
    ]
    assert persisted[0][1] == []
    assert consumer.closed
    assert conn.closed


def test_meter_simulator_flushes_and_closes_on_sigterm(monkeypatch):
    worker = load_worker(
        "kafka/producers/meter_simulator.py",
        "meter_simulator_shutdown_test",
        monkeypatch,
    )
    handlers = install_signal_capture(monkeypatch, worker)
    monkeypatch.setattr(worker, "NUM_METERS", 2)
    monkeypatch.setattr(worker, "EMIT_INTERVAL_SECONDS", 0)

    class FakeProducer:
        def __init__(self):
            self.sent = []
            self.flush_count = 0
            self.close_timeout = None

        def send(self, topic, **kwargs):
            self.sent.append((topic, kwargs))

        def flush(self):
            self.flush_count += 1
            handlers[worker.signal.SIGTERM](worker.signal.SIGTERM, None)

        def close(self, timeout=None):
            self.close_timeout = timeout

    producer = FakeProducer()
    monkeypatch.setattr(worker, "build_producer", lambda: producer)
    monkeypatch.setattr(
        worker,
        "make_reading",
        lambda meter_id, region, baseline: {"meter_id": meter_id},
    )

    worker.main()

    assert len(producer.sent) == 2
    assert all(topic == worker.TOPIC for topic, _ in producer.sent)
    assert producer.flush_count == 1
    assert producer.close_timeout == 10
