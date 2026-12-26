from uuid import UUID

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from src.telegram import texts


class RetryPost(CallbackData, prefix="retry"):
    post_id: UUID


def retry_keyboard(post_id: UUID) -> InlineKeyboardMarkup:
    button = InlineKeyboardButton(
        text=texts.RETRY_BUTTON,
        callback_data=RetryPost(post_id=post_id).pack(),
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])
