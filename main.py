import asyncio
import json
import logging
import os
import sys
import sqlite3
import random
import re
from datetime import datetime
from collections import defaultdict

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    LabeledPrice, PreCheckoutQuery
)
from openai import AsyncOpenAI

# --- КОНФИГУРАЦИЯ ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
PROXYAPI_KEY = os.getenv("PROXYAPI_KEY")
MODEL = os.getenv("AI_MODEL", "openai/gpt-4.1")
ADMIN_ID = 123456789  # ⚠️ ВСТАВЬ СВОЙ TELEGRAM ID

COMMON_PACKS = ["cmesharice", "Pozhelanie_1", "Graffiti_01", "Yappi_1", "Cmesharice_1", "Glamur_01", "Graffiti0_2", "Glamur_02", "Cmesharice_2", "malenkijChik1", "MalenkijCHik", "MorskayaSvinka51", "ananas_01",  ]
LARISKA_PACKS = ["Lariska_1", "Priznanie_1", "Larka_2", "Larka_3", "Larka_4", "Larka_5", "Larka_6", ]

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
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            coins INTEGER DEFAULT 7,
            stars INTEGER DEFAULT 0,
            msg_today INTEGER DEFAULT 0,
            bets_today INTEGER DEFAULT 0,
            last_date DATE DEFAULT '2000-01-01',
            gender TEXT DEFAULT '',
            name TEXT DEFAULT ''
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS stickers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pack TEXT,
            file_id TEXT
        )
    """)
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("SELECT coins, stars, msg_today, bets_today, last_date, gender, name FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if not row:
        cur.execute("INSERT INTO users (user_id) VALUES (?)", (user_id,))
        conn.commit()
        row = (7, 0, 0, 0, '2000-01-01', '', '')
    conn.close()
    return row

def reset_daily_if_needed(user_id):
    user = get_user(user_id)
    today = datetime.now().date()
    last = datetime.strptime(user[4], '%Y-%m-%d').date()
    if (today - last).days >= 1:
        conn = sqlite3.connect("lariska_game.db")
        cur = conn.cursor()
        cur.execute("UPDATE users SET msg_today = 0, bets_today = 0, last_date = ? WHERE user_id = ?", (today, user_id))
        conn.commit()
        conn.close()

def update_user(user_id, coins=0, stars=0, msg=0, bets=0):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("""
        UPDATE users SET 
            coins = coins + ?, stars = stars + ?, 
            msg_today = msg_today + ?, bets_today = bets_today + ?
        WHERE user_id = ?
    """, (coins, stars, msg, bets, user_id))
    conn.commit()
    conn.close()

def update_profile(user_id, gender=None, name=None):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    if gender is not None:
        cur.execute("UPDATE users SET gender = ? WHERE user_id = ?", (gender, user_id))
    if name is not None:
        cur.execute("UPDATE users SET name = ? WHERE user_id = ?", (name, user_id))
    conn.commit()
    conn.close()

def save_stickers(pack, file_ids):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("DELETE FROM stickers WHERE pack = ?", (pack,))
    for fid in file_ids:
        cur.execute("INSERT INTO stickers (pack, file_id) VALUES (?, ?)", (pack, fid))
    conn.commit()
    conn.close()

def get_random_sticker(pack):
    conn = sqlite3.connect("lariska_game.db")
    cur = conn.cursor()
    cur.execute("SELECT file_id FROM stickers WHERE pack = ?", (pack,))
    rows = cur.fetchall()
    conn.close()
    if not rows:
        return None
    return random.choice(rows)[0]

init_db()

# --- ЗАГРУЗКА СТИКЕРОВ ---
async def load_sticker_pack(pack_name):
    try:
        sticker_set = await bot.get_sticker_set(name=pack_name)
        file_ids = [s.file_id for s in sticker_set.stickers]
        save_stickers(pack_name, file_ids)
        print(f"✅ Загружено {len(file_ids)} стикеров из пака {pack_name}")
    except Exception as e:
        print(f"⚠️ Не удалось загрузить пак {pack_name}: {e}")

# --- КЛАВИАТУРЫ ---
def main_menu():
    kb = [
        [InlineKeyboardButton(text="💬 Общаться", callback_data="chat"),
         InlineKeyboardButton(text="🎲 Казино", callback_data="casino")],
        [InlineKeyboardButton(text="🛍 Магазин", callback_data="shop"),
         InlineKeyboardButton(text="💡 Совет дня", callback_data="advice")],
        [InlineKeyboardButton(text="💎 Купить звёзды", callback_data="buystars")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def casino_menu():
    kb = [
        [InlineKeyboardButton(text="Ставка 2 💰", callback_data="bet_2")],
        [InlineKeyboardButton(text="Ставка 5 💰", callback_data="bet_5")],
        [InlineKeyboardButton(text="Ставка 10 💰", callback_data="bet_10")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def stars_menu():
    kb = [
        [InlineKeyboardButton(text="30 ⭐ — 60 Stars (≈99 ₽)", callback_data="pay_30_60")],
        [InlineKeyboardButton(text="80 ⭐ — 150 Stars (≈249 ₽)", callback_data="pay_80_150")],
        [InlineKeyboardButton(text="180 ⭐ — 300 Stars (≈500 ₽)", callback_data="pay_180_300")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

# --- ХЕНДЛЕРЫ ---
@dp.message(CommandStart())
async def cmd_start(message: Message):
    dialog_history[message.from_user.id].clear()
    get_user(message.from_user.id)
    reset_daily_if_needed(message.from_user.id)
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

# --- КАЗИНО ---
@dp.callback_query(F.data == "casino")
async def show_casino(callback: CallbackQuery):
    user_id = callback.from_user.id
    reset_daily_if_needed(user_id)
    user = get_user(user_id)
    await callback.message.edit_text(
        f"🎲 Кибер-казино\n"
        f"Монеты: {user[0]} 💰 | Звёзды: {user[1]} ⭐\n"
        f"Бесплатных ставок сегодня: {max(0, 2 - user[3])}\n\n"
        f"Выбери ставку:",
        reply_markup=casino_menu()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("bet_"))
async def process_bet(callback: CallbackQuery):
    bet = int(callback.data.split("_")[1])
    user_id = callback.from_user.id
    reset_daily_if_needed(user_id)
    user = get_user(user_id)

    if user[0] < bet:
        await callback.answer("Не хватает монет!", show_alert=True)
        return

    if user[3] >= 2:
        if user[1] < 1:
            await callback.answer("Бесплатные ставки на сегодня кончились. Нужна 1 ⭐.", show_alert=True)
            return
        update_user(user_id, stars=-1)

    update_user(user_id, bets=1)
    await callback.message.delete()

    dice = await callback.message.answer_dice(emoji="🎲")
    await asyncio.sleep(4)
    value = dice.dice.value

    if value == 6:
        update_user(user_id, coins=bet * 2, stars=3)
        phrases = [
            f"🎉🎉 ДЖЕКПОТ! Выпало 6!\nТы получаешь: стикер Лариски + 3 ⭐ + {bet*2} 💰!",
            f"ОГО! ШЕСТЁРКА! 🎉 Лариска в шоке! Стикер + 3 ⭐ + {bet*2} 💰!",
            f"ДЖЕКПОТ! 🎰 Ты сорвал куш: стикер Лариски, 3 ⭐ и {bet*2} 💰!"
        ]
        text = random.choice(phrases)
        sticker = get_random_sticker(random.choice(LARISKA_PACKS))
    elif value >= 3:
        update_user(user_id, coins=bet)
        phrases = [
            f"🎉 Выпало {value}! Ты выиграл {bet} 💰!\nНу и? Настроение улучшилось!?🫵",
            f"Выпало {value}! +{bet} 💰! Неплохо, неплохо 😎",
            f"О, {value}! Повезло! Забирай {bet} 💰! 😉"
        ]
        text = random.choice(phrases)
        sticker = get_random_sticker(random.choice(COMMON_PACKS))
    else:
        update_user(user_id, coins=-bet)
        phrases = [
            f"💀 Выпало {value}. Ты проиграл {bet} 💰.\nДебил! Всмысле,проиграл!?",
            f"Выпало {value}... Минус {bet} 💰. Не повезло, ну и ладно 😏",
            f"Эх, {value}. Ты потерял {bet} 💰. В следующий раз повезёт!"
        ]
        text = random.choice(phrases)
        sticker = None

    if sticker:
        await callback.message.answer_sticker(sticker)
    await callback.message.answer(text, reply_markup=main_menu())
    await callback.answer()

# --- МАГАЗИН ---
@dp.callback_query(F.data == "shop")
async def show_shop(callback: CallbackQuery):
    user = get_user(callback.from_user.id)
    kb = [
        [InlineKeyboardButton(text="Купить стикер (15 💰)", callback_data="buy_sticker")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]
    ]
    await callback.message.edit_text(
        f"🛍 Магазин стикеров\nТвой баланс: {user[0]} 💰\n\nОбычный стикер — 15 💰",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb)
    )
    await callback.answer()

@dp.callback_query(F.data == "buy_sticker")
async def buy_sticker(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = get_user(user_id)

    if user[0] < 15:
        await callback.answer("Не хватает 15 💰! Играй в казино.", show_alert=True)
        return

    sticker = get_random_sticker(random.choice(COMMON_PACKS))
    if not sticker:
        await callback.answer("Стикеры ещё не загружены.", show_alert=True)
        return

    update_user(user_id, coins=-15)
    await callback.answer("🎉 Стикер куплен! -15 💰", show_alert=True)
    await callback.message.answer_sticker(sticker)
    await callback.message.answer("Держи свой стикер! 😎", reply_markup=main_menu())

# --- СОВЕТ ДНЯ ---
@dp.callback_query(F.data == "advice")
async def advice(callback: CallbackQuery):
    user_id = callback.from_user.id
    user = get_user(user_id)

    if user[1] < 3:
        await callback.answer("Не хватает 3 ⭐! Выбей джекпот или купи звёзды.", show_alert=True)
        return

    update_user(user_id, stars=-3)
    await callback.answer("💡 Совет дня получен! -3 ⭐", show_alert=True)

    sys_prompt = (
        f"Ты — {character['name']}. {character['personality']} "
        "Дай короткий дерзкий совет дня в своём стиле. 1–2 предложения."
    )
    try:
        response = await ai_client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": sys_prompt}],
            temperature=0.9, max_tokens=200,
        )
        advice_text = response.choices[0].message.content.strip()
    except Exception:
        advice_text = "Ой, мысли разбежались 😅 Попробуй позже."

    await callback.message.answer(advice_text, reply_markup=main_menu())

# --- ПОКУПКА ЗВЁЗД ---
@dp.callback_query(F.data == "buystars")
async def show_stars(callback: CallbackQuery):
    await callback.message.answer(
        "💎 Купить звёзды\n\nВыбери пакет:",
        reply_markup=stars_menu()
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("pay_"))
async def process_pay(callback: CallbackQuery):
    parts = callback.data.split("_")
    amount = int(parts[1])
    price = int(parts[2])

    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"Пакет {amount} ⭐",
        description=f"Игровые звёзды: {amount}",
        payload=f"stars_{amount}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=f"{amount} ⭐", amount=price)],
    )
    await callback.message.answer("Главное меню:", reply_markup=main_menu())
    await callback.answer()

@dp.pre_checkout_query()
async def pre_checkout(pre_checkout_query: PreCheckoutQuery):
    await bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)

@dp.message(F.successful_payment)
async def successful_payment(message: Message):
    payload = message.successful_payment.invoice_payload
    amount = int(payload.split("_")[1])
    update_user(message.from_user.id, stars=amount)
    await message.answer(f"✅ Оплата прошла! Начислено {amount} ⭐", reply_markup=main_menu())

# --- АДМИН ---
@dp.message(Command("reloadstickers"))
async def admin_reload_stickers(message: Message):
    if message.from_user.id != ADMIN_ID:
        return await message.answer("У тебя нет прав!")
    await message.answer("⏳ Загружаю стикеры...")
    for pack in COMMON_PACKS:
        await load_sticker_pack(pack)
    for pack in LARISKA_PACKS:
        await load_sticker_pack(pack)
    await message.answer("✅ Стикеры обновлены!")

# --- ЧАТ С ИИ ---
@dp.message(F.text)
async def handle_message(message: Message):
    user_text = message.text.strip()
    if not user_text or user_text.startswith("/"):
        return

    user_id = message.from_user.id
    reset_daily_if_needed(user_id)
    user = get_user(user_id)

    # Автоматически пытаемся понять пол и имя из сообщения
    if re.search(r'\bя\s+(девушка|девочка|женщина)\b', user_text, re.IGNORECASE):
        update_profile(user_id, gender="девушка")
    elif re.search(r'\bя\s+(парень|мужчина|мальчик)\b', user_text, re.IGNORECASE):
        update_profile(user_id, gender="парень")
    
    match_name = re.search(r'меня\s+зовут\s+([А-Яа-яA-Za-z0-9_]+)', user_text, re.IGNORECASE)
    if match_name:
        update_profile(user_id, name=match_name.group(1))

    user = get_user(user_id)  # обновляем после возможного сохранения

    if user[2] >= 15:
        if user[1] < 1:
            await message.answer("Лимит 15 сообщений на сегодня исчерпан. Купи звёзды или приходи завтра.", reply_markup=main_menu())
            return
        update_user(user_id, stars=-1)

    update_user(user_id, msg=1)

    dialog_history[user_id].append({"role": "user", "content": user_text})
    history = dialog_history[user_id][-20:]

    profile_info = ""
    if user[5]:  # gender
        profile_info += f"Пользователь — {user[5]}. "
    if user[6]:  # name
        profile_info += f"Его/её зовут {user[6]}. "

    sys_prompt = (
        f"Ты — {character['name']}. {character['personality']} "
        f"Отвечай на {character['language']} языке. "
        f"{profile_info}"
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
        await message.answer(ai_reply)  # без кнопок
    except Exception:
        logging.exception("Ошибка LLM")
        await message.answer("Ой, мысли разбежались 😅 Напиши ещё раз.")

async def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    print("🎮 Бот-игра с Лариской запущен...")
    for pack in COMMON_PACKS:
        await load_sticker_pack(pack)
    for pack in LARISKA_PACKS:
        await load_sticker_pack(pack)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
