from typing import Literal

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


class JobAction(CallbackData, prefix="job"):
    action: Literal["save", "ignore"]
    match_id: int


def job_keyboard(url: str, match_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Open", url=url),
                InlineKeyboardButton(
                    text="Save",
                    callback_data=JobAction(action="save", match_id=match_id).pack(),
                ),
                InlineKeyboardButton(
                    text="Ignore",
                    callback_data=JobAction(action="ignore", match_id=match_id).pack(),
                ),
            ]
        ]
    )
