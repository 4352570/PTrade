# -*- coding: utf-8 -*-
"""
PTrade 多股票策略 - 趋势跟随 v20
===========================================================
核心理念：顺势而为，不逆势抄底

v20 主要改进：
  - 不再使用固定股票池，自动从沪深300指数成份股中筛选
  - 每天开盘前更新股票池，确保使用最新的指数成份股
  - 保持v19的其他优秀特性不变

v19 架构重构：
  - 扫描与买卖分离：_scan_candidates 每30分钟执行（只评分备选，不下单）
  - _watch_and_trade 每分钟执行：持仓股盯盘卖出 + 候选股实时买入
  - 目标：候选股池持续备选，买卖点独立判断互不阻塞，提升信号捕获能力

作者：QClaw
日期：2026-04-14
"""

import datetime
import math


# ============================================
# ============================================
# g.universe：扫描股票池（每天开盘前从沪深300更新）
# g.positions：当前实际持仓集合（实盘由券商同步，回测由买卖操作维护）
# 两者职责完全分离，禁止混用
# ============================================
# 注意：g.universe 在 initialize 中初始化为空，
# 在 before_trading_start 中通过 get_index_stocks 获取沪深300成份股
g.universe = []


# ============================================
# 初始化
# ============================================
def initialize(context):
    g.max_stocks = 25       # 持仓上限 10 只
    g.max_per_stock = 200000  # 每只股票最大持仓金额（元）
    g.min_per_stock = 50000   # 每只股票最小持仓金额（元）
    g.rsi_buy = 35          # 【趋势跟随】入场 RSI 区间上限
    g.rsi_sell = 65         # RSI 超买卖出（趋势破坏时）
    g.stop_loss = 0.05      # 止损 5%
    g.rsi_period = 14
    g.min_avg_amount = 3000000  # 最小日均成交额（元），从1000万降到300万
    g.scan_days = 65
    g.up_limit_pct = 0.095
    g.down_limit_pct = -0.095
    g.max_drawdown = 0.15    # 最大回撤限制 15%
    g.portfolio_value_start = 0  # 初始 portfolio 值，用于计算回撤

    # v11 趋势跟随新增参数
    g.max_hold_days = 60     # 极长持仓期，基本靠趋势判断出逃
    g.ma_fast = 5           # 快速均线周期
    g.ma_slow = 20          # 慢速均线周期
    g.pullback_max = 0.10   # 入场时允许从均线回调的最大幅度（5%以内，比原来更严格）
    g.score_weights = {     # 多因子权重
        "trend": 0.35,       # 趋势强度（MA5 vs MA20）
        "pullback": 0.20,    # 回调幅度（越接近均线越好）
        "volume": 0.20,      # 放量确认
        "rsi": 0.15,         # RSI 评分因子（越超卖加分越多），仅作评分用不过滤
        "macd": 0.10,         # MACD 评分因子
    }

    # v13 日内买卖点验证参数（基于振幅区间定位）- 盈利优化版
    g.open_wait_minutes = 20     # 开盘后等待分钟数，让振幅区间形成（从15提到20，避开开盘波动）
    g.intra_buy_zone = 0.35      # 买入：价格需处于日内区间下35%以内（收紧，买更低位）
    g.morning_max_ratio = 0.6   # 上午最多占用60%仓位（从70%降到60%，留更多给下午低位机会）
    g.intra_sell_zone = 0.65    # 卖出：价格需处于日内区间上65%以内（收紧，卖更高位）
    g.profit_target_1 = 0.08    # 一级止盈 8%
    g.profit_target_2 = 0.15    # 二级止盈 15%
    g.trailing_stop = 0.05     # 移动止损基准：回撤超过5%强制出
    g.fixed_stop = -0.03       # 固定止损底线 -3%（ATR止损更小时用ATR，最坏不低于-3%）

    # v15 盈利优化：阶梯式移动止损 + ATR动态止损
    g.atr_period = 14           # ATR 计算周期
    g.atr_stop_multiplier = 2.0 # ATR 止损倍数（止损 = 买入价 - ATR * 倍数）
    g.trail_tighten_levels = [  # 阶梯式移动止损：盈利越多，止损越紧
        (0.03, 0.04),  # 盈利3%以上，回撤4%出
        (0.06, 0.035), # 盈利6%以上，回撤3.5%出
        (0.10, 0.03),  # 盈利10%以上，回撤3%出
        (0.15, 0.025), # 盈利15%以上，回撤2.5%出
    ]
    g.late_buy_boost = True      # 14:00后放宽买入区间（下午更容易出低价）
    g.late_buy_zone = 0.45       # 14:00后买入区间放宽到下45%（下午价格更稳定，可适度放宽）

    # v16 大盘过滤 + 分批建仓/卖出
    g.market_filter_on = True    # 开启大盘过滤（MA5<MA20时停止新开仓）
    g.market_bear_mode = False  # 大盘空头标志（自动计算，每日更新）
    g.market_index = "000300.SS"  # 用沪深300指数判断大盘方向（PTrade格式）
    g.scale_in_first_ratio = 0.6  # 分批建仓：首批买入比例
    g.scale_in_second_trigger = -0.03  # 触发第二批：价格比首批再跌3%
    g.scale_out_first_ratio = 0.5  # 分批卖出：首批卖出比例
    g.partial_sell_info = {}  # {code: {'first_price': float, 'remaining': int}} 分批卖出跟踪
    g.scale_in_info = {}  # {code: {'first_price': float, 'first_amount': int}} 分批建仓跟踪

    g.trade_count = 0
    g.total_profit = 0
    g.buy_dates = {}  # 记录买入日期，用于时间止损
    g.positions = set()  # 当前实际持仓代码集合（由 _sync_live_positions 同步，或买卖时维护）
    g.use_real_positions = True   # True=交易模式(用get_all_positions)，False=回测模式(用get_position)
    g.need_position_sync = True  # 持仓同步标志，买卖后重置为True

    # v14 新增：候选股池
    g.candidates = []  # 候选股列表 [(code, score, rsi_val, cur_price, ma5, ma20), ...]
    g.last_scan_minute = -1  # 上次扫描的分钟数（用于30分钟周期判断）
    g.stock_high_price = {}  # 各持仓股持仓期内最高价 {code: price}，用于移动止损

    # 注意：这里不设置 set_universe，因为我们在 before_trading_start 中更新股票池
    set_commission(commission_ratio=0.0003, min_commission=5.0, type="STOCK")
    g.portfolio_value_start = context.portfolio.portfolio_value  # 记录初始 portfolio 值
    log.info("=" * 65)
    log.info("趋势跟随策略 v20 启动（沪深300动态选股）")
    log.info("股票池：每天从沪深300指数自动更新 | 同时持仓上限: %d 只" % g.max_stocks)
    log.info("总资产: %.2f | 可用资金: %.2f" % (
        context.portfolio.portfolio_value, context.portfolio.cash))
    log.info("入场逻辑：MA5>MA20（趋势确立）+ 价格在MA20附近（±10%%）+ 放量")
    log.info("出场逻辑：MA5 下穿 MA20（死叉）| 止损%.0f%% | 移动止损%.0f%% | 日内止盈%d%%/%d%% | RSI>65离场" % (
        g.stop_loss * 100, g.trailing_stop * 100, g.profit_target_1 * 100, g.profit_target_2 * 100))
    log.info("v16架构：大盘过滤+分批建仓(60%%/40%%)+分批卖出(50%%/50%%)+阶梯止损+ATR动态止损")
    log.info("日内买点：开盘等%d分钟 + 下%d%%低位 + 不创新低 + 量价信号" % (
        g.open_wait_minutes, g.intra_buy_zone * 100))
    log.info("日内卖点：止盈%d%%/%d%% | 回撤%d%%移动止损 | 固定止损%.1f%%" % (
        g.profit_target_1 * 100, g.profit_target_2 * 100,
        g.trailing_stop * 100, g.fixed_stop * 100))
    log.info("风控：最大回撤限制%.0f%%" % (g.max_drawdown * 100))
    log.info("=" * 65)


