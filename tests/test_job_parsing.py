import pytest

from app.parsers.registry import parse_job_email
from app.schemas.email import DecodedEmail
from app.services.matching import match_keywords


def test_upwork_digest_matches_each_job_separately():
    email = DecodedEmail(
        sender="Upwork <alerts@notifications.upwork.com>",
        subject="Two new jobs",
        text="Python and Fast API project. JavaScript project.",
        html="""
        <article>
          <h2>Backend developer</h2><p>Python and Fast API project.</p>
          <a href="https://www.upwork.com/jobs/Backend_~021111?tracking=abc">View job</a>
        </article>
        <article>
          <h2>Frontend developer</h2><p>JavaScript project.</p>
          <a href="https://www.upwork.com/freelance-jobs/apply/Frontend_~022222/">Apply</a>
        </article>
        """,
    )

    jobs = parse_job_email(email)

    assert [job.title for job in jobs] == ["Backend developer", "Frontend developer"]
    assert jobs[0].url == "https://www.upwork.com/jobs/Backend_~021111"
    assert match_keywords(jobs[0].description, [("fastapi", False)]) == ["fastapi"]
    assert match_keywords(jobs[1].description, [("fastapi", False)]) == []


def test_kwork_plain_email_uses_description_around_the_link():
    email = DecodedEmail(
        sender="Kwork <notify@kwork.ru>",
        subject="Новый заказ",
        text="Нужен Python-разработчик\n\nhttps://kwork.ru/projects/12345?tracking=abc",
        html="",
    )

    [job] = parse_job_email(email)

    assert (job.source, job.external_id, job.url) == (
        "Kwork",
        "12345",
        "https://kwork.ru/projects/12345",
    )
    assert match_keywords(job.description, [("python", False)]) == ["python"]


@pytest.mark.parametrize(
    ("sender", "link"),
    [
        ("fake@notupwork.com", "https://www.upwork.com/jobs/~021111"),
        ("fake@upwork.com.example", "https://www.upwork.com/jobs/~021111"),
        ("alerts@upwork.com", "https://upwork.com.example/jobs/~021111"),
        ("alerts@upwork.com", "https://www.upwork.com@evil.example/jobs/~021111"),
        ("alerts@upwork.com", "https://www.upwork.com/jobs/search/"),
        ("alerts@upwork.com", "https://kwork.ru/projects/12345"),
    ],
)
def test_unrecognized_sender_or_job_url_is_ignored(sender, link):
    assert parse_job_email(DecodedEmail(sender, "Job", link, "")) == []


def test_keywords_respect_word_boundaries_and_negative_terms():
    assert match_keywords("Pythonic Django", [("python", False)]) == []
    assert match_keywords("PYTHON with Postgres", [("postgresql", False)]) == [
        "postgresql"
    ]
    assert match_keywords("Python and PHP", [("python", False), ("php", True)]) == []


def test_ambiguous_plain_digest_does_not_mix_jobs():
    email = DecodedEmail(
        "alerts@upwork.com",
        "New jobs",
        "Python jobs https://upwork.com/jobs/~1 https://upwork.com/jobs/~2\n\n"
        "JavaScript job https://upwork.com/jobs/~3",
        "",
    )
    [job] = parse_job_email(email)
    assert job.external_id == "~3"
    assert match_keywords(job.description, [("python", False)]) == []
