import re

from app.parsers.base import Source

UPWORK = Source(
    name="Upwork",
    domains=("upwork.com",),
    job_path=re.compile(
        r"/(?:jobs/|freelance-jobs/apply/)[^/]*(?P<id>~[A-Za-z0-9]+)/?"
    ),
)
