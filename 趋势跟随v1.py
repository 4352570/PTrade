# -*- coding: utf-8 -*-
"""
PTrade 多股票策略 - 趋势跟随 v11
===========================================================
核心理念：顺势而为，不逆势抄底

v10(v10 -> v11) 改造说明：
  - 从 RSI 超卖均值回归 → 趋势确认回调买入
  - 入场：趋势确立（MA5>MA20） + 回调到均线附近 + RSI 适度
  - 出场：MA5 下穿 MA20（死叉），或止损，或时间止损
  - 目标：让利润奔跑，截断亏损，跑赢沪深300基准

作者：QClaw
日期：2026-04-13
"""

import datetime
import math


# ============================================
# ============================================
# g.universe：扫描股票池（固定不变，用于候选股筛选）
# g.positions：当前实际持仓集合（实盘由券商同步，回测由买卖操作维护）
# 两者职责完全分离，禁止混用
# ============================================
g.universe = [
    # --- 301系列（创业板，格式修正 + 2021年后新开）---
    # --- 301系列（创业板，格式修正 + 2021年后新开）---
    "301658.SZ", "301667.SZ", "301373.SZ", "301043.SZ", "301079.SZ",
    "301005.SZ", "301609.SZ", "301606.SZ", "301636.SZ", "301137.SZ",
    "301357.SZ", "301396.SZ", "301071.SZ", "301308.SZ", "301136.SZ",
    "301158.SZ", "301638.SZ", "301085.SZ", "301408.SZ", "301179.SZ",
    "301526.SZ", "301141.SZ", "301662.SZ", "001209.SZ", "301321.SZ",
    "301160.SZ", "301120.SZ", "301563.SZ", "301171.SZ", "301117.SZ",
    "301293.SZ", "301678.SZ", "301042.SZ", "301235.SZ", "301551.SZ",
    "301159.SZ", "301213.SZ", "301001.SZ",

    # --- 603/688系列（沪市）---
    "603778.SS", "603353.SS", "603601.SS", "600343.SS", "603163.SS",
    "603598.SS", "600691.SS", "603216.SS", "601933.SS", "600678.SS",
    "603373.SS", "688585.SS", "603716.SS", "603175.SS", "603017.SS",
    "600973.SS", "603629.SS", "603803.SS", "605178.SS", "603773.SS",
    "603232.SS", "601096.SS", "605299.SS", "603352.SS", "603938.SS",
    "603898.SS", "603727.SS", "603278.SS", "603687.SS", "605136.SS",
    "603686.SS", "605188.SS", "603859.SS", "603132.SS", "603619.SS",
    "603052.SS", "603618.SS", "603667.SS", "603123.SS", "603829.SS",
    "603757.SS", "603103.SS", "603698.SS", "603051.SS", "603256.SS",
    "603936.SS", "603366.SS", "603011.SS", "603191.SS", "603396.SS",
    "603122.SS", "605222.SS", "605123.SS", "605007.SS", "605028.SS",
    "605580.SS", "605318.SS", "605090.SS", "605099.SS", "605598.SS",
    "688353.SS", "688392.SS", "688726.SS", "688790.SS", "688372.SS",
    "688143.SS", "688503.SS", "688033.SS", "688246.SS", "688485.SS",
    "688365.SS", "688102.SS", "688759.SS", "688710.SS", "688205.SS",
    "688313.SS", "688626.SS", "688662.SS", "688028.SS", "688011.SS",
    "688375.SS", "688335.SS", "688676.SS", "688586.SS", "688081.SS",
    "688691.SS", "688119.SS", "688660.SS", "688132.SS", "688172.SS",
    "688195.SS", "688229.SS", "688270.SS", "688387.SS", "688523.SS",
    "688568.SS", "688622.SS", "688623.SS", "688766.SS", "688805.SS",

    # --- 600/601系列（沪市主板）---
    "600722.SS", "600828.SS", "600118.SS", "600759.SS", "601212.SS",
    "600693.SS", "600683.SS", "600227.SS", "600879.SS", "600821.SS",
    "600838.SS", "600468.SS", "600268.SS", "601611.SS", "600785.SS",
    "600550.SS", "600370.SS", "601218.SS", "600556.SS", "600775.SS",
    "600339.SS", "601606.SS", "600089.SS", "600367.SS", "600501.SS",
    "601929.SS", "600108.SS", "600313.SS", "600076.SS", "600618.SS",
    "600681.SS", "600302.SS", "600868.SS", "600236.SS", "600955.SS",
    "600839.SS", "600583.SS", "600330.SS", "600362.SS", "600032.SS",
    "600026.SS", "600021.SS", "600409.SS", "600531.SS", "600058.SS",
    "600376.SS", "600537.SS", "600105.SS", "600170.SS", "600192.SS",
    "600198.SS", "600230.SS", "600266.SS", "600271.SS", "600280.SS",
    "600299.SS", "600301.SS", "600333.SS", "600391.SS", "600397.SS",
    "600498.SS", "600506.SS", "600527.SS", "600547.SS", "600590.SS",
    "600617.SS", "600676.SS", "600726.SS", "600791.SS", "600800.SS",
    "600858.SS", "600871.SS", "600916.SS", "600968.SS", "600986.SS",
    "600989.SS", "601015.SS", "601016.SS", "601069.SS", "601112.SS",
    "601116.SS", "601126.SS", "601133.SS", "601179.SS", "601226.SS",
    "601330.SS", "601360.SS", "601616.SS", "601669.SS", "601678.SS",
    "601698.SS", "601700.SS", "601808.SS", "601868.SS", "601869.SS",
    "601975.SS",

    # --- 000/001/002/003系列（深市主板/中小板）---
    "002969.SZ", "002361.SZ", "001896.SZ", "002112.SZ", "002565.SZ",
    "002757.SZ", "002931.SZ", "002131.SZ", "000981.SZ", "002716.SZ",
    "002339.SZ", "002201.SZ", "002828.SZ", "002510.SZ", "002971.SZ",
    "002150.SZ", "002278.SZ", "002025.SZ", "002298.SZ", "002165.SZ",
    "002187.SZ", "002207.SZ", "002195.SZ", "002173.SZ", "002149.SZ",
    "002202.SZ", "002181.SZ", "002177.SZ", "002179.SZ", "002190.SZ",
    "002208.SZ", "002261.SZ", "002272.SZ", "002291.SZ", "002300.SZ",
    "002309.SZ", "002358.SZ", "002366.SZ", "002378.SZ", "002383.SZ",
    "002407.SZ", "002470.SZ", "002490.SZ", "002519.SZ", "002606.SZ",
    "002629.SZ", "002682.SZ", "002703.SZ", "002733.SZ", "002792.SZ",
    "002905.SZ", "002927.SZ", "002929.SZ", "002952.SZ", "002995.SZ",
    "000815.SZ", "000816.SZ", "000878.SZ", "000899.SZ", "000993.SZ",
    "000630.SZ", "000657.SZ", "000659.SZ", "000703.SZ", "000767.SZ",
    "000798.SZ", "000858.SZ", "000862.SZ", "000890.SZ", "000901.SZ",
    "000912.SZ", "000962.SZ", "000968.SZ", "000995.SZ", "001255.SZ",
    "001258.SZ", "001280.SZ", "001316.SZ", "001330.SZ", "001337.SZ",
    "001369.SZ", "001382.SZ", "003009.SZ", "003018.SZ", "003035.SZ",
    "000688.SZ", "000056.SZ", "000066.SZ",

    # --- 300系列（创业板）---
    "300785.SZ", "300163.SZ", "300191.SZ", "300058.SZ", "300189.SZ",
    "002218.SZ", "300053.SZ", "300209.SZ", "300887.SZ", "300589.SZ",
    "300658.SZ", "300383.SZ", "300040.SZ", "300758.SZ", "300505.SZ",
    "300945.SZ", "300135.SZ", "300812.SZ", "300617.SZ", "300927.SZ",
    "300265.SZ", "300102.SZ", "300753.SZ", "300943.SZ", "300277.SZ",
    "300591.SZ", "300335.SZ", "300377.SZ", "300990.SZ", "300721.SZ",
    "300766.SZ", "300830.SZ", "300839.SZ", "300900.SZ", "300963.SZ",
    "300986.SZ", "300111.SZ", "300118.SZ", "300123.SZ", "300136.SZ",
    "300157.SZ", "300228.SZ", "300242.SZ", "300249.SZ", "300251.SZ",
    "300291.SZ", "300303.SZ", "300317.SZ", "300369.SZ", "300483.SZ",
    "300516.SZ", "300528.SZ", "300612.SZ", "300708.SZ", "300731.SZ",
    "300739.SZ", "300997.SZ", "300063.SZ", "300072.SZ", "300080.SZ",
    "300885.SZ",
]


