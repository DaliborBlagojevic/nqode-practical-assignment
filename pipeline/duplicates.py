import hashlib
import re
from collections import defaultdict

from .models import Claim, Extraction


def _normalize(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).casefold()


def find_duplicates(claims: list[Claim], extractions: dict[str, Extraction]) -> dict[str, list[str]]:
    """Map each duplicated claim id to the ids of the other claims with the same document.

    Matches on file hash, on number + date + total, or on vendor + date + total + items
    when the document has no number.
    """
    groups: dict[tuple, list[str]] = defaultdict(list)
    for claim in claims:
        groups[("file", hashlib.sha256(claim.path.read_bytes()).hexdigest())].append(claim.id)
        e = extractions.get(claim.id)
        if e is None or not e.readable:
            continue
        common = (e.issue_date, e.currency.upper(), round(e.total_amount, 2))
        number = _normalize(e.document_number or "")
        if number:
            groups[("number", number, *common)].append(claim.id)
        elif e.issue_date:
            items = tuple(sorted((_normalize(i.description), round(i.amount, 2)) for i in e.line_items))
            groups[("content", _normalize(e.vendor), items, *common)].append(claim.id)

    others: dict[str, set[str]] = defaultdict(set)
    for ids in groups.values():
        for claim_id in ids:
            others[claim_id].update(i for i in ids if i != claim_id)
    order = {c.id: n for n, c in enumerate(claims)}
    return {k: sorted(v, key=order.__getitem__) for k, v in others.items() if v}