# ============================================
# 每天开盘前 - v20：更新沪深300股票池
# ============================================
def before_trading_start(context, data):
    today_str = str(context.current_dt.date())
    
    # v20 新增：从沪深300指数获取最新成份股
    try:
        # 沪深300指数代码：000300.SH 或 399300.SZ
        # 先尝试 000300.SH（沪市）
        hs300_code = "000300.SS"
        try:
            g.universe = get_index_stocks(hs300_code)
            log.info("[股票池更新] 从 %s 获取成分股 %d 只" % (hs300_code, len(g.universe)))
        except Exception as e1:
            # 如果失败，尝试 399300.SZ（深市）
            try:
                hs300_code = "399300.SZ"
                g.universe = get_index_stocks(hs300_code)
                log.info("[股票池更新] 从 %s 获取成分股 %d 只" % (hs300_code, len(g.universe)))
            except Exception as e2:
                log.warning("[股票池更新] 获取沪深300成分股失败，错误: %s" % str(e2))
                # 如果获取失败，保持原有的股票池不变
                pass
        
        # 设置更新后的股票池
        if g.universe:
            set_universe(g.universe)
            log.info("[股票池更新] 设置完成，共 %d 只股票" % len(g.universe))
    except Exception as e:
        log.warning("[股票池更新] 异常: %s" % str(e))
    
    # 跨天后重置扫描计时器和中午检视标志
    g.last_scan_minute = -1
    g.midday_review_done = True
    # 只清 g.stock_high_price（持仓最高价跨日无效），候选股池保留供盯盘使用
    g.stock_high_price = {}
    g.scale_in_info = {}
    g.partial_sell_info = {}

    # v16: 判断大盘方向 (MA5 vs MA20)，空头时停止新开仓
    g.market_bear_mode = False
    if g.market_filter_on:
        try:
            df_mkt = get_history(25, "1d", ["close"], g.market_index, fq=None)
            if df_mkt is not None and len(df_mkt) >= 20:
                prices_mkt = df_mkt["close"].values
                ma5_mkt = sum(prices_mkt[-5:]) / 5
                ma20_mkt = sum(prices_mkt[-20:]) / 20
                g.market_bear_mode = (ma5_mkt < ma20_mkt)
                status = "空头(暂停新仓)" if g.market_bear_mode else "多头(正常交易)"
                log.info("[大盘过滤] 沪深300 MA5=%.2f MA20=%.2f -> %s" % (ma5_mkt, ma20_mkt, status))
        except Exception as e:
            log.warning("[大盘过滤] 异常: %s" % str(e))

    log.info('[开盘啦] %s' % today_str)


# ============================================
# 每分钟：候选股扫描（30分钟周期）+ 持仓盯盘 + 候选买入
# ============================================
def handle_data(context, data):
    now = context.current_dt
    h, m = now.hour, now.minute

    # 非交易时段跳过
    if not _is_trading_time(context):
        return

    # ---- 同步券商持仓（买卖后自动重置）----
    _sync_live_positions(context)

    # ---- 持仓数量（用实际持仓而非 g.positions，避免已卖出的残留代码导致计数虚高）----
    holdings_now, _ = _get_live_holdings(context)
    holdings_count = len(holdings_now)

    # ---- 大盘方向每小时刷新（避免 MA5/MA20 交叉后仍停在旧状态）----
    current_hour = context.current_dt.hour
    last_market_check = getattr(g, 'last_market_check_hour', -1)
    if current_hour != last_market_check and g.market_filter_on:
        g.last_market_check_hour = current_hour
        try:
            df_mkt = get_history(25, "1d", ["close"], g.market_index, fq=None)
            if df_mkt is not None and len(df_mkt) >= 20:
                prices_mkt = df_mkt["close"].values
                ma5_mkt = sum(prices_mkt[-5:]) / 5
                ma20_mkt = sum(prices_mkt[-20:]) / 20
                prev = g.market_bear_mode
                g.market_bear_mode = (ma5_mkt < ma20_mkt)
                if prev != g.market_bear_mode or current_hour == 9:
                    status = "空头(暂停新仓)" if g.market_bear_mode else "多头(正常交易)"
                    log.info("[大盘过滤] 沪深300 MA5=%.2f MA20=%.2f -> %s"
                             % (ma5_mkt, ma20_mkt, status))
        except Exception:
            pass

    # v16: 大盘空头时停止新开仓（只卖出，不买入）
    if g.market_bear_mode:
        _watch_sell_only(context, data)
        return

    # v16: 持仓满时：只盯盘卖出，不扫描不买入
    if holdings_count >= g.max_stocks:
        _watch_sell_only(context, data)
        return

    # ---- 每30分钟扫描候选股（持仓未满时才扫，省资源）----
    current_hour = h * 60 + m
    last_scan = getattr(g, 'last_scan_minute', -1)
    should_scan = (current_hour - last_scan >= 30) or (last_scan == -1)

    # ---- 11:25弱股中途检视（持仓未满才有换仓意义）----
    if h == 11 and m == 25 and getattr(g, 'midday_review_done', True):
        if holdings_count >= g.max_stocks:
            g.midday_review_done = False
        else:
            _midday_review(context, data)
            g.midday_review_done = False

    # 持仓满：只盯盘卖出，不扫不买
    if holdings_count >= g.max_stocks:
        _watch_sell_only(context, data)
        return

    # 持仓未满：扫描候选 + 盯盘卖出 + 候选买入
    if should_scan and (h > 9 or (h == 9 and m >= 30)):
        _scan_candidates(context, data)
        g.last_scan_minute = current_hour

    _watch_and_trade(context, data)


# ============================================
# 交易时段检查
# ============================================
def _is_trading_time(context):
    """检查当前是否在A股交易时段内"""
    now = context.current_dt
    h, m = now.hour, now.minute
    # 上午 09:30-11:30
    if h == 9 and m >= 30:
        return True
    if h == 10:
        return True
    if h == 11 and m <= 30:
        return True
    # 下午 13:00-15:00
    if h == 13:
        return True
    if h == 14:
        return True
    if h == 15 and m == 0:
        return True
    return False


# ============================================
# 持仓查询接口（统一从 g.positions 获取）
# ============================================
def _get_live_holdings(context):
    """
    获取当前实际持仓列表。
    数据来源统一为 g.positions：
      - 实盘模式：_sync_live_positions 已将券商持仓同步到 g.positions
      - 回测模式：买卖操作已维护 g.positions
    返回: (holdings_now: list[str], holdings_info: dict)
    """
    holdings_now = []
    holdings_info = {}
    stale_codes = []  # 已清仓但还在 g.positions 中的代码

    # 直接返回 g.positions（实盘由券商同步，回测由程序维护）
    for code in list(g.positions):
        try:
            p = get_position(code)
            if p.amount > 0:
                holdings_now.append(code)
                holdings_info[code] = {
                    "amount": int(p.amount),
                    "sellable": int(getattr(p, "enable_amount", p.amount)),
                    "buy_price": float(p.cost_basis),
                }
            else:
                stale_codes.append(code)  # 持仓量为0，标记为过期
        except Exception:
            stale_codes.append(code)  # 异常也标记过期

    # 清理 g.positions 中已无持仓的代码（兜底保护）
    if stale_codes:
        for code in stale_codes:
            g.positions.discard(code)
            if code in g.buy_dates:
                del g.buy_dates[code]
            if code in g.stock_high_price:
                del g.stock_high_price[code]

    return holdings_now, holdings_info


