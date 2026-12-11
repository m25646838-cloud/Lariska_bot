import asyncio
import json
import logging
import os
import sys
from collections import defaultdict

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from openai import AsyncOpenAI

# --- Конфигурация ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
PROXYAPI_KEY = os.getenv("PROXYAPI_KEY")
MODEL = os.getenv("AI_MODEL", "openai/gpt-4.1")

if not BOT_TOKEN or not PROXYAPI_KEY:
    print("❌ Ошибка: BOT_TOKEN или PROXYAPI_KEY не найдены в переменных BotHost!")
    sys.exit(1)

# Клиент ProxyAPI
ai_client = AsyncOpenAI(
    base_url="https://api.proxyapi.ru/v1",
    api_key=PROXYAPI_KEY,
)

with open("character.json", "r", encoding="utf-8") as f:
    character = json.load(f)

dialog_history: dict[int, list[dict]] = defaultdict(list)
MAX_HISTORY_MESSAGES = 20

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

def build_system_prompt() -> str:
    return (
        f"Ты — {character['name']}. {character['personality']} "
        f"Отвечай на {character['language']} языке. "
        "Никогда не выходи из роли. Не упоминай, что ты ИИ."
    )

@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start(message: Message) -> None:
    dialog_history[message.from_user.id].clear()
    await message.answer(character["greeting"])

@dp.message(Command("reset"), F.chat.type == "private")
async def cmd_reset(message: Message) -> None:
    dialog_history[message.from_user.id].clear()
    await message.answer("🧹 Контекст очищен.")

@dp.message(F.text, F.chat.type == "private")
async def handle_message(message: Message) -> None:
    user_id = message.from_user.id
    user_text = message.text.strip()
    if not user_text:
        return

    dialog_history[user_id].append({"role": "user", "content": user_text})
    history = dialog_history[user_id][-MAX_HISTORY_MESSAGES:]
    messages = [{"role": "system", "content": build_system_prompt()}] + history

    try:
        await bot.send_chat_action(chat_id=message.chat.id, action="typing")
        response = await ai_client.chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0.85,
            max_tokens=600,
        )
        ai_reply = response.choices[0].message.content.strip()
        dialog_history[user_id].append({"role": "assistant", "content": ai_reply})
        await message.answer(ai_reply)
    except Exception as e:
        logging.exception("Ошибка LLM")
        await message.answer("Ой, мысли разбежались 😅 Напиши ещё раз.")

async def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    print("🤖 Лариска на связи. Бот запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
