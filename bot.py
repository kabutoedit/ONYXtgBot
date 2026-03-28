import logging
import json
import os
import re
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters, ContextTypes, ConversationHandler
)

BOT_TOKEN = "8720134092:AAHBTnHZfuSafMFjnf9gC3mzUv_V-pnXXTM"
ADMIN_ID  = 7712379054

DB_FILE = "products.json"

def load_db() -> dict:
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # Миграция старой структуры men/women -> clothes
                if "clothes" not in data:
                    old_items = data.get("men", []) + data.get("women", [])
                    data = {"clothes": old_items}
                    save_db(data)
                return data
        except (json.JSONDecodeError, Exception):
            pass
    return {"clothes": []}

def save_db(db: dict):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

(
    ADD_NAME, ADD_DESC, ADD_PRICE, ADD_SIZES, ADD_PHOTO,
    EDIT_SELECT, EDIT_FIELD, EDIT_VALUE,
    DELETE_SELECT,
) = range(9)

logging.basicConfig(level=logging.INFO)

MAIN_KB = InlineKeyboardMarkup([
    [InlineKeyboardButton("🛍 Каталог одежды", callback_data="cat_clothes")],
    [InlineKeyboardButton("📞 Связаться с нами", callback_data="contact")],
])

# ══════════════════════════════════════════════
#  ГЛАВНОЕ МЕНЮ
# ══════════════════════════════════════════════
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data.clear()
    await update.message.reply_text(
        "👋 Добро пожаловать в магазин *Onyx*!\n\nВыберите раздел:",
        parse_mode="Markdown",
        reply_markup=MAIN_KB
    )

# ══════════════════════════════════════════════
#  ЕДИНЫЙ ОБРАБОТЧИК ВСЕХ CALLBACK КНОПОК
# ══════════════════════════════════════════════
async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    # ── Назад в главное меню ──
    if data in ("back_main", "go_main", "cancel_order"):
        ctx.user_data.pop("order_item", None)
        ctx.user_data.pop("order_size", None)
        ctx.user_data.pop("waiting_for", None)
        try:
            await query.edit_message_text(
                "👋 Добро пожаловать в магазин *Onyx*!\n\nВыберите раздел:",
                parse_mode="Markdown",
                reply_markup=MAIN_KB
            )
        except Exception:
            await ctx.bot.send_message(
                query.message.chat_id,
                "👋 Добро пожаловать в магазин *Onyx*!\n\nВыберите раздел:",
                parse_mode="Markdown",
                reply_markup=MAIN_KB
            )
        return

    # ── Контакты ──
    if data == "contact":
        await query.edit_message_text(
            "📞 *Свяжитесь с нами:*\n\n"
            "Менеджер: @nikolayFrontEnd\n"
            "Телефон: +996 708 825 165\n"
            "Instagram: [onyx.store.kg](https://instagram.com/onyx.store.kg)",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Назад", callback_data="back_main")]])
        )
        return

    # ── Каталог ──
    if data.startswith("cat_"):
        await _show_catalog(query, ctx)
        return

    # ── Навигация по страницам ──
    if data.startswith("page_"):
        parts = data.split("_")
        # Старый формат: page_men_0 или page_women_0 — игнорируем
        if not parts[-1].isdigit():
            await _show_catalog(query, ctx)
            return
        page = int(parts[-1])
        ctx.user_data["page"] = page
        await _show_catalog(query, ctx)
        return

    # ── Заказать ──
    if data.startswith("order_"):
        parts = data.split("_")
        # Старый формат: order_men_0 — берём последний элемент
        if not parts[-1].isdigit():
            await _show_catalog(query, ctx)
            return
        page = int(parts[-1])
        db = load_db()
        item = db["clothes"][page]
        ctx.user_data["order_item"] = item
        ctx.user_data["waiting_for"] = "size"
        sizes = [s.strip() for s in item["sizes"].split(",")]
        kb = [[InlineKeyboardButton(s, callback_data=f"sz_{s}")] for s in sizes]
        kb.append([InlineKeyboardButton("❌ Отмена", callback_data="cancel_order")])
        try:
            await query.edit_message_text(
                f"🛍 *{item['name']}*\n\nВыберите размер:",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(kb)
            )
        except Exception:
            await ctx.bot.send_message(
                query.message.chat_id,
                f"🛍 *{item['name']}*\n\nВыберите размер:",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(kb)
            )
        return

    # ── Выбор размера ──
    if data.startswith("sz_"):
        size = data[3:]
        ctx.user_data["order_size"] = size
        ctx.user_data["waiting_for"] = "contact"
        await query.edit_message_text(
            f"✅ Размер: *{size}*\n\n"
            "Напишите *имя фамилию* и *номер телефона* в одном сообщении:\n\n"
            "Пример: `Алибек Иванов +996700123456`\n"
            "или: `Алибек Иванов 0700123456`",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="cancel_order")]])
        )
        return


