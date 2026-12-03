import asyncio, logging, os, asyncpg
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton

BOT_TOKEN = "9151664871:AAFfOScqLhxkTIaKPm_m4Dw9Kdex6m5YxYo"
ADMIN_ID = 6239550580
DATABASE_URL = "postgresql://animebot_u007_user:7kSxix4LzWlIk6YMucAlFpfrIwkCQnJ2@dpg-dc8s8o3l550s73f2o8k0-a/animebot_u007"
MAIN_CHANNEL = "@tarjimaanimeuzkanal"
DEV_USERNAME = "@eennvvyyy1"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
pool = None

class AdminStates(StatesGroup):
    new_code, new_title, new_poster, new_info = State(), State(), State(), State()
    ep_code, ep_num, ep_video = State(), State(), State()
    del_code, del_ep_code, del_ep_num = State(), State(), State()
    ch_id, ch_url, ch_type = State(), State(), State()
    prem_id, broadcast, post_code = State(), State(), State()

class UserStates(StatesGroup):
    search = State()

def cancel_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Bekor qilish")]], resize_keyboard=True)

def user_main_kb(uid: int):
    btns = [[KeyboardButton(text="🔍 Qidirish"), KeyboardButton(text="🔥 Top 10")], [KeyboardButton(text="🆕 Yangilar"), KeyboardButton(text="🎲 Tasodifiy")], [KeyboardButton(text="📥 Saqlanganlar"), KeyboardButton(text="💎 Premium")], [KeyboardButton(text="☎️ Yordam / Aloqa")]]
    if uid == ADMIN_ID: btns.append([KeyboardButton(text="🛠 Admin Panel")])
    return ReplyKeyboardMarkup(keyboard=btns, resize_keyboard=True)

def admin_main_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="➕ Yangi Anime/Kino"), KeyboardButton(text="🎬 Qism qo'shish")], [KeyboardButton(text="🗑 Anime o'chirish"), KeyboardButton(text="✂️ Qism o'chirish")], [KeyboardButton(text="📢 Kanalga post"), KeyboardButton(text="🔗 Homiy kanallar")], [KeyboardButton(text="💎 Premium berish"), KeyboardButton(text="📨 Rassilka")], [KeyboardButton(text="📊 Statistika"), KeyboardButton(text="🔙 Asosiy menyu")]], resize_keyboard=True)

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
    if user_id == ADMIN_ID: return []
    async with pool.acquire() as conn:
        if await conn.fetchval("SELECT is_premium FROM users WHERE user_id = $1", user_id): return []
        channels = await conn.fetch("SELECT chat_id, url, is_request FROM channels")
    unsub = []
    for ch in channels:
        if ch['is_request']:
            async with pool.acquire() as conn:
                has_req = await conn.fetchval("SELECT 1 FROM join_requests WHERE user_id = $1 AND chat_id = $2", user_id, ch['chat_id'])
            if not has_req: unsub.append(ch['url'])
        else:
            try:
                member = await bot.get_chat_member(chat_id=ch['chat_id'], user_id=user_id)
                if member.status not in ["member", "administrator", "creator"]: unsub.append(ch['url'])
            except Exception: pass
    return unsub

