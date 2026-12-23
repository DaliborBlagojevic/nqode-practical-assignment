from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class Category(str, Enum):
    MEAL = "meal"
    TRANSPORT = "transport"
    ACCOMMODATION = "accommodation"
    EQUIPMENT = "equipment"
    SOFTWARE = "software"
    SERVICES = "services"
    OTHER = "other"


class Decision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class TransportType(str, Enum):
    NONE = "none"
    PUBLIC = "public"
    TAXI = "taxi"
    OTHER = "other"


class Purpose(str, Enum):
    BUSINESS = "business"
    PERSONAL = "personal"
    DOUBTFUL = "doubtful"
    UNCLEAR = "unclear"


class LineItem(BaseModel):
    description: str
    amount: float = Field(description="Line total in document currency; negative on a credit note")
    category: Category
    is_alcohol: bool
    is_personal: bool = Field(description="True only if the item is clearly for private use")


class Extraction(BaseModel):
    readable: bool = Field(description="False if the total or the purchased items cannot be read")
    is_credit_note: bool
    vendor: str
    document_number: Optional[str]
    issue_date: Optional[str] = Field(description="YYYY-MM-DD")
    currency: str = Field(description="ISO 4217 code of total_amount, e.g. EUR")
    total_amount: float = Field(description="Final total payable; negative on a credit note")
    stated_eur_total: Optional[float] = Field(
        description="EUR equivalent of the total, only if printed on a non-EUR document"
    )
    line_items: list[LineItem]
    adjustments: float = Field(
        description="Tax, tip, shipping or discount not included in the line amounts, else 0"
    )
    nights: Optional[int] = Field(description="Hotel nights shown on the document, else null")
    transport_type: TransportType
    is_client_meal: bool
    client_name: Optional[str]
    purpose_note: str = Field(description="One short sentence on whether the document supports the stated reason")
    purpose: Purpose
    claim_matches_document: bool
    mismatch_note: Optional[str]


@dataclass(frozen=True)
class Claim:
    id: str
    employee: str
    submitted_date: str
    amount_eur: Decimal
    description: str
    document: str
    path: Path


@dataclass(frozen=True)
class Result:
    id: str
    category: Category
    amount_eur: Decimal
    decision: Decision
    reasoning: str