async def _show_catalog(query, ctx):
    db = load_db()
    items = db.get("clothes", [])

    if not items:
        await query.edit_message_text(
            "🛍 *Каталог одежды*\n\nТоваров пока нет. Загляните позже!",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Назад", callback_data="back_main")]])
        )
        return

    page = ctx.user_data.get("page", 0)
    if page >= len(items):
        page = 0
    ctx.user_data["page"] = page
    item = items[page]

    text = (
        f"*{item['name']}*\n\n"
        f"{item['description']}\n\n"
        f"💰 Цена: {item['price']} сом\n"
        f"📏 Размеры: {item['sizes']}\n\n"
        f"_{page+1} из {len(items)}_"
    )
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️", callback_data=f"page_{page-1}"))
    if page < len(items) - 1:
        nav.append(InlineKeyboardButton("➡️", callback_data=f"page_{page+1}"))
    kb = []
    if nav:
        kb.append(nav)
    kb.append([InlineKeyboardButton("🛍 Заказать", callback_data=f"order_{page}")])
    kb.append([InlineKeyboardButton("🔙 Назад", callback_data="back_main")])
    markup = InlineKeyboardMarkup(kb)

    if item.get("photo"):
        try:
            await query.message.delete()
            await ctx.bot.send_photo(
                query.message.chat_id, photo=item["photo"],
                caption=text, parse_mode="Markdown", reply_markup=markup
            )
            return
        except Exception:
            pass
    try:
        await query.edit_message_text(text, parse_mode="Markdown", reply_markup=markup)
    except Exception:
        await ctx.bot.send_message(query.message.chat_id, text, parse_mode="Markdown", reply_markup=markup)


# ══════════════════════════════════════════════
#  ВАЛИДАЦИЯ И ПРИЁМ КОНТАКТА
# ══════════════════════════════════════════════
def parse_contact(text: str):
    text = text.strip()
    phone_pattern = re.compile(r'(\+996\d{9}|0\d{9})')
    phone_match = phone_pattern.search(text)
    if not phone_match:
        return None, None
    phone = phone_match.group(1)
    name = text.replace(phone, "").strip().strip(",;-").strip()
    name_parts = name.split()
    if len(name_parts) < 2:
        return None, None
    if not all(re.match(r'^[а-яёА-ЯЁa-zA-Z\-]+$', part) for part in name_parts):
        return None, None
    return name, phone

