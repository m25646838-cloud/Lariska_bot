import asyncio
import os
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.getenv("BOT_TOKEN")
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

@dp.message(CommandStart())
async def cmd_start(message: Message):
    # Вот тут мы создаем кнопки
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Общаться", callback_data="chat")],
        [InlineKeyboardButton(text="🛍 Магазин", callback_data="shop")]
    ])
    # Вот тут мы их ОТПРАВЛЯЕМ вместе с текстом
    await message.answer("ТЕСТ! Ты видишь кнопки?", reply_markup=kb)

async def main():
    print("ТЕСТОВЫЙ БОТ ЗАПУЩЕН")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
