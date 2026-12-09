from typing import Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import SessionFactory
from app.db.models import JobMatch, JobRecord, User
from app.schemas.job import Job
from app.services.matching import score_keywords


async def store_job_match(
    user_id: int, job: Job, keywords: list[tuple[str, bool, int]]
) -> JobMatch:
    async with SessionFactory.begin() as session:
        budget = job.budget
        job_id = await session.scalar(
            insert(JobRecord)
            .values(
                source=job.source,
                external_job_id=job.external_id,
                title=job.title,
                description=job.description,
                url=job.url,
                budget_min=budget.minimum if budget else None,
                budget_max=budget.maximum if budget else None,
                budget_currency=budget.currency if budget else None,
                budget_kind=budget.kind if budget else None,
            )
            .on_conflict_do_nothing(index_elements=["source", "external_job_id"])
            .returning(JobRecord.id)
        )
        if job_id is None:
            job_id = (
                await session.execute(
                    select(JobRecord.id).where(
                        JobRecord.source == job.source,
                        JobRecord.external_job_id == job.external_id,
                    )
                )
            ).scalar_one()

        query = select(JobMatch).where(
            JobMatch.user_id == user_id, JobMatch.job_id == job_id
        )
        existing = await session.scalar(query)
        if existing is not None:
            return existing

        result = score_keywords(f"{job.title}\n{job.description}", keywords)
        match = await session.scalar(
            insert(JobMatch)
            .values(
                user_id=user_id,
                job_id=job_id,
                score=result.score,
                matched_keywords=result.keywords,
            )
            .on_conflict_do_nothing(index_elements=["user_id", "job_id"])
            .returning(JobMatch)
        )
        return (
            match if match is not None else (await session.execute(query)).scalar_one()
        )


async def set_job_status(
    session: AsyncSession,
    telegram_id: int,
    chat_id: int,
    match_id: int,
    status: Literal["saved", "ignored"],
) -> bool:
    match = await session.scalar(
        select(JobMatch)
        .join(User)
        .where(
            JobMatch.id == match_id,
            User.telegram_id == telegram_id,
            User.chat_id == chat_id,
            JobMatch.score > 0,
        )
        .with_for_update(of=JobMatch)
    )
    if match is None:
        return False
    match.status = status
    await session.commit()
    return True


async def saved_jobs(
    session: AsyncSession, telegram_id: int, chat_id: int, offset: int, limit: int
) -> list[tuple[JobRecord, JobMatch]]:
    rows = await session.execute(
        select(JobRecord, JobMatch)
        .join(JobMatch)
        .join(User, User.id == JobMatch.user_id)
        .where(
            User.telegram_id == telegram_id,
            User.chat_id == chat_id,
            JobMatch.status == "saved",
        )
        .order_by(JobMatch.updated_at.desc(), JobMatch.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return [(job, match) for job, match in rows]
