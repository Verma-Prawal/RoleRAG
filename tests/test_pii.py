import pytest

from app.governance.pii import contains_pii, redact


@pytest.mark.parametrize(
    "text,label",
    [
        ("mail me at jane.doe@example.com", "EMAIL"),
        ("call +91 98765 43210 now", "PHONE"),
        ("my number is 9876543210", "PHONE"),
        ("US line +1 415 555 0134", "PHONE"),
        ("card 4111 1111 1111 1111 expires soon", "CREDIT_CARD"),
        ("aadhaar 2345 6789 0123", "AADHAAR"),
        ("PAN ABCDE1234F on file", "PAN"),
        ("ssn 123-45-6789", "SSN"),
        ("server 10.0.12.7 is down", "IP_ADDRESS"),
    ],
)
def test_detects_each_pii_type(text, label):
    r = redact(text)
    assert r.counts[label] == 1, r
    assert f"[REDACTED_{label}]" in r.text


def test_keeps_business_numbers():
    text = "Band is INR 18,00,000 to INR 28,00,000; salary INR 3600000; ticket 101; 24 days."
    assert redact(text).text == text


def test_non_luhn_long_number_is_not_a_card():
    assert "CREDIT_CARD" not in redact("order 1234 5678 9012 3456").counts


def test_index_contains_no_pii(rag):
    for chunk in rag.chunks:
        assert not contains_pii(chunk.text), chunk.id


def test_ingestion_report_counts_redactions(rag):
    assert rag.ingestion_report.redactions.get("EMAIL", 0) >= 6
    assert rag.ingestion_report.redactions.get("PHONE", 0) >= 1


def test_audit_log_question_is_redacted(rag, users):
    rag.answer("my email is leak.me@example.com, how many leave days do I get?", users["intern"])
    log = rag.audit.path.read_text()
    assert "leak.me@example.com" not in log
    assert "[REDACTED_EMAIL]" in log
