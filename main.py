import asyncio
import sqlite3
from datetime import datetime
from aiogram import Bot, Dispatcher, Router, types, F
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import CommandStart

# 🔒 FAQAT ADMIN KIRISHI UCHUN SHAXSIY ID RAQAMINGIZ
ADMIN_ID = 5195264704


# ---- 1. ASOSIY KLAVIATURA TUGMALARI ----
def get_main_keyboard():
    kb = [
        [types.KeyboardButton(text="Qarzdorlar ro'yxati")],
        [types.KeyboardButton(text="Qarz qo'shish"), types.KeyboardButton(text="Qarz ayirish")],
        [types.KeyboardButton(text="Qarz tarixi")]
    ]
    return types.ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


# ---- 2. MA'LUMOTLAR BAZASI (SQLITE) QISMI ----
def init_db():
    conn = sqlite3.connect("sharshara_shop.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS debtors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            total_debt REAL DEFAULT 0
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS debt_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            amount REAL,
            action_type TEXT,
            date_time TEXT
        )
    """)
    conn.commit()
    conn.close()


def add_debt(name, amount):
    conn = sqlite3.connect("sharshara_shop.db")
    cursor = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("SELECT total_debt FROM debtors WHERE name = ?", (name.lower(),))
    row = cursor.fetchone()

    if row:
        new_debt = row[0] + amount
        cursor.execute("UPDATE debtors SET total_debt = ? WHERE name = ?", (new_debt, name.lower()))
    else:
        cursor.execute("INSERT INTO debtors (name, total_debt) VALUES (?, ?)", (name.lower(), amount))

    cursor.execute("INSERT INTO debt_history (name, amount, action_type, date_time) VALUES (?, ?, 'Qarz oldi', ?)",
                   (name.lower(), amount, now))
    conn.commit()
    conn.close()


def reduce_debt(name, amount):
    conn = sqlite3.connect("sharshara_shop.db")
    cursor = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cursor.execute("SELECT total_debt FROM debtors WHERE name = ?", (name.lower(),))
    row = cursor.fetchone()

    if row:
        new_debt = max(0.0, row[0] - amount)
        if new_debt == 0:
            cursor.execute("DELETE FROM debtors WHERE name = ?", (name.lower(),))
        else:
            cursor.execute("UPDATE debtors SET total_debt = ? WHERE name = ?", (new_debt, name.lower()))

        cursor.execute("INSERT INTO debt_history (name, amount, action_type, date_time) VALUES (?, ?, 'Qarz uzdi', ?)",
                       (name.lower(), amount, now))
        conn.commit()
        conn.close()
        return True
    conn.close()
    return False


def get_debtors():
    conn = sqlite3.connect("sharshara_shop.db")
    cursor = conn.cursor()
    cursor.execute("SELECT name, total_debt FROM debtors WHERE total_debt > 0")
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_history(name):
    conn = sqlite3.connect("sharshara_shop.db")
    cursor = conn.cursor()
    cursor.execute("SELECT amount, action_type, date_time FROM debt_history WHERE name = ? ORDER BY id DESC LIMIT 5",
                   (name.lower(),))
    rows = cursor.fetchall()
    conn.close()
    return rows


# ---- 3. SUMMANI TO'G'RI FORMATLASH (MASALAN: 50.000) ----
def format_money(amount):
    # Summani nuqta bilan chiroyli ajratadi
    return f"{int(amount):,}".replace(",", ".")


# ---- 4. TELEGRAM BOT (AIOGRAM FSM) QISMI ----
class ShopStates(StatesGroup):
    waiting_for_add = State()
    waiting_for_reduce = State()
    waiting_for_history = State()


router = Router()


# 🛡️ XAVFSIZLIK FILTRI (BEGONA ODAMLARNI BLOKLASH)
@router.message(lambda message: message.from_user.id != ADMIN_ID)
async def check_admin(message: types.Message):
    await message.answer("❌ Kechirasiz, bu bot faqat 'Sharshara' do'koni admini uchun ishlaydi! Sizga ruxsat yo'q.")


@router.message(CommandStart())
async def start_cmd(message: types.Message, state: FSMContext):
    await state.clear()
    init_db()
    await message.answer("🏪 'Sharshara' do'koni qarz daftari botiga xush kelibsiz, Admin!",
                         reply_markup=get_main_keyboard())


@router.message(F.text == "Qarzdorlar ro'yxati")
async def list_debtors(message: types.Message, state: FSMContext):
    await state.clear()
    debtors = get_debtors()
    if not debtors:
        await message.answer("Do'konda hozircha qarzdorlar yo'q. 👍", reply_markup=get_main_keyboard())
        return
    text = "📋 **'Sharshara' do'koni qarzdorlari:**\n\n"
    for name, total in debtors:
        text += f"👤 {name.capitalize()} — {format_money(total)} so'm\n"
    await message.answer(text, parse_mode="Markdown", reply_markup=get_main_keyboard())


@router.message(F.text == "Qarz qo'shish")
async def add_debt_info(message: types.Message, state: FSMContext):
    await state.set_state(ShopStates.waiting_for_add)
    await message.answer("Ism va summani yozib yuboring.\n\nMasalan: `Shoazim 50000`", parse_mode="Markdown")


@router.message(F.text == "Qarz ayirish")
async def reduce_debt_info(message: types.Message, state: FSMContext):
    await state.set_state(ShopStates.waiting_for_reduce)
    await message.answer("Qarzini kamaytirmoqchi bo'lgan xaridor ismi va summasini yozing.\n\nMasalan: `Shoazim 20000`",
                         parse_mode="Markdown")


@router.message(F.text == "Qarz tarixi")
async def history_info(message: types.Message, state: FSMContext):
    await state.set_state(ShopStates.waiting_for_history)
    await message.answer("Qarz vaqtini ko'rish uchun faqat xaridor ismini yozing:\n\nMasalan: `Shoazim`",
                         parse_mode="Markdown")


# ➕ QARZ QO'SHISH JARAYONI
@router.message(ShopStates.waiting_for_add)
async def process_add_debt(message: types.Message, state: FSMContext):
    try:
        parts = message.text.strip().split()
        name = parts[0]
        amount = float(parts[1])
        add_debt(name, amount)
        await message.answer(f"✅ {name.capitalize()} hisobiga {format_money(amount)} so'm qarz qo'shildi.",
                             reply_markup=get_main_keyboard())
        await state.clear()
    except Exception:
        await message.answer("❌ Xato format. Faqat ism va summa yozing. Misol: `Shoazim 50000`")


# ➖ QARZ AYIRISH JARAYONI
@router.message(ShopStates.waiting_for_reduce)
async def process_reduce_debt(message: types.Message, state: FSMContext):
    try:
        parts = message.text.strip().split()
        name = parts[0]
        amount = float(parts[1])
        if reduce_debt(name, amount):
            await message.answer(f"📉 {name.capitalize()} hisobidan {format_money(amount)} so'm qarz ayirildi.",
                                 reply_markup=get_main_keyboard())
        else:
            await message.answer("❌ Bunday xaridor topilmadi.", reply_markup=get_main_keyboard())
        await state.clear()
    except Exception:
        await message.answer("❌ Xato format. Misol: `Shoazim 20000`")


# ⏳ SANA VA VAQT TARIXINI KO'RISH
@router.message(ShopStates.waiting_for_history)
async def process_history(message: types.Message, state: FSMContext):
    name = message.text.strip()
    history = get_history(name)
    if not history:
        await message.answer(f"ℹ️ {name.capitalize()} uchun hech qanday operatsiya topilmadi.",
                             reply_markup=get_main_keyboard())
        await state.clear()
        return
    text = f"⏳ **{name.capitalize()}ning qarz operatsiyalari vaqti:**\n\n"
    for amount, action, date_time in history:
        text += f"🔹 {date_time} — {action}: {format_money(amount)} so'm\n"
    await message.answer(text, parse_mode="Markdown", reply_markup=get_main_keyboard())
    await state.clear()


async def main():
    bot = Bot(token='8813208625:AAFVmuqHHcCoSDIrTV2OHPQZYrK7zT4YXto')  # <-- O'z tokeningizni yozing
    dp = Dispatcher()
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == '__main__':
    asyncio.run(main())
