from collections import defaultdict
from decimal import Decimal

from .currency import EurAmount, to_cents
from .models import Category, Claim, Decision, Extraction, Purpose, Result, TransportType

MEAL_LIMIT = Decimal("30")
CLIENT_MEAL_LIMIT = Decimal("80")
NIGHT_LIMIT = Decimal("120")
PURCHASE_LIMIT = Decimal("200")
PURCHASES = (Category.EQUIPMENT, Category.SOFTWARE, Category.SERVICES)

EXACT_TOLERANCE = Decimal("0.01")
CONVERTED_TOLERANCE = Decimal("0.02")  # share of the amount


def category_totals(e: Extraction, total_eur: Decimal) -> dict[Category, Decimal]:
    sums: dict[Category, Decimal] = defaultdict(Decimal)
    for item in e.line_items:
        sums[item.category] += Decimal(str(item.amount))
    items_total = sum(sums.values(), Decimal(0))
    if items_total == 0:
        return dict(sums)
    return {c: to_cents(s * total_eur / items_total) for c, s in sums.items()}


def main_category(e: Extraction) -> Category:
    sums: dict[Category, Decimal] = defaultdict(Decimal)
    for item in e.line_items:
        sums[item.category] += abs(Decimal(str(item.amount)))
    return max(sums, key=sums.__getitem__) if sums else Category.OTHER


def items_add_up(e: Extraction) -> bool:
    if not e.line_items:
        return True
    expected = sum(Decimal(str(i.amount)) for i in e.line_items) + Decimal(str(e.adjustments))
    return abs(expected - Decimal(str(e.total_amount))) <= Decimal("0.05")


def amount_matches(claim: Claim, amount: EurAmount) -> bool:
    tolerance = EXACT_TOLERANCE if amount.exact else abs(amount.value) * CONVERTED_TOLERANCE
    return abs(claim.amount_eur - amount.value) <= tolerance


def unprocessed(claim: Claim, reason: str) -> Result:
    return Result(claim.id, Category.OTHER, to_cents(claim.amount_eur), Decision.MANUAL_REVIEW,
                  f"The document was not processed automatically because {reason}. The reviewer should check "
                  "the category, amount and purpose by hand; the amount shown is the claimed one.")


def _sentence(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "!", "?")) else text + "."


def _violations(claim: Claim, e: Extraction, amount: EurAmount, totals: dict[Category, Decimal]) -> list[str]:
    found = []
    alcohol = [i.description for i in e.line_items if i.is_alcohol]
    if alcohol:
        found.append(f"the document includes alcohol ({', '.join(alcohol)}), which is not reimbursed")
    personal = [i.description for i in e.line_items if i.is_personal]
    if personal:
        found.append(f"it includes personal items ({', '.join(personal)}), which are not reimbursed")
    elif e.purpose is Purpose.PERSONAL:
        found.append("it is a personal expense, which is not reimbursed")
    if not amount_matches(claim, amount):
        found.append(f"the claimed {claim.amount_eur:.2f} EUR does not match the document total of "
                     f"{amount.value:.2f} EUR")

    meal = totals.get(Category.MEAL, Decimal(0))
    if meal > MEAL_LIMIT:
        if e.is_client_meal and not e.client_name:
            found.append(f"the client meal of {meal:.2f} EUR does not state the client's name")
        elif e.is_client_meal and meal > CLIENT_MEAL_LIMIT:
            found.append(f"the client meal of {meal:.2f} EUR is over the {CLIENT_MEAL_LIMIT} EUR limit")
        elif not e.is_client_meal:
            found.append(f"the meal of {meal:.2f} EUR is over the {MEAL_LIMIT} EUR limit")

    stay = totals.get(Category.ACCOMMODATION, Decimal(0))
    if e.nights and stay / e.nights > NIGHT_LIMIT:
        found.append(f"accommodation costs {to_cents(stay / e.nights)} EUR per night, over the "
                     f"{NIGHT_LIMIT} EUR limit")

    # Public transport is always approved, so it does not need a stated purpose.
    public_transport = e.transport_type is TransportType.PUBLIC and set(totals) == {Category.TRANSPORT}
    if e.purpose is Purpose.UNCLEAR and not public_transport:
        found.append(f'the claim "{claim.description}" does not give a clear business purpose')
    return found


