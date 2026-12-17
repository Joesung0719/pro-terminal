"""
美股多空雷達 ─ 布林通道 BB(20,2) 位置與帶寬（推播與網頁共用，純顯示，不參與篩選）

資料原則：以日K收盤價計算；資料不足 25 根就回傳 None，顯示「—」，不拿其他資料充數。
"""
import numpy as np
import pandas as pd


def calc_bollinger(df):
    """布林通道 BB(20,2)（母體標準差，與圖上一致）。以日K收盤價計算，資料不足 25 根回傳 None，不拿其他資料充數。
    帶寬 = (上軌-下軌)/中線；與 5 根前比較判斷收斂/開口（±10% 以內視為持平）；
    另在近 120 根歷史齊全時標示帶寬是否落在近半年最窄 20%。"""
    try:
        if df is None or len(df) < 25:
            return None
        c = df["Close"].astype(float)
        mid = c.rolling(20, min_periods=20).mean()
        sd = c.rolling(20, min_periods=20).std(ddof=0)
        up, lo = mid + 2.0 * sd, mid - 2.0 * sd
        m, u, l, p = float(mid.iloc[-1]), float(up.iloc[-1]), float(lo.iloc[-1]), float(c.iloc[-1])
        if any(np.isnan(x) for x in (m, u, l, p)) or m <= 0 or p <= 0:
            return None
        bw = (up - lo) / mid
        bw_now, bw_prev = float(bw.iloc[-1]), float(bw.iloc[-6]) if len(bw) >= 6 else np.nan
        if np.isnan(bw_now):
            return None
        trend = None
        if not np.isnan(bw_prev) and bw_prev > 0:
            r = bw_now / bw_prev
            trend = "squeeze" if r < 0.9 else ("expand" if r > 1.1 else "flat")
        low_zone = None
        hist = bw.dropna().iloc[-120:]
        if len(hist) >= 120:
            low_zone = bool(bw_now <= float(hist.quantile(0.2)))
        return {
            "mid": m, "up": u, "low": l, "close": p,
            "from_mid_pct": (p / m - 1.0) * 100.0,
            "to_up_pct": (u / p - 1.0) * 100.0,
            "to_low_pct": (p / l - 1.0) * 100.0 if l > 0 else None,
            "bw_pct": bw_now * 100.0, "bw_trend": trend, "bw_low_zone": low_zone,
        }
    except Exception:
        return None


def fmt_bb_text(b):
    """LINE/卡片用單行：布林：中線上 +1.8%｜距上軌 3.2%｜帶寬 8.5% 收斂。資料不足顯示「—」。"""
    if not b:
        return "布林：—（資料不足）"
    pos = f"中線{'上' if b['from_mid_pct'] >= 0 else '下'} {b['from_mid_pct']:+.1f}%"
    if b["close"] > b["up"]:
        edge = f"已超出上軌 {abs(b['to_up_pct']):.1f}%"
    elif b["close"] < b["low"]:
        edge = f"已跌破下軌 {abs(b['to_low_pct'] or 0):.1f}%"
    elif b["from_mid_pct"] >= 0:
        edge = f"距上軌 {b['to_up_pct']:.1f}%"
    else:
        edge = f"距下軌 {b['to_low_pct']:.1f}%" if b["to_low_pct"] is not None else "距下軌 —"
    tr = {"squeeze": "收斂", "expand": "開口", "flat": "持平"}.get(b["bw_trend"], "—")
    zone = "（近半年最窄20%）" if b.get("bw_low_zone") else ""
    return f"布林：{pos}｜{edge}｜帶寬 {b['bw_pct']:.1f}% {tr}{zone}"
