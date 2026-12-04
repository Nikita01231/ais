# -*- coding: utf-8 -*-
"""
Telegram-бот АИС «Образование» — авторизация и уведомления об оценках.

Возможности:
  • /start          — приветствие и меню с ЦВЕТНЫМИ кнопками (Bot API 9.4+: style)
  • Авторизация     — «Я ученик» / «Я родитель», логин и пароль от сайта
  • 📊 Мои оценки   — последние 12 оценок (через API сайта)
  • ❌ Отвязать     — отключить уведомления
  • Сайт сам шлёт   — новые оценки приходят автоматически (teacher_grade_save.php)

Запуск: python bot.py
"""

import asyncio
import logging
import os

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

# ==========================================================
# НАСТРОЙКИ — впишите свои значения (или задайте переменные окружения)
# ==========================================================
BOT_TOKEN = os.getenv("BOT_TOKEN", os.getenv("TG_BOT_TOKEN", "9093773730:AAEIIsLT8XZ50Pw6EU1a1GpLYput9sLXqyU"))

# Домен сайта. Ниже — punycode-запись домена аис-образование.рф
SITE_API_URL = os.getenv("SITE_API_URL", "https://xn----7sbabaj0b2ag3a0a5c2d.xn--p1ai")

# Общий секрет — ТОТ ЖЕ, что TG_SECRET в tg_lib.php на сайте!
SITE_SECRET = os.getenv("TG_SECRET", "daff6c5b5725503ea19c53d295316e4e")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("school-bot")

dp = Dispatcher(storage=MemoryStorage())


# ==========================================================
# Состояния авторизации
# ==========================================================
class Auth(StatesGroup):
    login = State()
    password = State()


# ==========================================================
# HTTP-запросы к API сайта
# ==========================================================
async def api(path: str, payload: dict) -> dict:
    payload = {"secret": SITE_SECRET, **payload}
    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as s:
            async with s.post(
                f"{SITE_API_URL.rstrip('/')}/{path}", json=payload
            ) as r:
                return await r.json(content_type=None)
    except Exception as e:
        log.warning("API %s failed: %s", path, e)
        return {"status": "error", "message": "Сайт временно недоступен"}


# ==========================================================
# Цветные кнопки (Bot API 9.4+): style = primary / success / danger
# Если версия aiogram не поддерживает style — кнопка создаётся обычной.
# ==========================================================
def colored_btn(text: str, callback_data: str, style=None) -> InlineKeyboardButton:
    if style is not None:
        try:
            return InlineKeyboardButton(text=text, callback_data=callback_data, style=style)
        except Exception:
            pass
    return InlineKeyboardButton(text=text, callback_data=callback_data)


def menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                colored_btn("🎓 Я ученик", "auth_student", style="primary"),
                colored_btn("👨‍👩‍👧 Я родитель", "auth_parent", style="primary"),
            ],
            [colored_btn("📊 Мои оценки", "btn_grades")],
            [colored_btn("🔕 Отвязать аккаунт", "btn_unlink", style="danger")],
            [colored_btn("ℹ️ Помощь", "btn_help")],
        ]
    )


def unlink_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [colored_btn("✅ Да, отвязать", "btn_unlink_yes", style="danger")],
            [colored_btn("↩️ Отмена", "btn_cancel")],
        ]
    )


HELP_TEXT = (
    "<b>ℹ️ Как работает бот</b>\n\n"
    "1. Нажмите «🎓 Я ученик» или «👨‍👩‍👧 Я родитель».\n"
    "2. Введите логин и пароль от вашего аккаунта на сайте.\n"
    "3. Готово! Теперь о каждой новой оценке придёт уведомление.\n\n"
    "🔐 Пароль сразу удаляется из чата, уведомления можно отключить "
    "кнопкой «🔕 Отвязать аккаунт».\n\n"
    "Команды: /start — меню, /help — справка"
)


