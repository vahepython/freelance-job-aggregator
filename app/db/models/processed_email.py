from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Model


class ProcessedEmail(Model):
    __tablename__ = "processed_emails"
    __table_args__ = (UniqueConstraint("google_account_id", "mailbox", "message_id"),)

    google_account_id: Mapped[int] = mapped_column(
        ForeignKey("googleaccounts.id", ondelete="CASCADE")
    )
    mailbox: Mapped[str] = mapped_column(String(320))
    message_id: Mapped[str] = mapped_column(String(255))