# ============================================
# 初始化
# ============================================
def initialize(context):
    g.max_stocks = 10       # 持仓上限 10 只
    g.max_per_stock = 200000  # 每只股票最大持仓金额（元）
    g.rsi_buy = 35          # 【趋势跟随】入场 RSI 区间上限
    g.rsi_sell = 65         # RSI 超买卖出（趋势破坏时）
    g.stop_loss = 0.05      # 止损 5%
    g.rsi_period = 14
    g.min_avg_amount = 10000000  # 最小日均成交额（元）
    g.scan_days = 65
    g.up_limit_pct = 0.095
    g.down_limit_pct = -0.095

    # v11 趋势跟随新增参数
    g.max_hold_days = 30    # 最大持仓天数（趋势跟随让利润跑，时间给够）
    g.ma_fast = 5           # 快速均线周期
    g.ma_slow = 20          # 慢速均线周期
    g.pullback_max = 0.08   # 入场时允许从均线回调的最大幅度（8%以内）
    g.score_weights = {     # 多因子权重
        "trend": 0.30,       # 趋势强度（MA5 vs MA20）
        "pullback": 0.25,    # 回调幅度（越接近均线越好）
        "volume": 0.25,      # 放量确认
        "rsi": 0.20,         # RSI 健康程度（不过热不超卖）
    }

    g.trade_count = 0
    g.total_profit = 0
    g.scan_done_today = False
    g.last_scan_date = ""
    g.buy_dates = {}  # 记录买入日期，用于时间止损
    g.positions = set()  # 当前实际持仓代码集合（由 _sync_live_positions 同步，或买卖时维护）
    g.morning_scan_done = False   # 早盘窗口（09:35-11:30）是否已完成
    g.afternoon_scan_done = False  # 午盘窗口（14:45-15:00）是否已完成
    g.is_first_run = True
    g.use_real_positions = False  # True=交易模式(用get_all_positions)，False=回测模式(用get_position)
    g.need_position_sync = True  # 持仓同步标志，买卖后重置为True

    set_universe(g.universe)

    log.info("=" * 65)
    log.info("趋势跟随策略 v11 启动")
    log.info("股票池: %d 只 | 同时持仓上限: %d 只" % (len(g.universe), g.max_stocks))
    log.info("总资产: %.2f | 可用资金: %.2f" % (
        context.portfolio.portfolio_value, context.portfolio.cash))
    log.info("入场逻辑：MA5>MA20（趋势确立）+ RSI 30-65（健康回调）+ 回调<8%% + 放量")
    log.info("出场逻辑：MA5 下穿 MA20（死叉）| 止损%.0f%% | 时间止损%d天 | RSI>65加速离场" % (
        g.stop_loss * 100, g.max_hold_days))
    log.info("多因子权重: 趋势=%.0f%% 回调=%.0f%% 量能=%.0f%% RSI=%.0f%%" % (
        g.score_weights["trend"] * 100, g.score_weights["pullback"] * 100,
        g.score_weights["volume"] * 100, g.score_weights["rsi"] * 100))
    log.info("=" * 65)


