# config.py — FIKO_BOT v14
# ============================================================
# إعدادات البوت الرئيسية — FIKO_BOT
# ============================================================

# --- بيانات التيلجرام ---
TOKEN = "8634902785:AAHdtHZkwSpUcjTJn2FGlz5UY8FtGIV4Hfg"
ADMIN_ID = "6798622376"
ADMIN_TELEGRAM_LINK = "https://t.me/zitrolen"  # رابط الأدمن للتجديد

# --- قاعدة البيانات (Neon Postgres) ---
# تم تحديث الرابط لضمان الاتصال المستقر مع psycopg2
# يدعم متغيرات البيئة (Environment Variables) على WispByte
import os
DB_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://neondb_owner:npg_m1rPzODkN9ya@ep-blue-king-adxqduv2-pooler.c-2.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
)

# تحويل postgresql:// إلى postgresql+psycopg2:// إذا لزم الأمر
if DB_URL.startswith("postgresql://"):
    DB_URL = DB_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

# --- المنصات المدعومة ---
SUPPORTED_EXCHANGES = ["MEXC", "BYBIT"]

# --- عملات التداول ---
AVAILABLE_COINS = ["SOL/USDT", "BNB/USDT", "ETH/USDT", "FLOKI/USDT", "XAU/USDT", "XAG/USDT"]

# --- أنماط التداول ---
TRADING_MODES = ["SPOT", "FUTURES"]

# --- إعدادات الاستراتيجية ---
MIN_SCORE_ENTRY = 61          # الحد الأدنى للسكور للدخول (الفلتر الذهبي)
MIN_SCORE_AFTER_LOSS = 75     # الحد الأدنى للسكور بعد خسارة (24 ساعة)
COOLDOWN_HOURS_COIN = 6       # ساعات تجميد العملة بعد الخسارة
COOLDOWN_HOURS_SCORE = 24     # ساعات رفع معيار السكور بعد الخسارة
LOSS_ALLOCATION_PENALTY = 0.5 # نسبة تخفيض الحجم بعد الخسارة (50%)
SCAN_INTERVAL = 60            # فترة الفحص بالثواني
MAX_OPEN_TRADES = 2           # الحد الأقصى للصفقات المفتوحة لكل مستخدم
TRIAL_DAYS = 0                # تم إلغاء التجربة التلقائية (تفعيل يدوي من الأدمن)
