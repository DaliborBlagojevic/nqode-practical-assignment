import json

import pytest

from ui import respond


@pytest.fixture
def root(tmp_path):
    (tmp_path / "claims.csv").write_text(
        "id,employee,submitted_date,amount_eur,description,document\n1,Đorđe,2026-12-01,30.00,Bus,a.pdf\n", encoding="utf-8")
    (tmp_path / "results.csv").write_text(
        "id,category,amount_eur,decision,reasoning\n1,transport,10.00,REJECTED,Amount differs.\n", encoding="utf-8")
    (tmp_path / "documents").mkdir()
    (tmp_path / "documents" / "a.pdf").write_bytes(b"%PDF")
    (tmp_path / ".env").write_text("GEMINI_API_KEY=secret")
    return tmp_path


def test_claims_are_joined_with_results(root):
    status, _, body = respond("/api/claims", root)
    row = json.loads(body)[0]
    assert status == 200
    assert (row["employee"], row["claimed"], row["amount"], row["has_pdf"]) == ("Đorđe", "30.00", "10.00", True)


def test_missing_results_give_a_clear_message(root):
    (root / "results.csv").unlink()
    status, _, body = respond("/api/claims", root)
    assert status == 404 and "main.py" in json.loads(body)["error"]


@pytest.mark.parametrize("path,status", [
    ("/", 200),
    ("/documents/a.pdf", 200),
    ("/documents/other.pdf", 404),
    ("/documents/../.env", 404),
    ("/.env", 404),
])
def test_only_expected_files_are_served(root, path, status):
    assert respond(path, root)[0] == status
