import logging
import asyncio
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
from config import TELEGRAM_TOKEN, ALLOWED_USERS, SYNC_SCHEDULE_HOUR, SYNC_SCHEDULE_MINUTE
from sbis_client import SbisClient
from iiko_client import IikoClient

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

def is_allowed(user_id):
    if not ALLOWED_USERS:
        return True
    return user_id in ALLOWED_USERS

def check_access(func):
    async def wrapper(update, context):
        if not is_allowed(update.effective_user.id):
            await update.effective_message.reply_text("⛔ Нет доступа.")
            return
        return await func(update, context)
    return wrapper

def run_sync_sync(days_back):
    sbis = SbisClient()
    iiko = IikoClient()
    try:
        if not sbis.authenticate():
            return 0, 0, ["❌ Не удалось подключиться к СБИС"]
        if not iiko.authenticate():
            return 0, 0, ["❌ Не удалось подключиться к iiko"]
        invoices = sbis.get_invoices(days_back=days_back)
        if not invoices:
            return 0, 0, [f"ℹ️ Накладных за последние {days_back} дн. не найдено"]
        success_count = 0
        error_count = 0
        messages = [f"📦 Найдено накладных: {len(invoices)}\n"]
        for inv in invoices:
            ok, msg = iiko.create_invoice(inv)
            messages.append(msg)
            if ok:
                success_count += 1
            else:
                error_count += 1
        return success_count, error_count, messages
    finally:
        sbis.logout()
        iiko.logout()

@check_access
async def cmd_start(update, context):
    text = "👋 *СБИС → iiko бот*\n\nКоманды:\n/sync — синхронизировать\n/status — статус подключений"
    await update.message.reply_text(text, parse_mode="Markdown")

@check_access
async def cmd_sync(update, context):
    keyboard = [[InlineKeyboardButton("📅 Сегодня", callback_data="sync_1"), InlineKeyboardButton("📅 3 дня", callback_data="sync_3"), InlineKeyboardButton("📅 7 дней", callback_data="sync_7")]]
    await update.message.reply_text("Выбери период:", reply_markup=InlineKeyboardMarkup(keyboard))

@check_access
async def cmd_status(update, context):
    msg = await update.message.reply_text("🔍 Проверяю подключения...")
    sbis = SbisClient()
    iiko = IikoClient()
    sbis_ok = sbis.authenticate()
    iiko_ok = iiko.authenticate()
    sbis.logout()
    iiko.logout()
    await msg.edit_text(f"*Статус:*\nСБИС: {'✅' if sbis_ok else '❌'}\niiko: {'✅' if iiko_ok else '❌'}\n\n🕐 Авто-синк: {SYNC_SCHEDULE_HOUR:02d}:{SYNC_SCHEDULE_MINUTE:02d}", parse_mode="Markdown")

async def do_sync(update, context, days_back):
    if update.callback_query:
        await update.callback_query.answer()
        send = update.callback_query.message.reply_text
    else:
        send = update.message.reply_text
    status_msg = await send(f"⏳ Синхронизирую за {days_back} дн...")
    success, errors, messages = await asyncio.to_thread(run_sync_sync, days_back)
    full_text = f"✅ Успешно: {success}  ❌ Ошибок: {errors}\n\n" + "\n".join(messages)
    await status_msg.edit_text(full_text[:4096])

async def button_handler(update, context):
    query = update.callback_query
    if not is_allowed(query.from_user.id):
        await query.answer("⛔ Нет доступа", show_alert=True)
        return
    if query.data.startswith("sync_"):
        days = int(query.data.split("_")[1])
        await do_sync(update, context, days_back=days)

async def auto_sync_job(context):
    logger.info("Авто-синк: запуск...")
    success, errors, messages = await asyncio.to_thread(run_sync_sync, 1)
    summary = f"🤖 *Авто-синк {datetime.now().strftime('%d.%m.%Y %H:%M')}*\n✅ {success}  ❌ {errors}\n\n" + "\n".join(messages)
    for user_id in ALLOWED_USERS:
        try:
            await context.bot.send_message(chat_id=user_id, text=summary[:4096], parse_mode="Markdown")
        except Exception as e:
            logger.error(f"Ошибка отправки {user_id}: {e}")

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_start))
    app.add_handler(CommandHandler("sync", cmd_sync))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CallbackQueryHandler(button_handler))
    if ALLOWED_USERS:
        app.job_queue.run_daily(auto_sync_job, time=datetime.now().replace(hour=SYNC_SCHEDULE_HOUR, minute=SYNC_SCHEDULE_MINUTE, second=0, microsecond=0).timetz())
    logger.info("Бот запущен")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
