# main.py — ICS Trading Bot v14
# ============================================================
# نقطة الدخول الرئيسية للبوت
# يشغّل محرك التداول ومدير الاشتراكات في خيوط مستقلة
# ============================================================

import threading
import asyncio
import logging
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, filters
)
from database import Base, engine, SessionLocal, BotSettings
from handlers import start, handle_callback, handle_message
from trading_engine import execute_trades
from subscription_manager import subscription_loop
from config import TOKEN

# ── إعداد نظام السجلات (Logging) ───────────────────────────
logging.basicConfig(
    format  = '%(asctime)s | %(levelname)s | %(name)s | %(message)s',
    level   = logging.INFO,
    handlers = [
        logging.StreamHandler(),
        logging.FileHandler('bot.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)

# ── إنشاء جداول قاعدة البيانات ─────────────────────────────
logger.info("🗄️ إنشاء جداول قاعدة البيانات...")
Base.metadata.create_all(engine)

# ── تحديث جداول قاعدة البيانات (إضافة أعمدة جديدة) ──────────
from sqlalchemy import text
db = SessionLocal()
try:
    # إضافة أعمدة الإحالة إذا لم تكن موجودة (متوافق مع PostgreSQL)
    # نستخدم محاولة فردية لكل عمود لتجنب توقف العملية بالكامل
    columns = [
        ("referred_by", "VARCHAR(255)"),
        ("referral_count", "INTEGER DEFAULT 0"),
        ("referral_reward_paid", "BOOLEAN DEFAULT FALSE")
    ]
    for col_name, col_type in columns:
        try:
            db.execute(text(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {col_name} {col_type};"))
            db.commit()
        except Exception as e:
            db.rollback()
            # إذا فشل IF NOT EXISTS (في بعض إصدارات Postgres القديمة)، نحاول الطريقة التقليدية
            try:
                db.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_type};"))
                db.commit()
            except:
                db.rollback()
    
    logger.info("✅ تم فحص وتحديث جداول قاعدة البيانات")
except Exception as e:
    logger.warning(f"⚠️ تحذير عام عند تحديث الجداول: {e}")
    db.rollback()
finally:
    db.close()

# ── إعداد الإعدادات الافتراضية ──────────────────────────────
db = SessionLocal()
if not db.query(BotSettings).first():
    db.add(BotSettings(is_global_active=True))
    db.commit()
    logger.info("✅ تم إنشاء إعدادات البوت الافتراضية")
db.close()

# ── بناء تطبيق التيلجرام ────────────────────────────────────
application = Application.builder().token(TOKEN).build()

# ── إضافة المعالجات ─────────────────────────────────────────
application.add_handler(CommandHandler("start", start))
application.add_handler(CallbackQueryHandler(handle_callback))
application.add_handler(MessageHandler(
    filters.TEXT & ~filters.COMMAND, handle_message
))


# ============================================================
# تشغيل محرك التداول في خيط مستقل
# ============================================================
def _run_trading_engine():
    """يشغّل محرك التداول في event loop مستقل."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(execute_trades(application))
    except Exception as e:
        logger.error(f"❌ توقف محرك التداول: {e}")
    finally:
        loop.close()


# ============================================================
# تشغيل مدير الاشتراكات في خيط مستقل
# ============================================================
def _run_subscription_manager():
    """يشغّل مدير الاشتراكات في event loop مستقل."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(subscription_loop(application))
    except Exception as e:
        logger.error(f"❌ توقف مدير الاشتراكات: {e}")
    finally:
        loop.close()


# ============================================================
# نقطة الانطلاق
# ============================================================
if __name__ == "__main__":
    logger.info("=" * 50)
    logger.info("🚀 ICS Trading Bot v14 — بدء التشغيل")
    logger.info("=" * 50)

    # تشغيل محرك التداول في خيط مستقل (daemon)
    trading_thread = threading.Thread(
        target = _run_trading_engine,
        daemon = True,
        name   = "TradingEngine"
    )
    trading_thread.start()
    logger.info("✅ محرك التداول يعمل في خيط مستقل")

    # تشغيل مدير الاشتراكات في خيط مستقل (daemon)
    subscription_thread = threading.Thread(
        target = _run_subscription_manager,
        daemon = True,
        name   = "SubscriptionManager"
    )
    subscription_thread.start()
    logger.info("✅ مدير الاشتراكات يعمل في خيط مستقل")

    # تشغيل بوت التيلجرام (الخيط الرئيسي)
    logger.info("✅ بوت التيلجرام جاهز — يستقبل الأوامر الآن")
    logger.info("=" * 50)
    application.run_polling(drop_pending_updates=True)