def sub_keyboard(urls: list, deep_link: str = ""):
    buttons = [[InlineKeyboardButton(text="❗️ Obuna bo'lish", url=u)] for u in urls]
    buttons.append([InlineKeyboardButton(text="✅ Tekshirish", callback_data=f"check_sub:{deep_link}" if deep_link else "check_sub")])
    buttons.append([InlineKeyboardButton(text="💎 «PREMIUM»", callback_data="buy_premium")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

async def build_episodes_kb(code: str, current_ep: int, page: int = 1):
    async with pool.acquire() as conn:
        episodes = await conn.fetch("SELECT ep_number FROM episodes WHERE anime_code = $1 ORDER BY ep_number ASC", code)
    ep_nums = [e['ep_number'] for e in episodes]
    per_page = 28
    total_pages = max(1, (len(ep_nums) + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    kb = [[InlineKeyboardButton(text="▶️ Baza Kanalimiz", url=f"https://t.me{MAIN_CHANNEL.replace('@', '')}")]]
    row = []
    for num in ep_nums[(page - 1) * per_page : page * per_page]:
        row.append(InlineKeyboardButton(text=f"· {num} ·" if num == current_ep else str(num), callback_data=f"ep:{code}:{num}:{page}"))
        if len(row) == 7: kb.append(row); row = []
    if row: kb.append(row)
    if total_pages > 1:
        nav = []
        if page > 1: nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"page:{code}:{current_ep}:{page-1}"))
        nav.append(InlineKeyboardButton(text=f"• {page}/{total_pages} •", callback_data="ignore"))
        if page < total_pages: nav.append(InlineKeyboardButton(text="➡️", callback_data=f"page:{code}:{current_ep}:{page+1}"))
        kb.append(nav)
    kb.append([InlineKeyboardButton(text="⚡ Barcha qismlarni yuklash", callback_data=f"all_eps:{code}")])
    bot_info = await bot.get_me()
    kb.append([InlineKeyboardButton(text="↗️ Ulashish", url=f"https://t.meshare/url?url=https://t.me{bot_info.username}?start={code}"), InlineKeyboardButton(text="📥 Saqlash", callback_data=f"save:{code}")])
    return InlineKeyboardMarkup(inline_keyboard=kb)
async def send_anime_episode(chat_id: int, code: str, ep_num: int = None, message_to_edit: types.Message = None):
    async with pool.acquire() as conn:
        anime = await conn.fetchrow("SELECT * FROM animes WHERE code = $1", code)
        if not anime: return await bot.send_message(chat_id, "❌ Bunday kodli anime/kino topilmadi.")
        ep = await conn.fetchrow("SELECT ep_number, file_id FROM episodes WHERE anime_code = $1 ORDER BY ep_number ASC LIMIT 1", code) if ep_num is None else await conn.fetchrow("SELECT ep_number, file_id FROM episodes WHERE anime_code = $1 AND ep_number = $2", code, ep_num)
        if not ep: return await bot.send_message(chat_id, "⏳ Bunga hali video qismlar yuklanmagan.")
        await conn.execute("UPDATE animes SET views = views + 1 WHERE code = $1", code)
        views = anime['views'] + 1
    bot_info = await bot.get_me()
    caption = f"<b>{anime['title']}</b>\n\n★ <b>Qism:</b> {ep['ep_number']}\n★ <b>Kanal:</b> {MAIN_CHANNEL}\n{anime['info']}\n\n🔘 <b>Kodi:</b> <code>{code}</code>\n👁 <b>Ko'rilgan:</b> {views} marta\n🤖 <b>Bot:</b> @{bot_info.username}"
    kb = await build_episodes_kb(code, ep['ep_number'], page=(ep['ep_number'] - 1) // 28 + 1)
    if message_to_edit: await message_to_edit.edit_media(media=types.InputMediaVideo(media=ep['file_id'], caption=caption, parse_mode="HTML"), reply_markup=kb)
    else: await bot.send_video(chat_id, video=ep['file_id'], caption=caption, parse_mode="HTML", reply_markup=kb)

@dp.message(F.text == "❌ Bekor qilish")
async def cancel_any_state(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🚫 Jarayon bekor qilindi:", reply_markup=admin_main_kb() if message.from_user.id == ADMIN_ID else user_main_kb(message.from_user.id))

@dp.message(CommandStart())
async def cmd_start(message: types.Message, command: CommandObject, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    async with pool.acquire() as conn: await conn.execute("INSERT INTO users (user_id) VALUES ($1) ON CONFLICT DO NOTHING", uid)
    deep_link = command.args if command.args else ""
    unsub = await get_unsubscribed_channels(uid)
    if unsub: return await message.answer("❗️ <b>Botdan foydalanish uchun kanallarga obuna bo'ling!</b>", parse_mode="HTML", reply_markup=sub_keyboard(unsub, deep_link))
    if deep_link: return await send_anime_episode(uid, deep_link)
    await message.answer(f"👋 <b>Assalomu alaykum, {message.from_user.full_name}!</b>\n\nMenyudan foydalaning yoki <b>kod/nom</b> yozing:", parse_mode="HTML", reply_markup=user_main_kb(uid))

@dp.message(F.text == "🔙 Asosiy menyu")
async def back_to_main(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🏠 Asosiy menyu:", reply_markup=user_main_kb(message.from_user.id))

@dp.message(F.text == "🔍 Qidirish")
async def btn_search(message: types.Message, state: FSMContext):
    await message.answer("🔎 Qidirmoqchi bo'lgan <b>kod</b> yoki <b>nomni</b> yozing:", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(UserStates.search)

@dp.message(F.text.in_(["🎲 Tasodifiy", "/rand"]))
async def cmd_rand(message: types.Message):
    async with pool.acquire() as conn: code = await conn.fetchval("SELECT code FROM animes ORDER BY RANDOM() LIMIT 1")
    if code: await send_anime_episode(message.from_user.id, code)
    else: await message.answer("📭 Bazada hali kontent yo'q.")

@dp.message(F.text.in_(["🔥 Top 10", "/top"]))
async def cmd_top(message: types.Message):
    async with pool.acquire() as conn: rows = await conn.fetch("SELECT code, title, views FROM animes ORDER BY views DESC LIMIT 10")
    if not rows: return await message.answer("📭 Bazada hali kontent yo'q.")
    await message.answer("🏆 <b>TOP 10:</b>", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"🔥 {r['title']} ({r['views']}👁)", callback_data=f"open:{r['code']}")] for r in rows]))

@dp.message(F.text.in_(["🆕 Yangilar", "/last"]))
async def cmd_last(message: types.Message):
    async with pool.acquire() as conn: rows = await conn.fetch("SELECT code, title FROM animes LIMIT 10")
    if not rows: return await message.answer("📭 Bazada hali kontent yo'q.")
    await message.answer("🆕 <b>Oxirgi qo'shilganlar:</b>", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"🎬 {r['title']}", callback_data=f"open:{r['code']}")] for r in rows]))

