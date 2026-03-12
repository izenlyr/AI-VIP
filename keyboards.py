# keyboards.py — FIKO_BOT v14
# ============================================================
# لوحات المفاتيح التفاعلية (Inline Keyboards)
# ============================================================

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

ALLOWED_ASSETS = ["SOL/USDT", "BNB/USDT", "ETH/USDT", "FLOKI/USDT", "XAU/USDT", "XAG/USDT"]
ASSET_EMOJIS   = {
    "SOL/USDT": "🌟", 
    "BNB/USDT": "🟡", 
    "ETH/USDT": "💎", 
    "FLOKI/USDT": "🐕", 
    "XAU/USDT": "🥇 الذهب", 
    "XAG/USDT": "🥈 الفضة"
}


# ============================================================
# الواجهة الرئيسية (Dashboard v14)
# ============================================================
def main_kb(user_id: str, is_admin: bool = False) -> InlineKeyboardMarkup:
    kb = [
        [
            InlineKeyboardButton("📊 مركز التحكم (P&L)", callback_data='account_stats'),
            InlineKeyboardButton("🎯 رادار السوق",        callback_data='market_radar'),
        ],
        [
            InlineKeyboardButton("⚙️ إعدادات المحرك",    callback_data='trading_settings'),
            InlineKeyboardButton("🔑 ربط الـ API",        callback_data='setup_api'),
        ],
        [
            InlineKeyboardButton("📞 الدعم والتجديد",     callback_data='support_renew'),
        ],
    ]
    if is_admin:
        kb.append([InlineKeyboardButton("👑 لوحة تحكم الأدمن", callback_data='admin_panel')])
    return InlineKeyboardMarkup(kb)


# ============================================================
# لوحة إعدادات المحرك
# ============================================================
def trading_settings_kb(is_frozen: bool, trading_mode: str, exchange: str) -> InlineKeyboardMarkup:
    status_btn  = "🟢 تشغيل المحرك" if is_frozen else "🔴 إيقاف المحرك"
    mode_icon   = "🔵" if trading_mode == "SPOT" else "🟣"
    mode_btn    = f"{mode_icon} النمط: {trading_mode} ← تغيير"
    exch_icon   = "🏦"
    exch_btn    = f"{exch_icon} المنصة: {exchange} ← تغيير"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(status_btn,  callback_data='toggle_user_freeze')],
        [InlineKeyboardButton(mode_btn,    callback_data='toggle_trading_mode')],
        [InlineKeyboardButton(exch_btn,    callback_data='toggle_exchange')],
        [InlineKeyboardButton("🪙 استثناء عملات", callback_data='exclude_assets')],
        [InlineKeyboardButton("⬅️ رجوع",   callback_data='back_main')],
    ])


# ============================================================
# لوحة ربط الـ API (اختيار المنصة أولاً)
# ============================================================
def api_setup_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🏦 ربط MEXC",  callback_data='api_select_MEXC'),
            InlineKeyboardButton("🏦 ربط Bybit", callback_data='api_select_BYBIT'),
        ],
        [InlineKeyboardButton("⬅️ رجوع", callback_data='back_main')],
    ])


# ============================================================
# لوحة استثناء العملات
# ============================================================
def exclude_assets_kb(disabled_assets_str: str) -> InlineKeyboardMarkup:
    disabled_list = disabled_assets_str.split(",") if disabled_assets_str else []
    kb = []
    for asset in ALLOWED_ASSETS:
        emoji  = ASSET_EMOJIS.get(asset, "🪙")
        status = "❌ موقوفة" if asset in disabled_list else "✅ نشطة"
        kb.append([InlineKeyboardButton(
            f"{emoji} {asset}  {status}",
            callback_data=f"toggle_asset_{asset.replace('/', '')}"
        )])
    kb.append([InlineKeyboardButton("⬅️ رجوع", callback_data='trading_settings_back')])
    return InlineKeyboardMarkup(kb)


# ============================================================
# لوحة الدعم والتجديد الاحترافية
# ============================================================
def support_kb(admin_link: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("💳 تجديد الاشتراك", url=admin_link),
            InlineKeyboardButton("🛠️ الدعم الفني", url=admin_link),
        ],
        [
            InlineKeyboardButton("🎁 نظام الإحالة", callback_data='referral_system'),
            InlineKeyboardButton("⚠️ إبلاغ عن مشكلة", url=admin_link),
        ],
        [
            InlineKeyboardButton("📢 قناة التحديثات", url="https://t.me/zitrolen"),
        ],
        [InlineKeyboardButton("⬅️ رجوع للقائمة الرئيسية", callback_data='back_main')],
    ])


# ============================================================
# لوحة تحكم الأدمن
# ============================================================
def admin_kb(is_active: bool, total_users: int, active_trades: int) -> InlineKeyboardMarkup:
    status_btn = "🔴 إيقاف البوت كلياً" if is_active else "🟢 تشغيل البوت كلياً"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(status_btn, callback_data='toggle_global_status')],
        [
            InlineKeyboardButton(f"👥 الأعضاء: {total_users}", callback_data='global_stats'),
            InlineKeyboardButton(f"📈 صفقات: {active_trades}", callback_data='active_trades_stats'),
        ],
        [
            InlineKeyboardButton("➕ إضافة عضو",   callback_data='add_user_id'),
            InlineKeyboardButton("🔍 بحث عن عضو",  callback_data='search_user'),
        ],
        [InlineKeyboardButton("📢 إرسال إشعار للجميع", callback_data='broadcast')],
        [InlineKeyboardButton("📊 إحصائيات تفصيلية",   callback_data='global_stats')],
        [InlineKeyboardButton("⬅️ رجوع",               callback_data='back_main')],
    ])


# ============================================================
# لوحة إدارة عضو (للأدمن)
# ============================================================
def manage_user_kb(target_id: str, is_banned: bool, is_frozen: bool) -> InlineKeyboardMarkup:
    ban_btn  = "🔓 إلغاء الحظر"  if is_banned  else "🚫 حظر العضو"
    frz_btn  = "🟢 إلغاء التجميد" if is_frozen  else "🧊 تجميد التداول"
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ تفعيل 7 أيام",  callback_data=f"act_{target_id}_7"),
            InlineKeyboardButton("✅ تفعيل 30 يوم",  callback_data=f"act_{target_id}_30"),
        ],
        [
            InlineKeyboardButton(frz_btn, callback_data=f"frz_{target_id}"),
            InlineKeyboardButton(ban_btn, callback_data=f"ban_{target_id}"),
        ],
        [InlineKeyboardButton("🔴 إلغاء التفعيل (VIP)", callback_data=f"unv_{target_id}")],
        [InlineKeyboardButton("⬅️ رجوع للوحة الأدمن",   callback_data='admin_panel')],
    ])


# ============================================================
# زر الرجوع البسيط
# ============================================================
def back_kb(target: str = 'back_main') -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ رجوع", callback_data=target)]
    ])
