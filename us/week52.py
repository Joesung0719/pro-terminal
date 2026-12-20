"""
美股多空雷達 ─ 52 週高低（推播用，純顯示，不參與篩選）

資料原則：以未還原日K最高/最低價計算；歷史未滿一年一律回傳 None 顯示「—」，不拿不足一年的區間充數。
合理性檢查：52 週高 ≥ 現價、52 週低 ≤ 現價（0.5% 容差）；不合理回傳 {"anomaly": True}，顯示「—」。
"""
import numpy as np
import pandas as pd


def sane(hi, lo, close):
    if any(v is None or np.isnan(v) for v in (hi, lo, close)):
        return False
    return hi >= lo and hi >= close * 0.995 and lo <= close * 1.005


def calc_week52(df):
    try:
        if df is None or len(df) < 200:
            return None
        last_dt = df.index[-1]
        if df.index[0] > last_dt - pd.Timedelta(days=340):
            return None
        w = df[df.index > last_dt - pd.Timedelta(days=365)]
        if len(w) < 200:
            return None
        hi, lo = float(w["High"].max()), float(w["Low"].min())
        c = float(w["Close"].iloc[-1])
        if hi <= 0 or lo <= 0:
            return None
        if not sane(hi, lo, c):
            return {"anomaly": True, "high": hi, "low": lo, "close": c}
        prior = w.iloc[:-1]
        return {
            "high": hi, "low": lo,
            "from_high_pct": (c / hi - 1.0) * 100.0,
            "new_high": bool(not prior.empty and float(w["High"].iloc[-1]) >= float(prior["High"].max())),
            "new_low": bool(not prior.empty and float(w["Low"].iloc[-1]) <= float(prior["Low"].min())),
        }
    except Exception:
        return None


def fmt_w52_text(w):
    if w and w.get("anomaly"):
        return "—（資料異常，暫不顯示）"
    if not w:
        return "—（資料不足一年）"
    flag = " 🏔️創52週高" if w["new_high"] else (" 🕳️創52週低" if w["new_low"] else "")
    return f"高 ${w['high']:.2f}（{w['from_high_pct']:+.1f}%）／低 ${w['low']:.2f}{flag}"
