import re

from app.parsers.base import Source

KWORK = Source(
    name="Kwork",
    domains=("kwork.ru", "kwork.com"),
    job_path=re.compile(r"/projects?/(?P<id>\d+)(?:/[^/]+)?/?"),
)
