import yfinance as yf, json
df = yf.download("SPCX", period="1y", interval="1d", auto_adjust=False, progress=False)
df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
c = df["Close"].dropna()
out = pd = None
import pandas as pd
d = pd.DataFrame({"close": c, "ma20": c.rolling(20).mean(), "ma60": c.rolling(60).mean()})
d["a20"] = d.close > d.ma20
d["a60"] = d.close > d.ma60
import os
os.makedirs("backtest_reports", exist_ok=True)
d.round(2).tail(40).to_csv("backtest_reports/spcx_ma.csv")
print(d.round(2).tail(25).to_string()); print(len(c), "bars; last", c.index[-1])
