import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, CallbackQueryHandler

TOKEN = "ТВОЙ_ТОКЕН"

print("Проверка: Python видит этот файл")

# --- БД ---
conn = sqlite3.connect("books.db", check_same_thread=False)
cur = conn.cursor()

cur.executescript("""
CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, username TEXT);
CREATE TABLE IF NOT EXISTS books(book_id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS ratings(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    book_id INTEGER,
    rating TEXT,
    UNIQUE(user_id, book_id)
);
""")
conn.commit()

# --- Главное меню ---
def main_menu():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📚 Добавить книгу", callback_data="menu_add")],
        [InlineKeyboardButton("📝 Мои книги", callback_data="menu_mybooks")],
        [InlineKeyboardButton("🤝 Найти книжных близнецов", callback_data="menu_match")]
    ])

# --- Старт ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    cur.execute("INSERT OR IGNORE INTO users(user_id, username) VALUES(?,?)", (user.id, user.username))
    conn.commit()

    # Отправляем меню независимо от типа update
    if update.message:
        await update.message.reply_text("Привет! Выбирай действие:", reply_markup=main_menu())
    elif update.callback_query:
        await update.callback_query.message.reply_text("Привет! Выбирай действие:", reply_markup=main_menu())

# --- Обработка меню ---
async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "menu_add":
        context.user_data["awaiting_book"] = True
        await query.message.reply_text("Напиши название книги:")

    elif query.data == "menu_mybooks":
        await mybooks(update, context)

    elif query.data == "menu_match":
        await match(update, context)

# --- Добавление книги ---
async def book_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("awaiting_book"):
        title = update.message.text.strip()
        cur.execute("INSERT OR IGNORE INTO books(title) VALUES(?)", (title,))
        conn.commit()
        cur.execute("SELECT book_id FROM books WHERE title = ?", (title,))
        book_id = cur.fetchone()[0]

        keyboard = [
            [InlineKeyboardButton("👍 понравилась", callback_data=f"{book_id}:like")],
            [InlineKeyboardButton("😐 равнодушно", callback_data=f"{book_id}:neutral")],
            [InlineKeyboardButton("👎 не понравилась", callback_data=f"{book_id}:dislike")]
        ]
        await update.message.reply_text("Как тебе книга?", reply_markup=InlineKeyboardMarkup(keyboard))
        context.user_data["awaiting_book"] = False

# --- Оценка книги ---
async def rating_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data

    # Если это кнопка меню
    if data.startswith("menu_"):
        await menu_handler(update, context)
        return

    # Если это оценка книги
    book_id, rating = data.split(":")
    user_id = query.from_user.id
    cur.execute("INSERT OR REPLACE INTO ratings(user_id, book_id, rating) VALUES(?,?,?)",
                (user_id, book_id, rating))
    conn.commit()

    cur.execute("""
        SELECT u.username FROM ratings r
        JOIN users u ON r.user_id = u.user_id
        WHERE r.book_id = ? AND r.rating = ? AND r.user_id != ?
    """, (book_id, rating, user_id))
    same_users = cur.fetchall()

    if same_users:
        names = ", ".join([u[0] for u in same_users])
        await query.message.reply_text("Люди с таким же мнением: " + names, reply_markup=main_menu())
    else:
        await query.message.reply_text("Пока нет совпадений по этой книге", reply_markup=main_menu())

# --- Мои книги ---
async def mybooks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    cur.execute("""
        SELECT b.title, r.rating FROM ratings r
        JOIN books b ON r.book_id = b.book_id
        WHERE r.user_id = ?
    """, (user_id,))
    rows = cur.fetchall()
    if not rows:
        await update.callback_query.message.reply_text("Ты ещё не добавил ни одной книги", reply_markup=main_menu())
        return
    result = "\n".join([f"{title} — {rating}" for title, rating in rows])
    await update.callback_query.message.reply_text("Твои книги:\n" + result, reply_markup=main_menu())

# --- Найти книжных близнецов ---
async def match(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    cur.execute("SELECT COUNT(*) FROM ratings WHERE user_id = ?", (user_id,))
    total = cur.fetchone()[0]
    if total == 0:
        await update.callback_query.message.reply_text("Ты ещё не оценил ни одной книги", reply_markup=main_menu())
        return

    cur.execute("""
        SELECT r2.user_id, u.username, COUNT(*) as matches
        FROM ratings r1
        JOIN ratings r2 ON r1.book_id = r2.book_id AND r1.rating = r2.rating
        JOIN users u ON r2.user_id = u.user_id
        WHERE r1.user_id = ? AND r2.user_id != ?
        GROUP BY r2.user_id
        ORDER BY matches DESC
        LIMIT 10
    """, (user_id, user_id))
    similar_users = cur.fetchall()

    if not similar_users:
        await update.callback_query.message.reply_text("Пока нет людей с похожими вкусами", reply_markup=main_menu())
        return

    result_lines = []
    for uid, username, matches in similar_users:
        percent = round(matches / total * 100)
        result_lines.append(f"{username} — совпадений: {matches} ({percent}%)")
    await update.callback_query.message.reply_text("Книжные близнецы:\n" + "\n".join(result_lines), reply_markup=main_menu())

# --- Запуск ---
app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, book_received))
app.add_handler(CallbackQueryHandler(rating_chosen))

print("Бот запущен...")
app.run_polling()

