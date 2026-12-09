import re
from dataclasses import dataclass, replace
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag

from app.parsers.budget import parse_budget
from app.schemas.email import DecodedEmail
from app.schemas.job import Job


@dataclass(frozen=True)
class Source:
    name: str
    domains: tuple[str, ...]
    job_path: re.Pattern[str]

    def matches_domain(self, hostname: str) -> bool:
        return any(
            hostname == domain or hostname.endswith(f".{domain}")
            for domain in self.domains
        )

    def job_link(self, value: str) -> tuple[str, str] | None:
        try:
            url = urlsplit(value)
        except ValueError:
            return None

        host = url.hostname or ""
        if (
            url.scheme != "https"
            or url.netloc.casefold() != host
            or not self.matches_domain(host)
        ):
            return None

        match = self.job_path.fullmatch(url.path)
        if match is None:
            return None
        return match["id"], urlunsplit(("https", host, url.path, "", ""))


def parse_jobs(email: DecodedEmail, source: Source) -> list[Job]:
    jobs = _html_jobs(email, source) if email.html else []
    return jobs or _plain_text_jobs(email, source)


def _html_jobs(email: DecodedEmail, source: Source) -> list[Job]:
    soup = BeautifulSoup(email.html, "html.parser")
    links: list[tuple[Tag, str, str]] = []
    jobs_by_section: dict[int, set[str]] = {}
    for anchor in soup.find_all("a", href=True):
        target = source.job_link(anchor["href"])
        if target is None:
            continue
        job_id, url = target
        links.append((anchor, job_id, url))
        for parent in anchor.parents:
            jobs_by_section.setdefault(id(parent), set()).add(job_id)

    single_job = len(jobs_by_section.get(id(soup), ())) == 1
    jobs: dict[str, Job] = {}
    for anchor, job_id, url in links:
        section = anchor
        for parent in anchor.parents:
            if jobs_by_section[id(parent)] != {job_id}:
                break
            section = parent

        article = anchor.find_parent("article")
        if article is not None and jobs_by_section[id(article)] == {job_id}:
            section = article
        heading = section.find(["h1", "h2", "h3", "h4"])
        anchor_text = anchor.get_text(" ", strip=True)
        title = heading.get_text(" ", strip=True) if heading else anchor_text
        section_text = section.get_text(" ", strip=True)
        description = (
            section_text if article is section or not single_job else email.text
        )
        previous = jobs.get(job_id)
        if previous is None or len(description) > len(previous.description):
            jobs[job_id] = Job(
                source.name,
                job_id,
                title or email.subject or source.name,
                description,
                url,
                parse_budget(section_text) or parse_budget(description),
            )
    return list(jobs.values())


def _plain_text_jobs(email: DecodedEmail, source: Source) -> list[Job]:
    jobs: dict[str, Job] = {}
    all_links: dict[str, str] = {}
    for paragraph in re.split(r"\r?\n[ \t]*\r?\n", email.text):
        links = {
            target[0]: target[1]
            for value in re.findall(r"https://[^\s<>\"']+", paragraph)
            if (target := source.job_link(value.rstrip(".,;:!?)]}"))) is not None
        }
        all_links.update(links)
        # A block with several job links cannot supply a description for each job.
        if len(links) != 1:
            continue
        job_id, url = next(iter(links.items()))
        title = next(
            (
                line.strip()
                for line in paragraph.splitlines()
                if line.strip() and "https://" not in line
            ),
            email.subject or source.name,
        )
        jobs[job_id] = Job(
            source.name, job_id, title, paragraph.strip(), url, parse_budget(paragraph)
        )

    if len(all_links) == 1 and jobs:
        job = next(iter(jobs.values()))
        jobs[job.external_id] = replace(
            job, description=email.text, budget=parse_budget(email.text)
        )
    return list(jobs.values())