# ============================================
# 每天开盘前：完整扫描（仅触发一次）
# ============================================
def before_trading_start(context, data):
    today_str = str(context.current_dt.date())
    if g.last_scan_date != today_str:
        g.scan_done_today = False
        g.morning_scan_done = False
        g.afternoon_scan_done = False
        g.last_scan_date = today_str
    log.info('[开盘啦] 策略启动， %s' % today_str)

# ============================================
# 每分钟：日内扫描 + 持仓盯盘
# ============================================
def handle_data(context, data):
    now = context.current_dt
    h, m = now.hour, now.minute

    # 非交易时段跳过
    if not _is_trading_time(context):
        return

    # ---- 同步券商持仓（买卖后自动重置）----
    _sync_live_positions(context)

    # 持仓盯盘（每分钟检查）
    _check_holdings(context, data)

    # ---- 盘中启动兜底：策略第一次运行时检测 ----
    if g.is_first_run:
        g.is_first_run = False
        log.info("[盘中启动] 策略在交易时段中途启动，立即执行扫描")
        _do_full_scan(context, data)
        # 根据当前所处窗口标记对应扫描已完成，防止窗口内重复触发
        if h < 11 or (h == 11 and m <= 30):
            g.morning_scan_done = True
        else:
            g.afternoon_scan_done = True
        return  # 启动时本次已扫描，直接返回

    # ---- 早盘窗口扫描（09:35-11:30，触发一次）----
    if not g.morning_scan_done and h == 9 and m >= 35:
        _do_full_scan(context, data)
        g.morning_scan_done = True
        return

    # ---- 午盘窗口扫描（14:45-15:00，触发一次）----
    if not g.afternoon_scan_done and h == 14 and m >= 45:
        _do_full_scan(context, data)
        g.afternoon_scan_done = True
        return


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
        except Exception:
            pass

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
        log.info("=" * 50)
        log.info("【持仓同步】共 %d 只" % len(all_positions))
    
        # 收集当前券商持仓的股票代码
        current_codes = set()
        for pos in all_positions:
            # 兼容多种持仓对象格式
            code = None
            if hasattr(pos, "security"):
                code = str(pos.security)
            elif isinstance(pos, dict):
                stock_code = str(pos.get("stock_code", "")).lstrip("0")
                exchange_type = str(pos.get("exchange_type", ""))
                suffix = ".XSHG" if exchange_type == "1" else ".XSHE"
                code = stock_code + suffix
            elif hasattr(pos, "stock_code"):
                code = str(pos.stock_code)
            
            if code:
                current_codes.add(code)
        
        # 实盘模式：用券商持仓同步 g.positions，保持 g.universe 不变
        g.positions = set(current_codes)
        log.info("[持仓同步] 更新持仓: %s" % list(g.positions))

        for pos in all_positions:
            # 兼容多种持仓对象格式
            code = None
            amount = 0
            enable_amount = 0
            cost_basis = 0
            
            # 格式1: 对象有 security 属性
            if hasattr(pos, "security"):
                code = str(pos.security)
                amount = int(pos.amount)
                enable_amount = int(pos.enable_amount)
                cost_basis = float(pos.cost_basis) if pos.cost_basis else 0
            # 格式2: dict 类型
            elif isinstance(pos, dict):
                stock_code = str(pos.get("stock_code", "")).lstrip("0")
                exchange_type = str(pos.get("exchange_type", ""))
                suffix = ".XSHG" if exchange_type == "1" else ".XSHE"
                code = stock_code + suffix
                amount = int(float(pos.get("amount", 0)))
                enable_amount = int(float(pos.get("enable_amount", 0)))
                cost_basis = float(pos.get("cost_basis", 0)) if pos.get("cost_basis") else 0
            # 格式3: 对象有 stock_code 属性
            elif hasattr(pos, "stock_code"):
                code = str(pos.stock_code)
                amount = int(getattr(pos, "amount", 0))
                enable_amount = int(getattr(pos, "enable_amount", 0))
                cost_basis = float(getattr(pos, "cost_basis", 0)) if getattr(pos, "cost_basis", None) else 0
            
            if not code:
                continue
                
            if amount <= 0:
                continue

            # 打印持仓信息
            log.info("  %s | 持仓%d | 可卖%d | 成本%.2f" % (code, amount, enable_amount, cost_basis))

            # 同步买入日期
            if code not in g.buy_dates:
                # 如果持仓数 > 可卖数量，说明是今天买的（T+1限制）
                if amount > enable_amount:
                    g.buy_dates[code] = today
                    log.info("  → 今日买入，跳过再次买入")
                else:
                    # 历史持仓，设为昨天避免时间止损误判
                    g.buy_dates[code] = today - datetime.timedelta(days=1)

        log.info("=" * 50)
        g.need_position_sync = False  # 同步完成，重置标志
    except Exception as e:
        log.warning("[持仓同步] 异常: %s" % str(e))