# ============================================
# 同步券商持仓 → g.positions（实盘专用，回测模式跳过）
# ============================================
def _sync_live_positions(context):
    """
    从券商拉取真实持仓，同步到 g.positions 和 g.buy_dates。
    g.universe（扫描股票池）不受此函数影响，始终保持不变。
    当 g.need_position_sync=True 时执行一次同步，然后重置标志。
    """
    today = context.current_dt.date()

    # 只有需要同步时才执行
    if not getattr(g, 'need_position_sync', False):
        return

    if not g.use_real_positions:
        return

    try:
        all_positions = get_all_positions()
        log.info("=" * 50)
        log.info("【持仓同步】共 %d 只" % len(all_positions))


        current_codes = set()

        for pos in all_positions:
            # 兼容多种持仓对象格式
            code = None
            amount = 0
            enable_amount = 0
            cost_basis = 0
            
            # 格式1: 对象有 security 属性（ptrade 标准持仓对象）
            if hasattr(pos, "security"):
                raw = str(pos.security).strip()
                if raw:
                    code = raw
                    amount = int(pos.amount)
                    enable_amount = int(pos.enable_amount)
                    cost_basis = float(pos.cost_basis) if pos.cost_basis else 0
            # 格式2: dict 类型（券商返回 dict）
            elif isinstance(pos, dict):
                stock_code_raw = str(pos.get("stock_code", "")).strip()
                exchange_type = str(pos.get("exchange_type", "")).strip()
                # exchange_type: 1=上海(.SS), 2=深圳(.SZ)
                if exchange_type in ("1", 1):
                    suffix = ".SS"
                elif exchange_type in ("2", 2):
                    suffix = ".SZ"
                else:
                    # 兜底：6/5开头=沪市，0/3开头=深市
                    suffix = ".SS" if stock_code_raw.startswith(("6", "5")) else ".SZ"
                
                # 如果已经是完整格式（如 "600570.SS"）则不拼接
                if "." in stock_code_raw:
                    code = stock_code_raw
                else:
                    # 注意：stock_code 不要 lstrip("0")！深市 000001/002416 前0是有效位
                    code = stock_code_raw + suffix
                
                # 券商 dict 的 key 是 current_amount（不是 amount）、cost_price（不是 cost_basis）
                amount = int(float(pos.get("current_amount", pos.get("amount", 0))))
                enable_amount = int(float(pos.get("enable_amount", 0)))
                cost_basis = float(pos.get("cost_price", pos.get("keep_cost_price", pos.get("cost_basis", 0))))
            # 格式3: 对象有 stock_code 属性（无 security 属性）
            elif hasattr(pos, "stock_code"):
                raw_sc = str(pos.stock_code).strip()
                if "." in raw_sc:
                    code = raw_sc
                else:
                    # 尝试根据代码首位判断市场：6开头沪市，0/3开头深市
                    suffix = ".SS" if raw_sc.startswith("6") or raw_sc.startswith("5") else ".SZ"
                    code = raw_sc + suffix
                amount = int(getattr(pos, "amount", 0))
                enable_amount = int(getattr(pos, "enable_amount", 0))
                cost_basis = float(getattr(pos, "cost_basis", 0)) if getattr(pos, "cost_basis", None) else 0
            
            if not code:
                log.warning("[持仓同步-跳过] 无法解析持仓: %s" % str(pos)[:200])
                continue

            if amount <= 0:
                continue

            current_codes.add(code)  # 收集到持仓代码集合

            # 打印持仓信息
            log.info("  %s | 持仓%d | 可卖%d | 成本%.2f" % (code, amount, enable_amount, cost_basis))

            # 同步买入日期
            if code not in g.buy_dates:
                # 可卖为0说明今天买的（T+1）
                if amount > enable_amount:
                    g.buy_dates[code] = today
                else:
                    g.buy_dates[code] = today - datetime.timedelta(days=1)

        # 用券商持仓覆盖 g.positions（g.universe 不变）
        g.positions = set(current_codes)
        #log.info("[持仓同步] 更新持仓: %s" % list(g.positions))

        log.info("=" * 50)
        g.need_position_sync = False  # 同步完成，重置标志
    except Exception as e:
        log.warning("[持仓同步] 异常: %s" % str(e))


# ============================================
# 每30分钟扫描候选股（只评分排名，不下单）— v14
# ============================================
def _scan_candidates(context, data):
    """
    每30分钟多因子扫描候选股，评分排序后存入 g.candidates。
    不执行买卖，仅备选。买卖逻辑移至 _watch_and_trade。
    """
    today_str = str(context.current_dt.date())
    holdings_now, _ = _get_live_holdings(context)

    candidates = []
    scan_count = 0
    skip_reasons = {'停牌': 0, 'ST': 0, '涨跌停': 0, '成交额不足': 0, '无信号': 0}

    # 批量获取数据，减少重复调用 get_history
    for code in g.universe:
        if code in holdings_now:
            continue

        try:
            df = get_history(g.scan_days, '1d',
                ['open', 'high', 'low', 'close', 'volume'], code, fq=None)
            if df is None or len(df) < g.rsi_period + 5:
                skip_reasons['停牌'] += 1
                continue

            prices = df['close'].values
            volumes = df['volume'].values
            open_prices = df['open'].values
            cur_price = getattr(data[code], 'close', 0) if code in data else prices[-1]
            if cur_price == 0:
                skip_reasons['停牌'] += 1
                continue

            stock_name = ''
            try:
                pos = get_position(code)
                stock_name = str(pos.name) if hasattr(pos, 'name') else ''
            except Exception:
                pass
            if stock_name and any(kw in stock_name for kw in ['ST', '*ST', '退市']):
                skip_reasons['ST'] += 1
                continue

            today_open = open_prices[-1] if len(open_prices) > 0 else 0
            if today_open > 0:
                change_pct = (cur_price - today_open) / today_open
                if change_pct > g.up_limit_pct or change_pct < g.down_limit_pct:
                    skip_reasons['涨跌停'] += 1
                    continue

            vol_len = min(5, len(volumes))
            recent_vols = volumes[-vol_len:]
            recent_prices_arr = prices[-vol_len:]
            total_amount = sum(rv * rp for rv, rp in zip(recent_vols, recent_prices_arr))
            avg_amount = total_amount / vol_len if vol_len > 0 else 0
            if avg_amount < g.min_avg_amount:
                skip_reasons['成交额不足'] += 1
                continue

            scan_count += 1

            if len(prices) < g.ma_slow:
                skip_reasons['无信号'] += 1
                continue
            
            # 计算均线
            ma5 = sum(prices[-g.ma_fast:]) / g.ma_fast
            ma20 = sum(prices[-g.ma_slow:]) / g.ma_slow
            if ma5 <= ma20:
                skip_reasons['无信号'] += 1
                continue

            # 计算 RSI（用于评分，RSI 越低超卖越深分数越高）
            rsi_val = calculate_rsi(prices, g.rsi_period)[-1]

            # 计算从MA20的偏离：放宽范围，提高成交机会
            pullback_from_ma20 = (ma20 - cur_price) / ma20
            # 涨离MA20超过15%不买，跌离MA20超过15%也不买（大幅放宽）
            if pullback_from_ma20 < -0.15 or pullback_from_ma20 > 0.15:
                skip_reasons['无信号'] += 1
                continue

            # 计算评分
            score = 0.0
            trend_strength = (ma5 - ma20) / ma20
            trend_score = min(trend_strength * 500, 100)
            score += trend_score * g.score_weights['trend']

            pullback_score = max(0, (0.10 + pullback_from_ma20) / 0.10) * 100
            score += pullback_score * g.score_weights['pullback']

            volume_score = _calc_volume_score(volumes)
            score += volume_score * g.score_weights['volume']

            rsi_score = max(0, (60 - rsi_val) / 30) * 100
            score += rsi_score * g.score_weights['rsi']

            # 添加 MACD 评分
            macd_score = _calc_macd_score(prices)
            score += macd_score * g.score_weights['macd']

            candidates.append((code, score, rsi_val, cur_price, ma5, ma20))
        except Exception as e:
            skip_reasons['停牌'] += 1
            continue

    # 排序并取前10个候选股
    candidates.sort(key=lambda x: x[1], reverse=True)
    g.candidates = candidates[:10]

    log.info('[%s 候选股扫描] 扫%d只->候选%d [跳停牌%d/ST%d/涨跌停%d/低流动%d/无信号%d]' % (
        today_str, scan_count, len(g.candidates),
        skip_reasons['停牌'], skip_reasons['ST'],
        skip_reasons['涨跌停'], skip_reasons['成交额不足'], skip_reasons['无信号']))


