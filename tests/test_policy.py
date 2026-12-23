import pytest

from helpers import claim, extraction, item
from pipeline.currency import convert
from pipeline.policy import decide


def run(total, category="meal", claimed=None, duplicate_of=(), **changes):
    e = extraction(total, category, **changes)
    c = claim(total if claimed is None else claimed)
    return decide(c, e, convert(e, lambda *_: 0), list(duplicate_of))


CLIENT = dict(is_client_meal=True, client_name="Beta Ltd")


@pytest.mark.parametrize("total,category,changes,expected", [
    (30.00, "meal", {}, "APPROVED"),
    (30.01, "meal", {}, "REJECTED"),
    (80.00, "meal", CLIENT, "APPROVED"),
    (80.01, "meal", CLIENT, "REJECTED"),
    (60.00, "meal", dict(is_client_meal=True), "REJECTED"),
    (120.00, "accommodation", dict(nights=1), "APPROVED"),
    (120.01, "accommodation", dict(nights=1), "REJECTED"),
    (240.00, "accommodation", dict(nights=2), "APPROVED"),
    (300.00, "accommodation", {}, "MANUAL_REVIEW"),
    (200.00, "equipment", {}, "APPROVED"),
    (200.01, "software", {}, "MANUAL_REVIEW"),
    (200.01, "services", {}, "MANUAL_REVIEW"),
    (14.00, "transport", dict(transport_type="taxi"), "APPROVED"),
    (14.00, "transport", dict(transport_type="taxi", purpose="unclear"), "REJECTED"),
    (30.00, "transport", dict(transport_type="public", purpose="unclear"), "APPROVED"),
    (20.00, "meal", dict(purpose="unclear"), "REJECTED"),
    (20.00, "other", dict(purpose="personal"), "REJECTED"),
    (12.00, "transport", dict(transport_type="taxi", purpose="doubtful"), "MANUAL_REVIEW"),
    (-20.00, "equipment", {}, "MANUAL_REVIEW"),
    (20.00, "meal", dict(claim_matches_document=False), "MANUAL_REVIEW"),
])
def test_rules_and_limits(total, category, changes, expected):
    assert run(total, category, **changes).decision.value == expected


def test_amount_mismatch_is_rejected_and_document_amount_reported():
    r = run(20.0, claimed="22")
    assert r.decision.value == "REJECTED"
    assert str(r.amount_eur) == "20.00"


@pytest.mark.parametrize("flag", ["alcohol", "personal"])
def test_forbidden_item_rejects_claim(flag):
    items = [item(15), item(5, description="Bad thing", **{flag: True})]
    r = run(20.0, line_items=items)
    assert r.decision.value == "REJECTED" and "Bad thing" in r.reasoning


def test_duplicate_goes_to_review_even_with_a_violation():
    r = run(50.0, duplicate_of=["8"])
    assert r.decision.value == "MANUAL_REVIEW" and "claim 8" in r.reasoning


def test_category_is_the_largest_sum_not_the_largest_line():
    items = [item(80, "equipment"), item(60, "software"), item(50, "software")]
    assert run(190.0, line_items=items).category.value == "software"


def test_tax_on_top_counts_towards_limits():
    items = [item(180, "equipment")]
    assert run(216.0, "equipment", line_items=items, adjustments=36).decision.value == "MANUAL_REVIEW"


def test_inconsistent_items_go_to_review():
    assert run(25.0, line_items=[item(20)]).decision.value == "MANUAL_REVIEW"
