# handlers.py — FIKO_BOT v14
# ============================================================
# معالجات الأوامر والأزرار | Dashboard v14 (HTML Live)
# ============================================================

import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from datetime import datetime, timedelta

from database import SessionLocal, User, ActiveTrade, BotSettings
from config   import ADMIN_ID, ADMIN_TELEGRAM_LINK, TRIAL_DAYS
import keyboards
from trading_engine import get_market_radar, build_exchange


# ============================================================
# دوال مساعدة
# ============================================================
async def _check_ban(user_id: str) -> bool:
    db   = SessionLocal()
    user = db.query(User).filter(User.telegram_id == str(user_id)).first()
    res  = user.is_banned if user else False
    db.close()
    return res


def _days_remaining(user: User) -> int:
    if user.telegram_id == str(ADMIN_ID):
        return 9999
    if not user.expiry_date:
        return 0
    delta = user.expiry_date - datetime.utcnow()
    return max(0, delta.days)


def _subscription_badge(user: User) -> str:
    if user.telegram_id == str(ADMIN_ID):
        return "♾️ اشتراك دائم (أدمن)"
    days = _days_remaining(user)
    if days > 7:
        return f"🟢 نشط — {days} يوم"
    elif days > 0:
        return f"🟡 ينتهي قريباً — {days} يوم"
    else:
        return "🔴 منتهي"


def _score_bar(score: int) -> str:
    filled = int(score / 10)
    empty  = 10 - filled
    return "█" * filled + "░" * empty


def _get_or_create_user(db, telegram_id: str, first_name: str, username: str = None) -> User:
    user = db.query(User).filter(User.telegram_id == telegram_id).first()
    if not user:
        user = User(
            telegram_id = telegram_id,
            first_name  = first_name,
            username    = username or "",
            is_vip      = False,
            expiry_date = datetime.utcnow()
        )
        db.add(user)
        db.commit()
    return user


# ============================================================
# /start — الواجهة الرئيسية (Dashboard v14)
# ============================================================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    user_id = str(tg_user.id)

    if await _check_ban(user_id):
        await update.message.reply_text("🚫 عذراً، تم حظرك من استخدام هذا البوت.")
        return

    db   = SessionLocal()
    user = db.query(User).filter(User.telegram_id == user_id).first()
    
    # --- منطق الإحالة (Referral Logic) ---
    is_new_user = False
    if not user:
        is_new_user = True
        ref_id = context.args[0] if context.args else None
        user = User(
            telegram_id = user_id,
            first_name  = tg_user.first_name,
            username    = tg_user.username or "",
            is_vip      = False,
            expiry_date = datetime.utcnow(),
            referred_by = ref_id if ref_id and ref_id != user_id else None
        )
        db.add(user)
        
        # تحديث عداد الشخص الذي قام بالإحالة (بدون منح مكافأة فورية)
        if ref_id and ref_id != user_id:
            referrer = db.query(User).filter(User.telegram_id == ref_id).first()
            if referrer:
                referrer.referral_count += 1
        
        db.commit()
    
    is_new   = (user.total_trades == 0 and user.api_key is None and not user.is_vip)
    is_admin = (user_id == str(ADMIN_ID))

    if is_new_user and not is_admin:
        try:
            await context.bot.send_message(
                ADMIN_ID,
                f"🆕 <b>عضو جديد انضم!</b>\n👤 الاسم: {tg_user.first_name}\n🆔 ID: <code>{user_id}</code>\n⏳ بانتظار التفعيل اليدوي.",
                parse_mode='HTML'
            )
        except: pass

    msg = _build_dashboard(user, is_admin)
    db.close()

    await update.message.reply_text(
        msg, parse_mode='HTML',
        reply_markup=keyboards.main_kb(user_id, is_admin)
    )