# ============================================
# 中午弱股检视 - v18新增
# 每天11:25执行，识别持仓中走弱的股票，用更强的候选股替换
# ============================================
def _midday_review(context, data):
    """
    中午检视逻辑（优化版，放宽换仓条件）：
    1. 找出持仓中当日盈亏最差的2只（如果有的话）
    2. 同时从候选股池取评分最高的2只
    3. 如果候选股评分高于弱持仓，则卖出弱持仓，买入强候选（放宽条件）
    4. 仅在候选股池非空时执行
    """
    if not g.candidates:
        return
    holdings_now, holdings_info = _get_live_holdings(context)
    if len(holdings_now) == 0:
        return

    today = context.current_dt.date()

    # 计算每只持仓的当日盈亏
    weak_stocks = []
    for code in list(holdings_now):
        info = holdings_info.get(code, {})
        buy_price = info.get("buy_price", 0)
        sellable = info.get("sellable", 0)
        if sellable <= 0 or buy_price <= 0 or code not in data:
            continue
        cur_price = getattr(data[code], "close", 0)
        if cur_price == 0:
            continue
        pct = (cur_price - buy_price) / buy_price
        weak_stocks.append((code, pct, buy_price, sellable))

    if len(weak_stocks) == 0:
        return

    # 找最弱的2只
    weak_stocks.sort(key=lambda x: x[1])
    weakest = weak_stocks[:2]

    # 找最强的2只候选股
    top_candidates = g.candidates[:2]

    # 执行替换：放宽换仓条件，更容易触发
    for weak_code, weak_pct, weak_buy, weak_sellable in weakest:
        for cand_code, cand_score, cand_rsi, cand_price, _, _ in top_candidates:
            if cand_code == weak_code:
                continue
            if cand_code in holdings_now:
                continue
            # 候选股评分只要>20就可以尝试（从30降到20）
            buy_ok, buy_info = _is_intra_buy_signal(cand_code, data, context)
            if not buy_ok:
                continue
            # 只要弱持仓收益较低（<2%）或亏损就可以换仓
            if weak_pct < 0.02 and cand_score > 20:
                log.info("[中午检视] 替换弱持仓 %s 盈亏=%.1f%% -> %s 评分=%.1f"
                         " 原因：持仓走弱且有更强候选"
                         % (weak_code, weak_pct * 100, cand_code, cand_score))
                order(weak_code, -weak_sellable)
                g.need_position_sync = True
                g.positions.discard(weak_code)
                if weak_code in g.buy_dates:
                    del g.buy_dates[weak_code]
                # 立即买入候选股（用弱持仓卖出后的资金）
                min_unit = 200 if cand_code.startswith("688") else 100
                live_price = getattr(data[cand_code], "close", 0) if cand_code in data else cand_price
                if context.portfolio.cash > 0:
                    buy_amount = int(context.portfolio.cash / min_unit) * min_unit
                    if buy_amount >= min_unit:
                        order(cand_code, buy_amount)
                        g.trade_count += 1
                        g.need_position_sync = True
                        g.positions.add(cand_code)
                        g.buy_dates[cand_code] = today
                        log.info("[中午检视] 买入 %s 价=%.2f 数量=%d 评分=%.1f"
                                 % (cand_code, live_price, buy_amount, cand_score))
                break  # 换完一只就退出，避免一次换太多


# ============================================
# v16: scale-in second batch check
# ============================================
def _check_scale_in_second(context, data):
    if not g.scale_in_info:
        return

    today = context.current_dt.date()
    min_unit = 100

    for code in list(g.scale_in_info.keys()):
        info = g.scale_in_info[code]
        first_price = info['first_price']
        total_target = info['total_target']

        # clear if not today
        if code in g.buy_dates and g.buy_dates[code] != today:
            del g.scale_in_info[code]
            continue

        holdings_now, _ = _get_live_holdings(context)
        if code not in holdings_now:
            del g.scale_in_info[code]
            continue

        cur_price = getattr(data[code], 'close', 0) if code in data else 0
        if cur_price == 0:
            continue

        drop_pct = (cur_price - first_price) / first_price if first_price > 0 else 0
        if drop_pct <= g.scale_in_second_trigger:
            holdings_now2, holdings_info2 = _get_live_holdings(context)
            current_amount = holdings_info2.get(code, {}).get('amount', 0)
            remaining_target = total_target - current_amount
            if remaining_target >= min_unit and context.portfolio.cash >= cur_price * remaining_target:
                second_amount = int(remaining_target / min_unit) * min_unit
                second_amount = max(min_unit, second_amount)
                order(code, second_amount)
                log.info("BUY [第二批] %s 首批100.2f->现价100.2f(100.2f%%) 补100d股"
                         % (code, first_price, cur_price, drop_pct * 100, second_amount))
                del g.scale_in_info[code]
                g.need_position_sync = True
        else:
            # 价格回升\uff0c取消第二批待命
            del g.scale_in_info[code]


# ============================================
# 持仓满时：只盯盘卖出，不扫描不买入 - 省资源
# ============================================
def _watch_sell_only(context, data):
    """持仓已满 g.max_stocks，只检查卖出信号，跳过所有买入逻辑"""
    _check_and_sell_holdings(context, data)