async def handle_contact(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if ctx.user_data.get("waiting_for") != "contact":
        return
    item = ctx.user_data.get("order_item")
    size = ctx.user_data.get("order_size")
    user = update.effective_user
    if not item or not size:
        await update.message.reply_text("❗ Что-то пошло не так. Начните заново: /start")
        return

    name, phone = parse_contact(update.message.text)
    if not name or not phone:
        await update.message.reply_text(
            "❗ *Неверный формат!*\n\n"
            "Напишите *имя фамилию* и *номер телефона* вместе, например:\n\n"
            "`Алибек Иванов +996700123456`\n"
            "`Алибек Иванов 0700123456`\n\n"
            "• Имя и фамилия обязательны\n"
            "• Телефон: +996XXXXXXXXX или 0XXXXXXXXX",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Отмена", callback_data="cancel_order")]])
        )
        return

    order_text = (
        f"🆕 *Новый заказ!*\n\n"
        f"Товар: {item['name']}\n"
        f"Размер: {size}\n"
        f"Цена: {item['price']} сом\n\n"
        f"Покупатель: @{user.username or 'нет'} (ID: {user.id})\n"
        f"Имя: {name}\n"
        f"Телефон: {phone}"
    )
    try:
        await ctx.bot.send_message(ADMIN_ID, order_text, parse_mode="Markdown")
    except Exception:
        pass
    ctx.user_data.pop("order_item", None)
    ctx.user_data.pop("order_size", None)
    ctx.user_data.pop("waiting_for", None)
    await update.message.reply_text(
        "✅ *Заказ принят!*\n\n"
        "Наш менеджер свяжется с вами в ближайшее время.\n"
        "Спасибо за покупку! 🙏",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🏠 На главную", callback_data="go_main")]])
    )


# ══════════════════════════════════════════════
#  АДМИН
# ══════════════════════════════════════════════
def is_admin(update: Update) -> bool:
    return update.effective_user and update.effective_user.id == ADMIN_ID

ADMIN_KB = ReplyKeyboardMarkup(
    [["➕ Добавить товар", "✏️ Редактировать товар"],
     ["🗑 Удалить товар",  "📋 Список товаров"]],
    resize_keyboard=True
)

async def admin_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        await update.message.reply_text("⛔ Нет доступа.")
        return
    ctx.user_data.clear()
    await update.message.reply_text("👑 Админ-панель:", reply_markup=ADMIN_KB)

async def add_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    await update.message.reply_text(
        "Введите название товара:",
        reply_markup=ReplyKeyboardMarkup([["❌ Отмена"]], resize_keyboard=True)
    )
    return ADD_NAME

async def add_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Отмена": return await cancel(update, ctx)
    ctx.user_data["new_name"] = update.message.text
    await update.message.reply_text("Введите описание товара:")
    return ADD_DESC

async def add_desc(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Отмена": return await cancel(update, ctx)
    ctx.user_data["new_desc"] = update.message.text
    await update.message.reply_text("Введите цену (только цифры, в сомах):")
    return ADD_PRICE

async def add_price(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Отмена": return await cancel(update, ctx)
    txt = update.message.text.strip()
    if not txt.isdigit():
        await update.message.reply_text("❗ Введите только цифры!")
        return ADD_PRICE
    ctx.user_data["new_price"] = txt
    await update.message.reply_text("Введите размеры через запятую (пример: S, M, L, XL):")
    return ADD_SIZES

async def add_sizes(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.message.text == "❌ Отмена": return await cancel(update, ctx)
    ctx.user_data["new_sizes"] = update.message.text
    kb = ReplyKeyboardMarkup([["⏭ Пропустить фото"], ["❌ Отмена"]], resize_keyboard=True)
    await update.message.reply_text("Отправьте фото товара или пропустите:", reply_markup=kb)
    return ADD_PHOTO

async def add_photo(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    photo_id = None
    if update.message.photo:
        photo_id = update.message.photo[-1].file_id
    elif update.message.text == "⏭ Пропустить фото":
        photo_id = None
    elif update.message.text == "❌ Отмена":
        return await cancel(update, ctx)
    else:
        await update.message.reply_text("❗ Отправьте фото или нажмите «⏭ Пропустить фото»")
        return ADD_PHOTO
    db = load_db()
    new_id = max((p.get("id", 0) for p in db["clothes"]), default=0) + 1
    db["clothes"].append({
        "id": new_id,
        "name": ctx.user_data["new_name"],
        "description": ctx.user_data["new_desc"],
        "price": ctx.user_data["new_price"],
        "sizes": ctx.user_data["new_sizes"],
        "photo": photo_id,
    })
    save_db(db)
    await update.message.reply_text(
        f"✅ Товар *{ctx.user_data['new_name']}* добавлен!",
        parse_mode="Markdown", reply_markup=ADMIN_KB
    )
    return ConversationHandler.END

async def list_products(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    db = load_db()
    items = db.get("clothes", [])
    if not items:
        await update.message.reply_text("📋 Товаров пока нет.")
        return
    lines = ["*📋 Список товаров:*\n"]
    for p in items:
        lines.append(f"ID {p['id']}: {p['name']} — {p['price']} сом")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

async def delete_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    await list_products(update, ctx)
    await update.message.reply_text("Введите ID товара для удаления:",
        reply_markup=ReplyKeyboardMarkup([["❌ Отмена"]], resize_keyboard=True))
    return DELETE_SELECT

async def delete_select(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip()
    if txt == "❌ Отмена": return await cancel(update, ctx)
    if not txt.isdigit():
        await update.message.reply_text("❗ Введите числовой ID")
        return DELETE_SELECT
    target_id = int(txt)
    db = load_db()
    found, name = False, ""
    for i, p in enumerate(db["clothes"]):
        if p["id"] == target_id:
            name = p["name"]; db["clothes"].pop(i); found = True; break
    if found:
        save_db(db)
        await update.message.reply_text(f"✅ Товар «{name}» удалён.", reply_markup=ADMIN_KB)
    else:
        await update.message.reply_text("❗ Не найден.", reply_markup=ADMIN_KB)
    return ConversationHandler.END

async def edit_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    await list_products(update, ctx)
    await update.message.reply_text("Введите ID товара для редактирования:",
        reply_markup=ReplyKeyboardMarkup([["❌ Отмена"]], resize_keyboard=True))
    return EDIT_SELECT

async def edit_select(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.strip()
    if txt == "❌ Отмена": return await cancel(update, ctx)
    if not txt.isdigit():
        await update.message.reply_text("❗ Введите числовой ID"); return EDIT_SELECT
    ctx.user_data["edit_id"] = int(txt)
    kb = ReplyKeyboardMarkup([["Название", "Описание"], ["Цена", "Размеры"], ["❌ Отмена"]], resize_keyboard=True)
    await update.message.reply_text("Что хотите изменить?", reply_markup=kb)
    return EDIT_FIELD

FIELD_MAP = {"Название": "name", "Описание": "description", "Цена": "price", "Размеры": "sizes"}

async def edit_field(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text
    if txt == "❌ Отмена": return await cancel(update, ctx)
    if txt not in FIELD_MAP:
        await update.message.reply_text("❗ Выберите поле из меню"); return EDIT_FIELD
    ctx.user_data["edit_field"] = FIELD_MAP[txt]
    await update.message.reply_text(f"Введите новое значение для «{txt}»:",
        reply_markup=ReplyKeyboardMarkup([["❌ Отмена"]], resize_keyboard=True))
    return EDIT_VALUE

async def edit_value(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text
    if txt == "❌ Отмена": return await cancel(update, ctx)
    field, target = ctx.user_data["edit_field"], ctx.user_data["edit_id"]
    db = load_db()
    found = False
    for p in db["clothes"]:
        if p["id"] == target:
            p[field] = txt; found = True; break
    if found: save_db(db)
    await update.message.reply_text("✅ Товар обновлён!" if found else "❗ Не найден.", reply_markup=ADMIN_KB)
    return ConversationHandler.END

async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Отменено.", reply_markup=ADMIN_KB)
    return ConversationHandler.END


# ══════════════════════════════════════════════
#  ЗАПУСК
# ══════════════════════════════════════════════
def main():
    app = Application.builder().token(BOT_TOKEN).build()

    add_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^➕ Добавить товар$"), add_start)],
        states={
            ADD_NAME:  [MessageHandler(filters.TEXT & ~filters.COMMAND, add_name)],
            ADD_DESC:  [MessageHandler(filters.TEXT & ~filters.COMMAND, add_desc)],
            ADD_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_price)],
            ADD_SIZES: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_sizes)],
            ADD_PHOTO: [MessageHandler(filters.PHOTO | filters.TEXT, add_photo)],
        },
        fallbacks=[MessageHandler(filters.Regex("^❌ Отмена$"), cancel)],
    )
    edit_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^✏️ Редактировать товар$"), edit_start)],
        states={
            EDIT_SELECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_select)],
            EDIT_FIELD:  [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_field)],
            EDIT_VALUE:  [MessageHandler(filters.TEXT & ~filters.COMMAND, edit_value)],
        },
        fallbacks=[MessageHandler(filters.Regex("^❌ Отмена$"), cancel)],
    )
    delete_conv = ConversationHandler(
        entry_points=[MessageHandler(filters.Regex("^🗑 Удалить товар$"), delete_start)],
        states={
            DELETE_SELECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, delete_select)],
        },
        fallbacks=[MessageHandler(filters.Regex("^❌ Отмена$"), cancel)],
    )

    app.add_handler(add_conv)
    app.add_handler(edit_conv)
    app.add_handler(delete_conv)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_menu))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.Regex("^📋 Список товаров$"), list_products))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_contact))

    print("🤖 Бот запущен!")
    app.run_polling()

if __name__ == "__main__":
    main()