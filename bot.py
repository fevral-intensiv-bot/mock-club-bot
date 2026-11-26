import os
import sqlite3
import threading
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
PRIVATE_CHANNEL_ID = int(os.environ.get("PRIVATE_CHANNEL_ID", "-1004474335362"))
TARGET_POINTS = int(os.environ.get("TARGET_POINTS", "5"))

# Agar majburiy obuna kanallari bo'lsa, @username larini vergul bilan yozing.
# Masalan: ["@majburiy_kanal1", "@majburiy_kanal2"]
REQUIRED_CHANNELS = []

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN muhit o'zgaruvchisi (Environment Variable) kiritilmagan!")

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)

# --- SQLite baza ---
conn = sqlite3.connect("bot_data.db", check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    full_name TEXT,
    invited_by INTEGER,
    points INTEGER DEFAULT 0,
    unlocked INTEGER DEFAULT 0
)
""")
conn.commit()
db_lock = threading.Lock()


def add_user_if_not_exists(user, inviter_id=None):
    with db_lock:
        cursor.execute("SELECT user_id, invited_by FROM users WHERE user_id = ?", (user.id,))
        row = cursor.fetchone()
        full_name = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Foydalanuvchi"
        if not row:
            valid_inviter = inviter_id if (inviter_id and inviter_id != user.id) else None
            cursor.execute(
                "INSERT INTO users (user_id, username, full_name, invited_by, points, unlocked) VALUES (?, ?, ?, ?, 0, 0)",
                (user.id, user.username, full_name, valid_inviter)
            )
            conn.commit()
            if valid_inviter:
                cursor.execute("SELECT user_id FROM users WHERE user_id = ?", (valid_inviter,))
                if cursor.fetchone():
                    cursor.execute(
                        "UPDATE users SET points = points + 1 WHERE user_id = ?",
                        (valid_inviter,)
                    )
                    conn.commit()
                    try:
                        bot.send_message(
                            valid_inviter,
                            f"🎉 Tabriklaymiz! Sizning havolangiz orqali <b>{full_name}</b> botga kirdi (+1 ball)."
                        )
                    except Exception:
                        pass
        else:
            cursor.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
                (user.username, full_name, user.id)
            )
            conn.commit()


def get_user(user_id):
    with db_lock:
        cursor.execute(
            "SELECT user_id, username, full_name, invited_by, points, unlocked FROM users WHERE user_id = ?",
            (user_id,)
        )
        return cursor.fetchone()


def mark_unlocked(user_id):
    with db_lock:
        cursor.execute("UPDATE users SET unlocked = 1 WHERE user_id = ?", (user_id,))
        conn.commit()


def check_subscriptions(user_id):
    not_subscribed = []
    for ch in REQUIRED_CHANNELS:
        ch_clean = ch.strip()
        if not ch_clean:
            continue
        try:
            member = bot.get_chat_member(ch_clean, user_id)
            if member.status in ("left", "kicked"):
                not_subscribed.append(ch_clean)
        except Exception:
            not_subscribed.append(ch_clean)
    return not_subscribed


def build_sub_keyboard(not_subscribed):
    kb = InlineKeyboardMarkup(row_width=1)
    for ch in not_subscribed:
        username = ch.lstrip("@")
        kb.add(InlineKeyboardButton(f"📢 {ch} kanaliga obuna bo'lish", url=f"https://t.me/{username}"))
    kb.add(InlineKeyboardButton("✅ Obunani tekshirish", callback_data="check_sub"))
    return kb


def build_main_keyboard(bot_username, user_id):
    ref_link = f"https://t.me/{bot_username}?start={user_id}"
    kb = InlineKeyboardMarkup(row_width=1)
    kb.add(InlineKeyboardButton("🔗 Referal havolani olish", callback_data="get_ref"))
    kb.add(InlineKeyboardButton("📊 Ballarim va holatim", callback_data="my_stats"))
    kb.add(InlineKeyboardButton("🔓 Yopiq kanal havolasini olish", callback_data="unlock_channel"))
    return kb, ref_link


@bot.message_handler(commands=["start"])
def handle_start(message):
    parts = message.text.split()
    inviter_id = None
    if len(parts) > 1 and parts[1].isdigit():
        inviter_id = int(parts[1])

    add_user_if_not_exists(message.from_user, inviter_id)

    not_sub = check_subscriptions(message.from_user.id)
    if not_sub:
        bot.send_message(
            message.chat.id,
            "👋 Xush kelibsiz! Botdan foydalanish uchun quyidagi majburiy kanallarga obuna bo'ling:",
            reply_markup=build_sub_keyboard(not_sub)
        )
        return

    bot_info = bot.get_me()
    user_row = get_user(message.from_user.id)
    points = user_row[4] if user_row else 0
    kb, ref_link = build_main_keyboard(bot_info.username, message.from_user.id)

    bot.send_message(
        message.chat.id,
        f"👋 Salom, <b>{message.from_user.first_name}</b>!\n\n"
        f"🏆 Yopiq <b>MOCK CLUB</b> kanaliga kirish uchun <b>{TARGET_POINTS} ta</b> do'stingizni taklif qiling.\n"
        f"⭐ Hozirgi ballaringiz: <b>{points} / {TARGET_POINTS}</b>\n\n"
        f"🔗 Sizning shaxsiy referal havolangiz:\n<code>{ref_link}</code>",
        reply_markup=kb
    )


@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    user_id = call.from_user.id
    add_user_if_not_exists(call.from_user)

    if call.data == "check_sub":
        not_sub = check_subscriptions(user_id)
        if not_sub:
            bot.answer_callback_query(call.id, "❌ Hali barcha kanallarga obuna bo'lmadingiz!", show_alert=True)
            bot.edit_message_text(
                "⚠️ Quyidagi kanallarga obuna bo'lib, qaytadan tekshiring:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=build_sub_keyboard(not_sub)
            )
            return

        bot.answer_callback_query(call.id, "✅ Obuna tasdiqlandi!")
        bot_info = bot.get_me()
        user_row = get_user(user_id)
        points = user_row[4] if user_row else 0
        kb, ref_link = build_main_keyboard(bot_info.username, user_id)
        bot.edit_message_text(
            f"✅ Obuna tasdiqlandi!\n\n"
            f"⭐ Ballaringiz: <b>{points} / {TARGET_POINTS}</b>\n"
            f"🔗 Shaxsiy referal havolangiz:\n<code>{ref_link}</code>",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=kb
        )
        return

    not_sub = check_subscriptions(user_id)
    if not_sub:
        bot.answer_callback_query(call.id, "❗ Avval majburiy kanallarga obuna bo'ling!", show_alert=True)
        return

    bot_info = bot.get_me()
    user_row = get_user(user_id)
    points = user_row[4] if user_row else 0
    kb, ref_link = build_main_keyboard(bot_info.username, user_id)

    if call.data == "get_ref":
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            f"🔗 Do'stlaringizga yuborish uchun shaxsiy referal havolangiz:\n\n"
            f"<code>{ref_link}</code>\n\n"
            f"Har bir yangi foydalanuvchi uchun <b>+1 ball</b> beriladi."
        )

    elif call.data == "my_stats":
        bot.answer_callback_query(call.id)
        qolgan = max(0, TARGET_POINTS - points)
        bot.send_message(
            call.message.chat.id,
            f"📊 <b>Sizning natijalaringiz:</b>\n\n"
            f"⭐ To'plangan ballar: <b>{points}</b>\n"
            f"🎯 Kerakli ball: <b>{TARGET_POINTS}</b>\n"
            f"⏳ Yopiq kanalga kirishgacha qoldi: <b>{qolgan} ball</b>"
        )

    elif call.data == "unlock_channel":
        if points < TARGET_POINTS:
            qolgan = TARGET_POINTS - points
            bot.answer_callback_query(
                call.id,
                f"❌ Hali yetarli ball yo'q! Yana {qolgan} ta do'st taklif qiling.",
                show_alert=True
            )
            return

        try:
            invite = bot.create_chat_invite_link(
                chat_id=PRIVATE_CHANNEL_ID,
                name=f"user_{user_id}",
                member_limit=1
            )
            mark_unlocked(user_id)
            bot.answer_callback_query(call.id, "🎉 Tabriklaymiz! Havola yaratildi.")
            bot.send_message(
                call.message.chat.id,
                f"🎉 Tabriklaymiz! Siz <b>{TARGET_POINTS} ta</b> ball to'pladingiz.\n\n"
                f"🔐 Yopiq <b>MOCK CLUB</b> kanaliga bir martalik kirish havolasi:\n"
                f"{invite.invite_link}\n\n"
                f"<i>Havola faqat 1 kishi kira oladi, uni boshqalarga bermang.</i>"
            )
        except Exception as e:
            bot.answer_callback_query(call.id, "❌ Havola yaratishda xatolik yuz berdi!", show_alert=True)
            bot.send_message(
                call.message.chat.id,
                f"⚠️ Xatolik: bot <b>MOCK CLUB</b> kanalida admin ekanligini va havola yaratish huquqi borligini tekshiring.\n"
                f"Texnik tafsilot: <code>{e}</code>"
            )


@app.route("/")
def index():
    return "Bot is running 24/7!", 200


def run_flask():
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)


def run_bot():
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)


if __name__ == "__main__":
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    run_bot()