# ============================================
# 持仓卖出检查（从 _watch_and_trade 抽取，供复用）
# ============================================
def _check_and_sell_holdings(context, data):
    """检查所有持仓的卖出信号，执行卖出（ATR动态止损 + 阶梯移动止损）"""
    holdings_now, holdings_info = _get_live_holdings(context)
    today = context.current_dt.date()

    for code in list(holdings_now):
        info = holdings_info[code]
        sellable = info['sellable']
        buy_price = info['buy_price']
        if sellable <= 0 or buy_price <= 0 or code not in data:
            continue
        cur_price = getattr(data[code], 'close', 0)
        if cur_price == 0:
            continue

        pct_change = (cur_price - buy_price) / buy_price

        stock_name = ''
        try:
            pos = get_position(code)
            stock_name = str(pos.name) if hasattr(pos, 'name') else ''
        except Exception:
            pass
        if stock_name and any(kw in stock_name for kw in ['ST', '*ST', '退市']):
            order(code, -sellable)
            g.need_position_sync = True
            g.positions.discard(code)
            pnl = (cur_price - buy_price) * sellable
            g.trade_count += 1
            g.total_profit += pnl
            if code in g.buy_dates:
                del g.buy_dates[code]
            log.info('WARNING [风控-ST清仓] %s %s 盈亏=%.2f(%.2f%%) 累计=%.2f'
                     % (code, stock_name, pnl, pct_change * 100, g.total_profit))
            continue

        today_open = getattr(data[code], 'open', 0)
        if today_open > 0:
            change_pct = (cur_price - today_open) / today_open
            if change_pct <= g.down_limit_pct:
                continue

        df = get_history(20, '1d', ['close', 'high', 'low'], code, fq=None)
        if df is None or len(df) < 20:
            continue
        prices = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        ma5 = sum(prices[-5:]) / 5
        ma20 = sum(prices[-20:]) / 20
        trend_up = ma5 > ma20

        atr = _calc_atr(highs, lows, prices, g.atr_period)
        atr_stop_price = buy_price - atr * g.atr_stop_multiplier
        atr_stop_pct = (atr_stop_price - buy_price) / buy_price if buy_price > 0 else g.fixed_stop
        effective_stop_pct = max(atr_stop_pct, g.fixed_stop)

        hold_days = 0
        if code in g.buy_dates:
            buy_d = g.buy_dates[code]
            if hasattr(buy_d, 'date'):
                buy_d = buy_d.date()
            hold_days = (today - buy_d).days

        rsi_val = calculate_rsi(prices, g.rsi_period)[-1]

        reason = ''
        if pct_change <= effective_stop_pct:
            reason = 'ATR止损(%.1f%%)' % (pct_change * 100)
        elif not trend_up:
            reason = '死叉离场'
        elif rsi_val >= g.rsi_sell and pct_change > 0.02:
            reason = 'RSI过热(%.0f)' % rsi_val

        if reason:
            order(code, -sellable)
            g.need_position_sync = True
            g.positions.discard(code)
            pnl = (cur_price - buy_price) * sellable
            g.trade_count += 1
            g.total_profit += pnl
            if code in g.buy_dates:
                del g.buy_dates[code]
            log.info('SELL [%s] %s 价=%.2f 盈亏=%.2f(%.2f%%) 持仓%d天 累计=%.2f' % (
                reason, code, cur_price, pnl, pct_change * 100, hold_days, g.total_profit))
            continue

        # 阶梯移动止损
        g.stock_high_price = getattr(g, "stock_high_price", {})
        high_price = g.stock_high_price.get(code, buy_price)
        if cur_price > high_price:
            g.stock_high_price[code] = cur_price
            high_price = cur_price

        trailing_loss = (high_price - cur_price) / high_price if high_price > 0 else 0
        max_profit = (high_price - buy_price) / buy_price if buy_price > 0 else 0
        trail_limit = g.trailing_stop
        for profit_level, trail_width in g.trail_tighten_levels:
            if max_profit >= profit_level:
                trail_limit = trail_width

        if pct_change > 0.01 and trailing_loss >= trail_limit:
            order(code, -sellable)
            g.need_position_sync = True
            g.positions.discard(code)
            pnl = (cur_price - buy_price) * sellable
            g.trade_count += 1
            g.total_profit += pnl
            if code in g.buy_dates:
                del g.buy_dates[code]
            log.info('SELL [阶梯移动止损(%.1f%%->%.1f%%)] %s 价=%.2f 盈亏=%.2f(%.2f%%) 高点=%.2f 累计=%.2f' % (
                trailing_loss * 100, trail_limit * 100, code, cur_price, pnl, pct_change * 100, high_price, g.total_profit))
            continue

        sell_ok, sell_reason, sell_info = _is_intra_sell_signal(
            code, data, context, buy_price, cur_price)
        if sell_ok:
            if code not in g.partial_sell_info:
                min_unit = 200 if code.startswith('688') else 100
                first_sell = int(sellable * g.scale_out_first_ratio / min_unit) * min_unit
                if first_sell < min_unit:
                    first_sell = sellable
                if first_sell > 0:
                    order(code, -first_sell)
                    g.partial_sell_info[code] = {
                        'remaining': sellable - first_sell,
                        'first_price': cur_price,
                        'reason': sell_reason,
                    }
                    g.need_position_sync = True
                    pnl = (cur_price - buy_price) * first_sell
                    g.total_profit += pnl
                    log.info('SELL [分批首批50%%] %s %s 价=%.2f 数量=%d 盈亏=%.2f 累计=%.2f'
                             % (sell_reason, code, cur_price, first_sell, pnl, g.total_profit))
            else:
                remaining = g.partial_sell_info[code]['remaining']
                order(code, -remaining)
                del g.partial_sell_info[code]
                g.need_position_sync = True
                g.positions.discard(code)
                pnl = (cur_price - buy_price) * remaining
                g.total_profit += pnl
                g.trade_count += 1
                if code in g.buy_dates:
                    del g.buy_dates[code]
                log.info('SELL [分批尾批] %s %s 价=%.2f 数量=%d 盈亏=%.2f 累计=%.2f'
                         % (sell_reason, code, cur_price, remaining, pnl, g.total_profit))


# ============================================
# 每分钟盯盘：持仓卖出 + 候选股买入
# ============================================
def _watch_and_trade(context, data):
    """
    持仓未满时：卖出检查 + 候选股买入
    """
    _check_and_sell_holdings(context, data)
    _check_scale_in_second(context, data)

    today = context.current_dt.date()
    holdings_now_after, _ = _get_live_holdings(context)
    now_h, now_m = context.current_dt.hour, context.current_dt.minute

    if now_h < 12:
        max_ratio = g.morning_max_ratio
    elif now_h < 14:
        max_ratio = 0.8
    else:
        max_ratio = 1.0
    available_slots = int(g.max_stocks * max_ratio) - len(holdings_now_after)
    available_slots = max(0, available_slots)
    if available_slots <= 0 or context.portfolio.cash <= 0:
        return

    per_stock = min(context.portfolio.cash / available_slots, g.max_per_stock)
    buy_count = 0

    for code, score, rsi_val, cur_price, ma5, ma20 in g.candidates:
        if buy_count >= available_slots:
            break
        if code in holdings_now_after:
            continue
        if code in g.buy_dates and g.buy_dates[code] == today:
            continue
        min_unit = 200 if code.startswith('688') else 100
        if context.portfolio.cash < cur_price * min_unit:
            continue

        buy_ok, buy_info = _is_intra_buy_signal(code, data, context)
        if not buy_ok:
            continue

        live_price = getattr(data[code], 'close', 0) if code in data else cur_price
        buy_amount = int(per_stock / live_price / min_unit) * min_unit
        if buy_amount < min_unit:
            continue

        first_amount = int(buy_amount * g.scale_in_first_ratio / min_unit) * min_unit
        if first_amount < min_unit:
            first_amount = min_unit

        order(code, first_amount)
        g.scale_in_info[code] = {
            'first_price': live_price,
            'first_amount': first_amount,
            'total_target': buy_amount,
            'first_time': context.current_dt,
        }
        buy_count += 1
        g.trade_count += 1
        g.need_position_sync = True
        g.positions.add(code)
        g.buy_dates[code] = today
        ratio_pct = g.scale_in_first_ratio * 100
        log.info('BUY [首批%.0f%%] %s 价=%.2f 数量=%d RSI=%.1f 评分=%.1f'
                 ' 日内位置=%.2f 量比=%.2f'
                 % (ratio_pct, code, live_price, first_amount, rsi_val, score,
                    buy_info.get('ratio', 0), buy_info.get('vol_ratio', 0)))


