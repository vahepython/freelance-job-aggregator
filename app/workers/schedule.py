GMAIL_POLL_SECONDS = 5 * 60

BEAT_SCHEDULE = {
    "poll-connected-gmail": {
        "task": "gmail.enqueue_checks",
        "schedule": GMAIL_POLL_SECONDS,
    }
}
