# subscription_manager.py — ICS Trading Bot v14
# ============================================================
# نظام إدارة الاشتراكات والتنبيهات التلقائية
# يعمل في خلفية مستقلة كل 60 دقيقة
# ============================================================

import asyncio
from datetime import datetime, timedelta
from database import SessionLocal, User
from config   import ADMIN_ID, ADMIN_TELEGRAM_LINK


# ============================================================
# الحلقة الرئيسية لمدير الاشتراكات
# ============================================================
async def subscription_loop(app):
    """
    يعمل في خيط مستقل كل ساعة ويقوم بـ:
    1. إرسال تنبيه قبل 24 ساعة من انتهاء الاشتراك (للأعضاء فقط).
    2. إيقاف التداول تلقائياً عند انتهاء الاشتراك (للأعضاء فقط).
    3. تنظيف سجلات التبريد المنتهية.
    """
    print("📅 مدير الاشتراكات يعمل الآن...")

    while True:
        await asyncio.sleep(3600)  # فحص كل ساعة
        db = SessionLocal()
        try:
            now = datetime.utcnow()

            # ── تنبيه 24 ساعة قبل الانتهاء (للأعضاء فقط) ───────────
            # الأدمن مستثنى من هذا الفحص (اشتراك دائم)
            users_expiring_soon = db.query(User).filter(
                User.telegram_id     != str(ADMIN_ID), # استثناء الأدمن
                User.is_vip          == True,
                User.is_banned       == False,
                User.notified_24h    == False,
                User.expiry_date     != None,
                User.expiry_date     <= now + timedelta(hours=25),
                User.expiry_date     >  now
            ).all()

            for user in users_expiring_soon:
                try:
                    msg = (
                        f"<b>⚠️ تنبيه مهم — اشتراكك ينتهي غداً!</b>\n"
                        f"{'━' * 30}\n\n"
                        f"مرحباً <b>{user.first_name}</b>،\n\n"
                        f"اشتراكك في <b>نظام التداول الخارق</b> سينتهي خلال <b>24 ساعة</b>.\n\n"
                        f"⚠️ عند انتهاء الاشتراك:\n"
                        f"  • سيتوقف المحرك الذكي عن العمل.\n"
                        f"  • لن تُفتح صفقات جديدة.\n\n"
                        f"للتجديد والاستمرار في التداول، تواصل مع الأدمن الآن 👇"
                    )
                    await app.bot.send_message(
                        chat_id    = user.telegram_id,
                        text       = msg,
                        parse_mode = 'HTML',
                        reply_markup = _renew_button()
                    )
                    user.notified_24h = True
                    db.commit()
                    print(f"📩 تم إرسال تنبيه 24 ساعة لـ {user.first_name}")
                except Exception as e:
                    print(f"⚠️ فشل إرسال تنبيه لـ {user.first_name}: {e}")

            # ── إيقاف التداول عند انتهاء الاشتراك (للأعضاء فقط) ───────────
            users_expired = db.query(User).filter(
                User.telegram_id != str(ADMIN_ID), # استثناء الأدمن
                User.is_vip      == True,
                User.expiry_date != None,
                User.expiry_date <= now
            ).all()

            for user in users_expired:
                user.is_vip    = False
                user.is_frozen = True
                db.commit()
                try:
                    msg = (
                        f"<b>🔴 انتهى اشتراكك</b>\n"
                        f"{'━' * 26}\n\n"
                        f"مرحباً <b>{user.first_name}</b>،\n\n"
                        f"انتهى اشتراكك في <b>نظام التداول الخارق</b>.\n"
                        f"تم إيقاف المحرك الذكي مؤقتاً.\n\n"
                        f"للتجديد والعودة للتداول، تواصل مع الأدمن 👇"
                    )
                    await app.bot.send_message(
                        chat_id    = user.telegram_id,
                        text       = msg,
                        parse_mode = 'HTML',
                        reply_markup = _renew_button()
                    )
                    print(f"🔴 تم إيقاف اشتراك {user.first_name}")
                except Exception as e:
                    print(f"⚠️ فشل إرسال إشعار انتهاء لـ {user.first_name}: {e}")

            # ── تنظيف سجلات التبريد المنتهية ─────────────────
            from database import CoinCooldown
            expired_cooldowns = db.query(CoinCooldown).filter(
                CoinCooldown.cooldown_until <= now
            ).all()
            for c in expired_cooldowns:
                db.delete(c)
            if expired_cooldowns:
                db.commit()
                print(f"🧹 تم حذف {len(expired_cooldowns)} سجل تبريد منتهي")

            # ── إعادة ضبط عقوبات التعلم الذاتي المنتهية ──────
            users_with_penalty = db.query(User).filter(
                User.allocation_penalty_active == True,
                User.allocation_penalty_until  <= now
            ).all()
            for user in users_with_penalty:
                user.allocation_penalty_active = False
                print(f"✅ انتهت عقوبة التخفيض لـ {user.first_name}")
            if users_with_penalty:
                db.commit()

        except Exception as e:
            print(f"⚠️ خطأ في مدير الاشتراكات: {e}")
        finally:
            db.close()


def _renew_button():
    """يعيد زر التجديد المرتبط برابط الأدمن."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📲 تواصل مع الأدمن للتجديد", url=ADMIN_TELEGRAM_LINK)]
    ])
