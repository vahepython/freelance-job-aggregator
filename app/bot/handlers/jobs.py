from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.jobs import JobAction
from app.integrations.telegram import send_job
from app.schemas.job import Job
from app.services.jobs import saved_jobs, set_job_status

jobs_router = Router()
SAVED_PAGE_SIZE = 10


@jobs_router.callback_query(JobAction.filter())
async def handle_job_action(
    callback: CallbackQuery, callback_data: JobAction, session: AsyncSession
) -> None:
    message = callback.message
    if not isinstance(message, Message) or message.chat.type != "private":
        await callback.answer("Заказ недоступен.")
        return

    ignored = callback_data.action == "ignore"
    updated = await set_job_status(
        session,
        callback.from_user.id,
        message.chat.id,
        callback_data.match_id,
        "ignored" if ignored else "saved",
    )
    if not updated:
        await callback.answer("Заказ недоступен.")
        return

    if ignored:
        await callback.answer("Заказ скрыт.")
        try:
            await message.edit_text("Заказ скрыт.")
        except TelegramBadRequest:
            # A repeated click can arrive after the notification was edited.
            pass
    else:
        await callback.answer("Сохранено в /saved.")


@jobs_router.message(Command("saved"), F.chat.type == "private")
async def show_saved_jobs(
    message: Message, command: CommandObject, session: AsyncSession, bot: Bot
) -> None:
    if message.from_user is None:
        return

    try:
        page = int(command.args or "1")
    except ValueError:
        page = 0
    if not 1 <= page <= (2**31 - 1) // SAVED_PAGE_SIZE:
        await message.answer("Укажи номер страницы, например /saved 2.")
        return

    await send_saved_jobs_page(message, message.from_user.id, page, session, bot)


@jobs_router.callback_query(F.data == "saved_jobs")
async def show_saved_jobs_from_menu(
    callback: CallbackQuery, session: AsyncSession, bot: Bot
) -> None:
    message = callback.message
    if not isinstance(message, Message) or message.chat.type != "private":
        await callback.answer(
            "Открой личный чат с ботом / Open a private chat with the bot"
        )
        return

    await callback.answer()
    await send_saved_jobs_page(message, callback.from_user.id, 1, session, bot)


async def send_saved_jobs_page(
    message: Message, telegram_id: int, page: int, session: AsyncSession, bot: Bot
) -> None:
    results = await saved_jobs(
        session,
        telegram_id,
        message.chat.id,
        offset=(page - 1) * SAVED_PAGE_SIZE,
        limit=SAVED_PAGE_SIZE + 1,
    )
    await session.commit()
    if not results:
        await message.answer("На этой странице нет сохранённых заказов.")
        return

    for job, match in results[:SAVED_PAGE_SIZE]:
        await send_job(
            bot,
            message.chat.id,
            Job(job.source, job.external_job_id, job.title, "", job.url, job.budget),
            match.id,
            match.score,
            match.matched_keywords,
        )
    if len(results) > SAVED_PAGE_SIZE:
        await message.answer(f"Следующая страница — /saved {page + 1}")