# ============================================
# 全量扫描（买入候选股）- v10 多因子选股
# ============================================
def _do_full_scan(context, data):
    today_str = str(context.current_dt.date())

    # ---- 同步当前持仓到 g.positions ----
    # 非交易时段跳过
    if not _is_trading_time(context):
        return

    try:
        # ---- 持仓（交易/回测统一接口）----
        holdings_now, holdings_info = _get_live_holdings(context)


        # ---- 持仓卖出检查（趋势好则继续持有）----
        for code in list(holdings_now):
            info = holdings_info[code]
            sellable = info["sellable"]
            buy_price = info["buy_price"]
            if sellable <= 0 or buy_price <= 0 or code not in data:
                continue
            cur_price = data[code]["close"]
            if cur_price == 0:
                continue

            df = get_history(g.scan_days, "1d",
                ["open", "high", "low", "close", "volume"], code, fq=None)
            if df is None or len(df) < g.rsi_period + 5:
                continue

            prices = df["close"].values
            rsi_val = calculate_rsi(prices, g.rsi_period)[-1]
            pct_change = (cur_price - buy_price) / buy_price

            # 时间止损：检查持仓天数
            hold_days = 0
            if code in g.buy_dates:
                buy_date = g.buy_dates[code]
                hold_days = (context.current_dt.date() - buy_date).days

            # 趋势判断：MA5 > MA20 表示趋势向上
            trend_up = False
            if len(prices) >= 20:
                ma5 = sum(prices[-5:]) / 5
                ma20 = sum(prices[-20:]) / 20
                trend_up = ma5 > ma20

            reason = ""
            # 止损（优先）
            if pct_change <= -g.stop_loss:
                reason = "止损"
            # 趋势破坏（MA5 下穿 MA20 = 死叉）
            elif not trend_up:
                reason = "死叉离场"
            # RSI 过热 + 有盈利
            elif rsi_val >= g.rsi_sell and pct_change > 0.02:
                reason = "RSI过热离场(%.0f)" % rsi_val
            # 时间止损（趋势走坏时强制出）
            elif hold_days >= g.max_hold_days and code in g.buy_dates:
                reason = "时间止损(%d天)" % hold_days

            if reason:
                order(code, -sellable)
                g.need_position_sync = True  # 卖出后需要重新同步持仓
                pnl = (cur_price - buy_price) * sellable
                g.trade_count += 1
                g.total_profit += pnl
                holdings_now.remove(code)
                g.positions.discard(code)  # 卖出后从持仓集合剔除
                if code in g.buy_dates:
                    del g.buy_dates[code]
                log.info("★★★ 平仓[%s] %s 价=%.2f 盈亏=%.2f(%.2f%%) 持仓%d天 累计=%.2f" % (
                    reason, code, cur_price, pnl, pct_change * 100, hold_days, g.total_profit))

        if len(holdings_now) >= g.max_stocks:
            log.info("[%s] 满仓(%d/%d)，跳过扫描" % (today_str, len(holdings_now), g.max_stocks))
            return

        # ---- 多因子扫描候选股 ----
        candidates = []  # (code, score, rsi_val, cur_price)
        scan_count = 0
        skip_reasons = {"停牌": 0, "ST": 0, "涨跌停": 0, "成交额不足": 0, "无信号": 0}

        for code in g.universe:
            if code in holdings_now:
                continue

            # 停牌过滤
            df = get_history(g.scan_days, "1d",
                ["open", "high", "low", "close", "volume"], code, fq=None)
            if df is None or len(df) < g.rsi_period + 5:
                skip_reasons["停牌"] += 1
                continue

            prices = df["close"].values
            volumes = df["volume"].values
            open_prices = df["open"].values
            cur_price = data[code]["close"] if code in data else prices[-1]
            if cur_price == 0:
                skip_reasons["停牌"] += 1
                continue

            # ST/退市名称过滤
            stock_name = ""
            try:
                pos = get_position(code)
                stock_name = str(pos.name) if hasattr(pos, "name") else ""
            except Exception:
                pass
            if stock_name and any(kw in stock_name for kw in ["ST", "*ST", "退市"]):
                skip_reasons["ST"] += 1
                continue

            # 涨跌停过滤
            today_open = open_prices[-1] if len(open_prices) > 0 else 0
            if today_open > 0:
                change_pct = (cur_price - today_open) / today_open
                if change_pct > g.up_limit_pct or change_pct < g.down_limit_pct:
                    skip_reasons["涨跌停"] += 1
                    continue

            # 成交额门槛
            vol_len = min(5, len(volumes))
            recent_vols = volumes[-vol_len:]
            recent_prices_arr = prices[-vol_len:]
            total_amount = sum(rv * rp for rv, rp in zip(recent_vols, recent_prices_arr))
            avg_amount = total_amount / vol_len if vol_len > 0 else 0
            if avg_amount < g.min_avg_amount:
                skip_reasons["成交额不足"] += 1
                continue

            scan_count += 1

            # ---- 趋势跟随核心评分 ----
            try:
                # ---- 1. 趋势确认：MA5 > MA20 ----
                if len(prices) < g.ma_slow:
                    skip_reasons["无信号"] += 1
                    continue
                ma5 = sum(prices[-g.ma_fast:]) / g.ma_fast
                ma20 = sum(prices[-g.ma_slow:]) / g.ma_slow
                if ma5 <= ma20:
                    skip_reasons["无信号"] += 1
                    continue

                # ---- 2. RSI 健康区间（30-65，不过热不超卖）----
                rsi_val = calculate_rsi(prices, g.rsi_period)[-1]
                if rsi_val < 30 or rsi_val > 65:
                    skip_reasons["无信号"] += 1
                    continue

                # ---- 3. 回调幅度：股价在 MA20 上方但不远（允许最大回调 g.pullback_max）----
                pullback_from_ma20 = (ma20 - cur_price) / ma20
                if pullback_from_ma20 < -g.pullback_max:
                    # 涨太远，追高风险大，跳过
                    skip_reasons["无信号"] += 1
                    continue

                # ---- 4. 评分 ----
                score = 0.0

                # 趋势强度：MA5 相对 MA20 越高 → 趋势越强
                trend_strength = (ma5 - ma20) / ma20
                trend_score = min(trend_strength * 500, 100)  # 0.5%偏离=25分，1%=50分，上限100
                score += trend_score * g.score_weights["trend"]

                # 回调深度：价格越接近 MA20（但未跌破）→ 回调越充分，加分越多
                # pullback_from_ma20 在 [-0.08, 0] 之间（负值=在均线上方）
                # 越接近 0（在均线附近）分数越高
                pullback_score = max(0, (g.pullback_max + pullback_from_ma20) / g.pullback_max) * 100
                score += pullback_score * g.score_weights["pullback"]

                # 量能评分：放量加分
                volume_score = _calc_volume_score(volumes)
                score += volume_score * g.score_weights["volume"]

                # RSI 健康度：RSI 50-65 是最健康的上升中回调区间
                # RSI 越接近 50（刚回调完正要起）分数越高
                rsi_score = max(0, (65 - rsi_val) / 35) * 100
                score += rsi_score * g.score_weights["rsi"]

                candidates.append((code, score, rsi_val, cur_price))
            except Exception:
                skip_reasons["停牌"] += 1
                continue

        # ---- 买入：按评分排序，选最优的 ----
        if not candidates:
            log.info("[%s] 扫描%d只(跳停牌%d/ST%d/涨跌停%d/低流动%d/无信号%d) 无候选" % (
                today_str, scan_count, skip_reasons["停牌"], skip_reasons["ST"],
                skip_reasons["涨跌停"], skip_reasons["成交额不足"], skip_reasons["无信号"]))
            return

        # 按评分降序排列，选最优的
        candidates.sort(key=lambda x: x[1], reverse=True)
        available_slots = g.max_stocks - len(holdings_now)

        # 资金分配：可用资金 / 剩余仓位，不超过单只上限
        available_cash = context.portfolio.cash

        if available_slots <= 0 or available_cash <= 0:
            log.info("[%s] 无仓位或无资金，跳过买入" % today_str)
            return

        per_stock = min(available_cash / available_slots, g.max_per_stock)

        buy_count = 0
        for code, score, rsi_val, cur_price in candidates:
            # 跳过已持仓的股票（包括今日已买入的）
            if code in holdings_now:
                continue
            # 跳过今日已买入的（T+1限制）
            if code in g.buy_dates and g.buy_dates[code] == context.current_dt.date():
                log.info("[今日已买] 跳过 %s" % code)
                continue
            if buy_count >= available_slots:
                break
            # 计算最小购买单位
            min_unit = 200 if code.startswith("688") else 100
            # 检查可用资金是否足够本次买入
            if context.portfolio.cash < cur_price * min_unit:
                log.info("[资金不足] 跳过 %s，当前现金%.2f" % (code, context.portfolio.cash))
                break
            buy_amount = int(per_stock / cur_price / min_unit) * min_unit
            if buy_amount < min_unit:
                continue
            order_id = order(code, buy_amount)
            buy_count += 1
            g.trade_count += 1
            g.need_position_sync = True  # 买入后需要重新同步持仓
            g.positions.add(code)  # 记录到持仓集合
            g.buy_dates[code] = context.current_dt.date()  # 记录买入日期
            log.info("★★★ 买入 %s 价=%.2f 数量=%d RSI=%.1f MA5>MA20=%.2f 评分=%.1f"
                     " [扫%d只/候选%d/排名%d/%d]"
                     % (code, cur_price, buy_amount, rsi_val, ma5/ma20, score,
                        scan_count, len(candidates), buy_count, available_slots))
    except Exception as e:
        log.info("[扫描异常] %s" % str(e))


