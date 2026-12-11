import asyncio
import json
import logging
import os
import sys
from collections import defaultdict

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode, ChatAction
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

# --- Конфигурация ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
MODEL = os.getenv("AI_MODEL", "deepseek/deepseek-chat")

if not BOT_TOKEN or not OPENROUTER_API_KEY:
    print("❌ Ошибка: проверь BOT_TOKEN и OPENROUTER_API_KEY в файле .env")
    sys.exit(1)

# Клиент OpenRouter
ai_client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=OPENROUTER_API_KEY,
)

# Характер персонажа
with open("character.json", "r", encoding="utf-8") as f:
    character = json.load(f)

# История диалога: {user_id: [messages]}
dialog_history: dict[int, list[dict]] = defaultdict(list)
MAX_HISTORY_MESSAGES = 20

# Инициализация
bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()


def build_system_prompt() -> str:
    return (
        f"Ты — {character['name']}. {character['personality']} "
        f"Отвечай на {character['language']} языке. "
        "Никогда не выходи из роли. Не упоминай, что ты ИИ или языковая модель."
    )


@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start(message: Message) -> None:
    dialog_history[message.from_user.id].clear()
    await message.answer(character["greeting"])


@dp.message(Command("reset"), F.chat.type == "private")
async def cmd_reset(message: Message) -> None:
    dialog_history[message.from_user.id].clear()
    await message.answer("🧹 Ладно, забудем прошлое. О чём поговорим?")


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
        await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)

        response = await ai_client.chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0.85,
            max_tokens=600,
            top_p=0.9,
        )
        ai_reply = response.choices[0].message.content.strip()

        dialog_history[user_id].append({"role": "assistant", "content": ai_reply})
        await message.answer(ai_reply)

    except Exception:
        logging.exception("Ошибка при запросе к LLM")
        await message.answer("Ой, что-то у меня мысли разбежались 😅 Напиши ещё раз чуть позже.")


async def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    print("🤖 Лариска на связи. Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
