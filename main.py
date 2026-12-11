import asyncio
import json
import logging
import os
import sys
import sqlite3
from collections import defaultdict

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, PreCheckoutQuery, ContentType
)
from openai import AsyncOpenAI

# --- Конфигурация ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
PROXYAPI_KEY = os.getenv("PROXYAPI_KEY")
MODEL = os.getenv("AI_MODEL", "openai/gpt-4.1")

if not BOT_TOKEN or not PROXYAPI_KEY:
    print("❌ Ошибка: BOT_TOKEN или PROXYAPI_KEY не найдены!")
    sys.exit(1)

ai_client = AsyncOpenAI(base_url="https://api.proxyapi.ru/v1", api_key=PROXYAPI_KEY)

with open("character.json", "r", encoding="utf-8") as f:
    character = json.load(f)

dialog_history = defaultdict(list)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- БАЗА ДАННЫХ (SQLite) ---
def init_db():
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            stars INTEGER DEFAULT 0,
            has_hat INTEGER DEFAULT 0,
            has_glasses INTEGER DEFAULT 0,
            quest1_done INTEGER DEFAULT 0,
            quest2_done INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("SELECT stars, has_hat, has_glasses, quest1_done, quest2_done FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        cur.execute("INSERT INTO users (user_id, stars) VALUES (?, ?)", (user_id, 10)) # Даем 10 звезд на старт
        conn.commit()
        row = (10, 0, 0, 0, 0)
    conn.close()
    return row

def update_db(user_id, stars=0, hat=0, glasses=0, q1=0, q2=0):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("""
        UPDATE users SET 
            stars = stars + ?, 
            has_hat = MAX(has_hat, ?), 
            has_glasses = MAX(has_glasses, ?),
            quest1_done = MAX(quest1_done, ?),
            quest2_done = MAX(quest2_done, ?)
        WHERE user_id = ?
    """, (stars, hat, glasses, q1, q2, user_id))
    conn.commit()
    conn.close()

init_db()

# --- КЛАВИАТУРЫ ---
def main_menu():
    kb = [
        [InlineKeyboardButton(text="💬 Общаться", callback_data="chat")],
        [InlineKeyboardButton(text="🛍 Магазин", callback_data="shop"), InlineKeyboardButton(text="📜 Задания", callback_data="quests")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def shop_menu():
    kb = [
        [InlineKeyboardButton(text="Купить Шляпу (10 ⭐)", callback_data="buy_hat")],
        [InlineKeyboardButton(text="Купить Очки (15 ⭐)", callback_data="buy_glasses")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def quests_menu():
    kb = [
        [InlineKeyboardButton(text="Задание 1: Погладить (Награда: 5 ⭐)", callback_data="quest_1")],
        [InlineKeyboardButton(text="Задание 2: Спросить как дела (Награда: 10 ⭐)", callback_data="quest_2")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

# --- ХЕНДЛЕРЫ ---
@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start(message: Message):
    dialog_history[message.from_user.id].clear()
    get_user(message.from_user.id)
    await message.answer(character["greeting"], reply_markup=main_menu())

@dp.callback_query(F.data == "back")
async def back_to_main(callback: CallbackQuery):
    await callback.message.edit_text("Главное меню:", reply_markup=main_menu())
    await callback.answer()

@dp.callback_query(F.data == "chat")
async def start_chat(callback: CallbackQuery):
    await callback.message.delete()
    await callback.message.answer("Я слушаю тебя! Напиши что-нибудь.")
    await callback.answer()

# --- МАГАЗИН И ОПЛАТА ЗВЕЗДАМИ ---
@dp.callback_query(F.data == "shop")
async def show_shop(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = get_user(user_id)
    await callback.message.edit_text(
        f"🛍 Магазин\n\nТвой баланс: {user[0]} ⭐\nШляпа: {'✅' if user[1] else '❌'}\nОчки: {'✅' if user[2] else '❌'}",
        reply_markup=shop_menu()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("buy_"))
async def process_buy(callback: CallbackQuery):
    item = callback.data.split("_")[1]
    if item == "hat":
        title, price = "Шляпа для Лариски", 10
    elif item == "glasses":
        title, price = "Крутые очки", 15
    
    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=title,
        description=f"Покупка: {title}",
        payload=f"buy_{item}",
        provider_token="",  # Для Telegram Stars токен провайдера должен быть пустым
        currency="XTR",     # XTR - это код валюты Telegram Stars
        prices=[LabeledPrice(label=title, amount=price)],
        reply_markup=None
    )
    await callback.answer()

@dp.pre_checkout_query()
async def pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)

@dp.message(F.content_type == ContentType.SUCCESSFUL_PAYMENT)
async def successful_payment(message: Message):
    payload = message.successful_payment.invoice_payload
    user_id = message.from_user.id
    
    if payload == "buy_hat":
        update_db(user_id, hat=1)
        await message.answer("🎉 Ты купил Шляпу! Лариска довольна.")
    elif payload == "buy_glasses":
        update_db(user_id, glasses=1)
        await message.answer("🎉 Ты купил Очки! Лариска выглядит стильно.")

# --- ЗАДАНИЯ ---
@dp.callback_query(F.data == "quests")
async def show_quests(callback: CallbackQuery):
    user = get_user(callback.from_user.id)
    await callback.message.edit_text(
        f"📜 Задания\n\nТвой баланс: {user[0]} ⭐",
        reply_markup=quests_menu()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("quest_"))
async def process_quest(callback: CallbackQuery):
    quest = callback.data.split("_")[1]
    user_id = callback.from_user.id
    user = get_user(user_id)
    
    if quest == "1":
        if user[3]: return await callback.answer("Ты уже выполнил это!", show_alert=True)
        update_db(user_id, stars=5, q1=1)
        await callback.answer("Задание выполнено! +5 ⭐", show_alert=True)
    elif quest == "2":
        if user[4]: return await callback.answer("Ты уже выполнил это!", show_alert=True)
        update_db(user_id, stars=10, q2=1)
        await callback.answer("Задание выполнено! +10 ⭐", show_alert=True)
        
    await show_quests(callback)

# --- ОБЩЕНИЕ С ИИ (ЕСЛИ НАЖАЛИ "ОБЩАТЬСЯ") ---
@dp.message(F.text, F.chat.type == "private")
async def handle_message(message: Message):
    user_text = message.text.strip()
    if not user_text or user_text.startswith("/"):
        return

    user_id = message.from_user.id
    dialog_history[user_id].append({"role": "user", "content": user_text})
    history = dialog_history[user_id][-20:]

    sys_prompt = (
        f"Ты — {character['name']}. {character['personality']} "
        f"Отвечай на {character['language']} языке. "
        "Никогда не выходи из роли. Не упоминай, что ты ИИ."
    )
    messages = [{"role": "system", "content": sys_prompt}] + history

    try:
        await bot.send_chat_action(chat_id=message.chat.id, action="typing")
        response = await ai_client.chat.completions.create(
            model=MODEL, messages=messages, temperature=0.85, max_tokens=600,
        )
        ai_reply = response.choices[0].message.content.strip()
        dialog_history[user_id].append({"role": "assistant", "content": ai_reply})
        await message.answer(ai_reply, reply_markup=main_menu())
    except Exception:
        logging.exception("Ошибка LLM")
        await message.answer("Ой, мысли разбежались 😅 Напиши ещё раз.")

async def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    print("🎮 Бот-игра с Лариской запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
