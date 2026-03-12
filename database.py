# database.py — ICS Trading Bot v14
# ============================================================
# نماذج قاعدة البيانات — Neon Postgres عبر SQLAlchemy
# ============================================================

from sqlalchemy import (
    create_engine, Column, Integer, String, Float,
    Boolean, DateTime, Text, JSON
)
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
from config import DB_URL

Base = declarative_base()

# --- الاتصال بقاعدة البيانات ---
# يستخدم Neon Postgres في الإنتاج، أو SQLite محلياً للتطوير
try:
    # [v14.4] تحسين إعدادات الاتصال لضمان الاستقرار مع Neon Postgres على WispByte
    engine = create_engine(
        DB_URL,
        pool_size=5,          # تقليل الحجم لتجنب تجاوز حدود الاتصالات في الخطط المجانية
        max_overflow=10,      # السماح بفيض محدود
        pool_pre_ping=True,   # فحص الاتصال قبل كل استعلام (هام جداً للاستضافات)
        pool_recycle=300,     # إعادة تدوير كل 5 دقائق
        pool_timeout=30,      # مهلة انتظار الاتصال
        connect_args={
            "sslmode": "require",
            "connect_timeout": 15,
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 5
        } if "postgresql" in DB_URL else {}
    )
except Exception as e:
    print(f"⚠️ فشل الاتصال بقاعدة البيانات البعيدة: {e}")
    # fallback محلي للتطوير
    engine = create_engine("sqlite:///bot_db.db", echo=False)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


# ============================================================
# جدول المستخدمين (Users)
# ============================================================
class User(Base):
    __tablename__ = "users"

    id              = Column(Integer, primary_key=True, index=True)
    telegram_id     = Column(String, unique=True, nullable=False, index=True)
    first_name      = Column(String, default="")
    username        = Column(String, nullable=True)

    # --- بيانات المنصة ---
    exchange        = Column(String, default="MEXC")   # "MEXC" أو "BYBIT"
    api_key         = Column(String, nullable=True)
    api_secret      = Column(String, nullable=True)
    trading_mode    = Column(String, default="SPOT")   # "SPOT" أو "FUTURES"

    # --- الرصيد والأرباح ---
    start_balance   = Column(Float, default=0.0)
    current_balance = Column(Float, default=0.0)
    total_profit    = Column(Float, default=0.0)

    # --- حالة الاشتراك ---
    is_vip          = Column(Boolean, default=False)
    expiry_date     = Column(DateTime, nullable=True)
    notified_24h    = Column(Boolean, default=False)   # هل تم إرسال تنبيه 24 ساعة؟

    # --- حالة التداول ---
    is_frozen       = Column(Boolean, default=False)   # إيقاف تداول خاص بالمستخدم
    is_banned       = Column(Boolean, default=False)   # حظر من المدير
    disabled_coins  = Column(String, default="")       # عملات مستثناة (مفصولة بفاصلة)

    # --- نظام التعلم الذاتي (Self-Learning) ---
    # رفع معيار السكور مؤقتاً بعد خسارة
    score_threshold_override    = Column(Float, default=0.0)
    score_override_until        = Column(DateTime, nullable=True)
    # تخفيض حجم الصفقة مؤقتاً بعد خسارة
    allocation_penalty_active   = Column(Boolean, default=False)
    allocation_penalty_until    = Column(DateTime, nullable=True)

    # --- إحصائيات التداول ---
    total_trades    = Column(Integer, default=0)
    winning_trades  = Column(Integer, default=0)
    losing_trades   = Column(Integer, default=0)

    # --- نظام الإحالة (Referral System) ---
    referred_by     = Column(String, nullable=True)    # ID الشخص الذي دعاه
    referral_count  = Column(Integer, default=0)       # عدد الأشخاص الذين دعاهم
    referral_reward_paid = Column(Boolean, default=False) # هل تم منح مكافأة لمن دعاه؟

    created_at      = Column(DateTime, default=datetime.utcnow)
    updated_at      = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# ============================================================
# جدول الصفقات النشطة (Active Trades)
# ============================================================
class ActiveTrade(Base):
    __tablename__ = "active_trades"

    id              = Column(Integer, primary_key=True, index=True)
    user_id         = Column(String, nullable=False, index=True)  # telegram_id
    exchange        = Column(String, default="MEXC")
    coin            = Column(String, nullable=False)
    trading_mode    = Column(String, default="SPOT")
    entry_price     = Column(Float, nullable=False)
    amount          = Column(Float, default=0.0)
    size_pct        = Column(Float, default=0.0)
    stop_loss_pct   = Column(Float, default=0.0)
    stop_loss_price = Column(Float, default=0.0)
    take_profit_price = Column(Float, default=0.0)
    highest_price   = Column(Float, default=0.0)
    leverage        = Column(Float, default=1.0)
    score_at_entry  = Column(Float, default=0.0)
    opened_at       = Column(DateTime, default=datetime.utcnow)


# ============================================================
# جدول سجل الصفقات (Trade History) — للتعلم الذاتي
# ============================================================
class TradeHistory(Base):
    __tablename__ = "trade_history"

    id              = Column(Integer, primary_key=True, index=True)
    user_id         = Column(String, nullable=False, index=True)
    exchange        = Column(String, default="MEXC")
    coin            = Column(String, nullable=False)
    trading_mode    = Column(String, default="SPOT")
    entry_price     = Column(Float, nullable=False)
    exit_price      = Column(Float, nullable=False)
    pnl_usdt        = Column(Float, default=0.0)
    pnl_pct         = Column(Float, default=0.0)
    exit_reason     = Column(String, default="")   # "STOP_LOSS", "TAKE_PROFIT", "TRAILING", "EMA_BREAK"
    score_at_entry  = Column(Float, default=0.0)
    # بصمة السوق عند الخسارة (للتعلم الذاتي)
    market_fingerprint = Column(JSON, nullable=True)
    opened_at       = Column(DateTime, nullable=True)
    closed_at       = Column(DateTime, default=datetime.utcnow)


# ============================================================
# جدول تبريد العملات (Coin Cooldowns) — للتعلم الذاتي
# ============================================================
class CoinCooldown(Base):
    __tablename__ = "coin_cooldowns"

    id              = Column(Integer, primary_key=True, index=True)
    user_id         = Column(String, nullable=False, index=True)
    coin            = Column(String, nullable=False)
    cooldown_until  = Column(DateTime, nullable=False)
    reason          = Column(String, default="STOP_LOSS")
    created_at      = Column(DateTime, default=datetime.utcnow)


# ============================================================
# جدول إعدادات البوت العامة (Bot Settings)
# ============================================================
class BotSettings(Base):
    __tablename__ = "settings"

    id                  = Column(Integer, primary_key=True)
    is_global_active    = Column(Boolean, default=True)
    maintenance_message = Column(Text, default="")
    total_broadcasts    = Column(Integer, default=0)
    created_at          = Column(DateTime, default=datetime.utcnow)


# ============================================================
# دالة مساعدة: الحصول على جلسة قاعدة البيانات
# ============================================================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