# ==========================================================
# Вспомогательное
# ==========================================================
async def get_link(chat_id: int) -> dict:
    return await api("api_tg_link.php", {"action": "get", "chat_id": chat_id})


async def send_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    link = await get_link(message.from_user.id)
    text = "👋 <b>Добро пожаловать!</b>\n\nВыберите действие:"
    if link.get("status") == "ok" and link.get("linked"):
        role_txt = "ученик" if link.get("role") == "student" else "родитель"
        text = (
            f"👋 С возвращением, <b>{link.get('name', '')}</b>!\n"
            f"Аккаунт привязан ({role_txt}). Оценки будут приходить автоматически."
        )
    await message.answer(text, reply_markup=menu_kb())


# ==========================================================
# Команды
# ==========================================================
@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await send_menu(message, state)


@dp.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT)


# ==========================================================
# Выбор роли
# ==========================================================
async def choose_role(callback: CallbackQuery, state: FSMContext, role: str) -> None:
    await state.set_state(Auth.login)
    await state.update_data(role=role)
    who = "ученика" if role == "student" else "родителя"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[colored_btn("↩️ Отмена", "btn_cancel", style="danger")]]
    )
    await callback.message.answer(
        f"🔑 Авторизация <b>{who}</b>.\n\nВведите <b>логин</b> (или e-mail) от аккаунта на сайте:",
        reply_markup=kb,
    )
    await callback.answer()


@dp.callback_query(F.data == "auth_student")
async def cb_auth_student(callback: CallbackQuery, state: FSMContext) -> None:
    await choose_role(callback, state, "student")


@dp.callback_query(F.data == "auth_parent")
async def cb_auth_parent(callback: CallbackQuery, state: FSMContext) -> None:
    await choose_role(callback, state, "parent")


# ==========================================================
# Ввод логина и пароля
# ==========================================================
@dp.message(Auth.login)
async def on_login(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.update_data(login=message.text.strip())
    await state.set_state(Auth.password)
    await message.answer(
        "🔒 Теперь введите <b>пароль</b>.\n\n"
        "⚠️ Сообщение с паролем будет удалено из чата сразу после проверки."
    )


@dp.message(Auth.password)
async def on_password(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    data = await state.get_data()

    # Сразу удаляем сообщение с паролем из чата
    try:
        await message.delete()
    except Exception:
        pass

    res = await api(
        "api_tg_auth.php",
        {"role": data.get("role", "student"), "login": data.get("login", ""), "password": message.text},
    )

    if res.get("status") != "ok":
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [colored_btn("🔁 Попробовать снова", "btn_retry_auth", style="primary")],
                [colored_btn("↩️ В меню", "btn_cancel", style="danger")],
            ]
        )
        await message.answer(
            f"❌ {res.get('message', 'Ошибка авторизации')}", reply_markup=kb
        )
        await state.clear()
        return

    # Привязываем Telegram к аккаунту на сайте
    link = await api(
        "api_tg_link.php",
        {
            "action": "link",
            "chat_id": message.from_user.id,
            "role": res.get("role", "student"),
            "user_id": res.get("user_id", 0),
            "name": res.get("name", ""),
        },
    )

    if link.get("status") == "ok":
        who = "ученик" if res.get("role") == "student" else "родитель"
        name = res.get("name", "")
        cls = res.get("class", "")
        text = (
            f"✅ <b>Готово!</b>\n\n"
            f"👤 {name}" + (f" ({cls})" if cls else "") + "\n"
            f"Роль: {who}\n\n"
            f"🔔 Теперь о каждой новой оценке вы будете получать уведомление сюда."
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[[colored_btn("📊 Мои оценки", "btn_grades", style="success")]]
        )
        await message.answer(text, reply_markup=kb)
    else:
        await message.answer(f"⚠️ {link.get('message', 'Не удалось привязать аккаунт')}")
    await state.clear()


