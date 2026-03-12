# trading_engine.py — ICS Trading Bot v14
# ============================================================
# محرك التداول الاحترافي | استراتيجية PRO Trend Momentum
# يدعم منصتي MEXC و Bybit | فلتر الدخول الذهبي (61+)
# ============================================================

import ccxt
import asyncio
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from database import SessionLocal, User, ActiveTrade, TradeHistory, CoinCooldown, BotSettings
from config import (
    AVAILABLE_COINS, SCAN_INTERVAL, MAX_OPEN_TRADES,
    MIN_SCORE_ENTRY, MIN_SCORE_AFTER_LOSS,
    COOLDOWN_HOURS_COIN, COOLDOWN_HOURS_SCORE,
    LOSS_ALLOCATION_PENALTY
)

# ============================================================
# دالة تحويل الرموز لضمان التوافق مع المنصات
# ============================================================
def get_exchange_symbol(exchange_name: str, coin: str, mode: str = "SPOT") -> str:
    """
    [v14.2] تحول الرمز من التنسيق الموحد إلى التنسيق الخاص بالمنصة بناءً على اختبارات حية.
    """
    exch = exchange_name.upper()
    symbol = coin.upper()
    is_futures = mode.upper() == "FUTURES"

    # --- Bybit Symbol Mapping ---
    if exch == "BYBIT":
        if is_futures:
            if symbol == "XAU/USDT": return "XAUUSDT"
            if symbol == "XAG/USDT": return "XAGUSDT"
            if symbol == "FLOKI/USDT": return "1000FLOKIUSDT"
            return symbol.replace("/", "")
        else: # SPOT
            if symbol == "XAU/USDT": return "XAUT/USDT"
            if symbol == "XAG/USDT": return "XAG/USDT:USDT"
            if symbol == "FLOKI/USDT": return "FLOKI/USDT"
            return symbol

    # --- MEXC Symbol Mapping ---
    if exch == "MEXC":
        if is_futures:
            if symbol == "XAU/USDT": return "XAUT/USDT:USDT"
            if symbol == "XAG/USDT": return "XAG/USDT:USDT"
            return symbol.replace("/", "") + ":USDT"
        else: # SPOT
            if symbol == "XAU/USDT": return "GOLD(XAUT)/USDT"
            if symbol == "XAG/USDT": return "SILVER/USDT:USDT"
            return symbol

    return symbol

# ============================================================
# دالة بناء الاتصال بالمنصة (MEXC أو Bybit)
# ============================================================
def build_exchange(user: User):
    """
    يبني كائن ccxt للمنصة المختارة من قِبَل المستخدم.
    يدعم MEXC و Bybit مع ضبط نمط التداول (SPOT/FUTURES).
    """
    exchange_name = (user.exchange or "MEXC").upper()
    mode = (user.trading_mode or "SPOT").lower()

    common_params = {
        'apiKey': user.api_key,
        'secret': user.api_secret,
        'enableRateLimit': True,
    }

    if exchange_name == "BYBIT":
        common_params['options'] = {
            'defaultType': 'linear' if mode == 'futures' else 'spot',
        }
        exchange = ccxt.bybit(common_params)

    else:  # MEXC (الافتراضي)
        common_params['options'] = {
            'defaultType': mode,
        }
        exchange = ccxt.mexc(common_params)

    return exchange


