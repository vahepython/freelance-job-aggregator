import asyncio
import json
import os
from base64 import urlsafe_b64encode
from collections import Counter
from datetime import UTC, datetime
from unittest.mock import AsyncMock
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

    from app.api.routes.oauth import get_google_callback
    from app.bot.enums import CountryEnum
    from app.bot.handlers.jobs import jobs_router
    from app.bot.handlers.keywords import keywords_router
    from app.bot.keyboards.jobs import JobAction
    from app.bot.middleware import database
    from app.core.encryption import decrypt_refresh_token, encrypt_refresh_token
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
    from app.integrations.google.oauth import GMAIL_READONLY_SCOPE
    from app.services import ingestion, jobs, notifications, users, utilities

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
                    User(telegram_id=11, chat_id=11, country=CountryEnum.ARMENIA),
                    User(telegram_id=22, chat_id=22),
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
        dispatcher.include_router(users.router)
        dispatcher.include_router(jobs_router)
        dispatcher.include_router(keywords_router)
        dispatcher.callback_query.middleware(database.DatabaseMiddleware())
        dispatcher.message.middleware(database.DatabaseMiddleware())

        async def press(update_id, actor, data):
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
                data=data,
            )
            await dispatcher.feed_update(
                bot, Update(update_id=update_id, callback_query=callback)
            )

        async def command(update_id, actor, text):
            message = Message(
                message_id=101,
                date=datetime.now(UTC),
                chat=Chat(id=actor, type="private"),
                from_user=TelegramUser(id=actor, first_name="Tester", is_bot=False),
                text=text,
            )
            await dispatcher.feed_update(
                bot, Update(update_id=update_id, message=message)
            )

        def menu_actions():
            return [
                option.callback_data
                for row in telegram.sent[-1].reply_markup.inline_keyboard
                for option in row
            ]

        async def connect_gmail(user_id, email, refresh_token=None):
            def google_oauth(request):
                if request.url.host == "oauth2.googleapis.com":
                    assert request.method == "POST"
                    tokens = {
                        "access_token": "test-access-token",
                        "token_type": "Bearer",
                        "scope": GMAIL_READONLY_SCOPE,
                    }
                    if refresh_token is not None:
                        tokens["refresh_token"] = refresh_token
                    return httpx.Response(200, json=tokens)
                assert request.url.host == "gmail.googleapis.com"
                assert request.url.path.endswith("/profile")
                assert request.headers["Authorization"] == "Bearer test-access-token"
                return httpx.Response(200, json={"emailAddress": email})

            state_data = json.dumps(
                {"user_id": user_id, "browser_session_id": "test-browser"}
            )
            redis = AsyncMock()
            redis.get.return_value = state_data
            redis.getdel.return_value = state_data
            monkeypatch.setattr(utilities, "Bot", lambda *, token: bot)
            async with (
                sessions() as session,
                httpx.AsyncClient(
                    transport=httpx.MockTransport(google_oauth)
                ) as client,
            ):
                return await get_google_callback(
                    state="test-state",
                    code="test-code",
                    error=None,
                    browser_id="test-browser",
                    redis_client=redis,
                    client=client,
                    session=session,
                )

        await press(1, 22, buttons[1].callback_data)
        async with sessions() as session:
            assert (await session.get(JobMatch, match_id)).status == "new"

        await press(2, 11, buttons[1].callback_data)
        await press(3, 11, buttons[1].callback_data)
        async with sessions() as session:
            assert len(await jobs.saved_jobs(session, 11, 11, 0, 10)) == 1

        await command(4, 11, "/start")
        assert "python, fastapi" in telegram.sent[-1].text
        assert menu_actions() == ["keywords_set", "saved_jobs", "gmail_connect"]

        await press(5, 11, "saved_jobs")
        assert (
            telegram.sent[-1].chat_id == 11 and "Python API" in telegram.sent[-1].text
        )
        await command(6, 11, "/saved")
        assert (
            telegram.sent[-1].chat_id == 11 and "Python API" in telegram.sent[-1].text
        )

        await press(7, 11, buttons[2].callback_data)
        async with sessions() as session:
            assert (await session.get(JobMatch, match_id)).status == "ignored"
            assert await jobs.saved_jobs(session, 11, 11, 0, 10) == []
        assert telegram.edits[-1].text == "Заказ скрыт."

        await command(8, 33, "/start")
        assert "country:am" in menu_actions()
        await command(9, 33, "/start")
        assert "country:am" in menu_actions()

        before = len(telegram.sent)
        await press(10, 33, "country:am")
        assert len(telegram.sent) == before + 1
        assert menu_actions() == ["gmail_connect"]
        await command(11, 33, "/start")
        assert menu_actions() == ["gmail_connect"]

        async with sessions() as session:
            user = (
                await session.execute(select(User).where(User.telegram_id == 33))
            ).scalar_one()
            assert user.country == CountryEnum.ARMENIA
        assert (
            await connect_gmail(user.id, "alerts@example.com", "first-token")
        ).status_code == 200
        assert menu_actions() == ["keywords_set"]
        async with sessions() as session:
            initial_account = (
                await session.execute(
                    select(GoogleAccount).where(GoogleAccount.user_id == user.id)
                )
            ).scalar_one()

        assert (await connect_gmail(user.id, "alerts@example.com")).status_code == 200
        assert menu_actions() == ["keywords_set"]
        await command(12, 33, "/start")
        rows = telegram.sent[-1].reply_markup.inline_keyboard
        assert [[button.text for button in row] for row in rows] == [
            ["Keywords Setup · Настроить ключевые слова"],
        ]
        assert menu_actions() == ["keywords_set"]

        await press(13, 33, "keywords_set")
        for update_id, keyword in enumerate(("python", "docker", "fastapi"), start=14):
            await command(update_id, 33, keyword)
        await press(17, 33, "keywords_done")

        confirmation = telegram.sent[-1].text
        assert "python, docker, fastapi" in confirmation
        assert "Что дальше\n" in confirmation and "What happens next\n" in confirmation
        assert "Раз в 5 мин. я проверяю уведомления Upwork и Kwork" in confirmation
        assert (
            "I check your Gmail for Upwork and Kwork alerts every 5 minutes"
            in confirmation
        )
        assert confirmation.count("/saved") == 2
        assert menu_actions() == ["keywords_set", "saved_jobs", "gmail_connect"]

        assert (await connect_gmail(user.id, "ALERTS@example.com")).status_code == 200
        assert "Gmail reconnected" in telegram.sent[-1].text
        assert "python, docker, fastapi" in telegram.sent[-1].text
        assert menu_actions() == ["keywords_set", "saved_jobs", "gmail_connect"]
        async with sessions() as session:
            account = await session.get(GoogleAccount, initial_account.id)
            assert (
                account.encrypted_refresh_token
                == initial_account.encrypted_refresh_token
            )

        assert (
            await connect_gmail(user.id, "alerts@example.com", "rotated-token")
        ).status_code == 200
        assert menu_actions() == ["keywords_set", "saved_jobs", "gmail_connect"]
        before = len(telegram.sent)
        assert (
            await connect_gmail(user.id, "different@example.com")
        ).status_code == 400
        assert len(telegram.sent) == before
        async with sessions() as session:
            account = (
                await session.execute(
                    select(GoogleAccount).where(GoogleAccount.user_id == user.id)
                )
            ).scalar_one()
            assert account.id == initial_account.id
            assert account.email == "alerts@example.com"
            assert (
                decrypt_refresh_token(account.encrypted_refresh_token)
                == "rotated-token"
            )
            assert await utilities.get_active_keywords(session, user.id) == [
                "python",
                "docker",
                "fastapi",
            ]
    finally:
        await bot.session.close()
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(DropSchema(schema, cascade=True))
        await admin.dispose()
