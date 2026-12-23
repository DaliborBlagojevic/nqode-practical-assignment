from decimal import Decimal
from pathlib import Path

from pipeline.models import Claim, Extraction


def item(amount, category="meal", description="Item", alcohol=False, personal=False):
    return dict(description=description, amount=amount, category=category,
                is_alcohol=alcohol, is_personal=personal)


def extraction(total=20.0, category="meal", **changes) -> Extraction:
    data = dict(readable=True, is_credit_note=False, vendor="Vendor", document_number="1", issue_date="2026-12-01",
                currency="EUR", total_amount=total, stated_eur_total=None, line_items=[item(total, category)],
                adjustments=0, nights=None, transport_type="none", is_client_meal=False, client_name=None,
                purpose="business", purpose_note="Work.", claim_matches_document=True, mismatch_note=None)
    return Extraction.model_validate(data | changes)


def claim(amount="20", id="1", path=Path("x.pdf"), description="Lunch during the workday") -> Claim:
    return Claim(id, "Ana", "2026-12-02", Decimal(str(amount)), description, path.name, path)