def _build_dashboard(user: User, is_admin: bool = False) -> str:
    sub_badge = _subscription_badge(user)
    profit    = user.total_profit
    p_icon    = "📈" if profit >= 0 else "📉"
    p_sign    = "+" if profit >= 0 else ""
    engine    = "🔴 متوقف" if user.is_frozen else "🟢 يعمل"
    exch      = user.exchange or "MEXC"
    mode      = user.trading_mode or "SPOT"
    api_stat  = "✅ مربوط" if user.api_key else "❌ غير مربوط"

    total  = user.total_trades
    wins   = user.winning_trades
    losses = user.losing_trades
    wr     = f"{(wins/total*100):.0f}%" if total > 0 else "—"

    header = "👑 لوحة تحكم المدير" if is_admin else "🚀 FIKO_BOT | Dashboard"

    msg = (
        f"<b>{header}</b>\n{'━' * 30}\n\n"
        f"👤 <b>مرحباً، {user.first_name}!</b>\n\n"
        f"<b>💰 الرصيد الحالي:</b>  <code>{user.current_balance:.2f} USDT</code>\n"
        f"<b>{p_icon} صافي الأرباح:</b>   <code>{p_sign}{profit:.2f} USDT</code>\n\n"
        f"<b>🏦 المنصة:</b>   <code>{exch}</code>  |  <b>النمط:</b> <code>{mode}</code>\n"
        f"<b>🔑 الـ API:</b>  {api_stat}\n"
        f"<b>⚙️ المحرك:</b>  {engine}\n\n"
        f"{'━' * 30}\n"
        f"<b>📅 الاشتراك:</b>  {sub_badge}\n"
        f"{'━' * 30}\n\n"
        f"<b>📊 إحصائيات التداول:</b>\n"
        f"  ├ إجمالي الصفقات: <code>{total}</code>\n"
        f"  ├ رابحة: <code>{wins}</code>  |  خاسرة: <code>{losses}</code>\n"
        f"  └ نسبة الفوز: <code>{wr}</code>\n"
    )
    return msg