@dp.message(F.text == "📥 Saqlanganlar")
async def btn_saved(message: types.Message):
    async with pool.acquire() as conn: rows = await conn.fetch("SELECT a.code, a.title FROM animes a JOIN saved_animes s ON a.code = s.anime_code WHERE s.user_id = $1", message.from_user.id)
    if not rows: return await message.answer("📭 Sizda saqlanganlar yo'q.")
    await message.answer("📥 <b>Saqlanganlar:</b>", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"📥 {r['title']}", callback_data=f"open:{r['code']}")] for r in rows]))

@dp.message(F.text.in_(["💎 Premium", "/premium"]))
@dp.callback_query(F.data == "buy_premium")
async def cmd_premium(event: types.Message | types.CallbackQuery):
    text = f"💎 <b>PREMIUM OBUNA:</b>\n✅ Majburiy obunasiz kirish\n💳 Sotib olish: {DEV_USERNAME}"
    if isinstance(event, types.CallbackQuery): await event.message.answer(text, parse_mode="HTML"); await event.answer()
    else: await event.answer(text, parse_mode="HTML")

@dp.message(F.text.in_(["☎️ Yordam / Aloqa", "/help"]))
async def cmd_help(message: types.Message):
    await message.answer(f"👨‍💻 <b>Admin:</b> {DEV_USERNAME}", parse_mode="HTML")
@dp.callback_query(F.data.startswith("check_sub"))
async def cb_check_sub(call: types.CallbackQuery):
    deep_link = call.data.split(":")[1] if ":" in call.data else ""
    if await get_unsubscribed_channels(call.from_user.id): return await call.answer("❌ Hali obuna bo'lmadingiz!", show_alert=True)
    await call.message.delete()
    if deep_link: await send_anime_episode(call.from_user.id, deep_link)
    else: await call.message.answer("✅ Obuna tasdiqlandi!", reply_markup=user_main_kb(call.from_user.id))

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
    await call.answer("⏳ Yuklanmoqda...")
    async with pool.acquire() as conn:
        eps = await conn.fetch("SELECT ep_number, file_id FROM episodes WHERE anime_code = $1 ORDER BY ep_number ASC", code)
        title = await conn.fetchval("SELECT title FROM animes WHERE code = $1", code)
    for ep in eps:
        await bot.send_video(call.from_user.id, ep['file_id'], caption=f"<b>{title}</b> — {ep['ep_number']}-qism", parse_mode="HTML")
        await asyncio.sleep(0.3)

@dp.callback_query(F.data.startswith("save:"))
async def cb_save_anime(call: types.CallbackQuery):
    async with pool.acquire() as conn: await conn.execute("INSERT INTO saved_animes (user_id, anime_code) VALUES ($1, $2) ON CONFLICT DO NOTHING", call.from_user.id, call.data.split(":")[1])
    await call.answer("✅ Saqlandi!", show_alert=True)

