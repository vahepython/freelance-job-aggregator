from dataclasses import dataclass


@dataclass(frozen=True)
class DecodedEmail:
    sender: str
    subject: str
    text: str
    html: str