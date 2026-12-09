from email.utils import parseaddr

from app.parsers.base import parse_jobs
from app.parsers.kwork import KWORK
from app.parsers.upwork import UPWORK
from app.schemas.email import DecodedEmail
from app.schemas.job import Job

SOURCES = (UPWORK, KWORK)
GMAIL_JOB_QUERY = (
    "newer_than:1d {"
    + " ".join(f"from:{domain}" for source in SOURCES for domain in source.domains)
    + "}"
)


def parse_job_email(email: DecodedEmail) -> list[Job]:
    _, sender = parseaddr(email.sender)
    _, separator, domain = sender.rpartition("@")
    if not separator:
        return []
    for source in SOURCES:
        if source.matches_domain(domain.casefold()):
            return parse_jobs(email, source)
    return []
