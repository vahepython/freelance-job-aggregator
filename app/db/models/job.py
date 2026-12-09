from decimal import Decimal

from sqlalchemy import Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Model
from app.schemas.job import Budget


class JobRecord(Model):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "external_job_id"),)

    source: Mapped[str] = mapped_column(String(32))
    external_job_id: Mapped[str] = mapped_column(String(255))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    budget_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    budget_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    budget_currency: Mapped[str | None] = mapped_column(String(3))
    budget_kind: Mapped[str | None] = mapped_column(String(8))

    @property
    def budget(self) -> Budget | None:
        if self.budget_currency is None or self.budget_kind is None:
            return None
        return Budget(
            self.budget_min, self.budget_max, self.budget_currency, self.budget_kind
        )
