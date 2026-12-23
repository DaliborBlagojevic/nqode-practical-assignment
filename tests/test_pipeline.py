import csv
from decimal import Decimal
from types import SimpleNamespace

import httpx2
import pytest
from google.genai import errors

from helpers import claim, extraction
from main import process
from pipeline.currency import convert
from pipeline.duplicates import find_duplicates
from pipeline.extractor import ConfigurationError, ExtractionFailed, GeminiExtractor, QuotaExhausted, RateLimiter
from pipeline.loader import InputError, load_claims, write_results


def api_error(code, message="x", details=None):
    return errors.APIError(code, {"error": {"code": code, "message": message, "details": details or []}})


class FakeClient:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome)


def make(client, cache_dir=None, **kw):
    sleeps = []
    return GeminiExtractor("k", "m", "policy", cache_dir, client=client, rpm=6000,
                           sleep=sleeps.append, log=lambda _: None, **kw), sleeps


@pytest.fixture
def pdf_claim(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"%PDF a")
    return claim(path=path, amount="77.31")


OK = extraction().model_dump_json()


@pytest.mark.parametrize("failure", [api_error(429), api_error(503), httpx2.ReadTimeout("t"), "not json"])
def test_temporary_failures_are_retried(pdf_claim, failure):
    client = FakeClient(failure, OK)
    extractor, _ = make(client)
    assert extractor.extract(pdf_claim).total_amount == 20
    assert len(client.calls) == 2


def test_retry_uses_the_delay_requested_by_the_server(pdf_claim):
    extractor, sleeps = make(FakeClient(api_error(429, details=[{"retryDelay": "41s"}]), OK))
    extractor.extract(pdf_claim)
    assert max(sleeps) >= 41


def test_gives_up_after_max_attempts(pdf_claim):
    extractor, _ = make(FakeClient(*[api_error(503)] * 3), max_attempts=3)
    with pytest.raises(ExtractionFailed):
        extractor.extract(pdf_claim)


@pytest.mark.parametrize("error,expected", [
    (api_error(403), ConfigurationError),
    (api_error(400, details=[{"reason": "API_KEY_INVALID"}]), ConfigurationError),
    (api_error(429, details=[{"quotaId": "GenerateRequestsPerDayPerProject"}]), QuotaExhausted),
])
def test_permanent_errors_are_not_retried(pdf_claim, error, expected):
    client = FakeClient(error)
    with pytest.raises(expected):
        make(client)[0].extract(pdf_claim)
    assert len(client.calls) == 1


def test_cache_avoids_second_call_and_prompt_hides_claimed_amount(pdf_claim, tmp_path):
    client = FakeClient(OK)
    extractor, _ = make(client, cache_dir=tmp_path / "cache")
    assert extractor.extract(pdf_claim) == extractor.extract(pdf_claim)
    assert len(client.calls) == 1
    assert "77.31" not in client.calls[0]["contents"][1]


def test_rate_limiter_spaces_requests():
    now = [100.0]
    starts = []
    limiter = RateLimiter(12, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    for _ in range(3):
        limiter.wait()
        starts.append(now[0])
    assert starts == [100, 105, 110]


def test_quota_exhaustion_still_gives_a_result_for_every_claim(tmp_path):
    claims = []
    for n in range(3):
        path = tmp_path / f"{n}.pdf"
        path.write_bytes(b"%PDF" + bytes([n]))
        claims.append(claim(id=str(n), path=path))
    client = FakeClient(OK, api_error(429, details=[{"quotaId": "PerDay"}]))
    results = process(claims, make(client)[0], log=lambda _: None)
    assert [r.decision.value for r in results] == ["APPROVED", "MANUAL_REVIEW", "MANUAL_REVIEW"]


def test_duplicates_by_file_and_by_content(tmp_path):
    claims = []
    for n, content in enumerate([b"same", b"same", b"scan", b"other"]):
        path = tmp_path / f"{n}.pdf"
        path.write_bytes(content)
        claims.append(claim(id=str(n), path=path))
    data = {"0": extraction(document_number="INV-7"), "1": extraction(document_number="INV-7"),
            "2": extraction(document_number="inv 7"), "3": extraction(document_number="INV-8")}
    assert find_duplicates(claims, data) == {"0": ["1", "2"], "1": ["0", "2"], "2": ["0", "1"]}


def test_currency_conversion():
    rate = lambda currency, date: Decimal("0.9")
    assert convert(extraction(100.0, currency="USD"), rate).value == Decimal("90.00")
    printed = convert(extraction(100.0, currency="USD", stated_eur_total=91.5), rate)
    assert printed.value == Decimal("91.50") and printed.exact
    assert convert(extraction(1172.0, currency="RSD"), rate).value == Decimal("10.00")


def test_csv_input_and_output(tmp_path, pdf_claim):
    source = tmp_path / "claims.csv"
    source.write_text('id,employee,submitted_date,amount_eur,description,document\n'
                      '1,Đorđe,2026-12-01,20.00,"Lunch, client",a.pdf\n', encoding="utf-8")
    claims = load_claims(source, tmp_path)
    assert claims[0].employee == "Đorđe" and claims[0].description == "Lunch, client"
    out = tmp_path / "results.csv"
    write_results(out, process(claims, make(FakeClient(OK))[0], log=lambda _: None))
    row = next(csv.DictReader(out.open(encoding="utf-8")))
    assert list(row) == ["id", "category", "amount_eur", "decision", "reasoning"]
    assert (row["category"], row["amount_eur"], row["decision"]) == ("meal", "20.00", "APPROVED")
    with pytest.raises(InputError):
        load_claims(source, tmp_path / "missing")
