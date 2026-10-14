"""Unit tests for the append-only identity-decision audit log."""

from __future__ import annotations

import json
from pathlib import Path

from sa_app.api.decision_audit import DecisionAuditLog, record_decision
from sa_core.utils.request_context import request_id_context


def test_record_appends_jsonl_and_tail_returns_newest_first(tmp_path: Path):
    log = DecisionAuditLog(tmp_path / "audit" / "decisions.jsonl")

    log.record({"operation": "verify", "decision": "ACCEPT"})
    log.record({"operation": "verify", "decision": "REJECT"})

    lines = (tmp_path / "audit" / "decisions.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["decision"] == "ACCEPT"
    assert first["timestamp"]
    assert first["requestId"] == "-"  # the shared no-request marker
    records = log.tail(10)
    assert [item["decision"] for item in records] == ["REJECT", "ACCEPT"]


def test_tail_skips_corrupt_lines_and_missing_files(tmp_path: Path):
    log = DecisionAuditLog(tmp_path / "decisions.jsonl")
    assert log.tail() == []
    log.path.write_text("not json\n", encoding="utf-8")
    log.record({"operation": "identify", "decision": "UNKNOWN"})
    assert [item["decision"] for item in log.tail(5)] == ["UNKNOWN"]


def test_tail_reads_a_bounded_window_not_the_whole_file(tmp_path: Path, monkeypatch):
    log = DecisionAuditLog(tmp_path / "decisions.jsonl")
    total = 3_000
    for index in range(total):
        log.record({"operation": "verify", "decision": f"D{index}", "pad": "x" * 64})
    assert log.path.stat().st_size > 2 * DecisionAuditLog._TAIL_BYTES

    def forbidden(self, *args, **kwargs):
        raise AssertionError("tail() must not read the whole file into memory")

    monkeypatch.setattr(Path, "read_text", forbidden)

    newest = log.tail(5)
    assert [item["decision"] for item in newest] == [f"D{total - 1 - i}" for i in range(5)]

    # A limit beyond one window still widens the read and returns everything.
    every = log.tail(total)
    assert len(every) == total
    assert every[0]["decision"] == f"D{total - 1}"


def test_tail_drops_a_line_cut_by_the_window_boundary(tmp_path: Path, monkeypatch):
    lines = [
        json.dumps({"operation": "verify", "decision": f"D{index}", "pad": "p" * 80}) + "\n"
        for index in range(5)
    ]
    log = DecisionAuditLog(tmp_path / "decisions.jsonl")
    log.path.write_text("".join(lines), encoding="utf-8")

    # A window that ends inside the fourth line: the cut fragment must be
    # dropped instead of surfacing as a corrupt or truncated record.
    window = len(lines[-1]) + 20
    monkeypatch.setattr(DecisionAuditLog, "_TAIL_BYTES", window)

    records = log.tail(1)
    assert records == [json.loads(lines[-1])]


def test_record_decision_is_a_no_op_without_a_log_and_rounds_scores(tmp_path: Path):
    # Auditing disabled: no log instance, nothing raised, nothing written.
    record_decision(
        None,
        operation="verify",
        subject="a.wav",
        speaker_id="A",
        decision="ACCEPT",
        score=0.123456,
    )
    log = DecisionAuditLog(tmp_path / "decisions.jsonl")
    record_decision(
        log,
        operation="verify",
        subject="a.wav",
        speaker_id="A",
        decision="ACCEPT",
        score=0.123456,
        threshold=0.54321,
        metric="cosine",
        model_key="campplus",
    )
    record = log.tail(1)[0]
    assert record["score"] == 0.1235
    assert record["threshold"] == 0.5432
    assert record["metric"] == "cosine"
    assert record["modelKey"] == "campplus"
    assert record["subject"] == "a.wav"


def test_record_carries_the_request_context_id(tmp_path: Path):
    request_id_context.set("req-audit-1")
    try:
        log = DecisionAuditLog(tmp_path / "decisions.jsonl")
        log.record({"operation": "identify", "decision": "MATCH"})
        assert log.tail(1)[0]["requestId"] == "req-audit-1"
    finally:
        request_id_context.set("")