# ==========================================================
# Кнопка «Мои оценки»
# ==========================================================
async def show_grades(chat_id: int, target: Message) -> None:
    link = await get_link(chat_id)
    if not (link.get("status") == "ok" and link.get("linked")):
        await target.answer(
            "🔐 Сначала привяжите аккаунт: нажмите «🎓 Я ученик» или «👨‍👩‍👧 Я родитель»."
        )
        return

    res = await api("api_tg_grades.php", {"chat_id": chat_id})
    if res.get("status") != "ok":
        await target.answer(f"❌ {res.get('message', 'Ошибка получения оценок')}")
        return

    items = res.get("items", [])
    if not items:
        await target.answer("📭 Оценок пока нет.")
        return

    lines = ["📊 <b>Последние оценки</b>\n"]
    for it in items:
        g = it.get("grade", "")
        emoji = "🚶" if g == "" else ("✅" if str(g).isdigit() and int(g) >= 4 else ("⚠️" if str(g) == "3" else "❗"))
        if str(g).isdigit() and int(g) == 0:
            g, emoji = "Н/А", "📝"
        name = it.get("student", "")
        if link.get("role") == "parent":
            lines.append(f"<b>{name}</b>")
        lines.append(
            f"{emoji} {it.get('subject', '')} — <b>{g}</b> ({it.get('date', '')})"
        )
        if it.get("note"):
            lines.append(f"   💬 {it['note']}")
        if it.get("attendance"):
            lines.append(f"   🚶 {it['attendance']}")
    await target.answer("\n".join(lines))


@dp.callback_query(F.data == "btn_grades")
async def cb_grades(callback: CallbackQuery) -> None:
    await show_grades(callback.from_user.id, callback.message)
    await callback.answer()


# ==========================================================
# Отвязка аккаунта
# ==========================================================
@dp.callback_query(F.data == "btn_unlink")
async def cb_unlink(callback: CallbackQuery) -> None:
    await callback.message.answer(
        "❓ Точно отвязать аккаунт? Уведомления о новых оценках перестанут приходить.",
        reply_markup=unlink_kb(),
    )
    await callback.answer()


@dp.callback_query(F.data == "btn_unlink_yes")
async def cb_unlink_yes(callback: CallbackQuery) -> None:
    res = await api("api_tg_link.php", {"action": "unlink", "chat_id": callback.from_user.id})
    text = "🔕 Уведомления отключены. В любой момент можно привязать аккаунт заново." \
        if res.get("status") == "ok" else f"⚠️ {res.get('message', 'Ошибка')}"
    await callback.message.answer(text)
    await callback.answer()


# ==========================================================
# Отмена / помощь / повтор
# ==========================================================
@dp.callback_query(F.data == "btn_cancel")
async def cb_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    try:
        await callback.message.answer("👋 Главное меню:", reply_markup=menu_kb())
    except Exception:
        pass
    await callback.answer()


@dp.callback_query(F.data == "btn_retry_auth")
async def cb_retry(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    role = data.get("role", "student")
    await state.set_state(Auth.login)
    who = "ученика" if role == "student" else "родителя"
    await callback.message.answer(f"🔑 Авторизация <b>{who}</b>. Введите <b>логин</b>:")
    await callback.answer()


@dp.callback_query(F.data == "btn_help")
async def cb_help(callback: CallbackQuery) -> None:
    await callback.message.answer(HELP_TEXT)
    await callback.answer()


# ==========================================================
# Запуск (long polling — для bothost.ru не нужен вебхук и домен)
# ==========================================================
async def main() -> None:
    if "ВСТАВЬ" in BOT_TOKEN or "ВСТАВЬ" in SITE_SECRET:
        print("!!! ВПИШИТЕ BOT_TOKEN, SITE_API_URL и SITE_SECRET в начало bot.py")
    bot = Bot(token=BOT_TOKEN)
    log.info("Бот запущен (long polling)...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Бот остановлен")
