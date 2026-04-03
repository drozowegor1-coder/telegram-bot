import asyncio
import sqlite3
import random
import string
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# ========== КОНФИГУРАЦИЯ ==========
BOT_TOKEN = "8521437233:AAE1KdYbvFTeEXP-VrTLvrppV456WujkqEY"
ADMIN_IDS = [5073930745]
SUPPORT_LINK = "https://t.me/mnp_deserve"
NEWS_CHANNEL_LINK = "https://t.me/deserve_shop"  # 👈 ССЫЛКА НА ТВОЙ НОВОСТНОЙ КАНАЛ
CARD_NUMBER = "2200 7021 2505 2493"  # 👈 НОМЕР КАРТЫ
STAR_PRICE = 1.4
MAX_STARS_PER_PURCHASE = 5000

storage = MemoryStorage()
dp = Dispatcher(storage=storage)


# ========== БАЗА ДАННЫХ ==========
def init_db():
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0,
            total_spent REAL DEFAULT 0,
            orders_count INTEGER DEFAULT 0,
            reg_date TEXT
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS promocodes (
            code TEXT PRIMARY KEY,
            discount_percent INTEGER,
            cash_amount REAL,
            uses_left INTEGER,
            expires_at TEXT
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pending_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount REAL,
            status TEXT DEFAULT 'pending',
            created_at TEXT
        )
    ''')
    conn.commit()
    conn.close()
    print("✅ База данных готова")


init_db()


def get_user(user_id):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    conn.close()
    return user


def create_user(user_id, username):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO users (user_id, username, reg_date) VALUES (?, ?, ?)',
                   (user_id, username, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()


def update_balance(user_id, amount, spent=0, order=0):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute(
        'UPDATE users SET balance = balance + ?, total_spent = total_spent + ?, orders_count = orders_count + ? WHERE user_id = ?',
        (amount, spent, order, user_id))
    conn.commit()
    conn.close()


def add_pending_payment(user_id, amount):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('INSERT INTO pending_payments (user_id, amount, created_at) VALUES (?, ?, ?)',
                   (user_id, amount, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    payment_id = cursor.lastrowid
    conn.close()
    return payment_id


def get_pending_payment(payment_id):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM pending_payments WHERE id = ? AND status = "pending"', (payment_id,))
    payment = cursor.fetchone()
    conn.close()
    return payment


def complete_payment(payment_id):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE pending_payments SET status = "completed" WHERE id = ?', (payment_id,))
    conn.commit()
    conn.close()


def apply_promo(code):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM promocodes WHERE code = ?', (code.upper(),))
    promo = cursor.fetchone()

    if not promo:
        conn.close()
        return None, None, "not_found"

    if promo[3] <= 0:
        conn.close()
        return None, None, "used"

    if promo[4] and datetime.now() > datetime.strptime(promo[4], "%Y-%m-%d %H:%M:%S"):
        conn.close()
        return None, None, "expired"

    cursor.execute('UPDATE promocodes SET uses_left = uses_left - 1 WHERE code = ?', (code.upper(),))
    conn.commit()
    conn.close()
    return promo[1], promo[2], "success"


# ========== КЛАВИАТУРЫ ==========
def main_keyboard():
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="⭐ Купить звезды")],
            [KeyboardButton(text="🗂 Профиль"), KeyboardButton(text="💰 Пополнить баланс")],
            [KeyboardButton(text="🎁 Промокод"), KeyboardButton(text="📢 Новостной канал")],
            [KeyboardButton(text="🆘 Поддержка")]
        ],
        resize_keyboard=True
    )
    return kb


# ========== СОСТОЯНИЯ ==========
class ReplenishStates(StatesGroup):
    waiting_for_amount = State()


class BuyStarsStates(StatesGroup):
    waiting_for_stars = State()


class PromoStates(StatesGroup):
    waiting_for_promo = State()


# ========== КОМАНДЫ ==========
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or message.from_user.full_name
    if not get_user(user_id):
        create_user(user_id, username)

    await message.answer(
        f"🌟 Добро пожаловать, {message.from_user.full_name}!\n\n"
        f"💫 <b>Как купить Telegram Stars:</b>\n\n"
        f"1️⃣ Нажмите «💰 Пополнить баланс» и создайте заявку\n"
        f"2️⃣ 1-5 минут и баланс пополнен\n"
        f"3️⃣ Нажмите «⭐ Купить звезды»\n\n"
        f"💰 Курс: 1 звезда = {STAR_PRICE}₽",
        reply_markup=main_keyboard(),
        parse_mode="HTML"
    )


# ========== ПОПОЛНЕНИЕ БАЛАНСА ==========
@dp.message(F.text == "💰 Пополнить баланс")
async def replenish_balance(message: types.Message, state: FSMContext):
    await message.answer(
        f"💰 <b>Пополнение баланса</b>\n\n"
        f"Введите сумму пополнения в рублях (от 10 до 100000):\n\n"
        f"💳 <b>Реквизиты для перевода:</b>\n"
        f"<code>{CARD_NUMBER}</code>\n\n"
        f"⚠️ После перевода система проверит платеж и пополнит баланс.",
        parse_mode="HTML"
    )
    await state.set_state(ReplenishStates.waiting_for_amount)


@dp.message(ReplenishStates.waiting_for_amount)
async def process_replenish_amount(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text.replace(",", "."))
        if amount < 10:
            await message.answer("❌ Минимальная сумма: 10₽!")
            return
        if amount > 100000:
            await message.answer("❌ Максимальная сумма: 100,000₽!")
            return

        user_id = message.from_user.id
        payment_id = add_pending_payment(user_id, amount)

        # Уведомление админов
        for admin_id in ADMIN_IDS:
            try:
                await bot.send_message(
                    admin_id,
                    f"🆕 <b>ЗАЯВКА НА ПОПОЛНЕНИЕ #{payment_id}</b>\n\n"
                    f"👤 Пользователь: @{message.from_user.username or message.from_user.full_name}\n"
                    f"🆔 ID: {user_id}\n"
                    f"💰 Сумма: {amount}₽\n\n"
                    f"✅ /confirm_replenish {payment_id}",
                    parse_mode="HTML"
                )
            except:
                pass

        await message.answer(
            f"✅ <b>Заявка #{payment_id} создана!</b>\n\n"
            f"💰 Сумма: {amount}₽\n\n"
            f"📤 <b>Переведите {amount}₽ на карту:</b>\n"
            f"<code>{CARD_NUMBER}</code>\n\n"
            f"После оплаты система подтвердит пополнение.\n"
            f"Баланс появится в профиле.",
            parse_mode="HTML"
        )
        await state.clear()
    except ValueError:
        await message.answer("❌ Введите число!")


# ========== ПОКУПКА ЗВЕЗД (СПИСАНИЕ С БАЛАНСА) ==========
@dp.message(F.text == "⭐ Купить звезды")
async def buy_stars(message: types.Message, state: FSMContext):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer("❌ Ошибка, нажмите /start")
        return

    balance = user[2]
    if balance <= 0:
        await message.answer(
            f"❌ <b>Недостаточно средств!</b>\n\n"
            f"💰 Ваш баланс: {balance}₽\n\n"
            f"Пополните баланс через «💰 Пополнить баланс»",
            parse_mode="HTML"
        )
        return

    await message.answer(
        f"⭐ <b>Покупка Telegram Stars</b> ⭐\n\n"
        f"💰 Ваш баланс: {balance}₽\n"
        f"⭐ Курс: 1 звезда = {STAR_PRICE}₽\n\n"
        f"Введите количество звёзд (от 50 до {MAX_STARS_PER_PURCHASE}):\n\n"
        f"💡 Максимум звезд за раз: {MAX_STARS_PER_PURCHASE}",
        parse_mode="HTML"
    )
    await state.set_state(BuyStarsStates.waiting_for_stars)


@dp.message(BuyStarsStates.waiting_for_stars)
async def process_buy_stars(message: types.Message, state: FSMContext):
    try:
        stars = int(message.text)
        if stars < 50:
            await message.answer("❌ Минимальное количество: 50 звезд!")
            return
        if stars > MAX_STARS_PER_PURCHASE:
            await message.answer(f"❌ Максимум за раз: {MAX_STARS_PER_PURCHASE} звезд!\nРазбейте на несколько покупок.")
            return

        user = get_user(message.from_user.id)
        balance = user[2]
        price = stars * STAR_PRICE

        if price > balance:
            await message.answer(
                f"❌ <b>Недостаточно средств!</b>\n\n"
                f"⭐ {stars} звезд = {price}₽\n"
                f"💰 Ваш баланс: {balance}₽\n\n"
                f"Пополните баланс на {price - balance}₽",
                parse_mode="HTML"
            )
            return

        # Списываем с баланса
        update_balance(message.from_user.id, -price, price, 1)

        await message.answer(
            f"✅ <b>Покупка успешна!</b>\n\n"
            f"⭐ <b>{stars} звезд</b> зачислены!\n"
            f"💰 Списано: {price}₽\n"
            f"📦 Заказов: {user[4] + 1}\n\n"
            f"✨ Спасибо за покупку!",
            parse_mode="HTML"
        )
        await state.clear()
    except ValueError:
        await message.answer("❌ Введите число!")


# ========== ПРОФИЛЬ ==========
@dp.message(F.text == "🗂 Профиль")
async def profile(message: types.Message):
    user = get_user(message.from_user.id)
    if not user:
        await message.answer("❌ Ошибка, нажмите /start")
        return

    text = (
        f"🗂 <b>Профиль</b> 🗂\n\n"
        f"🆔 ID: <code>{user[0]}</code>\n"
        f"👤 Username: @{user[1] if user[1] else 'нет'}\n"
        f"💸 Сумма покупок: {user[3]}₽\n"
        f"📦 Количество заказов: {user[4]}\n"
        f"💰 Баланс: {user[2]}₽\n"
        f"📅 Регистрация: {user[5]}"
    )
    await message.answer(text, parse_mode="HTML")


# ========== ПРОМОКОДЫ ==========
@dp.message(F.text == "🎁 Промокод")
async def promo_code(message: types.Message, state: FSMContext):
    await message.answer(
        "🎁 <b>Введите промокод</b>\n\n"
        "Промокоды могут давать:\n"
        "• Скидку на покупку звезд (%)\n"
        "• Бесплатные рубли на баланс (₽)\n\n"
        "Введите код:",
        parse_mode="HTML"
    )
    await state.set_state(PromoStates.waiting_for_promo)


@dp.message(PromoStates.waiting_for_promo)
async def process_promo_code(message: types.Message, state: FSMContext):
    promo_code = message.text.strip().upper()
    discount, cash, status = apply_promo(promo_code)

    if status == "not_found":
        await message.answer("❌ Неверный промокод!")
    elif status == "used":
        await message.answer("❌ Промокод уже использован!")
    elif status == "expired":
        await message.answer("⏰ Срок действия промокода истек!")
    elif status == "success":
        if cash and cash > 0:
            update_balance(message.from_user.id, cash)
            await message.answer(
                f"✅ <b>Промокод активирован!</b>\n\n"
                f"💰 Вам начислено {cash}₽ на баланс!\n"
                f"Текущий баланс можно проверить в профиле.",
                parse_mode="HTML"
            )
        elif discount:
            await message.answer(
                f"✅ <b>Промокод активирован!</b>\n\n"
                f"🎉 Вы получили скидку {discount}% на следующую покупку звезд!\n\n"
                f"При покупке звезд сумма будет автоматически уменьшена.",
                parse_mode="HTML"
            )
            await state.update_data(discount=discount)

    await state.clear()


# ========== НОВОСТНОЙ КАНАЛ ==========
@dp.message(F.text == "📢 Новостной канал")
async def news_channel(message: types.Message):
    await message.answer(
        f"📢 <b>Наш новостной канал</b>\n\n"
        f"Подпишись, чтобы быть в курсе акций и новостей!\n\n"
        f"🔗 {NEWS_CHANNEL_LINK}",
        parse_mode="HTML"
    )


# ========== ПОДДЕРЖКА ==========
@dp.message(F.text == "🆘 Поддержка")
async def support(message: types.Message):
    await message.answer(
        f"🆘 <b>Поддержка</b>\n\n"
        f"По всем вопросам: {SUPPORT_LINK}\n\n"
        f"⏰ Время ответа: обычно 5-15 минут",
        parse_mode="HTML"
    )


# ========== АДМИН-КОМАНДЫ ==========
@dp.message(Command("confirm_replenish"))
async def confirm_replenish(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("❌ Доступ запрещен!")
        return

    try:
        payment_id = int(message.text.split()[1])
    except:
        await message.answer("❌ /confirm_replenish <ID заявки>")
        return

    payment = get_pending_payment(payment_id)
    if not payment:
        await message.answer("❌ Заявка не найдена!")
        return

    user_id = payment[1]
    amount = payment[2]

    update_balance(user_id, amount)
    complete_payment(payment_id)

    await message.answer(f"✅ Заявка #{payment_id} подтверждена! Пользователю начислено {amount}₽.")

    try:
        await bot.send_message(
            user_id,
            f"✅ <b>Баланс пополнен!</b>\n\n"
            f"💰 Вам начислено {amount}₽\n"
            f"Теперь вы можете купить звезды через «⭐ Купить звезды»",
            parse_mode="HTML"
        )
    except:
        pass


@dp.message(Command("add_promo"))
async def add_promo(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("❌ Доступ запрещен!")
        return

    args = message.text.split()
    if len(args) < 5:
        await message.answer(
            "❌ <b>Использование:</b>\n"
            "/add_promo <значение> <тип> <лимит> <дней>\n\n"
            "<b>Примеры:</b>\n"
            "/add_promo 20 discount 10 30 - скидка 20%, 10 раз, 30 дней\n"
            "/add_promo 100 cash 5 7 - +100₽ на баланс, 5 раз, 7 дней",
            parse_mode="HTML"
        )
        return

    value = int(args[1])
    promo_type = args[2]
    uses_left = int(args[3])
    days = int(args[4])

    code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
    expires_at = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")

    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    if promo_type == "discount":
        cursor.execute('INSERT INTO promocodes VALUES (?, ?, ?, ?, ?)', (code, value, None, uses_left, expires_at))
        await message.answer(
            f"✅ <b>Промокод создан!</b>\n\n"
            f"Код: <code>{code}</code>\n"
            f"Тип: Скидка {value}%\n"
            f"Лимит: {uses_left} раз\n"
            f"Срок: {days} дней",
            parse_mode="HTML"
        )
    elif promo_type == "cash":
        cursor.execute('INSERT INTO promocodes VALUES (?, ?, ?, ?, ?)', (code, None, value, uses_left, expires_at))
        await message.answer(
            f"✅ <b>Промокод создан!</b>\n\n"
            f"Код: <code>{code}</code>\n"
            f"Тип: +{value}₽ на баланс\n"
            f"Лимит: {uses_left} раз\n"
            f"Срок: {days} дней",
            parse_mode="HTML"
        )
    else:
        await message.answer("❌ Тип должен быть 'discount' или 'cash'")
        conn.close()
        return

    conn.commit()
    conn.close()


@dp.message(Command("stats"))
async def stats(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("❌ Доступ запрещен!")
        return

    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM users')
    users_count = cursor.fetchone()[0]
    cursor.execute('SELECT SUM(amount) FROM pending_payments WHERE status = "pending"')
    pending_sum = cursor.fetchone()[0] or 0
    cursor.execute('SELECT SUM(total_spent) FROM users')
    total_volume = cursor.fetchone()[0] or 0
    conn.close()

    await message.answer(
        f"📊 <b>Статистика бота</b>\n\n"
        f"👥 Пользователей: {users_count}\n"
        f"💰 Оборот: {total_volume:.2f}₽\n"
        f"⏳ Ожидает пополнения: {pending_sum:.2f}₽",
        parse_mode="HTML"
    )


# ========== ЗАПУСК ==========
async def main():
    global bot
    bot = Bot(token=BOT_TOKEN)

    print("=" * 50)
    print("   TELEGRAM STARS BOT")
    print("=" * 50)
    print("✅ Бот запущен!")
    print("=" * 50)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())