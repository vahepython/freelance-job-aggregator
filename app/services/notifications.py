from aiogram import Bot
from sqlalchemy.dialects.postgresql import insert

from app.db.base import SessionFactory
from app.db.models.job_match import JobMatch
from app.db.models.notifications import Notification
from app.integrations.telegram import send_job
from app.schemas.job import Job


async def deliver_job(
    bot: Bot, user_id: int, chat_id: int, job: Job, match: JobMatch
) -> bool:
    if match.score <= 0 or match.status == "ignored":
        return False

    async with SessionFactory.begin() as session:
        claim = (
            insert(Notification)
            .values(user_id=user_id, source=job.source, external_job_id=job.external_id)
            .on_conflict_do_nothing(
                index_elements=["user_id", "source", "external_job_id"]
            )
            .returning(Notification.id)
        )
        if await session.scalar(claim) is None:
            return False

        # Commit after Telegram accepts the message. A failed send releases the claim.
        await send_job(bot, chat_id, job, match.id, match.score, match.matched_keywords)
    return True