@dp.message(F.text.in_(["🛠 Admin Panel", "/admin"]), F.from_user.id == ADMIN_ID)
async def cmd_admin(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("🛠 <b>Admin Panel:</b>", parse_mode="HTML", reply_markup=admin_main_kb())

@dp.message(F.text == "➕ Yangi Anime/Kino", F.from_user.id == ADMIN_ID)
async def adm_new_anime(message: types.Message, state: FSMContext):
    await message.answer("1️⃣ Yangi <b>kod</b> kiriting:", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.new_code)

@dp.message(AdminStates.new_code)
async def adm_new_code(message: types.Message, state: FSMContext):
    code = message.text.strip()
    async with pool.acquire() as conn:
        if await conn.fetchval("SELECT 1 FROM animes WHERE code = $1", code): return await message.answer("⚠️ Bu kod band! Boshqa kod yozing:", reply_markup=cancel_kb())
    await state.update_data(code=code)
    await message.answer("2️⃣ Endi <b>nomini</b> kiriting:", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.new_title)

@dp.message(AdminStates.new_title)
async def adm_new_title(message: types.Message, state: FSMContext):
    await state.update_data(title=message.text.strip())
    await message.answer("3️⃣ Kanalga post uchun <b>rasm</b> yuboring:", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.new_poster)

@dp.message(AdminStates.new_poster)
async def adm_new_poster(message: types.Message, state: FSMContext):
    if not message.photo: return await message.answer("⚠️ Faqat <b>RASM</b> yuboring:", parse_mode="HTML", reply_markup=cancel_kb())
    await state.update_data(poster=message.photo[-1].file_id)
    await message.answer("4️⃣ Qo'shimcha ma'lumot yozing:", reply_markup=cancel_kb())
    await state.set_state(AdminStates.new_info)

@dp.message(AdminStates.new_info)
async def adm_new_info(message: types.Message, state: FSMContext):
    data = await state.get_data()
    async with pool.acquire() as conn: await conn.execute("INSERT INTO animes (code, title, poster_id, info) VALUES ($1, $2, $3, $4)", data['code'], data['title'], data['poster'], message.text)
    await message.answer(f"✅ <b>{data['title']}</b> (Kod: <code>{data['code']}</code>) saqlandi!", parse_mode="HTML", reply_markup=admin_main_kb())
    await state.clear()

@dp.message(F.text == "🎬 Qism qo'shish", F.from_user.id == ADMIN_ID)
async def adm_add_ep(message: types.Message, state: FSMContext):
    await message.answer("🔢 Qaysi <b>kodga</b> video qo'shmoqchisiz?", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.ep_code)

@dp.message(AdminStates.ep_code)
async def adm_ep_code(message: types.Message, state: FSMContext):
    code = message.text.strip()
    async with pool.acquire() as conn:
        anime = await conn.fetchrow("SELECT title FROM animes WHERE code = $1", code)
        last_ep = await conn.fetchval("SELECT MAX(ep_number) FROM episodes WHERE anime_code = $1", code)
    if not anime: return await message.answer("❌ Bunday kod topilmadi! Qayta kiriting:", reply_markup=cancel_kb())
    await state.update_data(code=code, title=anime['title'])
    await message.answer(f"🎬 <b>{anime['title']}</b>. Nechinchi qism? (Tavsiya: <code>{(last_ep or 0) + 1}</code>):", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.ep_num)

@dp.message(AdminStates.ep_num)
async def adm_ep_num(message: types.Message, state: FSMContext):
    if not message.text.strip().isdigit(): return await message.answer("⚠️ Faqat raqam kiriting:", reply_markup=cancel_kb())
    await state.update_data(ep_num=int(message.text.strip()))
    await message.answer("🎥 Endi <b>videoni</b> yuboring:", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.ep_video)

@dp.message(AdminStates.ep_video)
async def adm_ep_video(message: types.Message, state: FSMContext):
    if not message.video: return await message.answer("⚠️ Faqat <b>VIDEO</b> yuboring:", parse_mode="HTML", reply_markup=cancel_kb())
    data = await state.get_data()
    async with pool.acquire() as conn: await conn.execute("INSERT INTO episodes (anime_code, ep_number, file_id) VALUES ($1, $2, $3) ON CONFLICT (anime_code, ep_number) DO UPDATE SET file_id=$3", data['code'], data['ep_num'], message.video.file_id)
    next_ep = data['ep_num'] + 1
    await state.update_data(ep_num=next_ep)
    await message.answer(f"✅ {data['ep_num']}-qism saqlandi!\n➡️ Keyingi (<b>{next_ep}-qism</b>) videosini yuboring yoki <b>❌ Bekor qilish</b> bosing:", parse_mode="HTML", reply_markup=cancel_kb())
@dp.message(F.text == "🗑 Anime o'chirish", F.from_user.id == ADMIN_ID)
async def adm_del_anime(message: types.Message, state: FSMContext):
    await message.answer("🗑 O'chirmoqchi bo'lgan <b>kodni</b> kiriting:", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.del_code)

@dp.message(AdminStates.del_code)
async def adm_del_anime_done(message: types.Message, state: FSMContext):
    code = message.text.strip()
    async with pool.acquire() as conn: res = await conn.execute("DELETE FROM animes WHERE code = $1", code)
    await message.answer("❌ Topilmadi." if res == "DELETE 0" else f"✅ <code>{code}</code> o'chirildi!", parse_mode="HTML", reply_markup=admin_main_kb())
    await state.clear()

@dp.message(F.text == "✂️ Qism o'chirish", F.from_user.id == ADMIN_ID)
async def adm_del_ep(message: types.Message, state: FSMContext):
    await message.answer("🔢 Qaysi koddan qism o'chirmoqchisiz?", reply_markup=cancel_kb())
    await state.set_state(AdminStates.del_ep_code)

@dp.message(AdminStates.del_ep_code)
async def adm_del_ep_code(message: types.Message, state: FSMContext):
    await state.update_data(code=message.text.strip())
    await message.answer("🔢 Nechinchi qismni o'chirasiz? (Raqam):", reply_markup=cancel_kb())
    await state.set_state(AdminStates.del_ep_num)

@dp.message(AdminStates.del_ep_num)
async def adm_del_ep_done(message: types.Message, state: FSMContext):
    if not message.text.strip().isdigit(): return await message.answer("⚠️ Raqam kiriting:", reply_markup=cancel_kb())
    data = await state.get_data()
    async with pool.acquire() as conn: await conn.execute("DELETE FROM episodes WHERE anime_code = $1 AND ep_number = $2", data['code'], int(message.text.strip()))
    await message.answer("✅ Qism o'chirildi!", reply_markup=admin_main_kb())
    await state.clear()

@dp.message(F.text == "📢 Kanalga post", F.from_user.id == ADMIN_ID)
async def adm_post(message: types.Message, state: FSMContext):
    await message.answer("🔢 Post qilinadigan kodni yuboring:", reply_markup=cancel_kb())
    await state.set_state(AdminStates.post_code)

@dp.message(AdminStates.post_code)
async def adm_post_send(message: types.Message, state: FSMContext):
    code = message.text.strip()
    async with pool.acquire() as conn:
        anime = await conn.fetchrow("SELECT * FROM animes WHERE code = $1", code)
        ep_count = await conn.fetchval("SELECT COUNT(*) FROM episodes WHERE anime_code = $1", code)
    if anime:
        bot_info = await bot.get_me()
        caption = f"<b>{anime['title']}</b>\n\n★ <b>Qismlar:</b> {ep_count} ta\n★ <b>Kanal:</b> {MAIN_CHANNEL}\n{anime['info']}"
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📥 Yuklab olish", url=f"https://t.me{bot_info.username}?start={code}")]])
        await bot.send_photo(MAIN_CHANNEL, photo=anime['poster_id'], caption=caption, parse_mode="HTML", reply_markup=kb)
        await message.answer("✅ Kanalga post joylandi!", reply_markup=admin_main_kb())
    else: await message.answer("❌ Kod topilmadi.", reply_markup=admin_main_kb())
    await state.clear()

@dp.message(F.text == "🔗 Homiy kanallar", F.from_user.id == ADMIN_ID)
async def adm_channels(message: types.Message, state: FSMContext):
    await message.answer("🆔 Kanal ID yuboring (yoki <code>clear</code>):", parse_mode="HTML", reply_markup=cancel_kb())
    await state.set_state(AdminStates.ch_id)

@dp.message(AdminStates.ch_id)
async def adm_ch_id(message: types.Message, state: FSMContext):
    if message.text.strip().lower() == "clear":
        async with pool.acquire() as conn: await conn.execute("DELETE FROM channels")
        await message.answer("🗑 Barcha homiy kanallar o'chirildi!", reply_markup=admin_main_kb())
        return await state.clear()
    try: ch_id = int(message.text.strip())
    except ValueError: return await message.answer("⚠️ ID xato! Masalan: -100123456789", reply_markup=cancel_kb())
    await state.update_data(ch_id=ch_id)
    await message.answer("🔗 Kanal linkini yuboring:", reply_markup=cancel_kb())
    await state.set_state(AdminStates.ch_url)

@dp.message(AdminStates.ch_url)
async def adm_ch_url(message: types.Message, state: FSMContext):
    await state.update_data(url=message.text.strip())
    await message.answer("❓ Zayavkali kanalmi? (ha / yoq):", reply_markup=cancel_kb())
    await state.set_state(AdminStates.ch_type)

@dp.message(AdminStates.ch_type)
async def adm_ch_type(message: types.Message, state: FSMContext):
    data = await state.get_data()
    async with pool.acquire() as conn: await conn.execute("INSERT INTO channels (chat_id, url, is_request) VALUES ($1, $2, $3) ON CONFLICT (chat_id) DO UPDATE SET url=$2, is_request=$3", data['ch_id'], data['url'], message.text.strip().lower() == "ha")
    await message.answer("✅ Homiy kanal qo'shildi!", reply_markup=admin_main_kb())
    await state.clear()

@dp.message(F.text == "💎 Premium berish", F.from_user.id == ADMIN_ID)
async def adm_prem(message: types.Message, state: FSMContext):
    await message.answer("👤 Foydalanuvchi ID raqamini kiriting:", reply_markup=cancel_kb())
    await state.set_state(AdminStates.prem_id)

@dp.message(AdminStates.prem_id)
async def adm_prem_done(message: types.Message, state: FSMContext):
    if not message.text.strip().isdigit(): return await message.answer("⚠️ Faqat raqam:", reply_markup=cancel_kb())
    uid = int(message.text.strip())
    async with pool.acquire() as conn: await conn.execute("INSERT INTO users (user_id, is_premium) VALUES ($1, TRUE) ON CONFLICT (user_id) DO UPDATE SET is_premium=TRUE", uid)
    await message.answer(f"✅ {uid} ga PREMIUM berildi!", reply_markup=admin_main_kb())
    await state.clear()

@dp.message(F.text == "📊 Statistika", F.from_user.id == ADMIN_ID)
async def adm_stats(message: types.Message):
    async with pool.acquire() as conn:
        u_cnt = await conn.fetchval("SELECT COUNT(*) FROM users")
        a_cnt = await conn.fetchval("SELECT COUNT(*) FROM animes")
        e_cnt = await conn.fetchval("SELECT COUNT(*) FROM episodes")
    await message.answer(f"📊 <b>Statistika:</b>\n👤 Foydalanuvchilar: {u_cnt}\n🎬 Kontentlar: {a_cnt}\n🎞 Qismlar: {e_cnt}", parse_mode="HTML")

@dp.message(F.text == "📨 Rassilka", F.from_user.id == ADMIN_ID)
async def adm_broadcast(message: types.Message, state: FSMContext):
    await message.answer("📨 Yuboriladigan xabarni kiriting:", reply_markup=cancel_kb())
    await state.set_state(AdminStates.broadcast)

@dp.message(AdminStates.broadcast)
async def adm_broadcast_send(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("⏳ Tarqatilmoqda...", reply_markup=admin_main_kb())
    async with pool.acquire() as conn: users = await conn.fetch("SELECT user_id FROM users")
    sent = 0
    for u in users:
        try: await message.copy_to(u['user_id']); sent += 1; await asyncio.sleep(0.05)
        except Exception: pass
    await message.answer(f"✅ {sent} ta foydalanuvchiga yuborildi.")

@dp.message(F.text)
async def search_anime(message: types.Message, state: FSMContext):
    await state.clear()
    unsub = await get_unsubscribed_channels(message.from_user.id)
    if unsub: return await message.answer("❗️ Avval kanallarga obuna bo'ling!", reply_markup=sub_keyboard(unsub))
    query = message.text.strip()
    async with pool.acquire() as conn:
        exact = await conn.fetchrow("SELECT code, title FROM animes WHERE code = $1", query)
        if exact: return await message.answer(f"🔎 <b>{query}</b> kodi bo'yicha:", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"▶️ {exact['title']}", callback_data=f"open:{exact['code']}")]]))
        results = await conn.fetch("SELECT code, title FROM animes WHERE title ILIKE $1 LIMIT 15", f"%{query}%")
    if results: await message.answer(f"🔎 <b>{query}</b> bo'yicha {len(results)} ta natija:", parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"🎬 {r['title']}", callback_data=f"open:{r['code']}")] for r in results]))
    else: await message.answer("❌ Bunday kod yoki nom topilmadi.", reply_markup=user_main_kb(message.from_user.id))

async def health(request): return web.Response(text="OK")

async def main():
    await init_db()
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)

if __name__ == "__main__": asyncio.run(main())
