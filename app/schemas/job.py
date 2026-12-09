from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Budget:
    minimum: Decimal | None
    maximum: Decimal | None
    currency: str
    kind: str

    def display(self) -> str:
        if self.minimum == self.maximum:
            amount = _display_amount(self.minimum)
        elif self.minimum is None:
            amount = f"до {_display_amount(self.maximum)}"
        elif self.maximum is None:
            amount = f"от {_display_amount(self.minimum)}"
        else:
            amount = f"{_display_amount(self.minimum)}–{_display_amount(self.maximum)}"
        unit = " / час" if self.kind == "hourly" else ""
        return f"{amount} {self.currency}{unit}"


def _display_amount(amount: Decimal | None) -> str:
    return format(amount, "f").removesuffix(".00") if amount is not None else ""


@dataclass(frozen=True)
class Job:
    source: str
    external_id: str
    title: str
    description: str
    url: str
    budget: Budget | None = None