# ============================================================
# معالج الأزرار الرئيسي
# ============================================================
async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query   = update.callback_query
    await query.answer()
    user_id = str(query.from_user.id)

    if await _check_ban(user_id): return

    db       = SessionLocal()
    user     = db.query(User).filter(User.telegram_id == user_id).first()
    settings = db.query(BotSettings).first()
    is_admin = (user_id == str(ADMIN_ID))

    try:
        data = query.data

        if data == 'back_main':
            await query.edit_message_text(_build_dashboard(user, is_admin), parse_mode='HTML', reply_markup=keyboards.main_kb(user_id, is_admin))

        elif data == 'account_stats':
            open_trades = db.query(ActiveTrade).filter(ActiveTrade.user_id == user_id).all()
            trades_text = "\n<b>📌 الصفقات المفتوحة:</b>\n" + "\n".join([f"  • {t.coin} | دخول: <code>{t.entry_price:.4f}</code>" for t in open_trades]) if open_trades else "\n<i>لا توجد صفقات مفتوحة حالياً.</i>\n"
            msg = (f"<b>📊 مركز التحكم (P&L)</b>\n{'━' * 28}\n\n👤 {user.first_name}\n"
                   f"<b>💰 الرصيد:</b> <code>{user.current_balance:.2f} USDT</code>\n"
                   f"<b>📈 الأرباح:</b> <code>{user.total_profit:.2f} USDT</code>\n"
                   f"{trades_text}\n<b>📅 الاشتراك:</b> {_subscription_badge(user)}")
            await query.edit_message_text(msg, parse_mode='HTML', reply_markup=keyboards.back_kb('back_main'))

        elif data == 'market_radar':
            # [v14.4] تحسين: استخدام رسالة مؤقتة لتجنب الثقل
            await query.edit_message_text("🎯 <b>رادار السوق</b>\n\n⏳ جارٍ تحليل السوق بالذكاء الاصطناعي...\n<i>قد يستغرق ذلك بضع ثوانٍ لضمان دقة البيانات.</i>", parse_mode='HTML')
            try:
                # زيادة المهلة قليلاً لضمان اكتمال التحليل على الاستضافة
                radar_data = await asyncio.wait_for(get_market_radar(), timeout=20)
                if not radar_data: 
                    msg = "🎯 <b>رادار السوق</b>\n\n⚠️ تعذّر جلب البيانات حالياً، يرجى المحاولة لاحقاً.\n<i>تأكد من استقرار اتصال الإنترنت في الاستضافة.</i>"
                else:
                    msg = "<b>🎯 رادار السوق — تحليل حي</b>\n" + "━" * 28 + "\n\n"
                    # عرض جميع العملات المتاحة (عادة 6 عملات) ليكون الرادار شاملاً
                    for item in radar_data:
                        msg += f"<b>{item['coin']}</b> | 💲<code>{item['price']}</code>\n السكور: <code>{item['score']}/100</code> {_score_bar(item['score'])}\n\n"
                    msg += f"<i>آخر تحديث: {datetime.now().strftime('%H:%M:%S')}</i>"
            except asyncio.TimeoutError:
                msg = "🎯 <b>رادار السوق</b>\n\n⚠️ استغرق التحليل وقتاً طويلاً بسبب ضغط الشبكة، يرجى المحاولة مرة أخرى."
            except Exception as e:
                msg = f"🎯 <b>رادار السوق</b>\n\n⚠️ حدث خطأ غير متوقع: <code>{str(e)}</code>"
            
            await query.edit_message_text(msg, parse_mode='HTML', reply_markup=keyboards.back_kb('back_main'))

        elif data == 'support_renew':
            days = _days_remaining(user)
            expiry_str = user.expiry_date.strftime("%Y-%m-%d") if user.expiry_date else "غير محدد"
            sub_badge = _subscription_badge(user)
            
            msg = (
                f"<b>📞 مركز الدعم والتجديد</b>\n"
                f"{'━' * 28}\n\n"
                f"👤 <b>المستخدم:</b> {user.first_name}\n"
                f"🆔 <b>المعرف:</b> <code>{user.telegram_id}</code>\n\n"
                f"📅 <b>حالة الاشتراك:</b> {sub_badge}\n"
                f"⏳ <b>تاريخ الانتهاء:</b> <code>{expiry_str}</code>\n"
                f"🕒 <b>الأيام المتبقية:</b> <code>{days} يوم</code>\n\n"
                f"{'━' * 28}\n"
                f"💡 <i>للتجديد أو طلب الدعم الفني، يرجى استخدام الأزرار أدناه للتواصل مع الإدارة مباشرة.</i>"
            )
            await query.edit_message_text(msg, parse_mode='HTML', reply_markup=keyboards.support_kb(ADMIN_TELEGRAM_LINK))

        elif data == 'referral_system':
            bot_username = (await context.bot.get_me()).username
            ref_link = f"https://t.me/{bot_username}?start={user_id}"
            
            msg = (
                f"<b>🎁 نظام الإحالة (Referral System)</b>\n"
                f"{'━' * 28}\n\n"
                f"شارك رابط الإحالة الخاص بك مع أصدقائك واحصل على <b>يوم مجاني (24 ساعة)</b> تضاف لاشتراكك تلقائياً عن كل عضو جديد ينضم عبر رابطك <b>ويقوم بربط الـ API الخاص به بنجاح!</b> 🚀\n\n"
                f"📊 <b>إحصائياتك:</b>\n"
                f"  ├ عدد الإحالات: <code>{user.referral_count}</code> عضو\n"
                f"  └ المكافأة: <code>تُمنح عند تفعيل الـ API ✅</code>\n\n"
                f"🔗 <b>رابط الإحالة الخاص بك:</b>\n"
                f"<code>{ref_link}</code>\n\n"
                f"{'━' * 28}\n"
                f"💡 <i>قم بنسخ الرابط ومشاركته الآن لزيادة مدة اشتراكك مجاناً!</i>"
            )
            await query.edit_message_text(msg, parse_mode='HTML', reply_markup=keyboards.back_kb('back_main'))

        elif data == 'setup_api':
            await query.edit_message_text("🔑 <b>ربط الـ API</b>\n\nاختر المنصة التي تريد ربطها بحسابك:", parse_mode='HTML', reply_markup=keyboards.api_setup_kb())

        elif data.startswith('api_select_'):
            exch = data.replace('api_select_', '')
            user.exchange = exch
            db.commit()
            context.user_data['action'] = 'entering_api_key'
            context.user_data['exchange'] = exch
            await query.edit_message_text(f"🏦 <b>منصة {exch}</b>\n\nالخطوة 1/2: أرسل الآن <b>API Key</b> الخاص بك:", parse_mode='HTML', reply_markup=keyboards.back_kb('setup_api'))

        elif data in ('trading_settings', 'trading_settings_back'):
            await query.edit_message_text(f"<b>⚙️ إعدادات المحرك</b>\n{'━' * 26}\n\n🏦 المنصة: <code>{user.exchange or 'MEXC'}</code>\n⚙️ الحالة: {'🔴 متوقف' if user.is_frozen else '🟢 يعمل'}", parse_mode='HTML', reply_markup=keyboards.trading_settings_kb(user.is_frozen, user.trading_mode, user.exchange or "MEXC"))

        elif data == 'toggle_user_freeze':
            user.is_frozen = not user.is_frozen
            db.commit()
            await query.edit_message_text(f"✅ تم تحديث حالة المحرك: {'🔴 متوقف' if user.is_frozen else '🟢 يعمل'}", parse_mode='HTML', reply_markup=keyboards.trading_settings_kb(user.is_frozen, user.trading_mode, user.exchange or "MEXC"))

        elif data == 'toggle_trading_mode':
            user.trading_mode = "FUTURES" if user.trading_mode == "SPOT" else "SPOT"
            db.commit()
            await query.edit_message_text(f"✅ تم تغيير النمط إلى: <b>{user.trading_mode}</b>", parse_mode='HTML', reply_markup=keyboards.trading_settings_kb(user.is_frozen, user.trading_mode, user.exchange or "MEXC"))

        elif data == 'toggle_exchange':
            user.exchange = "BYBIT" if user.exchange == "MEXC" else "MEXC"
            db.commit()
            await query.edit_message_text(f"✅ تم تغيير المنصة إلى: <b>{user.exchange}</b>", parse_mode='HTML', reply_markup=keyboards.trading_settings_kb(user.is_frozen, user.trading_mode, user.exchange or "MEXC"))

        elif data == 'exclude_assets':
            await query.edit_message_text("🪙 <b>استثناء العملات</b>\n\nاختر العملات التي تريد إيقاف التداول عليها:", parse_mode='HTML', reply_markup=keyboards.exclude_assets_kb(user.disabled_coins))

        elif data.startswith('toggle_asset_'):
            # تحسين: التعامل مع الأسماء بشكل أكثر مرونة لضمان عمل الاستثناء
            asset_raw = data.replace('toggle_asset_', '')
            asset_full = asset_raw.replace('USDT', '/USDT')
            
            disabled = [c for c in user.disabled_coins.split(",") if c] if user.disabled_coins else []
            
            # التحقق من كلا التنسيقين (بفاصلة وبدون)
            if asset_full in disabled:
                disabled.remove(asset_full)
            elif asset_raw in disabled:
                disabled.remove(asset_raw)
            else:
                disabled.append(asset_full)
                disabled.append(asset_raw) # إضافة كلا التنسيقين لضمان الفلترة
                
            user.disabled_coins = ",".join(list(set(disabled))) # إزالة التكرار
            db.commit()
            await query.edit_message_reply_markup(reply_markup=keyboards.exclude_assets_kb(user.disabled_coins))

        # ── لوحة تحكم الأدمن ──────────────────────────────────
        elif data == 'admin_panel' and is_admin:
            total_users = db.query(User).count()
            active_trades = db.query(ActiveTrade).count()
            await query.edit_message_text(f"<b>👑 لوحة تحكم الأدمن</b>\n\n👥 الأعضاء: <code>{total_users}</code>\n📈 صفقات: <code>{active_trades}</code>", parse_mode='HTML', reply_markup=keyboards.admin_kb(settings.is_global_active, total_users, active_trades))

        elif data == 'active_trades_stats' and is_admin:
            open_trades = db.query(ActiveTrade).all()
            if open_trades:
                msg = "<b>📈 الصفقات المفتوحة (جميع الأعضاء)</b>\n" + "━" * 28 + "\n\n"
                for t in open_trades:
                    msg += f"👤 <code>{t.user_id}</code> | {t.coin} | دخول: <code>{t.entry_price:.4f}</code> | المنصة: <code>{t.exchange}</code>\n"
            else:
                msg = "<b>📈 الصفقات المفتوحة</b>\n\n<i>لا توجد صفقات مفتوحة حالياً.</i>"
            await query.edit_message_text(msg, parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data == 'global_stats' and is_admin:
            users = db.query(User).all()
            msg = "<b>👥 قائمة الأعضاء المشتركين:</b>\n\n"
            for u in users:
                status = "✅" if u.is_vip else "❌"
                msg += f"{status} <code>{u.telegram_id}</code> | {u.first_name}\n"
            msg += "\nاضغط على ID العضو للبحث عنه وإدارته."
            await query.edit_message_text(msg, parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data == 'toggle_global_status' and is_admin:
            settings.is_global_active = not settings.is_global_active
            db.commit()
            total_users = db.query(User).count()
            active_trades = db.query(ActiveTrade).count()
            await query.edit_message_text(f"✅ تم تحديث حالة البوت كلياً: {'🟢 يعمل' if settings.is_global_active else '🔴 متوقف'}", parse_mode='HTML', reply_markup=keyboards.admin_kb(settings.is_global_active, total_users, active_trades))

        elif data.startswith('ban_') and is_admin:
            tid = data.replace('ban_', '')
            target = db.query(User).filter(User.telegram_id == tid).first()
            if target:
                target.is_banned = not target.is_banned
                db.commit()
                await query.edit_message_text(f"✅ تم {'حظر' if target.is_banned else 'إلغاء حظر'} العضو <code>{tid}</code>.", parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data.startswith('frz_') and is_admin:
            tid = data.replace('frz_', '')
            target = db.query(User).filter(User.telegram_id == tid).first()
            if target:
                target.is_frozen = not target.is_frozen
                db.commit()
                await query.edit_message_text(f"✅ تم {'تجميد' if target.is_frozen else 'إلغاء تجميد'} تداول العضو <code>{tid}</code>.", parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data.startswith('unv_') and is_admin:
            tid = data.replace('unv_', '')
            target = db.query(User).filter(User.telegram_id == tid).first()
            if target:
                target.is_vip = False
                target.expiry_date = datetime.utcnow()
                db.commit()
                await query.edit_message_text(f"✅ تم إلغاء تفعيل VIP للعضو <code>{tid}</code>.", parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data == 'add_user_id' and is_admin:
            context.user_data['action'] = 'adding_user'
            await query.edit_message_text("➕ <b>إضافة عضو جديد</b>\n\nأرسل الآن معرف التيلجرام (Telegram ID) للعضو الذي تريد إضافته:", parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data == 'search_user' and is_admin:
            context.user_data['action'] = 'searching_user'
            await query.edit_message_text("🔍 <b>بحث عن عضو</b>\n\nأرسل معرف التيلجرام (ID) للبحث عنه:", parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data == 'broadcast' and is_admin:
            context.user_data['action'] = 'broadcasting'
            await query.edit_message_text("📢 <b>إرسال إشعار للجميع</b>\n\nأرسل نص الرسالة التي تريد إرسالها لجميع المشتركين:", parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))

        elif data.startswith('act_') and is_admin:
            parts = data.split('_')
            tid, days = parts[1], int(parts[2])
            target = db.query(User).filter(User.telegram_id == tid).first()
            if target:
                target.is_vip = True
                target.expiry_date = datetime.utcnow() + timedelta(days=days)
                target.notified_24h = False
                db.commit()
                await query.edit_message_text(f"✅ تم تفعيل العضو <code>{tid}</code> لمدة {days} يوم.", parse_mode='HTML', reply_markup=keyboards.back_kb('admin_panel'))
                try: await context.bot.send_message(tid, f"🎉 تم تفعيل اشتراكك في FIKO_BOT لمدة {days} يوم.", parse_mode='HTML')
                except: pass

        elif data.startswith('manage_user_') and is_admin:
            tid = data.replace('manage_user_', '')
            target = db.query(User).filter(User.telegram_id == tid).first()
            if target:
                msg = f"<b>👤 بيانات العضو</b>\n{'━' * 26}\n\nالاسم: {target.first_name}\n🆔 ID: <code>{tid}</code>\n📅 الاشتراك: {_subscription_badge(target)}"
                await query.edit_message_text(msg, parse_mode='HTML', reply_markup=keyboards.manage_user_kb(tid, target.is_banned, target.is_frozen))

    except Exception as e: print(f"Error: {e}")
    finally: db.close()

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    action = context.user_data.get('action')
    if not action: return
    db = SessionLocal()
    is_admin = (user_id == str(ADMIN_ID))
    try:
        text = update.message.text.strip()
        if is_admin and action == 'adding_user':
            target = db.query(User).filter(User.telegram_id == text).first()
            if not target:
                target = User(telegram_id=text, first_name=f"User_{text}", expiry_date=datetime.utcnow())
                db.add(target)
                db.commit()
            context.user_data['action'] = None
            await update.message.reply_text(f"👤 <b>بيانات العضو</b>\n\nID: <code>{text}</code>", parse_mode='HTML', reply_markup=keyboards.manage_user_kb(text, target.is_banned, target.is_frozen))
        elif is_admin and action == 'searching_user':
            target = db.query(User).filter(User.telegram_id == text).first()
            context.user_data['action'] = None
            if target: await update.message.reply_text(f"👤 <b>بيانات العضو</b>\n\nID: <code>{text}</code>", parse_mode='HTML', reply_markup=keyboards.manage_user_kb(text, target.is_banned, target.is_frozen))
            else: await update.message.reply_text("❌ لم يتم العثور على العضو.")
        elif is_admin and action == 'broadcasting':
            users = db.query(User).all()
            for u in users:
                try: await context.bot.send_message(u.telegram_id, f"📢 <b>رسالة من الإدارة:</b>\n\n{text}", parse_mode='HTML')
                except: pass
            context.user_data['action'] = None
            await update.message.reply_text("✅ تم الإرسال للجميع.")
        
        elif action == 'entering_api_key':
            user = db.query(User).filter(User.telegram_id == user_id).first()
            if user:
                context.user_data['temp_api_key'] = text
                context.user_data['action'] = 'entering_api_secret'
                await update.message.reply_text(f"✅ تم استلام <b>API Key</b>.\n\nالخطوة 2/2: أرسل الآن <b>API Secret</b> الخاص بك:", parse_mode='HTML')
            else:
                await update.message.reply_text("❌ حدث خطأ، يرجى المحاولة مرة أخرى من القائمة الرئيسية.")

        elif action == 'entering_api_secret':
            user = db.query(User).filter(User.telegram_id == user_id).first()
            if user:
                api_key = context.user_data.get('temp_api_key')
                api_secret = text
                
                await update.message.reply_text("⏳ جاري التحقق من صحة المفاتيح والاتصال بالمنصة...")
                
                try:
                    # إنشاء كائن مؤقت للتحقق
                    import ccxt
                    exch_name = (user.exchange or "MEXC").upper()
                    mode = (user.trading_mode or "SPOT").lower()
                    
                    params = {
                        'apiKey': api_key,
                        'secret': api_secret,
                        'enableRateLimit': True,
                    }
                    
                    if exch_name == "BYBIT":
                        params['options'] = {'defaultType': 'linear' if mode == 'futures' else 'spot'}
                        exchange = ccxt.bybit(params)
                    else:
                        params['options'] = {'defaultType': mode}
                        exchange = ccxt.mexc(params)
                    
                    # محاولة جلب الرصيد للتحقق من الاتصال
                    balance_data = exchange.fetch_balance()
                    total_usdt = balance_data['total'].get('USDT', 0.0)
                    
                    # إذا نجح الاتصال، نقوم بالحفظ النهائي في قاعدة البيانات
                    user.api_key = api_key
                    user.api_secret = api_secret
                    user.current_balance = total_usdt
                    db.commit()
                    
                    status_msg = f"✅ <b>تم ربط الـ API بنجاح!</b>\n\n💰 الرصيد الحالي: <code>{total_usdt:.2f} USDT</code>\n"
                    
                    # --- منطق مكافأة الإحالة ---
                    if user.referred_by and not user.referral_reward_paid:
                        referrer = db.query(User).filter(User.telegram_id == user.referred_by).first()
                        if referrer:
                            now = datetime.utcnow()
                            current_expiry = referrer.expiry_date if referrer.expiry_date and referrer.expiry_date > now else now
                            referrer.expiry_date = current_expiry + timedelta(days=1)
                            user.referral_reward_paid = True
                            db.commit()
                            try:
                                await context.bot.send_message(
                                    user.referred_by,
                                    f"🎁 <b>مكافأة إحالة نشطة!</b>\n\n👤 قام العضو <code>{user.first_name}</code> بربط الـ API بنجاح.\n⏳ تم إضافة <b>يوم مجاني</b> لاشتراكك.",
                                    parse_mode='HTML'
                                )
                            except: pass
                    
                    if total_usdt < 1.0:
                        status_msg += "⚠️ الرصيد منخفض جداً. سيعمل البوت في <b>وضع الإشارات فقط</b>."
                    else:
                        status_msg += "🚀 الرصيد كافٍ. سيبدأ المحرك بالتداول الحقيقي."
                    
                    context.user_data['action'] = None
                    context.user_data.pop('temp_api_key', None)
                    await update.message.reply_text(status_msg, parse_mode='HTML', reply_markup=keyboards.main_kb(user_id, is_admin))
                    
                except Exception as e:
                    print(f"API Validation Error: {e}")
                    await update.message.reply_text(f"❌ <b>فشل الاتصال بالمنصة!</b>\n\nالسبب: مفاتيح API غير صالحة أو لا تملك صلاحيات (Fetch Balance).\n\nيرجى التأكد من المفاتيح والمحاولة مرة أخرى.", parse_mode='HTML', reply_markup=keyboards.api_setup_kb())
            else:
                await update.message.reply_text("❌ حدث خطأ، يرجى المحاولة مرة أخرى.")
    except Exception as e: print(f"Error: {e}")
    finally: db.close()