def _open_questions(e: Extraction, totals: dict[Category, Decimal]) -> list[str]:
    questions = []
    if not e.claim_matches_document:
        note = _sentence(e.mismatch_note or "The claim describes something other than the document")
        questions.append(f"{note} The reviewer should check that the right document is attached.")
    if e.purpose is Purpose.DOUBTFUL:
        questions.append(f"{_sentence(e.purpose_note)} The reviewer should ask the employee to confirm the "
                         "business purpose.")
    stay = totals.get(Category.ACCOMMODATION, Decimal(0))
    if stay > NIGHT_LIMIT and not e.nights:
        questions.append(f"Accommodation costs {stay:.2f} EUR but the document does not show the number of nights. "
                         f"The reviewer should check that it is at most {NIGHT_LIMIT} EUR per night.")
    purchases = sum((totals.get(c, Decimal(0)) for c in PURCHASES), Decimal(0))
    if purchases > PURCHASE_LIMIT:
        questions.append(f"Equipment, software and services come to {purchases:.2f} EUR, over the {PURCHASE_LIMIT} EUR "
                         "limit for automatic approval. The reviewer should check that the purchase is needed "
                         "and was agreed.")
    return questions


def _approval_reason(e: Extraction, category: Category, amount: EurAmount, totals: dict[Category, Decimal]) -> str:
    value = f"{amount.value:.2f} EUR"
    if category is Category.MEAL:
        if e.is_client_meal and e.client_name:
            rule = f"Client meal with {e.client_name} for {value}, within the {CLIENT_MEAL_LIMIT} EUR limit"
        else:
            rule = f"Meal for {value}, within the {MEAL_LIMIT} EUR limit"
    elif category is Category.TRANSPORT:
        rule = {TransportType.PUBLIC: f"Public transport for {value}, which is always approved",
                TransportType.TAXI: f"Business taxi ride for {value}",
                }.get(e.transport_type, f"Business transport for {value}")
    elif category is Category.ACCOMMODATION:
        stay = totals[Category.ACCOMMODATION]
        if e.nights:
            rule = f"Accommodation at {to_cents(stay / e.nights)} EUR per night, within the {NIGHT_LIMIT} EUR limit"
        else:
            rule = f"Accommodation for {stay:.2f} EUR in total, within the limit for a single night"
    elif category in PURCHASES:
        rule = f"{category.value.capitalize()} for {value}, within the {PURCHASE_LIMIT} EUR limit"
    else:
        rule = f"Business expense for {value} that breaks no policy rule"
    if amount.note:
        rule += f" ({amount.note})"
    return f"{rule}. The claimed amount matches the document."


def decide(claim: Claim, e: Extraction, amount: EurAmount, duplicate_of: list[str]) -> Result:
    category = main_category(e)
    totals = category_totals(e, amount.value)

    def result(decision: Decision, reasoning: str) -> Result:
        return Result(claim.id, category, amount.value, decision, " ".join(reasoning.split()))

    if duplicate_of:
        ids = ", ".join(duplicate_of)
        return result(Decision.MANUAL_REVIEW,
                      f"The same document was also submitted in claim {ids}. The reviewer should check which claim "
                      "is valid and make sure it is paid only once.")
    if e.is_credit_note or amount.value < 0:
        return result(Decision.MANUAL_REVIEW,
                      f"This is a credit note for {amount.value:.2f} EUR. The reviewer should check which earlier "
                      "expense it refers to and that the refund is booked.")
    if not items_add_up(e):
        return result(Decision.MANUAL_REVIEW,
                      f"The line items do not add up to the document total of {to_cents(e.total_amount)} "
                      f"{e.currency}. The reviewer should check the amounts on the document.")
    violations = _violations(claim, e, amount, totals)
    if violations:
        text = "; ".join(violations)
        return result(Decision.REJECTED, f"Rejected because {text}.")
    questions = _open_questions(e, totals)
    if questions:
        return result(Decision.MANUAL_REVIEW, " ".join(questions))
    return result(Decision.APPROVED, _approval_reason(e, category, amount, totals))