# ============================================
# 多因子评分辅助函数
# ============================================
def _calc_macd_score(prices):
    """MACD 评分（优化版，更容易通过）：放宽要求，提高成交率"""
    try:
        if len(prices) < 25:  # 从35降到25
            return 50.0

        # 计算 MACD (12, 26, 9)
        ema12 = _calc_ema(prices, 12)
        ema26 = _calc_ema(prices, 26)

        # 取较短的长度对齐
        min_len = min(len(ema12), len(ema26))
        if min_len < 5:  # 从10降到5
            return 50.0

        dif = [ema12[i] - ema26[i] for i in range(min_len)]
        dea = _calc_ema(dif, 9)
        macd = [(dif[i] - dea[min(len(dea), i)]) * 2
                for i in range(min(len(dif), len(dea)))]

        if len(macd) < 5:  # 从10降到5
            return 50.0

        # 简化判断：只要MACD不在明显的下跌趋势就可以
        latest_macd = macd[-1]
        prev_macd = macd[-3] if len(macd) >= 3 else latest_macd
        
        # 只要最新MACD >= 之前的MACD，或者MACD在上升趋势，就给高分
        if latest_macd >= prev_macd - 0.01:
            return 60.0  # 上升或稳定，高分
        elif latest_macd > -0.5:
            return 50.0  # 中性
        else:
            return 40.0  # 较差
    except Exception:
        return 50.0  # 出错给中间分，不中断扫描


def _calc_volume_score(volumes):
    """量比评分（优化版，放宽条件）：更容易获得高分"""
    if len(volumes) < 5:  # 从10降到5
        return 50.0

    # 量比 = 今日成交量 / 5日均量
    today_vol = volumes[-1]
    avg_vol_arr = volumes[-4:-1] if len(volumes) >= 4 else volumes  # 缩短计算周期
    if len(avg_vol_arr) == 0 or sum(avg_vol_arr) == 0:
        return 50.0

    avg_vol = sum(avg_vol_arr) / len(avg_vol_arr)
    vol_ratio = today_vol / avg_vol if avg_vol > 0 else 1.0

    if vol_ratio >= 1.5:
        return 80.0  # 倍量（从2.0降到1.5）
    elif vol_ratio >= 1.0:
        return 60.0  # 放量（从1.5降到1.0）
    elif vol_ratio >= 0.7:
        return 50.0  # 正常（从1.0降到0.7）
    else:
        return 40.0  # 缩量（从30提到40）


# ============================================
# 日内买卖点验证（v13 重构）
# 核心逻辑：先等振幅区间形成（开盘N分钟后），
# 再判断位置 + 量价结构，综合决定是否买卖
# ============================================

def _is_intra_buy_signal(code, data, context):
    """
    v15 买点验证（盈利优化版，更严格的入场价格）：
    条件1：开盘等待 g.open_wait_minutes 分钟，让振幅区间形成
    条件2：价格位于日内区间下 g.intra_buy_zone 以内（收紧到35%）
    条件2b：14:00后放宽到 g.late_buy_zone（下午低位更可靠）
    条件3：RSI < 50（更严格，买更超卖的）
    条件4：量价配合（量比合理 + 不能缩量）
    条件5：MACD 中性即可
    条件6：价格靠近MA5支撑加分（趋势中回调买入）
    """
    now = context.current_dt
    h, m = now.hour, now.minute

    if not _is_trading_time(context):
        return False, {}

    # 条件1：等待振幅区间形成（排除午休时段）
    if h == 9 and m < g.open_wait_minutes:
        return False, {}
    if h < 9 or (h == 11 and m > 30) or h == 12:
        return False, {}

    try:
        df_min = get_history(70, "1m", ["open", "high", "low", "close", "volume"], code, fq=None)
        if df_min is None or len(df_min) < 10:
            return False, {}

        cur_price = float(getattr(data[code], "close", 0)) if code in data else float(df_min["close"].iloc[-1])

        # 过滤只要今日的分钟K线
        now_dt = context.current_dt
        today_start = now_dt.replace(hour=9, minute=30, second=0, microsecond=0)
        try:
            if hasattr(df_min.index, 'date'):
                mask = df_min.index.to_series().dt.date == now_dt.date()
            else:
                mask = [True] * len(df_min)
            df_min = df_min[mask]
        except Exception:
            pass

        if len(df_min) < 3:
            return False, {}

        day_high = float(df_min["high"].max())
        day_low = float(df_min["low"].min())
        day_range = day_high - day_low

        # 条件2：价格在日内低位区（下午放宽）
        if day_range < 0.001:
            price_ratio = 0.5
        else:
            price_ratio = (cur_price - day_low) / day_range

        # 下午14点后放宽买入区间
        buy_zone = g.intra_buy_zone
        if g.late_buy_boost and h >= 14:
            buy_zone = g.late_buy_zone

        if price_ratio >= buy_zone:
            return False, {"reason": "非低位区", "ratio": price_ratio}

        # 条件3：RSI < 50（收紧，买更超卖的票）
        rsi_vals = calculate_rsi(df_min["close"].values, g.rsi_period)
        rsi_now = rsi_vals[-1] if rsi_vals else 50
        rsi_ok = rsi_now < 50

        # 条件4：量价配合（量比不能太离谱 + 不能严重缩量）
        recent_vol = float(df_min["volume"].iloc[-1])
        avg_vol_ref = float(df_min["volume"].iloc[-6:-1].mean()) if len(df_min) > 5 else recent_vol
        vol_ratio = recent_vol / avg_vol_ref if avg_vol_ref > 0 else 1
        volume_reasonable = (avg_vol_ref > 0) and (vol_ratio <= 2.0) and (vol_ratio >= 0.5)

        # 条件5：MACD 只要不是明显看空即可
        macd_score = _calc_macd_score(df_min["close"].values)
        macd_ok = macd_score >= 40

        # 条件6：价格靠近MA5支撑加分（趋势中回调）
        df_daily = get_history(10, '1d', ['close'], code, fq=None)
        near_ma5_bonus = False
        if df_daily is not None and len(df_daily) >= 5:
            ma5 = sum(df_daily['close'].values[-5:]) / 5
            # 价格在MA5附近±1.5%范围内，说明是趋势回调买入
            if abs(cur_price - ma5) / ma5 < 0.015 and cur_price <= ma5:
                near_ma5_bonus = True

        # 买入条件
        buy_signal = volume_reasonable and rsi_ok and macd_ok

        if not buy_signal:
            return False, {"reason": "条件未满足", "ratio": price_ratio, "rsi": rsi_now, "macd": macd_score}

        return True, {
            "ratio": price_ratio,
            "rsi": rsi_now,
            "vol_ratio": vol_ratio,
            "low_zone": buy_zone,
            "macd": macd_score,
            "near_ma5": near_ma5_bonus,
        }
    except Exception as e:
        return False, {"reason": "异常", "err": str(e)}


