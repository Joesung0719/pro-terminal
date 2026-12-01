import yfinance as yf, pandas as pd, numpy as np, json
def get(s, period="5y"):
    d = yf.Ticker(s).history(period=period, auto_adjust=False).dropna(subset=["Close"])
    d.index = d.index.tz_localize(None) if d.index.tz is not None else d.index
    return d
import os
SYM=os.environ.get("SYM","PLTR")
df = get(SYM); spy=get("SPY"); qqq=get("QQQ")
out = {"last_bar": str(df.index[-1].date())}
c=df.Close; h=df.High; l=df.Low; v=df.Volume
last=df.iloc[-1]; out["bars_tail"]=df.tail(8)[["Open","High","Low","Close","Volume"]].round(2).reset_index().astype(str).to_dict("records")
for n in (10,20,50,60,100,200): out[f"ma{n}"]=round(float(c.rolling(n).mean().iloc[-1]),2)
for n in (10,20,55): out[f"prev{n}d_high"]=round(float(h.iloc[-n-1:-1].max()),2)
y=df.iloc[-252:]; out["hi52"]=round(float(y.High.max()),2); out["hi52_date"]=str(y.High.idxmax().date()); out["lo52"]=round(float(y.Low.min()),2)
tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
atr=tr.ewm(alpha=1/14,adjust=False).mean(); out["atr14"]=round(float(atr.iloc[-1]),2); out["atr_pct"]=round(float(atr.iloc[-1]/c.iloc[-1]*100),2)
out["vol_last"]=int(v.iloc[-1]); out["vol_ma20_prev"]=int(v.iloc[-21:-1].mean()); out["vol_ratio"]=round(float(v.iloc[-1]/v.iloc[-21:-1].mean()),2)
out["ret5"]=round(float(c.iloc[-1]/c.iloc[-6]*100-100),2); out["ret20"]=round(float(c.iloc[-1]/c.iloc[-21]*100-100),2)
out["pct_from_hi52"]=round(float(c.iloc[-1]/out["hi52"]*100-100),2)
for nm,d in (("SPY",spy),("QQQ",qqq)):
    cc=d.Close; out[nm]={"close":round(float(cc.iloc[-1]),2),"ma60":round(float(cc.rolling(60).mean().iloc[-1]),2),"ma200":round(float(cc.rolling(200).mean().iloc[-1]),2),"ret5":round(float(cc.iloc[-1]/cc.iloc[-6]*100-100),2),"last":str(d.index[-1].date())}
# intraday snapshot
try:
    i=yf.Ticker(SYM).history(period="1d",interval="5m"); out["intraday_last"]=str(i.index[-1]); out["intraday_px"]=round(float(i.Close.iloc[-1]),2); out["day_hi"]=round(float(i.High.max()),2); out["day_lo"]=round(float(i.Low.min()),2); out["day_vol"]=int(i.Volume.sum())
except Exception as e: out["intraday_err"]=str(e)
# PLTR own history study: close breaks prior 20d high (high), vol>=1.2x, close>MA20; entry next open; 10% trailing stop from highest close... use intraday-high-based trail, exit at stop level (gap -> open)
def study(df, nb=20, vr=1.2, trail=0.10, maxhold=60, regime=None, cost=0.0015, start=None):
    o=df.Open.values;hh=df.High.values;ll=df.Low.values;cc=df.Close.values;vv=df.Volume.values
    ma20=df.Close.rolling(20).mean().values; ma200=df.Close.rolling(200).mean().values
    rs=[];i=nb+1;N=len(df)
    while i<N-1:
        prevhi=hh[i-nb:i].max(); vm=vv[i-20:i].mean()
        ok=cc[i]>prevhi and vv[i]>=vr*vm and cc[i]>ma20[i] and (regime is None or regime[i])
        if start is not None and df.index[i]<pd.Timestamp(start): ok=False
        if ok:
            e=o[i+1]; peak=e; j=i+1; ex=None
            while j<N:
                peak=max(peak,hh[j]); stop=peak*(1-trail)
                if j>i+1 or True:
                    if ll[j]<=stop: ex=min(o[j],stop) if o[j]<stop else stop; break
                if j-(i+1)>=maxhold: ex=cc[j]; break
                j+=1
            if ex is None: ex=cc[-1]
            rs.append((df.index[i],ex/e-1-cost)); i=max(j,i+1)
        else: i+=1
    return rs
def summ(rs):
    if not rs: return None
    r=np.array([x[1] for x in rs]); w=r[r>0]; lo=r[r<=0]
    return {"n":len(r),"win%":round(float((r>0).mean()*100),1),"avg%":round(float(r.mean()*100),2),"median%":round(float(np.median(r)*100),2),"avgwin%":round(float(w.mean()*100),2) if len(w) else None,"avgloss%":round(float(lo.mean()*100),2) if len(lo) else None,"best%":round(float(r.max()*100),1),"worst%":round(float(r.min()*100),1)}
spyma=spy.Close.rolling(60).mean(); reg=(spy.Close>spyma).reindex(df.index).ffill().fillna(False).values
out["study_pltr_all"]={f"trail{int(t*100)}":summ(study(df,trail=t)) for t in (0.08,0.10,0.12,0.15)}
out["study_pltr_spy_above60"]=summ(study(df,regime=reg))
out["study_pltr_2023on"]=summ(study(df,start="2023-01-01"))
out["study_pltr_last_trades"]=[(str(a.date()),round(b*100,1)) for a,b in study(df)[-12:]]
# today's quality: close in range stats
out["bars_n"]=len(df)
json.dump(out,open("pltr_out.json","w"),ensure_ascii=False,indent=1,default=str); print(json.dumps(out,ensure_ascii=False,indent=1,default=str))
