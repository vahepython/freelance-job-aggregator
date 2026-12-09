from base64 import b64decode
from email.message import Message

from bs4 import BeautifulSoup

from app.schemas.email import DecodedEmail


def decode_gmail_message(message: dict) -> DecodedEmail:
    """Extract the headers and inline body from a Gmail format=full response."""
    payload = message.get("payload", {})
    headers = _headers(payload)
    text, html = _decode_part(payload)

    return DecodedEmail(
        sender=headers.get("from", ""),
        subject=headers.get("subject", ""),
        text=text or _html_to_text(html),
        html=html,
    )


def _headers(part: dict) -> dict[str, str]:
    return {
        header["name"].casefold(): header["value"]
        for header in part.get("headers", [])
    }


def _decode_part(part: dict) -> tuple[str | None, str]:
    """Return readable text when available and preserve the decoded HTML."""
    mime_type = part.get("mimeType", "").casefold()
    headers = _headers(part)
    mime_headers = Message()
    mime_headers["Content-Disposition"] = headers.get("content-disposition", "")
    mime_headers["Content-Type"] = headers.get("content-type", mime_type)

    if part.get("filename") or mime_headers.get_content_disposition() == "attachment":
        return None, ""

    if mime_type.startswith("multipart/"):
        parts = part.get("parts", [])
        if mime_type == "multipart/related" and parts:
            root_id = mime_headers.get_param("start")
            root = next(
                (
                    child
                    for child in parts
                    if _headers(child).get("content-id", "") == root_id
                ),
                parts[0],
            )
            return _decode_part(root)

        sections = [_decode_part(child) for child in parts]
        if mime_type == "multipart/alternative":
            # The sections describe the same content. Keep one version of each.
            text = next((text for text, _ in reversed(sections) if text), None)
            html = next((html for _, html in reversed(sections) if html), "")
            return text, html

        html = "\n".join(html for _, html in sections if html)
        if all(text is None for text, _ in sections):
            return None, html

        text_sections = (text or _html_to_text(html) for text, html in sections)
        text = "\n\n".join(section for section in text_sections if section)
        return text, html

    data = part.get("body", {}).get("data")
    if mime_type not in {"text/plain", "text/html"} or not data:
        return None, ""

    padded_data = data + "=" * (-len(data) % 4)
    raw_body = b64decode(padded_data, altchars=b"-_", validate=True)
    charset = mime_headers.get_content_charset() or "utf-8"
    try:
        content = raw_body.decode(charset, errors="replace")
    except LookupError:
        content = raw_body.decode("utf-8", errors="replace")

    if mime_type == "text/html":
        return None, content
    return (content if content.strip() else None), ""


def _html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(["head", "script", "style", "template"]):
        tag.decompose()
    return soup.get_text(" ", strip=True)