def _is_intra_sell_signal(code, data, context, buy_price, cur_price):
    """
    v15 卖点验证（盈利优化版，更严格的出场价格）：
    P0: 固定止损底线 -3%，立即出（由ATR止损覆盖，这里只做保底）
    P1: 阶梯式移动止损（盈利越多止损越紧，已在 _check_and_sell_holdings 处理）
    P2: 盈利 >= 8%，在高位（>65%）优先出
    P3: 盈利 >= 15%，在高位必须出
    P4: 日内高位（>65%）+ 放量滞涨，无条件出

    日内高低价使用当日已形成区间，不限制窗口时段。
    """
    pct_change = (cur_price - buy_price) / buy_price
    now = context.current_dt
    h, m = now.hour, now.minute

    # ---- P0 固定止损底线 ----
    if pct_change <= g.fixed_stop:
        return True, "固定止损(%.1f%%)" % (pct_change * 100), {}

    # ---- P1 阶梯式移动止损 ----
    g.stock_high_price = getattr(g, "stock_high_price", {})
    high_price = g.stock_high_price.get(code, buy_price)
    if cur_price > high_price:
        g.stock_high_price[code] = cur_price
        high_price = cur_price

    trailing_loss = (high_price - cur_price) / high_price if high_price > 0 else 0
    max_profit = (high_price - buy_price) / buy_price if buy_price > 0 else 0
    trail_limit = g.trailing_stop
    for profit_level, trail_width in g.trail_tighten_levels:
        if max_profit >= profit_level:
            trail_limit = trail_width

    if pct_change > 0.01 and trailing_loss >= trail_limit:
        return True, "阶梯移动止损(%.1f%%→%.1f%%)" % (trailing_loss * 100, trail_limit * 100), {"high_price": high_price}

    try:
        df_min = get_history(70, "1m", ["open", "high", "low", "close", "volume"], code, fq=None)
        if df_min is None or len(df_min) < 10:
            pass
        else:
            # 过滤只要今日的分钟K线
            try:
                if hasattr(df_min.index, 'date'):
                    mask = df_min.index.to_series().dt.date == context.current_dt.date()
                else:
                    mask = [True] * len(df_min)
                df_min = df_min[mask]
            except Exception:
                pass

            if len(df_min) < 5:
                pass
            else:
                day_low = float(df_min["low"].min())
                day_high = float(df_min["high"].max())
                day_range = day_high - day_low

                if day_range >= 0.001:
                    price_ratio = (cur_price - day_low) / day_range
                    in_high_zone = price_ratio > g.intra_sell_zone  # > 65%

                    # 量能：当前量 / 前5分钟均量
                    avg_vol = float(df_min["volume"].iloc[-6:-1].mean()) if len(df_min) > 5 else 1
                    recent_vol = float(df_min["volume"].iloc[-1])
                    vol_ratio = recent_vol / avg_vol if avg_vol > 0 else 1
                    vol_expanding = vol_ratio > 1.5

                    # 价格变化：最近10分钟涨跌幅
                    price_change_10m = 0.0
                    if len(df_min) >= 10:
                        p_start = float(df_min["close"].iloc[-10])
                        if p_start > 0:
                            price_change_10m = (float(df_min["close"].iloc[-1]) - p_start) / p_start
                    price_stalling = price_change_10m < 0.005  # 10分钟内涨幅不足0.5%

                    # ---- P3: 盈利 >= 15% 且在高位，必须出 ----
                    if pct_change >= g.profit_target_2 and in_high_zone:
                        return True, "二级止盈(%.1f%%)" % (pct_change * 100), {"ratio": price_ratio}

                    # ---- P2: 盈利 >= 8% 且在高位，优先出 ----
                    if pct_change >= g.profit_target_1 and in_high_zone:
                        reason = "一级止盈(%.1f%%)" % (pct_change * 100)
                        if vol_expanding and price_stalling:
                            reason += "+滞涨"
                        return True, reason, {"ratio": price_ratio, "vol_ratio": vol_ratio}

                    # ---- P4: 高位 + 放量滞涨，要求盈利>2% ----
                    if in_high_zone and vol_expanding and price_stalling and pct_change > 0.02:
                        return True, "高位滞涨出(%.1f%%)" % (pct_change * 100), {"ratio": price_ratio}

        # ---- 14:45后尾盘强平，不留隔夜风险 ----
        if h == 14 and m >= 45:
            return True, "尾盘强平", {}

    except Exception:
        pass

    return False, "", {}


# ============================================
# 旧函数（v12 兼容，下13删除）
# ============================================
def _is_near_low(code, data, context):
    """兼容旧版，已废弃，由 _is_intra_buy_signal 替代"""
    return True, 0.5


def _is_near_high(code, data, context):
    """兼容旧版，已废弃，由 _is_intra_sell_signal 替代"""
    return True, 0.5


def _calc_trend_score(prices):
    """趋势评分：接近 MA20 且在 MA60 附近 = 超卖反弹位置好"""
    if len(prices) < 60:
        return 50.0

    ma20_arr = prices[-20:]
    ma60_arr = prices[-60:]
    if len(ma20_arr) < 20 or len(ma60_arr) < 60:
        return 50.0

    ma20 = sum(ma20_arr) / 20
    ma60 = sum(ma60_arr) / 60
    cur = prices[-1]

    # 价格在 MA20 下方且接近 MA20 = 超卖位置
    if ma20 <= 0:
        return 50.0

    dist_ma20 = (ma20 - cur) / ma20

    if dist_ma20 > 0.05:
        return 80.0  # 明显低于 MA20，超卖
    elif dist_ma20 > 0:
        return 60.0  # 略低于 MA20
    else:
        return 40.0  # 已在 MA20 上方


def _calc_ema(data, period):
    """计算 EMA"""
    if not data or len(data) < period:
        return [data[-1]] if data else [0]

    multiplier = 2.0 / (period + 1)
    ema = [sum(data[:period]) / period]
    for i in range(period, len(data)):
        ema.append((data[i] - ema[-1]) * multiplier + ema[-1])
    return ema


