from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Model


class Notification(Model):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("user_id", "source", "external_job_id"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(32))
    external_job_id: Mapped[str] = mapped_column(String(255))
