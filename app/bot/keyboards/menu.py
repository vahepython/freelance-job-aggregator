from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

COUNTRIES = {
    "am": "🇦🇲 Армения / Armenia",
    "az": "🇦🇿 Азербайджан / Azerbaijan",
    "by": "🇧🇾 Беларусь / Belarus",
    "ge": "🇬🇪 Грузия / Georgia",
    "kz": "🇰🇿 Казахстан / Kazakhstan",
    "kg": "🇰🇬 Кыргызстан / Kyrgyzstan",
    "md": "🇲🇩 Молдова / Moldova",
    "ru": "🇷🇺 Россия / Russia",
    "tj": "🇹🇯 Таджикистан / Tajikistan",
    "tm": "🇹🇲 Туркменистан / Turkmenistan",
    "uz": "🇺🇿 Узбекистан / Uzbekistan",
    "ua": "🇺🇦 Украина / Ukraine",
}


def country_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    for code, label in COUNTRIES.items():
        builder.button(
            text=label,
            callback_data=f"country:{code}",
        )

    builder.adjust(2)

    builder.row(
        InlineKeyboardButton(
            text="🌍 Другая / Other",
            callback_data="country:other",
        )
    )

    return builder.as_markup()


def get_gmail_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Подключить Gmail / Connect Gmail", callback_data="gmail_connect"
    )
    return builder.as_markup()


def get_keywords_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Keywords Setup · Настроить ключевые слова", callback_data="keywords_set"
    )
    return builder.as_markup()


def main_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="Изменить ключевые слова / Edit keywords", callback_data="keywords_set"
    )
    builder.button(text="Сохранённые заказы / Saved jobs", callback_data="saved_jobs")
    builder.button(
        text="Переподключить Gmail / Reconnect Gmail", callback_data="gmail_connect"
    )
    builder.adjust(1)
    return builder.as_markup()


def done_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Готово ✅ \nDone ✅", callback_data="keywords_done")

    return builder.as_markup()