# ============================================
# 持仓盯盘 - v10 趋势感知
# ============================================
def _check_holdings(context, data):
    """检查所有持仓是否需要卖出"""
    # 统一持仓获取（交易模式用 get_all_positions，回测用 get_position）
    holdings_now, holdings_info = _get_live_holdings(context)
    today = context.current_dt.date()

    for code in holdings_now:
        info = holdings_info[code]
        sellable = info["sellable"]
        buy_price = info["buy_price"]
        if sellable <= 0 or buy_price <= 0 or code not in data:
            continue
        cur_price = getattr(data[code], "close", 0)
        if cur_price == 0:
            continue

        pct_change = (cur_price - buy_price) / buy_price

        # ST/退市风控
        stock_name = ""
        try:
            pos = get_position(code)
            stock_name = str(pos.name) if hasattr(pos, "name") else ""
        except Exception:
            pass
        if stock_name and any(kw in stock_name for kw in ["ST", "*ST", "退市"]):
            order(code, -sellable)
            g.need_position_sync = True  # 卖出后需要重新同步持仓
            pnl = (cur_price - buy_price) * sellable
            g.trade_count += 1
            g.total_profit += pnl
            if code in g.buy_dates:
                del g.buy_dates[code]
            log.info("🚨 [风控-ST持仓清仓] %s 名称=%s 价=%.2f 盈亏=%.2f 累计=%.2f"
                     % (code, stock_name, cur_price, pnl, g.total_profit))
            continue

        # 跌停封板跳过止损
        today_open = 0
        try:
            today_open = getattr(data[code], "open", 0)
        except Exception:
            pass
        if today_open > 0:
            change_pct = (cur_price - today_open) / today_open
            if change_pct <= g.down_limit_pct:
                continue

        # 获取历史数据
        df = get_history(g.scan_days, "1d", ["close", "high"], code, fq=None)
        if df is None or len(df) < 20:
            continue
        prices = df["close"].values
        highs = df["high"].values

        ma5 = sum(prices[-5:]) / 5
        ma20 = sum(prices[-20:]) / 20
        trend_up = ma5 > ma20

        # 持仓天数（仅限本策略买入的票，防止对历史仓位误判时间止损）
        hold_days = 0
        if code in g.buy_dates:
            buy_d = g.buy_dates[code]
            if hasattr(buy_d, "date"):
                buy_d = buy_d.date()
            hold_days = (today - buy_d).days

        rsi_val = calculate_rsi(prices, g.rsi_period)[-1]

        reason = ""

        # 1. 止损（优先）
        if pct_change <= -g.stop_loss:
            reason = "止损"
        # 2. 趋势破坏（MA5 下穿 MA20 = 死叉，核心卖出信号）
        elif not trend_up:
            reason = "死叉离场"
        # 3. RSI 过热 + 有盈利（加速离场，不让利润回吐太多）
        elif rsi_val >= g.rsi_sell and pct_change > 0.02:
            reason = "RSI过热离场(%.0f)" % rsi_val
        # 4. 时间止损（仅限本策略买入的票，趋势走坏时强制出）

        if reason:
            # v13: 止损/死叉/时间止损立即执行，不等待高位
            order(code, -sellable)
            g.need_position_sync = True  # 卖出后需要重新同步持仓
            pnl = (cur_price - buy_price) * sellable
            g.trade_count += 1
            g.total_profit += pnl
            if code in g.buy_dates:
                del g.buy_dates[code]
            log.info("★★★ [%s] %s 价=%.2f 盈亏=%.2f(%.2f%%) 持仓%d天 趋势%s 累计=%.2f" % (
                reason, code, cur_price, pnl, pct_change * 100, hold_days,
                "↑" if trend_up else "↓", g.total_profit))
            continue

        # v13: 日内卖点信号（止盈/移动止损/高位滞涨）
        sell_ok, sell_reason, sell_info = _is_intra_sell_signal(
            code, data, context, buy_price, cur_price)
        if sell_ok:
            order(code, -sellable)
            g.need_position_sync = True
            pnl = (cur_price - buy_price) * sellable
            g.trade_count += 1
            g.total_profit += pnl
            if code in g.buy_dates:
                del g.buy_dates[code]
            ratio = sell_info.get('ratio', 0)
            log.info("★★★ [盯盘-日内卖点] %s %s 价=%.2f 盈亏=%.2f(%.2f%%) 日内位置=%.2f 累计=%.2f" % (
                sell_reason, code, cur_price, pnl, pct_change * 100, ratio, g.total_profit))


# ============================================
# 盘后
# ============================================
def after_trading_end(context, data):
    g.scan_done_today = False
    _check_unfilled_orders(context)

    # ---- 账户信息 ----
    pf = context.portfolio
    total_val = pf.total_value
    cash = pf.cash
    positions_value = total_val - cash
    daily_pnl = getattr(pf, "daily_pnl", 0)
    daily_returns = getattr(pf, "daily_returns", 0)

    log.info("=" * 60)
    log.info("[收盘-账户] 总资产=%.2f | 持仓市值=%.2f | 现金=%.2f" % (
        total_val, positions_value, cash))
    log.info("[收盘-账户] 当日盈亏=%.2f | 当日收益率=%.2f%%" % (
        daily_pnl, daily_returns * 100))

    # ---- 持仓明细 ----
    holdings_count = 0
    for code in g.positions:
        pos = get_position(code)
        if pos.amount > 0:
            holdings_count += 1
            buy_price = pos.cost_basis
            cur_price = getattr(data[code], "close", 0) if code in data else 0
            pct_change = (cur_price - buy_price) / buy_price if buy_price > 0 else 0
            market_val = cur_price * pos.amount
            pnl = (cur_price - buy_price) * pos.amount
            log.info("[持仓] %s 数量=%d 成本=%.2f 现价=%.2f 市值=%.2f 盈亏=%.2f(%.2f%%)" % (
                code, pos.amount, buy_price, cur_price, market_val, pnl, pct_change * 100))

    log.info("[收盘-统计] 持仓%d只 | 累计交易%d次 | 累计盈亏=%.2f" % (
        holdings_count, g.trade_count, g.total_profit))
    log.info("=" * 60)


def _check_unfilled_orders(context):
    try:
        orders = get_orders()
        for oid, o in orders.items():
            status = getattr(o, "status", None)
            if status in [0, 2, 3]:
                code = getattr(o, "security", "unknown")
                amount = getattr(o, "amount", 0)
                if status == 0:
                    log.info("[风控-未成交] %s 数量%d 当日未成交，次日重新评估" % (code, abs(amount)))
                elif status == 2:
                    log.info("[风控-废单] %s 数量%d 被拒，次日重新评估" % (code, abs(amount)))
                try:
                    cancel_order(oid)
                except Exception:
                    pass
    except Exception:
        pass


# ============================================
# ATR 计算（Average True Range）
# ============================================
def _calc_atr(highs, lows, closes, period=14):
    """计算 ATR 用于动态止损，波动大的股给更宽的止损空间"""
    if len(highs) < period + 1 or len(lows) < period + 1 or len(closes) < period + 1:
        # 数据不足，返回收盘价的2%作为默认值
        return closes[-1] * 0.02 if len(closes) > 0 else 1.0

    tr_list = []
    for i in range(1, len(highs)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1])
        )
        tr_list.append(tr)

    if len(tr_list) < period:
        return sum(tr_list) / len(tr_list) if tr_list else closes[-1] * 0.02

    # 用最近 period 个 TR 的均值
    atr = sum(tr_list[-period:]) / period
    return atr


# ============================================
# RSI 计算
# ============================================
def calculate_rsi(prices, period=14):
    n = len(prices)
    if n < period + 1:
        return [50.0] * n
    rsi = [50.0] * period
    
    # 计算初始的 gain 和 loss
    gain = 0.0
    loss = 0.0
    for j in range(1, period + 1):
        delta = prices[j] - prices[j - 1]
        if delta > 0:
            gain += delta
        else:
            loss -= delta
    avg_gain = gain / period
    avg_loss = loss / period
    
    # 计算第一个 RSI 值
    if avg_loss == 0.0:
        rsi.append(100.0)
    else:
        rs = avg_gain / avg_loss
        rsi.append(100.0 - 100.0 / (1.0 + rs))
    
    # 用移动平均法计算后续 RSI 值，避免重复计算
    for i in range(period + 1, n):
        delta = prices[i] - prices[i - 1]
        current_gain = delta if delta > 0 else 0
        current_loss = -delta if delta < 0 else 0
        
        avg_gain = (avg_gain * (period - 1) + current_gain) / period
        avg_loss = (avg_loss * (period - 1) + current_loss) / period
        
        if avg_loss == 0.0:
            rsi.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi.append(100.0 - 100.0 / (1.0 + rs))
    return rsi