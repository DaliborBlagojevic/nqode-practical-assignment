import csv
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import Claim, Result

CLAIM_COLUMNS = {"id", "employee", "submitted_date", "amount_eur", "description", "document"}
RESULT_COLUMNS = ["id", "category", "amount_eur", "decision", "reasoning"]


class InputError(Exception):
    pass


def load_claims(csv_path: Path, documents_dir: Path) -> list[Claim]:
    if not csv_path.is_file():
        raise InputError(f"Claims file not found: {csv_path}")
    claims, seen = [], set()
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = CLAIM_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise InputError(f"{csv_path} is missing columns: {', '.join(sorted(missing))}")
        for row in reader:
            claim_id = row["id"].strip()
            if claim_id in seen:
                raise InputError(f"Duplicate claim id {claim_id}")
            seen.add(claim_id)
            try:
                amount = Decimal(row["amount_eur"].strip())
            except InvalidOperation:
                raise InputError(f"Claim {claim_id}: invalid amount {row['amount_eur']!r}") from None
            document = row["document"].strip()
            claims.append(Claim(
                id=claim_id,
                employee=row["employee"].strip(),
                submitted_date=row["submitted_date"].strip(),
                amount_eur=amount,
                description=row["description"].strip(),
                document=document,
                path=documents_dir / document,
            ))
    absent = [c.document for c in claims if not c.path.is_file()]
    if absent:
        raise InputError(f"{len(absent)} document(s) not found in {documents_dir}: {', '.join(absent[:5])}")
    return claims


def write_results(path: Path, results: list[Result]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(RESULT_COLUMNS)
        for r in results:
            writer.writerow([r.id, r.category.value, f"{r.amount_eur:.2f}", r.decision.value, r.reasoning])
    os.replace(tmp, path)
