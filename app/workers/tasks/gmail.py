import asyncio
import logging
from collections.abc import Awaitable
from typing import TypeVar

import httpx
from aiogram import Bot
from aiogram.exceptions import (
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.db.base import async_engine
from app.integrations.google.oauth import GoogleReconnectRequired
from app.services.ingestion import ingest_gmail, users_with_job_alerts
from app.workers.celery_app import celery_app
from app.workers.schedule import GMAIL_POLL_SECONDS

logger = logging.getLogger(__name__)
T = TypeVar("T")


async def _with_database(operation: Awaitable[T]) -> T:
    try:
        return await operation
    finally:
        # Each synchronous Celery task creates its own event loop.
        await async_engine.dispose()


@celery_app.task(name="gmail.enqueue_checks")
def enqueue_checks() -> int:
    user_ids = asyncio.run(_with_database(users_with_job_alerts()))
    for user_id in user_ids:
        check_mailbox.apply_async(args=(user_id,), expires=GMAIL_POLL_SECONDS)
    return len(user_ids)


async def _check_mailbox(user_id: int) -> int:
    async with (
        httpx.AsyncClient() as client,
        Bot(token=settings.bot_token).context() as bot,
    ):
        return await ingest_gmail(user_id, client, bot)


@celery_app.task(
    bind=True,
    name="gmail.check_mailbox",
    autoretry_for=(
        httpx.RequestError,
        TelegramNetworkError,
        TelegramServerError,
        OperationalError,
    ),
    retry_backoff=True,
    max_retries=3,
    acks_late=True,
)
def check_mailbox(self, user_id: int) -> int:
    try:
        return asyncio.run(_with_database(_check_mailbox(user_id)))
    except GoogleReconnectRequired:
        logger.info("User %s needs to reconnect Gmail", user_id)
        return 0
    except TelegramRetryAfter as exc:
        raise self.retry(exc=exc, countdown=exc.retry_after) from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429 or exc.response.is_server_error:
            raise self.retry(exc=exc, countdown=60) from exc
        raise
