from aiogram import Bot

from app.bot.keyboards.jobs import job_keyboard
from app.schemas.job import Job


async def send_job(
    bot: Bot, chat_id: int, job: Job, match_id: int, score: int, keywords: list[str]
) -> None:
    description = job.description.strip()
    if len(description) > 900:
        description = description[:897].rstrip() + "…"

    text = f"{job.source} · {job.title[:300]}"
    if description and description != job.title:
        text += f"\n\n{description}"
    if job.budget is not None:
        text += f"\n\nБюджет: {job.budget.display()}"
    text += f"\n\nScore: {score}\nКлючевые слова: {', '.join(keywords)[:300]}"
    await bot.send_message(
        chat_id=chat_id, text=text, reply_markup=job_keyboard(job.url, match_id)
    )
