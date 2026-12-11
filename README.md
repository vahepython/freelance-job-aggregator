# Freelance Job Aggregator

The Telegram bot turns Upwork and Kwork email alerts into a shortlist of freelance jobs. It extracts the title, description, direct link, and budget when the alert includes one. The budget keeps its currency, range, and fixed or hourly rate. Each notification has **Open**, **Save**, and **Ignore** buttons. Use `/saved` to reopen shortlisted jobs.

## Architecture

```mermaid
flowchart LR
    User[Telegram user] <-->|Onboarding and job actions| Bot[aiogram bot]
    User -->|Connect Gmail| API[FastAPI OAuth]
    API <-->|Read-only OAuth| Google[Google]
    API -->|Encrypted refresh token| DB[(PostgreSQL)]
    Bot <-->|Keywords and saved jobs| DB
    Beat[Celery Beat] -->|Every five minutes| Redis[(Redis queue)]
    Redis --> Worker[Celery worker]
    Worker <-->|Recent alerts| Gmail[Gmail API]
    Worker --> Parse[Decode MIME and parse jobs]
    Parse --> Match[Score each job for the user]
    Match -->|Jobs, scores, and delivery state| DB
    Worker -->|Job card| User
```

The worker scans the previous 24 hours of Gmail alerts. PostgreSQL deduplicates Gmail message IDs per mailbox, jobs by platform and external job ID, and deliveries per user and job. Each matched keyword contributes its saved weight once. A matching exclusion sets the score to zero. Jobs with a positive score are eligible for delivery. **Ignore** hides the notification and removes the job from the saved list.

## Run with Docker Compose

1. Create `.env` from `.env.example`. Set your Telegram bot token, Google OAuth credentials, and PostgreSQL password. Generate `ENCRYPTION_KEY` locally with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` after installing the project dependencies. Keep the same key when restarting an existing deployment so it can still read saved OAuth tokens.
2. Point `API_BASE_URL` at your public HTTPS API URL. A local setup can tunnel the host port in `API_PORT`. Set `GOOGLE_REDIRECT_URI` to `<API_BASE_URL>/oauth/google/callback` and register that exact URL in Google Cloud.
3. From the repository root, start the stack.

   ```sh
   docker compose up --build -d
   docker compose ps -a
   ```

Compose runs Alembic before starting the API, bot, worker, and scheduler. It uses its own PostgreSQL volume. For a native installation with an existing database, the commands below use your current `DATABASE_URL`. Point Docker Compose at an existing database with `COMPOSE_DATABASE_URL` if the database is reachable from the containers and you intend to migrate it.

Use `/start` in Telegram, connect Gmail, and save your keywords. Celery Beat starts sending checks after its first five-minute interval.

## Run natively

Use the same `.env` settings for FastAPI, the Telegram bot, Celery Beat, and the worker. PostgreSQL and Redis must be running. If you're setting up the project, install its Python dependencies with `python -m pip install -r requirements.txt`.

Apply the database migrations before starting the worker.

```sh
python -m alembic upgrade head
```

Run each process in its own terminal from the repository root with your project's virtual environment activated.

```sh
python -m uvicorn app.main:app
python -m app.bot.main
python -m celery -A app.workers.celery_app:celery_app worker --loglevel=INFO
python -m celery -A app.workers.celery_app:celery_app beat --loglevel=INFO
```

For local development on Windows, start the worker with `--pool=solo`. Use one Beat process per Redis broker.

## Tests

Run `python -m pytest -q` for MIME decoding, parser examples, and keyword scoring. To include the PostgreSQL workflow test, set `TEST_DATABASE_URL` to an asyncpg URL for a test database where the role can create schemas. The test uses a temporary schema and mocked Gmail and Telegram responses. It exercises parallel polling, retry after a failed send, per-user delivery, Save and Ignore, and `/saved`.

The parser supports direct job links in HTML or plain-text alerts. The repository's parser examples are synthetic. New live email templates can be verified with anonymized samples.
