import logging
from binascii import Error as Base64Error

import httpx
from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.db.base import SessionFactory
from app.db.models import GoogleAccount, Keyword, ProcessedEmail, User
from app.integrations.google.gmail import get_message, get_messages_list
from app.integrations.google.message_decoder import decode_gmail_message
from app.parsers.registry import GMAIL_JOB_QUERY, parse_job_email
from app.services.gmail_connection import refresh_connected_account
from app.services.jobs import store_job_match
from app.services.notifications import deliver_job

logger = logging.getLogger(__name__)


async def users_with_job_alerts() -> list[int]:
    positive_keywords = (
        select(Keyword.id)
        .where(
            Keyword.user_id == GoogleAccount.user_id,
            Keyword.is_negative.is_(False),
            Keyword.weight > 0,
        )
        .exists()
    )
    async with SessionFactory() as session:
        return list(
            await session.scalars(
                select(GoogleAccount.user_id).where(positive_keywords)
            )
        )


async def ingest_gmail(user_id: int, client: httpx.AsyncClient, bot: Bot) -> int:
    async with SessionFactory() as session:
        account_row = (
            await session.execute(
                select(GoogleAccount, User.chat_id)
                .join(User, User.id == GoogleAccount.user_id)
                .where(User.id == user_id)
            )
        ).one_or_none()
        if account_row is None:
            return 0
        account, chat_id = account_row
        keywords = [
            (word, is_negative, weight)
            for word, is_negative, weight in await session.execute(
                select(Keyword.keywords, Keyword.is_negative, Keyword.weight)
                .where(Keyword.user_id == user_id)
                .order_by(Keyword.id)
            )
        ]

    if not any(not is_negative and weight > 0 for _, is_negative, weight in keywords):
        return 0

    access_token = await refresh_connected_account(account, client)
    mailbox = (account.email or "").casefold()
    page_token = None
    sent = 0
    while True:
        page = await get_messages_list(
            access_token,
            client,
            query=GMAIL_JOB_QUERY,
            page_token=page_token,
            max_results=100,
        )
        message_ids = [message["id"] for message in page.get("messages", [])]
        if message_ids:
            async with SessionFactory() as session:
                processed_ids = set(
                    await session.scalars(
                        select(ProcessedEmail.message_id).where(
                            ProcessedEmail.google_account_id == account.id,
                            ProcessedEmail.mailbox == mailbox,
                            ProcessedEmail.message_id.in_(message_ids),
                        )
                    )
                )

            for message_id in dict.fromkeys(message_ids):
                if message_id in processed_ids:
                    continue

                async with SessionFactory.begin() as session:
                    # Claim before fetching the message. A failed scan releases the claim.
                    claim = await session.scalar(
                        insert(ProcessedEmail)
                        .values(
                            google_account_id=account.id,
                            mailbox=mailbox,
                            message_id=message_id,
                        )
                        .on_conflict_do_nothing(
                            index_elements=[
                                "google_account_id",
                                "mailbox",
                                "message_id",
                            ]
                        )
                        .returning(ProcessedEmail.id)
                    )
                    if claim is None:
                        continue

                    try:
                        message = await get_message(message_id, access_token, client)
                    except httpx.HTTPStatusError as exc:
                        if exc.response.status_code == 404:
                            continue
                        raise

                    try:
                        jobs = parse_job_email(decode_gmail_message(message))
                    except (Base64Error, UnicodeError):
                        logger.warning(
                            "Skipping unreadable Gmail message for user %s", user_id
                        )
                        continue

                    for job in jobs:
                        match = await store_job_match(user_id, job, keywords)
                        if await deliver_job(bot, user_id, chat_id, job, match):
                            sent += 1

        page_token = page.get("nextPageToken")
        if not page_token:
            return sent
