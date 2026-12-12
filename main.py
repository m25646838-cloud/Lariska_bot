import asyncio
import json
import logging
import os
import sys
import sqlite3
import random
from datetime import datetime, timedelta
from collections import defaultdict

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
)
from openai import AsyncOpenAI

# --- КОНФИГУРАЦИЯ ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
PROXYAPI_KEY = os.getenv("PROXYAPI_KEY")
MODEL = os.getenv("AI_MODEL", "openai/gpt-4.1")
ADMIN_ID = 123456789  # ⚠️ ВСТАВЬ СЮДА СВОЙ TELEGRAM ID (узнать можно у @userinfobot)

if not BOT_TOKEN or not PROXYAPI_KEY:
    print("❌ Ошибка: BOT_TOKEN или PROXYAPI_KEY не найдены!")
    sys.exit(1)

ai_client = AsyncOpenAI(base_url="https://api.proxyapi.ru/v1", api_key=PROXYAPI_KEY)

with open("character.json", "r", encoding="utf-8") as f:
    character = json.load(f)

dialog_history = defaultdict(list)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- БАЗА ДАННЫХ ---
def init_db():
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    # Игроки
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            coins INTEGER DEFAULT 5,
            last_bonus DATE DEFAULT '2000-01-01'
        )
    """)
    # Магазин (вещи и их стикеры)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS shop (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            price INTEGER,
            sticker_id TEXT
        )
    """)
    # Хотелки (что Лариска хочет сегодня)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS wishes (
            user_id INTEGER,
            item_id INTEGER,
            date DATE,
            status INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("SELECT coins, last_bonus FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        cur.execute("INSERT INTO users (user_id) VALUES (?)", (user_id,))
        conn.commit()
        row = (5, '2000-01-01')
    conn.close()
    return row

def update_coins(user_id, amount):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("UPDATE users SET coins = coins + ? WHERE user_id = ?", (amount, user_id))
    conn.commit()
    conn.close()

def add_shop_item(name, price, sticker_id):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("INSERT INTO shop (name, price, sticker_id) VALUES (?, ?, ?)", (name, price, sticker_id))
    conn.commit()
    conn.close()

def get_shop_items():
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("SELECT id, name, price FROM shop")
    rows = cur.fetchall()
    conn.close()
    return rows

init_db()

# --- КЛАВИАТУРЫ ---
def main_menu():
    kb = [
        [InlineKeyboardButton(text="🎲 Казино", callback_data="casino"), InlineKeyboardButton(text="🛍 Магазин", callback_data="shop")],
        [InlineKeyboardButton(text="🎁 Ежедневный бонус", callback_data="daily"), InlineKeyboardButton(text="💬 Общаться", callback_data="chat")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def casino_menu():
    kb = [
        [InlineKeyboardButton(text="Ставка 2 🪙", callback_data="bet_2")],
        [InlineKeyboardButton(text="Ставка 5 🪙", callback_data="bet_5")],
        [InlineKeyboardButton(text="Ставка 10 🪙", callback_data="bet_10")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

# --- ХЕНДЛЕРЫ ---
@dp.message(CommandStart())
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

@dp.callback_query(F.data == "daily")
async def daily_bonus(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = get_user(user_id)
    today = datetime.now().date()
    last_bonus = datetime.strptime(user[1], '%Y-%m-%d').date()
    
    if (today - last_bonus).days < 1:
        await callback.answer("Ты уже получал бонус сегодня! Приходи завтра.", show_alert=True)
        return
    
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("UPDATE users SET coins = coins + 5, last_bonus = ? WHERE user_id = ?", (today, user_id))
    conn.commit()
    conn.close()
    
    await callback.answer("🎁 Ты получил 5 монет на халяву!", show_alert=True)
    await callback.message.edit_text(f"Твой баланс: {get_user(user_id)[0]} 🪙", reply_markup=main_menu())

# --- КАЗИНО (КОСТИ) ---
@dp.callback_query(F.data == "casino")
async def show_casino(callback: CallbackQuery):
    user = get_user(callback.from_user.id)
    await callback.message.edit_text(
        f"🎲 Кибер-казино\nТвой баланс: {user[0]} 🪙\n\nВыбери ставку. Если выпадет 3 или больше — ты выиграл x2. Если меньше — проиграл.",
        reply_markup=casino_menu()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("bet_"))
async def process_bet(callback: CallbackQuery):
    bet = int(callback.data.split("_")[1])
    user_id = callback.from_user.id
    user = get_user(user_id)
    
    if user[0] < bet:
        await callback.answer("Не хватает монет! Иди получи бонус.", show_alert=True)
        return
    
    await callback.message.delete()
    
    # Бросаем кубик
    dice = await callback.message.answer_dice(emoji="🎲")
    await asyncio.sleep(4)  # Ждем анимацию кубика
    
    # dice.dice.value - выпавшее число от 1 до 6
    value = dice.dice.value
    
    if value >= 3:
        update_coins(user_id, bet)
        text = f"🎉 Выпало {value}! Ты выиграл {bet} 🪙!\nНу и что ты думаешь!?😆"
    else:
        update_coins(user_id, -bet)
        text = f"💀 Выпало {value}. Ты проиграл {bet} 🪙.\nДебил! Всмысле!?"
    
    await callback.message.answer(text, reply_markup=main_menu())
    await callback.answer()

# --- МАГАЗИН ---
@dp.callback_query(F.data == "shop")
async def show_shop(callback: CallbackQuery):
    items = get_shop_items()
    text = "🛍 Магазин (Хотелки Лариски)\n\n"
    kb = []
    
    for item in items:
        text += f"• {item[1]} — {item[2]} 🪙\n"
        kb.append([InlineKeyboardButton(text=f"Купить {item[1]}", callback_data=f"buy_{item[0]}")])
    
    if not items:
        text += "Пока пусто. Админ еще не добавил товары."
    
    kb.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back")])
    await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    await callback.answer()

@dp.callback_query(F.data.startswith("buy_"))
async def buy_item(callback: CallbackQuery):
    item_id = int(callback.data.split("_")[1])
    user_id = callback.from_user.id
    user = get_user(user_id)
    
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("SELECT name, price, sticker_id FROM shop WHERE id = ?", (item_id,))
    item = cur.fetchone()
    conn.close()
    
    if not item:
        return await callback.answer("Товар не найден", show_alert=True)
    
    name, price, sticker_id = item
    
    if user[0] < price:
        await callback.answer(f"Не хватает {price - user[0]} монет! Придется копить или пополнить.", show_alert=True)
        return
    
    update_coins(user_id, -price)
    await callback.answer(f"🎉 Ты купил: {name}!", show_alert=True)
    
    # ОТПРАВЛЯЕМ СТИКЕР
    if sticker_id != "0":
        await callback.message.answer_sticker(sticker_id)
    
    await callback.message.answer(f"ооо спасибо тебе милый человек🤗\n*надела {name}*")

# --- АДМИН-ПАНЕЛЬ (ДОБАВЛЕНИЕ ТОВАРОВ) ---
@dp.message(Command("additem"))
async def admin_add_item(message: Message):
    if message.from_user.id != ADMIN_ID:
        return await message.answer("У тебя нет прав!")
    
    # Формат: /additem Название Цена ID_стикера
    try:
        parts = message.text.split(" ", 3)
        name = parts[1]
        price = int(parts[2])
        sticker_id = parts[3]
        
        add_shop_item(name, price, sticker_id)
        await message.answer(f"✅ Товар '{name}' добавлен за {price} монет!")
    except Exception as e:
        await message.answer(f"❌ Ошибка формата. Пиши так:\n/additem Шляпа 50 CAACAgIAAxk...")

# --- ОБЩЕНИЕ С ИИ ---
@dp.message(F.text)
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
        
        # Отправляем ответ ИИ и снизу прикрепляем меню с кнопками
        await message.answer(ai_reply, reply_markup=main_menu())
    except Exception:
        logging.exception("Ошибка LLM")
        await message.answer("Ой, мысли разбежались 😅 Напиши ещё раз.", reply_markup=main_menu())

async def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    print("🎮 Бот-игра с Лариской запущен...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