# ============================================
# 多因子评分辅助函数
# ============================================
def _calc_macd_score(prices):
    """MACD 底背离评分：价格新低但 MACD 不创新低 = 底背离 = 加分"""
    try:
        if len(prices) < 35:
            return 50.0

        # 计算 MACD (12, 26, 9)
        ema12 = _calc_ema(prices, 12)
        ema26 = _calc_ema(prices, 26)

        # 取较短的长度对齐
        min_len = min(len(ema12), len(ema26))
        if min_len < 10:
            return 40.0

        dif = [ema12[i] - ema26[i] for i in range(min_len)]
        dea = _calc_ema(dif, 9)
        macd = [(dif[i] - dea[min(len(dea), i)]) * 2
                for i in range(min(len(dif), len(dea)))]

        if len(macd) < 10:
            return 40.0

        # 检查底背离：最近5天价格新低，但 MACD 不创新低
        recent_prices = prices[-5:]
        prev_prices = prices[-10:-5]
        recent_macd = macd[-5:]
        prev_macd = macd[-10:-5]

        if not recent_macd or not prev_macd:
            return 50.0  # 数据不足给中间分

        price_new_low = min(recent_prices) < min(prev_prices)
        macd_not_new_low = min(recent_macd) > min(prev_macd) - 0.01

        if price_new_low and macd_not_new_low:
            return 80.0  # 底背离，高分
        elif macd[-1] > 0:
            return 60.0  # MACD 金叉
        else:
            return 40.0  # 普通
    except Exception:
        return 50.0  # 出错给中间分，不中断扫描


