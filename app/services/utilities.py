import logging
from collections.abc import AsyncIterator

import httpx
from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from fastapi import Request
from redis.asyncio import Redis
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.menu import (
    done_keyboard,
    get_keywords_keyboard,
    main_menu_keyboard,
)
from app.core.config import settings
from app.db.models.keywords import Keyword
from app.db.models.user import User
from app.workers.schedule import GMAIL_POLL_SECONDS

logger = logging.getLogger(__name__)

async def get_user(session: AsyncSession, user_id: int) -> User | None:
    user_query = select(User).where(User.telegram_id == user_id)
    user = await session.scalar(user_query)
    if not user:
        return None

    return user


async def get_active_keywords(session: AsyncSession, user_id: int) -> list[str]:
    return list(
        await session.scalars(
            select(Keyword.keywords)
            .where(
                Keyword.user_id == user_id,
                Keyword.is_negative.is_(False),
                Keyword.weight > 0,
            )
            .order_by(Keyword.id)
        )
    )


def get_redis(request: Request) -> Redis:
    return request.app.state.redis_client


async def get_async_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        yield client


async def notify_gmail_connected(
    chat_id: int, *, saved_keywords: list[str] | None = None
) -> None:
    if saved_keywords:
        text = (
            "Gmail переподключён ✅ / Gmail reconnected\n\n"
            "Продолжаю подбор по твоим словам / Still matching these keywords\n"
            f"{', '.join(saved_keywords)}"
        )
        keyboard = main_menu_keyboard()
    else:
        text = (
            "Gmail подключён ✅\nКлючевые слова можно настроить по кнопке ниже.\n\n"
            "Gmail connected ✅\nUse the button below to set your keywords."
        )
        keyboard = get_keywords_keyboard()

    async with Bot(token=settings.bot_token).context() as bot:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=keyboard)

async def finish_keywords(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    telegram_id: int,
):

    min_keywords = 3
    max_keywords = 10

    data = await state.get_data()
    words = list(dict.fromkeys(data.get("keywords", [])))

    if not min_keywords <= len(words) <= max_keywords:
        await message.answer("Нужно добавить от 3 до 10 keywords. "
                             "At least 3 keywords should be added. ")
        return

    try:
        user_id = await session.scalar(
            select(User.id).where(
                User.telegram_id == telegram_id
            )
        )

        if user_id is None:
            await message.answer(
                "Пользователь не найден. Запусти /start.\n"
                "User not found. Press /start"
            )
            return

        await session.execute(
            delete(Keyword).where(
                Keyword.user_id == user_id,
                Keyword.is_negative.is_(False),
            )
        )

        session.add_all(
            [
                Keyword(
                    user_id=user_id,
                    keywords=word,
                    weight=1,
                    is_negative=False,
                )
                for word in words
            ]
        )

        await session.commit()

    except SQLAlchemyError:
        await session.rollback()
        logger.exception("Failed to save keywords")

        await message.answer(
            "Не удалось сохранить keywords. "
            "Нажми «Готово», чтобы повторить."
            "Could not save the keywords.\n"
            "Press <Done> to restart' " ,
            reply_markup=done_keyboard(),
        )
        return

    await state.clear()

    interval = GMAIL_POLL_SECONDS // 60
    await message.answer(
        "✅ Ключевые слова сохранены / Keywords saved\n"
        f"{', '.join(words)}\n\n"
        "Что дальше\n"
        f"Раз в {interval} мин. я проверяю уведомления Upwork и Kwork в твоём Gmail. "
        "Подходящие заказы пришлю сюда с описанием, прямой ссылкой и бюджетом, если он указан.\n"
        "Открывай заказ через Open, сохраняй через Save или скрывай через Ignore. "
        "Сохранённые заказы доступны в /saved.\n\n"
        "What happens next\n"
        f"I check your Gmail for Upwork and Kwork alerts every {interval} minutes. "
        "I'll send matching jobs here with a description, a direct link, and the budget when listed.\n"
        "Tap Open to view a job, Save to keep it, or Ignore to hide it. "
        "Find your saved jobs with /saved.",
        reply_markup=main_menu_keyboard(),
    )