# ============================================================
# حساب المؤشرات الفنية الكاملة
# ============================================================
def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    يحسب جميع المؤشرات الفنية المطلوبة:
    EMA20, EMA50, EMA200, RSI(14), Volume SMA(20), ATR(14)
    """
    close = df['close']
    high  = df['high']
    low   = df['low']

    # --- المتوسطات المتحركة الأسية ---
    df['ema20']  = close.ewm(span=20,  adjust=False).mean()
    df['ema50']  = close.ewm(span=50,  adjust=False).mean()
    df['ema200'] = close.ewm(span=200, adjust=False).mean()

    # --- مؤشر RSI (14 فترة) ---
    delta = close.diff()
    gain  = delta.where(delta > 0, 0.0).rolling(window=14).mean()
    loss  = (-delta.where(delta < 0, 0.0)).rolling(window=14).mean()
    rs    = gain / loss.replace(0, np.nan)
    df['rsi'] = 100 - (100 / (1 + rs))

    # --- متوسط حجم التداول (20 شمعة) ---
    df['vol_sma20'] = df['volume'].rolling(window=20).mean()

    # --- مؤشر ATR (14 فترة) لقياس التقلب ---
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low  - prev_close).abs()
    ], axis=1).max(axis=1)
    df['atr'] = tr.rolling(window=14).mean()

    return df


# ============================================================
# تحديد حالة السوق (Market Regime)
# ============================================================
def get_market_regime(df: pd.DataFrame) -> str:
    """
    يحدد حالة السوق:
    - TRENDING: سوق صاعد واضح (EMA20 > EMA50 > EMA200)
    - RANGE: سوق عرضي (فرق صغير بين EMA20 و EMA50)
    - CHAOTIC: سوق فوضوي (لا يصلح للتداول)
    """
    last = df.iloc[-1]
    ema20, ema50, ema200 = last['ema20'], last['ema50'], last['ema200']

    if ema20 > ema50 > ema200:
        return "TRENDING"
    elif abs(ema20 - ema50) / ema50 < 0.005:
        return "RANGE"
    else:
        return "CHAOTIC"


# ============================================================
# فلتر الدخول الذهبي — حساب السكور (0-100)
# ============================================================
def calculate_golden_score(df: pd.DataFrame, regime: str) -> dict:
    """
    يحسب سكور الفرصة وفق توزيع النقاط الاحترافي:
    - الاتجاه  (Trend):      35 نقطة
    - الزخم    (Momentum):   25 نقطة
    - السيولة  (Volume):     20 نقطة
    - التقلب   (Volatility): 20 نقطة
    المجموع: 100 نقطة
    """
    last  = df.iloc[-1]
    score = 0
    breakdown = {}

    # ── الاتجاه (35 نقطة) ──────────────────────────────────
    trend_score = 0
    close, ema20, ema50, ema200 = last['close'], last['ema20'], last['ema50'], last['ema200']

    if close > ema20 and ema20 > ema50 and ema50 > ema200:
        trend_score = 35   # اتجاه صاعد كامل ومتوافق
    elif close > ema20 and ema20 > ema50:
        trend_score = 25   # اتجاه صاعد جزئي
    elif close > ema20:
        trend_score = 12   # فوق EMA20 فقط
    score += trend_score
    breakdown['trend'] = trend_score

    # ── الزخم (25 نقطة) — RSI بين 50 و 65 ─────────────────
    momentum_score = 0
    rsi = last['rsi']
    if 50 <= rsi <= 65:
        momentum_score = 25   # منطقة الزخم المثالية
    elif 45 <= rsi < 50:
        momentum_score = 12   # زخم ضعيف لكن مقبول
    elif 65 < rsi <= 70:
        momentum_score = 10   # زخم قوي لكن يقترب من التشبع
    # rsi > 70 = 0 نقاط (تشبع شرائي — لا ندخل)
    score += momentum_score
    breakdown['momentum'] = momentum_score

    # ── السيولة (20 نقطة) — الحجم > متوسط 20 شمعة ─────────
    volume_score = 0
    vol, vol_sma = last['volume'], last['vol_sma20']
    if vol > vol_sma * 1.5:
        volume_score = 20   # حجم قوي جداً
    elif vol > vol_sma:
        volume_score = 15   # حجم فوق المتوسط
    elif vol > vol_sma * 0.8:
        volume_score = 8    # حجم مقبول
    score += volume_score
    breakdown['volume'] = volume_score

    # ── التقلب (20 نقطة) — ATR صحي ────────────────────────
    volatility_score = 0
    atr   = last['atr']
    price = last['close']
    atr_pct = (atr / price) * 100 if price > 0 else 0

    if 0.3 <= atr_pct <= 3.0:
        volatility_score = 20   # تقلب صحي ومناسب
    elif 0.1 <= atr_pct < 0.3:
        volatility_score = 8    # تقلب منخفض (سوق عرضي)
    elif 3.0 < atr_pct <= 5.0:
        volatility_score = 10   # تقلب مرتفع قليلاً
    # atr_pct > 5% = 0 نقاط (تقلب خطير)
    score += volatility_score
    breakdown['volatility'] = volatility_score

    # ── مكافأة حالة السوق ──────────────────────────────────
    if regime == "TRENDING":
        pass   # السكور الكامل محسوب بالفعل
    elif regime == "RANGE":
        score = int(score * 0.7)   # خصم 30% في السوق العرضي

    breakdown['total'] = min(score, 100)
    return breakdown


# ============================================================
# حساب إعدادات الصفقة (SPOT vs FUTURES)
# ============================================================
def get_trade_config(score: float, last_row: pd.Series, trading_mode: str, balance: float) -> dict:
    """
    يحسب إعدادات الصفقة الكاملة بناءً على:
    - نمط التداول (SPOT / FUTURES)
    - السكور المحقق
    - مؤشر ATR للوقف والهدف
    - الرصيد المتاح
    """
    atr   = last_row['atr']
    price = last_row['close']
    mode  = trading_mode.upper()

    if mode == "SPOT":
        # ── نمط السبوت ──────────────────────────────────────
        # الرافعة: دائماً 1x
        leverage = 1.0

        # حجم الدخول: 20% من المحفظة
        if score >= 85:
            allocation_pct = 0.20
        elif score >= 75:
            allocation_pct = 0.15
        else:
            allocation_pct = 0.10

        # وقف الخسارة: ATR × 2.0 (بعيد لتجنب الضوضاء)
        sl_distance = atr * 2.0
        sl_price    = price - sl_distance
        sl_pct      = (sl_distance / price) * 100

        # الهدف: Trailing Stop (لا هدف ثابت — يتبع السعر)
        tp_price    = None
        tp_type     = "TRAILING"

    else:
        # ── نمط الفيوتشر ────────────────────────────────────
        # الرافعة الديناميكية: تُحسب لتساوي مخاطرة 1% من الرصيد
        risk_amount = balance * 0.01   # 1% من الرصيد كمخاطرة
        sl_distance = atr * 1.5        # وقف دقيق: ATR × 1.5
        sl_pct      = (sl_distance / price) * 100

        # الرافعة = (مخاطرة 1%) / (حجم الهامش × نسبة الوقف)
        margin_pct  = 0.05             # 5% من الرصيد كهامش
        margin_usdt = balance * margin_pct
        if sl_pct > 0:
            leverage = round(min(risk_amount / (margin_usdt * sl_pct / 100), 20), 1)
        else:
            leverage = 1.0

        allocation_pct = margin_pct
        sl_price       = price - sl_distance

        # الهدف الثابت: RR 1:2
        tp_price = price + (sl_distance * 2)
        tp_type  = "FIXED_RR_2"

    usdt_amount = balance * allocation_pct
    coin_amount = usdt_amount / price if price > 0 else 0

    return {
        'leverage':       leverage,
        'allocation_pct': allocation_pct,
        'usdt_amount':    usdt_amount,
        'coin_amount':    coin_amount,
        'sl_price':       sl_price,
        'sl_pct':         sl_pct,
        'tp_price':       tp_price,
        'tp_type':        tp_type,
        'atr':            atr,
    }


# ============================================================
# نظام التعلم الذاتي — معالجة الخسارة
# ============================================================
def apply_self_learning(db, user: User, coin: str, fingerprint: dict):
    """
    عند ضرب وقف الخسارة، يُطبّق البوت آليات التعلم الذاتي:
    1. رفع حد السكور إلى 75 لمدة 24 ساعة.
    2. وضع العملة في قائمة التبريد لمدة 6 ساعات.
    3. تفعيل عقوبة تخفيض حجم الصفقة (50%) لمدة 24 ساعة.
    """
    now = datetime.utcnow()

    # 1. رفع معيار السكور مؤقتاً
    user.score_threshold_override = MIN_SCORE_AFTER_LOSS
    user.score_override_until     = now + timedelta(hours=COOLDOWN_HOURS_SCORE)

    # 2. تجميد العملة الخاسرة
    existing_cooldown = db.query(CoinCooldown).filter(
        CoinCooldown.user_id == user.telegram_id,
        CoinCooldown.coin    == coin
    ).first()
    if existing_cooldown:
        existing_cooldown.cooldown_until = now + timedelta(hours=COOLDOWN_HOURS_COIN)
    else:
        db.add(CoinCooldown(
            user_id        = user.telegram_id,
            coin           = coin,
            cooldown_until = now + timedelta(hours=COOLDOWN_HOURS_COIN),
            reason         = "STOP_LOSS"
        ))

    # 3. تفعيل عقوبة تخفيض الحجم
    user.allocation_penalty_active = True
    user.allocation_penalty_until  = now + timedelta(hours=COOLDOWN_HOURS_SCORE)

    db.commit()
    print(f"🧠 Self-Learning: {user.first_name} | {coin} | Cooldown Applied")


# ============================================================
# دوال مساعدة للمحرك
# ============================================================
def get_effective_score_threshold(user: User) -> float:
    """يعيد حد السكور المطلوب حالياً للمستخدم."""
    now = datetime.utcnow()
    if (user.score_threshold_override > 0 
            and user.score_override_until 
            and now < user.score_override_until):
        return user.score_threshold_override
    return MIN_SCORE_ENTRY

def is_coin_in_cooldown(db, user_id: str, coin: str) -> bool:
    """يتحقق مما إذا كانت العملة في فترة التبريد."""
    now = datetime.utcnow()
    cooldown = db.query(CoinCooldown).filter(
        CoinCooldown.user_id == user_id,
        CoinCooldown.coin    == coin,
        CoinCooldown.cooldown_until > now
    ).first()
    return cooldown is not None


# ============================================================
# المحرك الرئيسي (Main Loop)
# ============================================================
async def execute_trades(app=None):
    """
    الحلقة الرئيسية لمحرك التداول — تعمل في خيط مستقل.
    تفحص الفرص كل 60 ثانية وتدير الصفقات المفتوحة.
    """
    print("🚀 محرك التداول ICS v14 يعمل الآن...")

    while True:
        db = SessionLocal()
        try:
            # فحص حالة البوت العامة
            settings = db.query(BotSettings).first()
            if not settings or not settings.is_global_active:
                db.close()
                await asyncio.sleep(SCAN_INTERVAL)
                continue

            # جلب المستخدمين النشطين (VIP، غير مجمدين، لديهم API)
            now   = datetime.utcnow()
            users = db.query(User).filter(
                User.is_vip          == True,
                User.is_frozen       == False,
                User.is_banned       == False,
                User.api_key         != None,
                User.api_secret      != None,
                User.expiry_date     > now
            ).all()

            # معالجة المستخدمين بالتوازي لتحسين الأداء
            tasks = [_process_user(db, user, app) for user in users]
            if tasks:
                await asyncio.gather(*tasks)

        except Exception as e:
            print(f"⚠️ خطأ عام في محرك التداول: {e}")
        finally:
            db.close()

        await asyncio.sleep(SCAN_INTERVAL)


async def _process_user(db, user: User, app):
    """معالجة صفقات مستخدم واحد."""
    exchange = build_exchange(user)

    # تحديث الرصيد الحالي
    try:
        loop = asyncio.get_running_loop()
        balance_data = await loop.run_in_executor(None, lambda: exchange.fetch_balance())
        total_usdt   = balance_data['total'].get('USDT', 0.0)
        user.current_balance = total_usdt
        if user.start_balance == 0:
            user.start_balance = total_usdt
        user.total_profit = total_usdt - user.start_balance
        db.commit()
    except Exception as e:
        print(f"⚠️ فشل تحديث رصيد {user.first_name}: {e}")
        return

    # ── إدارة الصفقات المفتوحة ──────────────────────────────
    open_trades = db.query(ActiveTrade).filter(
        ActiveTrade.user_id == user.telegram_id
    ).all()

    open_coins = []
    for trade in open_trades:
        open_coins.append(trade.coin)
        try:
            loop = asyncio.get_running_loop()
            exch_symbol = get_exchange_symbol(user.exchange, trade.coin, user.trading_mode)
            ohlcv = await loop.run_in_executor(None, lambda: exchange.fetch_ohlcv(exch_symbol, timeframe='1m', limit=50))
            df    = calculate_indicators(
                pd.DataFrame(ohlcv, columns=['ts','open','high','low','close','volume'])
            )
            curr_price = df['close'].iloc[-1]
            last_row   = df.iloc[-1]

            # تحديث أعلى سعر (للـ Trailing Stop)
            if curr_price > trade.highest_price:
                trade.highest_price = curr_price
                db.commit()

            exit_reason = None

            # فحص وقف الخسارة
            if curr_price <= trade.stop_loss_price:
                exit_reason = "STOP_LOSS"

            # فحص كسر EMA20 (خروج ذكي للسبوت)
            elif user.trading_mode == "SPOT" and curr_price < last_row['ema20']:
                exit_reason = "EMA20_BREAKDOWN"

            # فحص الهدف الثابت (للفيوتشر)
            elif (user.trading_mode == "FUTURES"
                  and trade.take_profit_price
                  and curr_price >= trade.take_profit_price):
                exit_reason = "TAKE_PROFIT"

            # Trailing Stop للسبوت: إذا انخفض السعر 1.5% من أعلى نقطة
            elif (user.trading_mode == "SPOT"
                  and curr_price < trade.highest_price * 0.985):
                exit_reason = "TRAILING_STOP"

            if exit_reason:
                await _close_trade(db, user, trade, curr_price, exit_reason, df, app)

        except Exception as e:
            print(f"⚠️ خطأ في مراقبة صفقة {trade.coin} لـ {user.first_name}: {e}")

    # ── البحث عن فرص جديدة ──────────────────────────────────
    current_open_count = len(open_trades)

    if current_open_count < MAX_OPEN_TRADES:
        await _scan_opportunities(db, user, exchange, open_coins, app)


async def _close_trade(db, user: User, trade: ActiveTrade, exit_price: float,
                       reason: str, df: pd.DataFrame, app):
    """إغلاق صفقة وتسجيلها في السجل + تطبيق التعلم الذاتي عند الخسارة."""
    last_row = df.iloc[-1]
    pnl_usdt = (exit_price - trade.entry_price) * trade.amount
    pnl_pct  = ((exit_price - trade.entry_price) / trade.entry_price) * 100

    # بصمة السوق عند الخسارة (للتعلم الذاتي)
    fingerprint = {
        'rsi':    round(float(last_row['rsi']), 2),
        'ema20':  round(float(last_row['ema20']), 4),
        'ema50':  round(float(last_row['ema50']), 4),
        'atr':    round(float(last_row['atr']), 4),
        'volume': round(float(last_row['volume']), 2),
    }

    # تسجيل الصفقة في السجل
    history = TradeHistory(
        user_id            = user.telegram_id,
        exchange           = user.exchange,
        coin               = trade.coin,
        trading_mode       = user.trading_mode,
        entry_price        = trade.entry_price,
        exit_price         = exit_price,
        pnl_usdt           = pnl_usdt,
        pnl_pct            = pnl_pct,
        exit_reason        = reason,
        score_at_entry     = trade.score_at_entry,
        market_fingerprint = fingerprint,
        opened_at          = trade.opened_at,
    )
    db.add(history)

    # تحديث إحصائيات المستخدم
    user.total_trades += 1
    if pnl_usdt >= 0:
        user.winning_trades += 1
    else:
        user.losing_trades += 1

    # تطبيق التعلم الذاتي عند الخسارة
    if reason == "STOP_LOSS":
        apply_self_learning(db, user, trade.coin, fingerprint)

    # حذف الصفقة من الجدول النشط
    db.delete(trade)
    db.commit()

    emoji = "✅" if pnl_usdt >= 0 else "❌"
    print(f"{emoji} إغلاق: {user.first_name} | {trade.coin} | {reason} | PnL: {pnl_usdt:+.2f} USDT")

    # إرسال إشعار للمستخدم عبر التيلجرام
    if app:
        direction = "🟢 ربح" if pnl_usdt >= 0 else "🔴 خسارة"
        msg = (
            f"<b>📊 إغلاق صفقة | {trade.coin}</b>\n\n"
            f"🏦 المنصة: <code>{user.exchange}</code>\n"
            f"📌 سعر الدخول: <code>{trade.entry_price:.4f}</code>\n"
            f"📌 سعر الخروج: <code>{exit_price:.4f}</code>\n"
            f"💰 النتيجة: {direction} <code>{pnl_usdt:+.2f} USDT ({pnl_pct:+.2f}%)</code>\n"
            f"📋 السبب: <code>{reason}</code>\n"
        )
        if reason == "STOP_LOSS":
            msg += "\n🧠 <i>تم تفعيل نظام التعلم الذاتي: رفع معيار الدخول لـ 24 ساعة</i>"
        try:
            await app.bot.send_message(
                chat_id    = user.telegram_id,
                text       = msg,
                parse_mode = 'HTML'
            )
        except Exception as e:
            print(f"⚠️ فشل إرسال إشعار الإغلاق: {e}")


async def _scan_opportunities(db, user: User, exchange, open_coins: list, app):
    """فحص الفرص الجديدة وفق فلتر الدخول الذهبي."""
    threshold = get_effective_score_threshold(user)
    balance   = user.current_balance

    # تطبيق عقوبة تخفيض الحجم إذا كانت نشطة
    allocation_multiplier = 1.0
    now = datetime.utcnow()
    if (user.allocation_penalty_active
            and user.allocation_penalty_until
            and now < user.allocation_penalty_until):
        allocation_multiplier = LOSS_ALLOCATION_PENALTY  # 0.5 = 50%

    best_opportunity = None

    disabled_list = user.disabled_coins.split(",") if user.disabled_coins else []

    # فحص العملات بالتوازي لتقليل وقت المسح
    async def check_coin(coin):
        if coin in open_coins or coin in disabled_list:
            return None
        
        # تصحيح منطق الاستثناء: التأكد من تطابق التنسيق (SOL/USDT vs SOLUSDT)
        coin_alt = coin.replace("/", "")
        if coin_alt in disabled_list:
            return None

        if is_coin_in_cooldown(db, user.telegram_id, coin):
            return None

        try:
            loop = asyncio.get_running_loop()
            exch_symbol = get_exchange_symbol(user.exchange, coin, user.trading_mode)
            ohlcv = await loop.run_in_executor(None, lambda: exchange.fetch_ohlcv(exch_symbol, timeframe='5m', limit=250))
            df    = calculate_indicators(
                pd.DataFrame(ohlcv, columns=['ts','open','high','low','close','volume'])
            )
            regime    = get_market_regime(df)

            if regime == "CHAOTIC":
                return None

            breakdown = calculate_golden_score(df, regime)
            score     = breakdown['total']

            if score >= threshold:
                exch_symbol = get_exchange_symbol(user.exchange, coin, user.trading_mode)
                ticker = await loop.run_in_executor(None, lambda: exchange.fetch_ticker(exch_symbol))
                curr_p = ticker['last']
                return {
                    'coin':      coin,
                    'score':     score,
                    'breakdown': breakdown,
                    'price':     curr_p,
                    'last_row':  df.iloc[-1],
                    'regime':    regime,
                }
        except Exception as e:
            print(f"⚠️ خطأ في فحص {coin}: {e}")
        return None

    results = await asyncio.gather(*(check_coin(coin) for coin in AVAILABLE_COINS))

    # اختيار أفضل فرصة (أعلى سكور)
    valid_results = [r for r in results if r is not None]
    if valid_results:
        best_opportunity = max(valid_results, key=lambda x: x['score'])

    if best_opportunity:
        config = get_trade_config(
            score        = best_opportunity['score'],
            last_row     = best_opportunity['last_row'],
            trading_mode = user.trading_mode,
            balance      = balance if balance >= 1.0 else 100.0 # استخدم 100 افتراضياً للحسابات الوهمية/الإشارات
        )

        # هل الرصيد يسمح بالتداول الحقيقي؟
        is_real_trade = balance >= 1.0

        if is_real_trade:
            # تطبيق عقوبة تخفيض الحجم
            config['coin_amount'] *= allocation_multiplier
            config['usdt_amount'] *= allocation_multiplier

            # تسجيل الصفقة في قاعدة البيانات (حقيقي)
            new_trade = ActiveTrade(
                user_id           = user.telegram_id,
                exchange          = user.exchange,
                coin              = best_opportunity['coin'],
                trading_mode      = user.trading_mode,
                entry_price       = best_opportunity['price'],
                amount            = config['coin_amount'],
                size_pct          = config['allocation_pct'] * allocation_multiplier,
                stop_loss_pct     = config['sl_pct'],
                stop_loss_price   = config['sl_price'],
                take_profit_price = config['tp_price'] or 0.0,
                highest_price     = best_opportunity['price'],
                leverage          = config['leverage'],
                score_at_entry    = best_opportunity['score'],
            )
            db.add(new_trade)
            db.commit()
            print(f"🚀 دخول حقيقي: {user.first_name} | {best_opportunity['coin']} | {user.exchange} | Score: {best_opportunity['score']}")
        else:
            print(f"📡 إشارة فقط (رصيد منخفض): {user.first_name} | {best_opportunity['coin']} | Score: {best_opportunity['score']}")

        # إرسال إشعار للمستخدم
        if app:
            bd = best_opportunity['breakdown']
            penalty_note = f"\n⚠️ <i>حجم مخفض 50% (نظام التعلم الذاتي)</i>" if (allocation_multiplier < 1 and is_real_trade) else ""
            threshold_note = f"\n🧠 <i>معيار الدخول المُفعَّل: {threshold}/100</i>" if threshold > MIN_SCORE_ENTRY else ""
            
            sl_price = config['sl_price']
            tp_price = config['tp_price']
            tp_text  = f"<code>{tp_price:.4f}</code>" if tp_price else "متحرك (Trailing)"
            
            header = "🚀 صفقة جديدة" if is_real_trade else "🎯 إشارة تداول محتملة"
            footer = "\n\n⚙️ <i>ملاحظة: هذه إشارة فقط لأن الرصيد أقل من 1$</i>" if not is_real_trade else ""

            msg = (
                f"<b>{header} | {best_opportunity['coin']}</b>\n\n"
                f"🏦 المنصة: <code>{user.exchange}</code> | النمط: <code>{user.trading_mode}</code>\n"
                f"📈 سعر الدخول: <code>{best_opportunity['price']:.4f}</code>\n"
                f"🛡️ وقف الخسارة: <code>{sl_price:.4f}</code>\n"
                f"🎯 الهدف: {tp_text}\n"
                f"⚡ الرافعة: <code>{config['leverage']}x</code>\n\n"
                f"<b>📊 تفاصيل السكور: {best_opportunity['score']}/100</b>\n"
                f"├ الاتجاه:  <code>{bd['trend']}/35</code>\n"
                f"├ الزخم:    <code>{bd['momentum']}/25</code>\n"
                f"├ السيولة:  <code>{bd['volume']}/20</code>\n"
                f"└ التقلب:   <code>{bd['volatility']}/20</code>"
                f"{penalty_note}{threshold_note}{footer}"
            )
            try:
                await app.bot.send_message(
                    chat_id    = user.telegram_id,
                    text       = msg,
                    parse_mode = 'HTML'
                )
            except Exception as e:
                print(f"⚠️ فشل إرسال إشعار: {e}")


# ============================================================
# دالة رادار السوق — للعرض في الداشبورد
# ============================================================
async def get_market_radar() -> list:
    """
    [v14.4] يفحص جميع العملات المتاحة ويعيد قائمة بالسكور الحالي لكل عملة.
    تم تحسين الأداء لضمان العمل على WispByte وتجنب الـ Timeout.
    """
    results = []
    # استخدام ccxt بدون مفاتيح للبيانات العامة
    exchange = ccxt.bybit({'enableRateLimit': True})
    
    async def scan_coin(coin):
        try:
            # تحويل الرمز للتنسيق المناسب لـ Bybit (الرادار يستخدم Bybit Spot افتراضياً)
            exch_symbol = get_exchange_symbol("BYBIT", coin, "SPOT")
            loop = asyncio.get_running_loop()
            
            # تقليل عدد الشموع المطلوبة للرادار لتسريع العملية (100 شمعة كافية للمؤشرات)
            ohlcv = await loop.run_in_executor(None, lambda: exchange.fetch_ohlcv(exch_symbol, timeframe='5m', limit=100))
            
            if not ohlcv or len(ohlcv) < 50:
                return

            df = calculate_indicators(
                pd.DataFrame(ohlcv, columns=['ts','open','high','low','close','volume'])
            )
            
            regime = get_market_regime(df)
            breakdown = calculate_golden_score(df, regime)
            
            # جلب السعر اللحظي من آخر شمعة مباشرة لتوفير طلب API إضافي
            price = df['close'].iloc[-1]
            
            # تنسيق السعر ليدعم العملات ذات الأصفار الكثيرة (مثل فلوكي)
            formatted_price = f"{price:.8f}".rstrip('0').rstrip('.') if price < 1 else f"{price:.4f}"
            
            results.append({
                'coin':    coin,
                'price':   formatted_price,
                'score':   breakdown['total'],
                'regime':  regime,
                'rsi':     round(float(df['rsi'].iloc[-1]), 1),
                'trend':   breakdown['trend'],
                'momentum':breakdown['momentum'],
                'volume':  breakdown['volume'],
            })
        except Exception as e:
            print(f"⚠️ Radar Error for {coin}: {e}")

    try:
        # تنفيذ المسح بحد أقصى 12 ثانية لتجنب تعليق البوت
        await asyncio.wait_for(
            asyncio.gather(*(scan_coin(coin) for coin in AVAILABLE_COINS)),
            timeout=12.0
        )
    except asyncio.TimeoutError:
        print("⚠️ Radar scan timed out for some coins")
    except Exception as e:
        print(f"⚠️ Radar general error: {e}")

    results.sort(key=lambda x: x['score'], reverse=True)
    return results