def _calc_volume_score(volumes):
    """量比评分：放量超卖加分"""
    if len(volumes) < 10:
        return 50.0

    # 量比 = 今日成交量 / 5日均量
    today_vol = volumes[-1]
    avg_vol_arr = volumes[-6:-1]
    if len(avg_vol_arr) == 0 or sum(avg_vol_arr) == 0:
        return 50.0

    avg_vol = sum(avg_vol_arr) / len(avg_vol_arr)
    vol_ratio = today_vol / avg_vol if avg_vol > 0 else 1.0

    if vol_ratio >= 2.0:
        return 90.0  # 倍量
    elif vol_ratio >= 1.5:
        return 70.0  # 放量
    elif vol_ratio >= 1.0:
        return 50.0  # 正常
    else:
        return 30.0  # 缩量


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
        cur_price = data[code]["close"]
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
            today_open = data[code]["open"]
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

        rsi_val = 50.0
        try:
            rsi_val = calculate_rsi(prices, g.rsi_period)[-1]
        except Exception:
            pass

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
        elif hold_days >= g.max_hold_days and code in g.buy_dates:
            reason = "时间止损(%d天)" % hold_days

        if reason:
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
            cur_price = data[code]["close"] if code in data else 0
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
# RSI 计算
# ============================================
def calculate_rsi(prices, period=14):
    n = len(prices)
    if n < period + 1:
        return [50.0] * n
    rsi = [50.0] * period
    for i in range(period, n):
        gain = 0.0
        loss = 0.0
        for j in range(i - period + 1, i + 1):
            delta = prices[j] - prices[j - 1]
            if delta > 0:
                gain += delta
            else:
                loss -= delta
        avg_gain = gain / period
        avg_loss = loss / period
        if avg_loss == 0.0:
            rsi.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi.append(100.0 - 100.0 / (1.0 + rs))
    return rsi
