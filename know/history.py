"""Payment history summary for a vendor: count, median, range, last paid."""
from datetime import date
from decimal import Decimal
from statistics import median
from typing import Optional

from contracts.schemas import HistorySummary

from . import master

_CENT = Decimal("0.01")


def summarise(vendor_id: str) -> Optional[HistorySummary]:
    rows = master.history_for(vendor_id)
    if not rows:
        return None
    amounts = sorted(Decimal(str(r["amount"])) for r in rows)
    return HistorySummary(
        payments=len(amounts),
        median_amount=Decimal(median(amounts)).quantize(_CENT),
        min_amount=amounts[0].quantize(_CENT),
        max_amount=amounts[-1].quantize(_CENT),
        last_paid_on=max(date.fromisoformat(r["paid_on"]) for r in rows),
    )
