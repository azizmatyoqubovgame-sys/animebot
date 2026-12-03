import asyncio
import logging
import os
import asyncpg
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

BOT_TOKEN = os.getenv("9151664871:AAHPDVh3ommohGMqYLUeFynw6KJbWrcRc5Y", "")
ADMIN_ID = int(os.getenv("6239550580", "0"))
DATABASE_URL = os.getenv("postgresql://neondb_owner:npg_aVYANOmDp05c@ep-withered-bread-bejt7bou-pooler.c-9.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require", "")
MAIN_CHANNEL = os.getenv("https://t.me/TarjimaAnimeUzKanal", "@Animelar_bazasi")
DEV_USERNAME = os.getenv("@eennvvyyy1", "@admin")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
pool = None

class AdminStates(StatesGroup):
    new_code = State()
    new_title = State()
    new_poster = State()
    new_info = State()
    ep_code = State()
    ep_num = State()
    ep_video = State()
    ch_id = State()
    ch_url = State()
    ch_type = State()
    prem_id = State()
    broadcast = State()
    post_code = State()

async def init_db():
    global pool
    pool = await asyncpg.create_pool(DATABASE_URL)
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (user_id BIGINT PRIMARY KEY, is_premium BOOLEAN DEFAULT FALSE);
            CREATE TABLE IF NOT EXISTS animes (code TEXT PRIMARY KEY, title TEXT, poster_id TEXT, info TEXT, views INT DEFAULT 0);
            CREATE TABLE IF NOT EXISTS episodes (id SERIAL PRIMARY KEY, anime_code TEXT REFERENCES animes(code) ON DELETE CASCADE, ep_number INT, file_id TEXT, UNIQUE(anime_code, ep_number));
            CREATE TABLE IF NOT EXISTS channels (chat_id BIGINT PRIMARY KEY, url TEXT, is_request BOOLEAN DEFAULT FALSE);
            CREATE TABLE IF NOT EXISTS join_requests (user_id BIGINT, chat_id BIGINT, PRIMARY KEY (user_id, chat_id));
            CREATE TABLE IF NOT EXISTS saved_animes (user_id BIGINT, anime_code TEXT, PRIMARY KEY (user_id, anime_code));
        """)
@dp.chat_join_request()
async def handle_join_request(update: types.ChatJoinRequest):
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO join_requests (user_id, chat_id) VALUES ($1, $2) ON CONFLICT DO NOTHING", update.from_user.id, update.chat.id)

async def get_unsubscribed_channels(user_id: int):
    if user_id == ADMIN_ID:
        return []
    async with pool.acquire() as conn:
        if await conn.fetchval("SELECT is_premium FROM users WHERE user_id = $1", user_id):
            return []
        channels = await conn.fetch("SELECT chat_id, url, is_request FROM channels")
    unsub = []
    for ch in channels:
        if ch['is_request']:
            async with pool.acquire() as conn:
                has_req = await conn.fetchval("SELECT 1 FROM join_requests WHERE user_id = $1 AND chat_id = $2", user_id, ch['chat_id'])
            if not has_req:
                unsub.append(ch['url'])
        else:
            try:
                member = await bot.get_chat_member(chat_id=ch['chat_id'], user_id=user_id)
                if member.status not in ["member", "administrator", "creator"]:
                    unsub.append(ch['url'])
            except Exception:
                pass
    return unsub

def sub_keyboard(urls: list, deep_link: str = ""):
    buttons = [[InlineKeyboardButton(text="❗️ Obuna bo'lish", url=u)] for u in urls]
    cb_data = f"check_sub:{deep_link}" if deep_link else "check_sub"
    buttons.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data=cb_data)])
    buttons.append([InlineKeyboardButton(text="💎 «PREMIUM»", callback_data="buy_premium")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

async def build_episodes_kb(code: str, current_ep: int, page: int = 1):
    async with pool.acquire() as conn:
        episodes = await conn.fetch("SELECT ep_number FROM episodes WHERE anime_code = $1 ORDER BY ep_number ASC", code)
    ep_nums = [e['ep_number'] for e in episodes]
    per_page = 28
    total_pages = max(1, (len(ep_nums) + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    page_eps = ep_nums[(page - 1) * per_page : page * per_page]
    kb = [[InlineKeyboardButton(text="▶️ Ko'proq Animelar", url=f"https://t.me{MAIN_CHANNEL.replace('@', '')}")]]
    row = []
    for num in page_eps:
        label = f"· {num} ·" if num == current_ep else str(num)
        row.append(InlineKeyboardButton(text=label, callback_data=f"ep:{code}:{num}:{page}"))
        if len(row) == 7:
            kb.append(row)
            row = []
    if row:
        kb.append(row)
    if total_pages > 1:
        nav = []
        if page > 1:
            nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"page:{code}:{current_ep}:{page-1}"))
        nav.append(InlineKeyboardButton(text=f"• {page}/{total_pages} •", callback_data="ignore"))
        if page < total_pages:
            nav.append(InlineKeyboardButton(text="➡️", callback_data=f"page:{code}:{current_ep}:{page+1}"))
        kb.append(nav)
    kb.append([InlineKeyboardButton(text="⚡ Barcha qismni yuklab olish", callback_data=f"all_eps:{code}")])
    bot_info = await bot.get_me()
    share_url = f"https://t.meshare/url?url=https://t.me{bot_info.username}?start={code}"
    kb.append([InlineKeyboardButton(text="↗️ Ulashish", url=share_url), InlineKeyboardButton(text="📥 Saqlash", callback_data=f"save:{code}")])
    return InlineKeyboardMarkup(inline_keyboard=kb)
async def send_anime_episode(chat_id: int, code: str, ep_num: int = None, message_to_edit: types.Message = None):
    async with pool.acquire() as conn:
        anime = await conn.fetchrow("SELECT * FROM animes WHERE code = $1", code)
        if not anime:
            await bot.send_message(chat_id, "❌ Bunday kodli anime topilmadi.")
            return
        if ep_num is None:
            ep = await conn.fetchrow("SELECT ep_number, file_id FROM episodes WHERE anime_code = $1 ORDER BY ep_number ASC LIMIT 1", code)
        else:
            ep = await conn.fetchrow("SELECT ep_number, file_id FROM episodes WHERE anime_code = $1 AND ep_number = $2", code, ep_num)
        if not ep:
            await bot.send_message(chat_id, "⏳ Bu animega hali qismlar yuklanmagan.")
            return
        await conn.execute("UPDATE animes SET views = views + 1 WHERE code = $1", code)
        views = anime['views'] + 1
    bot_info = await bot.get_me()
    caption = f"<b>{anime['title']}</b>\n\n★ <b>Qism {ep['ep_number']}</b>\n★ <b>Baza kanal | {MAIN_CHANNEL}</b>\n{anime['info']}\n\n🔘 <b>Anime kodi:</b> <code>{code}</code>\n📈 <b>Yuklab olishlar:</b> {views} ta\n🤖 <b>Bot:</b> @{bot_info.username}"
    kb = await build_episodes_kb(code, ep['ep_number'], page=(ep['ep_number'] - 1) // 28 + 1)
    if message_to_edit:
        await message_to_edit.edit_media(media=types.InputMediaVideo(media=ep['file_id'], caption=caption, parse_mode="HTML"), reply_markup=kb)
    else:
        await bot.send_video(chat_id, video=ep['file_id'], caption=caption, parse_mode="HTML", reply_markup=kb)

@dp.message(CommandStart())
async def cmd_start(message: types.Message, command: CommandObject):
    user_id = message.from_user.id
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO users (user_id) VALUES ($1) ON CONFLICT DO NOTHING", user_id)
    deep_link = command.args if command.args else ""
    unsub = await get_unsubscribed_channels(user_id)
    if unsub:
        await message.answer("❗️ <b>Botdan foydalanish uchun quyidagi kanallarga obuna bo'ling!</b>\n\n💎 Yoki PREMIUM olib barcha cheklovlarni olib tashlang.", parse_mode="HTML", reply_markup=sub_keyboard(unsub, deep_link))
        return
    if deep_link:
        await send_anime_episode(user_id, deep_link)
        return
    start_text = "👋 <b>Salom.</b>\n\n<blockquote>/rand - 🎲 Random Anime\n/top - 🏆 Top Anime\n/last - 🎬 Oxirgi yuklangan\n/help - ☎️ Qo'llab quvvatlash\n/premium - 💎 Premium\n/dev - 👨‍💻 Dasturchi</blockquote>\n\n🔎 <b>Anime nomi yoki kodini kiriting:</b>"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="▶️ Ko'proq Animelar", url=f"https://t.me{MAIN_CHANNEL.replace('@', '')}")], [InlineKeyboardButton(text="📥 Saqlangan Animelar", callback_data="my_saved")]])
    await message.answer(start_text, parse_mode="HTML", reply_markup=kb)

@dp.callback_query(F.data.startswith("check_sub"))
async def cb_check_sub(call: types.CallbackQuery):
    parts = call.data.split(":")
    deep_link = parts[1] if len(parts) > 1 else ""
    if await get_unsubscribed_channels(call.from_user.id):
        await call.answer("❌ Hali barcha kanallarga obuna bo'lmadingiz!", show_alert=True)
        return
    await call.message.delete()
    if deep_link:
        await send_anime_episode(call.from_user.id, deep_link)
    else:
        await call.message.answer("✅ Obuna tasdiqlandi! Anime nomi yoki kodini yuboring.")

@dp.message(Command("rand"))
async def cmd_rand(message: types.Message):
    async with pool.acquire() as conn:
        code = await conn.fetchval("SELECT code FROM animes ORDER BY RANDOM() LIMIT 1")
    if code:
        await send_anime_episode(message.from_user.id, code)

@dp.message(Command("top"))
async def cmd_top(message: types.Message):
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT code, title, views FROM animes ORDER BY views DESC LIMIT 10")
    if rows:
        kb = [[InlineKeyboardButton(text=f"🔥 {r['title']} ({r['views']}👁)", callback_data=f"open:{r['code']}")] for r in rows]
        await message.answer("🏆 <b>TOP 10 animelar:</b>", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

@dp.message(Command("last"))
async def cmd_last(message: types.Message):
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT code, title FROM animes LIMIT 10")
    if rows:
        kb = [[InlineKeyboardButton(text=f"🎬 {r['title']}", callback_data=f"open:{r['code']}")] for r in rows]
        await message.answer("🆕 <b>Oxirgi yuklanganlar:</b>", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))

@dp.message(Command("premium"))
@dp.callback_query(F.data == "buy_premium")
async def cmd_premium(event: types.Message | types.CallbackQuery):
    text = f"💎 <b>PREMIUM OBUNA:</b>\n✅ Majburiy obunasiz foydalanish\n💳 Sotib olish uchun: {DEV_USERNAME}"
    if isinstance(event, types.CallbackQuery):
        await event.message.answer(text, parse_mode="HTML")
        await event.answer()
    else:
        await event.answer(text, parse_mode="HTML")

@dp.message(Command("help", "dev"))
async def cmd_help(message: types.Message):
    await message.answer(f"👨‍💻 <b>Admin:</b> {DEV_USERNAME}", parse_mode="HTML")

@dp.callback_query(F.data.startswith("open:"))
async def cb_open_anime(call: types.CallbackQuery):
    await call.message.delete()
    await send_anime_episode(call.from_user.id, call.data.split(":")[1])

@dp.callback_query(F.data.startswith("ep:"))
async def cb_select_ep(call: types.CallbackQuery):
    _, code, ep_num, _ = call.data.split(":")
    await send_anime_episode(call.from_user.id, code, int(ep_num), call.message)
    await call.answer()

@dp.callback_query(F.data.startswith("page:"))
async def cb_page(call: types.CallbackQuery):
    _, code, current_ep, page = call.data.split(":")
    await call.message.edit_reply_markup(reply_markup=await build_episodes_kb(code, int(current_ep), int(page)))
    await call.answer()

@dp.callback_query(F.data.startswith("all_eps:"))
async def cb_all_eps(call: types.CallbackQuery):
    code = call.data.split(":")[1]
    await call.answer("⏳ Barcha qismlar yuborilmoqda...")
    async with pool.acquire() as conn:
        eps = await conn.fetch("SELECT ep_number, file_id FROM episodes WHERE anime_code = $1 ORDER BY ep_number ASC", code)
        title = await conn.fetchval("SELECT title FROM animes WHERE code = $1", code)
    for ep in eps:
        await bot.send_video(call.from_user.id, ep['file_id'], caption=f"<b>{title}</b> — {ep['ep_number']}-qism", parse_mode="HTML")
        await asyncio.sleep(0.3)

@dp.callback_query(F.data.startswith("save:"))
async def cb_save_anime(call: types.CallbackQuery):
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO saved_animes (user_id, anime_code) VALUES ($1, $2) ON CONFLICT DO NOTHING", call.from_user.id, call.data.split(":")[1])
    await call.answer("✅ Saqlanganlarga qo'shildi!", show_alert=True)

@dp.callback_query(F.data == "my_saved")
async def cb_my_saved(call: types.CallbackQuery):
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT a.code, a.title FROM animes a JOIN saved_animes s ON a.code = s.anime_code WHERE s.user_id = $1", call.from_user.id)
    if not rows:
        await call.answer("📭 Saqlangan animelar yo'q.", show_alert=True)
        return
    kb = [[InlineKeyboardButton(text=f"📥 {r['title']}", callback_data=f"open:{r['code']}")] for r in rows]
    await call.message.answer("📥 <b>Saqlangan animelar:</b>", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    await call.answer()
@dp.message(Command("admin"), F.from_user.id == ADMIN_ID)
async def cmd_admin(message: types.Message):
    kb = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="➕ Yangi Anime"), KeyboardButton(text="🎬 Qism qo'shish")], [KeyboardButton(text="📢 Kanalga post"), KeyboardButton(text="🔗 Homiy kanallar")], [KeyboardButton(text="💎 Premium berish"), KeyboardButton(text="📨 Rassilka")], [KeyboardButton(text="📊 Statistika")]], resize_keyboard=True)
    await message.answer("🛠 <b>Admin Panel:</b>", parse_mode="HTML", reply_markup=kb)

@dp.message(F.text == "➕ Yangi Anime", F.from_user.id == ADMIN_ID)
async def adm_new_anime(message: types.Message, state: FSMContext):
    await message.answer("🔢 Yangi anime kodini kiriting:")
    await state.set_state(AdminStates.new_code)

@dp.message(AdminStates.new_code)
async def adm_new_code(message: types.Message, state: FSMContext):
    await state.update_data(code=message.text.strip())
    await message.answer("📝 Anime nomini kiriting:")
    await state.set_state(AdminStates.new_title)

@dp.message(AdminStates.new_title)
async def adm_new_title(message: types.Message, state: FSMContext):
    await state.update_data(title=message.text.strip())
    await message.answer("🖼 Poster rasmini yuboring:")
    await state.set_state(AdminStates.new_poster)

@dp.message(AdminStates.new_poster, F.photo)
async def adm_new_poster(message: types.Message, state: FSMContext):
    await state.update_data(poster=message.photo[-1].file_id)
    await message.answer("ℹ️ Qo'shimcha ma'lumot yozing:")
    await state.set_state(AdminStates.new_info)

@dp.message(AdminStates.new_info)
async def adm_new_info(message: types.Message, state: FSMContext):
    data = await state.get_data()
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO animes (code, title, poster_id, info) VALUES ($1, $2, $3, $4) ON CONFLICT (code) DO UPDATE SET title=$2, poster_id=$3, info=$4", data['code'], data['title'], data['poster'], message.text)
    await message.answer(f"✅ <b>{data['title']}</b> (Kod: <code>{data['code']}</code>) saqlandi!", parse_mode="HTML")
    await state.clear()

@dp.message(F.text == "🎬 Qism qo'shish", F.from_user.id == ADMIN_ID)
async def adm_add_ep(message: types.Message, state: FSMContext):
    await message.answer("🔢 Qaysi anime kodiga qism qo'shmoqchisiz?")
    await state.set_state(AdminStates.ep_code)

@dp.message(AdminStates.ep_code)
async def adm_ep_code(message: types.Message, state: FSMContext):
    await state.update_data(code=message.text.strip())
    await message.answer("🔢 Nechinchi qism? (Raqam kiriting):")
    await state.set_state(AdminStates.ep_num)

@dp.message(AdminStates.ep_num)
async def adm_ep_num(message: types.Message, state: FSMContext):
    await state.update_data(ep_num=int(message.text.strip()))
    await message.answer("🎥 Videoni yuboring:")
    await state.set_state(AdminStates.ep_video)

@dp.message(AdminStates.ep_video, F.video)
async def adm_ep_video(message: types.Message, state: FSMContext):
    data = await state.get_data()
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO episodes (anime_code, ep_number, file_id) VALUES ($1, $2, $3) ON CONFLICT (anime_code, ep_number) DO UPDATE SET file_id=$3", data['code'], data['ep_num'], message.video.file_id)
    await message.answer(f"✅ {data['code']}-kodli animening {data['ep_num']}-qismi qo'shildi!")
    await state.clear()

@dp.message(F.text == "📢 Kanalga post", F.from_user.id == ADMIN_ID)
async def adm_post(message: types.Message, state: FSMContext):
    await message.answer("🔢 Kanalga post qilinadigan anime kodini yuboring:")
    await state.set_state(AdminStates.post_code)

@dp.message(AdminStates.post_code)
async def adm_post_send(message: types.Message, state: FSMContext):
    code = message.text.strip()
    async with pool.acquire() as conn:
        anime = await conn.fetchrow("SELECT * FROM animes WHERE code = $1", code)
        ep_count = await conn.fetchval("SELECT COUNT(*) FROM episodes WHERE anime_code = $1", code)
    if anime:
        bot_info = await bot.get_me()
        caption = f"<b>{anime['title']}</b>\n\n★ <b>Qism {ep_count}</b>\n★ <b>Baza kanal | {MAIN_CHANNEL}</b>\n{anime['info']}"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📥 Yuklab olish", url=f"https://t.me{bot_info.username}?start={code}")]])
        await bot.send_photo(MAIN_CHANNEL, photo=anime['poster_id'], caption=caption, parse_mode="HTML", reply_markup=kb)
        await message.answer("✅ Kanalga post joylandi!")
    await state.clear()

@dp.message(F.text == "🔗 Homiy kanallar", F.from_user.id == ADMIN_ID)
async def adm_channels(message: types.Message, state: FSMContext):
    await message.answer("🆔 Kanal ID raqamini yuboring (yoki 'clear' deb yozing):")
    await state.set_state(AdminStates.ch_id)

@dp.message(AdminStates.ch_id)
async def adm_ch_id(message: types.Message, state: FSMContext):
    if message.text.strip().lower() == "clear":
        async with pool.acquire() as conn:
            await conn.execute("DELETE FROM channels")
        await message.answer("🗑 Barcha homiy kanallar o'chirildi!")
        await state.clear()
        return
    await state.update_data(ch_id=int(message.text.strip()))
    await message.answer("🔗 Kanal havolasini (link) yuboring:")
    await state.set_state(AdminStates.ch_url)

@dp.message(AdminStates.ch_url)
async def adm_ch_url(message: types.Message, state: FSMContext):
    await state.update_data(url=message.text.strip())
    await message.answer("❓ Zayavkali kanalmi? (ha / yoq):")
    await state.set_state(AdminStates.ch_type)

@dp.message(AdminStates.ch_type)
async def adm_ch_type(message: types.Message, state: FSMContext):
    data = await state.get_data()
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO channels (chat_id, url, is_request) VALUES ($1, $2, $3) ON CONFLICT (chat_id) DO UPDATE SET url=$2, is_request=$3", data['ch_id'], data['url'], message.text.strip().lower() == "ha")
    await message.answer("✅ Homiy kanal qo'shildi!")
    await state.clear()

@dp.message(F.text == "💎 Premium berish", F.from_user.id == ADMIN_ID)
async def adm_prem(message: types.Message, state: FSMContext):
    await message.answer("👤 Foydalanuvchi ID raqamini kiriting:")
    await state.set_state(AdminStates.prem_id)

@dp.message(AdminStates.prem_id)
async def adm_prem_done(message: types.Message, state: FSMContext):
    uid = int(message.text.strip())
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO users (user_id, is_premium) VALUES ($1, TRUE) ON CONFLICT (user_id) DO UPDATE SET is_premium=TRUE", uid)
    await message.answer(f"✅ {uid} ga PREMIUM berildi!")
    await state.clear()

@dp.message(F.text == "📊 Statistika", F.from_user.id == ADMIN_ID)
async def adm_stats(message: types.Message):
    async with pool.acquire() as conn:
        u_cnt = await conn.fetchval("SELECT COUNT(*) FROM users")
        a_cnt = await conn.fetchval("SELECT COUNT(*) FROM animes")
        e_cnt = await conn.fetchval("SELECT COUNT(*) FROM episodes")
    await message.answer(f"📊 <b>Statistika:</b>\n👤 Foydalanuvchilar: {u_cnt}\n🎬 Animelar: {a_cnt}\n🎞 Qismlar: {e_cnt}", parse_mode="HTML")

@dp.message(F.text == "📨 Rassilka", F.from_user.id == ADMIN_ID)
async def adm_broadcast(message: types.Message, state: FSMContext):
    await message.answer("📨 Xabarni kiriting:")
    await state.set_state(AdminStates.broadcast)

@dp.message(AdminStates.broadcast)
async def adm_broadcast_send(message: types.Message, state: FSMContext):
    await state.clear()
    async with pool.acquire() as conn:
        users = await conn.fetch("SELECT user_id FROM users")
    sent = 0
    for u in users:
        try:
            await message.copy_to(u['user_id'])
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            pass
    await message.answer(f"✅ {sent} ta foydalanuvchiga yuborildi.")

@dp.message(F.text)
async def search_anime(message: types.Message):
    unsub = await get_unsubscribed_channels(message.from_user.id)
    if unsub:
        await message.answer("❗️ Avval kanallarga obuna bo'ling!", reply_markup=sub_keyboard(unsub))
        return
    query = message.text.strip()
    async with pool.acquire() as conn:
        exact = await conn.fetchrow("SELECT code, title FROM animes WHERE code = $1", query)
        if exact:
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=exact['title'], callback_data=f"open:{exact['code']}")]])
            await message.answer(f"🔎 <b>{query}</b> qidiruvi bo'yicha natijalar: 1 ta", parse_mode="HTML", reply_markup=kb)
            return
        results = await conn.fetch("SELECT code, title FROM animes WHERE title ILIKE $1 LIMIT 15", f"%{query}%")
    if results:
        kb = [[InlineKeyboardButton(text=r['title'], callback_data=f"open:{r['code']}")] for r in results]
        await message.answer(f"🔎 <b>{query}</b> qidiruvi bo'yicha natijalar: {len(results)} ta", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    else:
        await message.answer("❌ Bunday kod yoki nomdagi anime topilmadi.")

async def health(request):
    return web.Response(text="OK")

async def main():
    await init_db()
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
