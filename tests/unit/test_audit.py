import json
import logging

from speaker_recognition.api.audit import emit_audit_event


def test_emit_audit_event_is_structured_and_omits_sensitive_payloads(caplog):
    with caplog.at_level(logging.INFO, logger="speaker_recognition.audit"):
        emit_audit_event(
            event="speaker_deleted",
            request_id="req-1",
            method="DELETE",
            path="/v1/speakers/A",
            status_code=204,
            duration_ms=2.34,
            job_id="job-1",
            details={"speakerId": "A"},
        )

    record = json.loads(caplog.records[-1].message)
    assert record == {
        "details": {"speakerId": "A"},
        "durationMs": 2.3,
        "event": "speaker_deleted",
        "jobId": "job-1",
        "method": "DELETE",
        "path": "/v1/speakers/A",
        "requestId": "req-1",
        "statusCode": 204,
    }
