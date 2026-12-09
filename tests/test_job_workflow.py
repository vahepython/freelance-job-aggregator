import asyncio
import os
from base64 import urlsafe_b64encode
from collections import Counter
from datetime import UTC, datetime
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import EditMessageText, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update
from aiogram.types import User as TelegramUser
from cryptography.fernet import Fernet
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL, reason="TEST_DATABASE_URL is not set"
)


class TelegramStub(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent = []
        self.edits = []
        self.fail_once = True

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, SendMessage):
            if self.fail_once:
                self.fail_once = False
                raise TelegramNetworkError(method, "Simulated transient failure")
            self.sent.append(method)
        if isinstance(method, EditMessageText):
            self.edits.append(method)
        return True

    async def stream_content(self, *args, **kwargs):
        raise NotImplementedError


def email_payload(sender, mime_type, body):
    return {
        "payload": {
            "mimeType": mime_type,
            "headers": [{"name": "From", "value": sender}],
            "body": {"data": urlsafe_b64encode(body.encode()).decode().rstrip("=")},
        }
    }


@pytest.mark.asyncio
async def test_mailbox_retry_dedup_and_user_job_actions(monkeypatch):
    environment = {
        "DATABASE_URL": TEST_DATABASE_URL,
        "BOT_TOKEN": "123456:fixture-token",
        "CLIENT_ID": "fixture",
        "CLIENT_SECRET": "fixture",
        "GOOGLE_REDIRECT_URI": "http://localhost/oauth/google/callback",
        "ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "REDIS_URL": "redis://localhost:6379/0",
        "API_BASE_URL": "http://localhost",
    }
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    from app.bot.handlers.jobs import jobs_router
    from app.bot.keyboards.jobs import JobAction
    from app.bot.middleware import database
    from app.core.encryption import encrypt_refresh_token
    from app.db.base import Model
    from app.db.models import (
        GoogleAccount,
        JobMatch,
        JobRecord,
        Keyword,
        Notification,
        ProcessedEmail,
        User,
    )
    from app.services import ingestion, jobs, notifications

    schema = f"job_test_{uuid4().hex}"
    admin = create_async_engine(TEST_DATABASE_URL)
    engine = create_async_engine(
        TEST_DATABASE_URL, connect_args={"server_settings": {"search_path": schema}}
    )
    async with admin.begin() as conn:
        await conn.execute(CreateSchema(schema))
    telegram = TelegramStub()
    bot = Bot(token=environment["BOT_TOKEN"], session=telegram)

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Model.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        for module in (ingestion, jobs, notifications, database):
            monkeypatch.setattr(module, "SessionFactory", sessions)

        async with sessions.begin() as session:
            session.add_all(
                [
                    User(id=1, telegram_id=11, chat_id=11),
                    User(id=2, telegram_id=22, chat_id=22),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    GoogleAccount(
                        user_id=user_id,
                        email=f"user{user_id}@example.com",
                        encrypted_refresh_token=encrypt_refresh_token(str(user_id)),
                    )
                    for user_id in (1, 2)
                ]
            )
            session.add_all(
                [
                    Keyword(user_id=1, keywords="python", weight=4),
                    Keyword(user_id=1, keywords="fastapi", weight=3),
                    Keyword(user_id=2, keywords="django", weight=2),
                ]
            )

        upwork = email_payload(
            "alerts@upwork.com",
            "text/html",
            "<article><h2>Python API</h2><p>Build with Fast API. Budget: $500</p>"
            '<a href="https://upwork.com/jobs/~111">Open</a></article>',
        )
        kwork = email_payload(
            "notify@kwork.ru",
            "text/plain",
            "Django shop\nБюджет: до 10 000 ₽\nhttps://kwork.ru/projects/555",
        )
        messages = {"original": upwork, "duplicate": upwork, "second": kwork}
        fetches = Counter()

        def google(request):
            if request.url.host == "oauth2.googleapis.com":
                account = parse_qs(request.content.decode())["refresh_token"][0]
                return httpx.Response(200, json={"access_token": account})
            assert request.url.host == "gmail.googleapis.com"
            if request.url.path.endswith("/messages"):
                return httpx.Response(
                    200, json={"messages": [{"id": key} for key in messages]}
                )
            message_id = request.url.path.rsplit("/", 1)[1]
            fetches[(request.headers["Authorization"], message_id)] += 1
            return httpx.Response(200, json=messages[message_id])

        async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as client:
            with pytest.raises(TelegramNetworkError):
                await ingestion.ingest_gmail(1, client, bot)
            results = await asyncio.gather(
                ingestion.ingest_gmail(1, client, bot),
                ingestion.ingest_gmail(1, client, bot),
                ingestion.ingest_gmail(2, client, bot),
            )
            assert sum(results) == 2
            assert fetches[("Bearer 1", "original")] == 2
            assert fetches[("Bearer 1", "duplicate")] == 1
            before = fetches.copy()
            assert await ingestion.ingest_gmail(1, client, bot) == 0
            assert before == fetches

        assert sorted(
            (method.chat_id, method.reply_markup.inline_keyboard[0][0].url)
            for method in telegram.sent
        ) == [
            (11, "https://upwork.com/jobs/~111"),
            (22, "https://kwork.ru/projects/555"),
        ]
        card = next(method for method in telegram.sent if method.chat_id == 11)
        assert "Score: 7" in card.text and "500 USD" in card.text
        buttons = card.reply_markup.inline_keyboard[0]
        assert [button.text for button in buttons] == ["Open", "Save", "Ignore"]
        match_id = JobAction.unpack(buttons[1].callback_data).match_id

        async with sessions() as session:
            for table, expected in (
                (JobRecord, 2),
                (JobMatch, 4),
                (ProcessedEmail, 6),
                (Notification, 2),
            ):
                assert (
                    await session.scalar(select(func.count()).select_from(table))
                    == expected
                )

        dispatcher = Dispatcher()
        dispatcher.include_router(jobs_router)
        dispatcher.callback_query.middleware(database.DatabaseMiddleware())
        dispatcher.message.middleware(database.DatabaseMiddleware())

        async def press(update_id, actor, button):
            user = TelegramUser(id=actor, first_name="Tester", is_bot=False)
            message = Message(
                message_id=100,
                date=datetime.now(UTC),
                chat=Chat(id=actor, type="private"),
            )
            callback = CallbackQuery(
                id=str(update_id),
                from_user=user,
                chat_instance="test",
                message=message,
                data=button.callback_data,
            )
            await dispatcher.feed_update(
                bot, Update(update_id=update_id, callback_query=callback)
            )

        await press(1, 22, buttons[1])
        async with sessions() as session:
            assert (await session.get(JobMatch, match_id)).status == "new"

        await press(2, 11, buttons[1])
        await press(3, 11, buttons[1])
        async with sessions() as session:
            assert len(await jobs.saved_jobs(session, 11, 11, 0, 10)) == 1

        saved = Message(
            message_id=101,
            date=datetime.now(UTC),
            chat=Chat(id=11, type="private"),
            from_user=TelegramUser(id=11, first_name="Tester", is_bot=False),
            text="/saved",
        )
        await dispatcher.feed_update(bot, Update(update_id=4, message=saved))
        assert (
            telegram.sent[-1].chat_id == 11 and "Python API" in telegram.sent[-1].text
        )

        await press(5, 11, buttons[2])
        async with sessions() as session:
            assert (await session.get(JobMatch, match_id)).status == "ignored"
            assert await jobs.saved_jobs(session, 11, 11, 0, 10) == []
        assert telegram.edits[-1].text == "Заказ скрыт."
    finally:
        await bot.session.close()
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(DropSchema(schema, cascade=True))
        await admin.dispose()
