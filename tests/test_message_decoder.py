from base64 import urlsafe_b64encode

import pytest

from app.integrations.google.message_decoder import decode_gmail_message


def body_part(mime_type: str, data: bytes, **fields) -> dict:
    return {
        "mimeType": mime_type,
        "body": {"data": urlsafe_b64encode(data).decode().rstrip("=")},
        **fields,
    }


@pytest.mark.parametrize(
    ("charset", "body_bytes"),
    [
        ("windows-1251", "Новый заказ".encode("cp1251")),
        ("unknown-charset", "Новый заказ".encode()),
        ("utf-8", "Новый заказ".encode()),
    ],
)
def test_decodes_single_part_with_case_insensitive_headers(charset, body_bytes):
    payload = body_part(
        "text/plain",
        body_bytes,
        headers=[
            {"name": "fRoM", "value": "Alerts <alerts@example.com>"},
            {"name": "SUBJECT", "value": "New job"},
            {"name": "Content-Type", "value": f'text/plain; charset="{charset}"'},
        ],
    )

    email = decode_gmail_message({"payload": payload, "snippet": "Новый"})

    assert email.sender == "Alerts <alerts@example.com>"
    assert email.subject == "New job"
    assert email.text == "Новый заказ"
    assert email.html == ""


def test_nested_alternatives_keep_links_and_exclude_attachments():
    html = '<p><a href="https://example.com/jobs/42">Python job</a></p>'
    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    body_part("text/plain", b"Python job"),
                    body_part("text/html", html.encode()),
                ],
            },
            body_part("text/plain", b"Attachment", filename="notes.txt"),
            body_part(
                "text/html",
                b"File with no filename",
                headers=[{"name": "Content-Disposition", "value": "ATTACHMENT"}],
            ),
            {"mimeType": "text/plain", "body": {"attachmentId": "external-body"}},
        ],
    }

    email = decode_gmail_message({"payload": payload})

    assert email.text == "Python job"
    assert email.html == html


def test_html_only_body_yields_readable_text_and_original_links():
    html = (
        "<head><title>Subject again</title></head>"
        '<body><p>Build a <a href="https://example.com/jobs/42">Python API</a></p>'
        "<style>p {color: red}</style><script>console.log('ignore');</script></body>"
    )

    email = decode_gmail_message({"payload": body_part("text/html", html.encode())})

    assert email.text == "Build a Python API"
    assert email.html == html


def test_mixed_body_keeps_plain_text_and_the_related_html_root():
    html = "<p>Budget: $500</p>"
    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            body_part("text/plain", b"Python job"),
            {
                "mimeType": "multipart/related",
                "headers": [
                    {"name": "Content-Type", "value": 'multipart/related; start="<root>"'}
                ],
                "parts": [
                    body_part("text/plain", b"Inline resource"),
                    body_part(
                        "text/html",
                        html.encode(),
                        headers=[{"name": "Content-ID", "value": "<root>"}],
                    ),
                ],
            },
        ],
    }

    email = decode_gmail_message({"payload": payload})

    assert email.text == "Python job\n\nBudget: $500"
    assert email.html == html


def test_missing_payload_yields_empty_fields():
    email = decode_gmail_message({"snippet": "Only a preview"})

    assert email.sender == email.subject == email.text == email.html == ""