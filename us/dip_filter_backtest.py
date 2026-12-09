"""
抄底模式｜加一層篩選能不能提高勝率？（只回測，不改雷達／推播／篩選）
基準＝現行抄底：收盤 > 200 日線 且 5 日跌 ≥10%，訊號日收盤買、3×ATR 盤中停損、最長持有 20 天、成本 0.1%。
候選篩選（全部用訊號日收盤已知的資訊）：止跌 K、量能、相對強弱（RS）、位置。每條單獨測，再測組合。
防過度配適：①樣本內(≤2014)挑、樣本外(2015+)驗；②每條與「隨機同比例抽樣」的雜訊範圍比較；③揭露測試總數。
重用 dip_strict_backtest.py 的成分股／停損模擬／統計／組合模擬。輸出 backtest_reports/dip_filter_backtest.md
"""
import os, sys, time, itertools, datetime as dt
os.environ["MODE"] = "above200"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import dip_strict_backtest as D

BASE = D.BASE
OUT = os.path.join(BASE, "backtest_reports", "dip_filter_backtest.md")
SYNTH = os.environ.get("SYNTH") == "1"
NW, HMAX = D.NW, D.HMAX
SPLIT = 2014   # 樣本內 ≤2014、樣本外 ≥2015
LOG = D.LOG
log = D.log


def fetch_v(tickers):
    import yfinance as yf
    out = {}
    for i in range(0, len(tickers), 40):
        batch = tickers[i:i + 40]; raw = None
        for _ in range(3):
            try:
                raw = yf.download(batch, start=D.START, auto_adjust=True, group_by="ticker", threads=True, progress=False); break
            except Exception as e:
                log("下載重試", repr(e)[:80]); time.sleep(5)
        if raw is None or len(raw) == 0:
            continue
        multi = isinstance(raw.columns, pd.MultiIndex)
        for t in batch:
            try:
                sub = raw[t] if multi else raw
            except KeyError:
                continue
            sub = sub[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "High", "Low", "Close"])
            if getattr(sub.index, "tz", None) is not None:
                sub.index = sub.index.tz_localize(None)
            if len(sub) >= 260:
                out[t] = sub.astype(float)
        log(f"下載 {min(i + 40, len(tickers))}/{len(tickers)}，累計成功 {len(out)}")
    return out


def build(data, kinds, last_day, spy):
    base_cols = ["tk", "kind", "i", "date", "ret5", "atr"]
    feat_cols = ["volr", "vol3", "volprev", "clpos", "lowsh", "red", "upday", "brkh", "maxd1", "rs60", "rs126", "dist52h", "dist52l", "dist200", "ma50gt", "spy60"]
    cols = {k: [] for k in base_cols + feat_cols + list("OHLCD")}
    spyc = spy["Close"]
    for t, df in data.items():
        if t not in kinds:
            continue
        o, h, l, c = (df[x].values for x in ["Open", "High", "Low", "Close"])
        cs = df["Close"]
        ret5 = (cs / cs.shift(5) - 1).values
        sma200 = cs.rolling(200).mean().values
        pc_ = cs.shift(1)
        tr = pd.concat([df.High - df.Low, (df.High - pc_).abs(), (df.Low - pc_).abs()], axis=1).max(axis=1)
        atr = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean().values
        ok = (ret5 <= -0.08) & (c > sma200) & ~np.isnan(atr) & (atr > 0) & (atr / c < 0.25) & (df.index >= D.FIRST_SIG)
        ii = np.flatnonzero(ok)
        if len(ii) == 0:
            continue
        v = df["Volume"].replace(0, np.nan)
        va20 = v.rolling(20).mean().shift(1)
        rng = (df.High - df.Low).replace(0, np.nan)
        sc = spyc.reindex(df.index, method="ffill")
        F = {
            "volr": (v / va20).values, "vol3": (v.shift(1).rolling(3).mean() / va20).values, "volprev": (v / v.shift(1)).values,
            "clpos": ((df.Close - df.Low) / rng).values, "lowsh": ((np.minimum(df.Open, df.Close) - df.Low) / rng).values,
            "red": (df.Close > df.Open).values.astype(float), "upday": (cs > cs.shift(1)).values.astype(float), "brkh": (cs > df.High.shift(1)).values.astype(float),
            "maxd1": cs.pct_change().rolling(5).min().values,
            "rs60": ((cs / cs.shift(60) - 1) - (sc / sc.shift(60) - 1)).values, "rs126": ((cs / cs.shift(126) - 1) - (sc / sc.shift(126) - 1)).values,
            "dist52h": (cs / df.High.rolling(252, min_periods=200).max() - 1).values, "dist52l": (cs / df.Low.rolling(252, min_periods=200).min() - 1).values,
            "dist200": (cs / pd.Series(sma200, index=df.index) - 1).values, "ma50gt": (cs.rolling(50).mean() > pd.Series(sma200, index=df.index)).values.astype(float),
            "spy60": (sc / sc.shift(60) - 1).values,
        }
        ended = df.index[-1] < last_day - pd.Timedelta(days=10)
        pad = NW
        fill = lambda a: np.concatenate([a, np.full(pad, a[-1] if ended else np.nan)])
        O, H, L, C = fill(o), fill(h), fill(l), fill(c)
        Dd = np.concatenate([df.index.values.astype("datetime64[ns]"), np.full(pad, np.datetime64("NaT", "ns"))])
        win = ii[:, None] + np.arange(NW)[None, :]
        cols["tk"] += [t] * len(ii); cols["kind"] += [kinds[t]] * len(ii)
        cols["i"] += list(ii); cols["date"] += list(df.index.values[ii]); cols["ret5"] += list(ret5[ii]); cols["atr"] += list(atr[ii])
        for k in feat_cols:
            cols[k] += list(F[k][ii])
        for k, A in zip("OHLCD", [O, H, L, C, Dd]):
            cols[k].append(A[win])
    S = pd.DataFrame({k: cols[k] for k in base_cols + feat_cols})
    W = {k: np.vstack(cols[k]) for k in "OHLCD"}
    S["date"] = pd.to_datetime(S["date"])
    return S, W


def noise_band(ret, base_mask_idx, pass_mask, dates, rng, nsim=400):
    """同日同比例隨機抽樣的『平均差』分布（對個股層級篩選的虛無假設）。回傳 (p5, p95)。"""
    r = ret[base_mask_idx]; d = dates[base_mask_idx]
    ud, inv = np.unique(d, return_inverse=True)
    cnt = np.bincount(inv); pas = np.bincount(inv, weights=pass_mask[base_mask_idx].astype(float))
    p = (pas / cnt)[inv]
    m0 = r.mean(); diffs = []
    for _ in range(nsim):
        sel = rng.random(len(r)) < p
        if sel.sum() >= 5:
            diffs.append(r[sel].mean() - m0)
    return np.percentile(diffs, 5), np.percentile(diffs, 95)


def main():
    t0 = time.time()
    members, current, meta = D.load_membership(); log(meta)
    pit_ok = not meta.startswith("Wikipedia 抓取失敗")
    if SYNTH:
        pit_ok = True; data = D.synth_data(); rg = np.random.default_rng(3)
        for k, df in data.items():
            df["Volume"] = rg.lognormal(15, 0.4, len(df))
        allt = [k for k in data if k.startswith("S")]
        members = {t: [(pd.Timestamp(D.START), pd.Timestamp("2100-01-01"))] for t in allt}; current = set(allt[:40])
    else:
        data = fetch_v(sorted(set(members) | {"SPY", "^VIX"}))
    spy = data["SPY"]; last_day = spy.index[-1]; vix = data.get("^VIX")
    kinds = {t: "stock" for t in members if t in data}
    S, W = build(data, kinds, last_day, spy)
    log(f"原始訊號 {len(S)} 筆；資料至 {last_day.date()}")
    sc = spy["Close"]; sma200 = sc.rolling(200).mean()
    feat = pd.DataFrame({"bull": sc > sma200, "spy5": sc / sc.shift(5) - 1})
    Fm = feat.reindex(S["date"].values, method="ffill").reset_index(drop=True)
    S["spy5"] = Fm["spy5"].values; S["bull"] = Fm["bull"].astype(bool).values
    pit = np.array([D.in_member(members, t, d) for t, d in zip(S["tk"], S["date"])])
    # 注意：D.sim 讀 S["atr"]；D.stats 讀 S["date"]
    base = D.sim(W, S, "close", ("atr_intra", 3), 20)
    thr10 = (S["ret5"].values <= -0.10)
    mb = D.cooled(S, thr10 & pit) & base["valid"]
    yrs = S["date"].dt.year.values
    ret = base["ret"]; dates = S["date"].values
    idx_b = np.flatnonzero(mb)
    B0 = D.stats(mb, base, S, spy)

    f = lambda name: S[name].values
    ex5 = S["ret5"].values - S["spy5"].values
    FILT = [  # (群組, 名稱, mask)
        ("止跌K", "訊號日收紅（收>開）", f("red") == 1),
        ("止跌K", "收在當日區間上半（收盤位置≥50%）", f("clpos") >= 0.5),
        ("止跌K", "收在當日區間上段（≥70%）", f("clpos") >= 0.7),
        ("止跌K", "長下影線（下影≥區間 40%）", f("lowsh") >= 0.4),
        ("止跌K", "收盤高於前一日收盤", f("upday") == 1),
        ("止跌K", "收盤站上前一日最高點", f("brkh") == 1),
        ("量能", "恐慌量：量 ≥1.5× 20日均量", f("volr") >= 1.5),
        ("量能", "爆量：量 ≥2× 20日均量", f("volr") >= 2.0),
        ("量能", "量縮：量 <1× 20日均量", f("volr") < 1.0),
        ("量能", "量比前一日縮小（賣壓減輕）", f("volprev") < 1.0),
        ("量能", "量縮後放量：前3日均量<均量 且 今日量≥1.2×均量", (f("vol3") < 1.0) & (f("volr") >= 1.2)),
        ("相對強弱", "近60日強於 SPY（RS60>0）", f("rs60") > 0),
        ("相對強弱", "近126日強於 SPY ≥10%（強勢股被殺）", f("rs126") >= 0.10),
        ("相對強弱", "個股獨跌：5日跌幅比 SPY 多跌 ≥8%", ex5 <= -0.08),
        ("相對強弱", "大盤沒事：SPY 5日 > −2%", S["spy5"].values > -0.02),
        ("位置", "離52週高 ≤25%", f("dist52h") >= -0.25),
        ("位置", "離52週高 >25%", f("dist52h") < -0.25),
        ("位置", "離200日線 ≥10%（緩衝厚）", f("dist200") >= 0.10),
        ("位置", "離200日線 <10%（貼近長線）", f("dist200") < 0.10),
        ("位置", "50日線在200日線上（多頭排列）", f("ma50gt") == 1),
        ("位置", "5日內有單日急殺 ≤−8%（跳空／消息衝擊）", f("maxd1") <= -0.08),
        ("位置", "5日內無單日 ≤−8%（逐步下殺）", f("maxd1") > -0.08),
    ]
    rng = np.random.default_rng(7)

    def cmp_row(lab, m):
        st = D.stats(mb & m, base, S, spy); out = D.stats(mb & ~m, base, S, spy)
        if st is None:
            return f"| {lab} | <5 | | | | | | | | | |", None
        nb = noise_band(ret, idx_b, m, dates, rng)
        diff = st["mean"] - B0["mean"]
        sig = "★" if diff > nb[1] else ("▽" if diff < nb[0] else "")
        return (f"| {lab} | {st['n']} | {st['eps']} | {D.pc(st['win'], 0)} | {D.pc(st['mean'], 2, True)} | {D.pc(st['exc'], 2, True)} | {D.f2(st['ER'])} | {D.f2(st['t'], 1)} | "
                f"{D.pc(st['e1'], 2, True)}（{st['n1']}） / {D.pc(st['e2'], 2, True)}（{st['n2']}） | {D.pc(out['mean'], 2, True) if out else '—'} | "
                f"{D.pc(diff, 2, True)}{sig}（雜訊 {D.pc(nb[0], 1, True)}～{D.pc(nb[1], 1, True)}） |"), st

    SH = ["| 篩選條件 | 筆數 | 獨立事件 | 勝率 | 平均 | 超額於SPY | 期望值(R) | t值 | ≤2014 平均（筆） / ≥2015 平均（筆） | 未通過者平均 | 比基準多（雜訊範圍） |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    L = [f"# 抄底名單加篩選｜回測（{dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC）", "",
         "只回測，未改雷達／推播／篩選。數據：yfinance 還原權息日線（含成交量），抓不到一律「—」。", "",
         "## 設定",
         "- 基準＝現行抄底：收盤 > 200 日線、5 日跌 ≥10%；訊號日收盤買、3×ATR14 盤中停損、最長持有 20 個交易日、成本 0.1%；S&P 500 時點成分股，2004–2026；同股 10 日冷卻。",
         "- 每個篩選都是基準的子集合（先冷卻再篩，確保比較公平）。所有條件只用訊號日收盤已知資訊，沒有前視。",
         f"- 防過度配適：≤{SPLIT} 為樣本內、≥{SPLIT + 1} 為樣本外；「比基準多」欄旁的雜訊範圍＝同日同比例**隨機抽樣** 400 次的 5%～95% 區間（個股層級篩選的虛無假設）。★＝超過隨機上限、▽＝低於隨機下限。",
         "- 倖存者偏差：曾移出成分股 Yahoo 只抓到約 38%，數字偏樂觀；這裡看的是『篩選前後的相對差異』，偏差大致同時影響兩邊。", ""]
    L += ["## 1. 基準", "", *D.HEAD, D.row("基準（現行抄底，持有20天）", B0), ""]

    L += ["## 2. 單一篩選（逐條測）", "", *SH]
    singles = []
    grp = None
    for g, name, m in FILT:
        r, st = cmp_row(f"[{g}] {name}", m)
        L.append(r)
        if st is not None:
            singles.append((g, name, m, st))
    ntests = len(FILT)
    L.append("")
    L.append(f"_共測 {ntests} 條。就算全是隨機，也會有約 {max(1, round(ntests * 0.05))} 條超出 5% 雜訊邊界；要看樣本外（≥2015）是否同向，而不是只看單一表。_")
    L.append("")

    # 分位數表：量能比、RS60、收盤位置
    def terc(title, arr, labels):
        v = arr[mb]; v = v[~np.isnan(v)]
        qs = np.percentile(v, [25, 50, 75])
        L.extend([f"**{title}（四分位，由低到高）**", "", *SH])
        edges = [-np.inf, *qs, np.inf]
        for k in range(4):
            m = (arr > edges[k]) & (arr <= edges[k + 1]) if k else (arr <= edges[1])
            r, _ = cmp_row(f"{labels} Q{k + 1}（{edges[k]:.2f}～{edges[k + 1]:.2f}）".replace("-inf", "最低").replace("inf", "最高"), m)
            L.append(r)
        L.append("")
    L += ["## 3. 連續型指標分四等份（看是否單調：越極端越好／越差）", ""]
    terc("訊號日量 ÷ 20日均量", f("volr"), "量比")
    terc("近60日相對 SPY 報酬（RS60）", f("rs60"), "RS60")
    terc("收盤在當日區間的位置（0=最低、1=最高）", f("clpos"), "收盤位置")
    terc("離52週高的距離", f("dist52h"), "離52高")

    # 組合：樣本內挑、樣本外驗
    cand = []
    for g, name, m, st in singles:
        e = D.stats(mb & m & (yrs <= SPLIT), base, S, spy)
        if e is not None and e["n"] >= 150:
            cand.append((e["mean"], g, name, m))
    cand.sort(key=lambda x: -x[0])
    top = cand[:8]
    L += ["## 4. 組合（只用樣本內 ≤2014 的單條表現挑前 8 條互相配對；樣本外 ≥2015 是真正的檢驗）", "",
          "| 組合 | 樣本內 ≤2014：筆／勝率／平均 | 樣本外 ≥2015：筆／勝率／平均／超額 | 全期：筆／勝率／平均／超額／t | 全期比基準多（雜訊） |", "|---|---|---|---|---|"]
    combos = []
    for (a, b) in itertools.combinations(top, 2):
        if a[1] == b[1] and False:
            continue
        m = a[3] & b[3]
        combos.append((f"{a[2]} ＋ {b[2]}", m))
    for (a, b, c3) in itertools.combinations(top[:5], 3):
        combos.append((f"{a[2]} ＋ {b[2]} ＋ {c3[2]}", a[3] & b[3] & c3[3]))
    rows_c = []
    for lab, m in combos:
        ein = D.stats(mb & m & (yrs <= SPLIT), base, S, spy); eout = D.stats(mb & m & (yrs > SPLIT), base, S, spy); al = D.stats(mb & m, base, S, spy)
        if ein is None or eout is None or al is None or eout["n"] < 60:
            continue
        rows_c.append((ein["mean"], lab, m, ein, eout, al))
    rows_c.sort(key=lambda x: -x[0])
    keep = []
    for _, lab, m, ein, eout, al in rows_c[:12]:
        nb = noise_band(ret, idx_b, m, dates, rng); diff = al["mean"] - B0["mean"]
        L.append(f"| {lab} | {ein['n']}／{D.pc(ein['win'], 0)}／{D.pc(ein['mean'], 2, True)} | {eout['n']}／{D.pc(eout['win'], 0)}／{D.pc(eout['mean'], 2, True)}／{D.pc(eout['exc'], 2, True)} | "
                 f"{al['n']}／{D.pc(al['win'], 0)}／{D.pc(al['mean'], 2, True)}／{D.pc(al['exc'], 2, True)}／{D.f2(al['t'], 1)} | {D.pc(diff, 2, True)}{'★' if diff > nb[1] else ''}（{D.pc(nb[0], 1, True)}～{D.pc(nb[1], 1, True)}） |")
        keep.append((lab, m))
    L.append("")
    nt_total = ntests + len(combos)
    L.append(f"_全部嘗試過 {nt_total} 個條件／組合（單條 {ntests}＋組合 {len(combos)}）；組合是從樣本內表現挑的，樣本外數字才算數。基準：樣本內 {D.pc(D.stats(mb & (yrs <= SPLIT), base, S, spy)['mean'], 2, True)}、樣本外 {D.pc(D.stats(mb & (yrs > SPLIT), base, S, spy)['mean'], 2, True)}。_")
    L.append("")

    # 最佳組合詳細
    if keep:
        lab, m = keep[0]
        L += [f"## 5. 樣本內最佳組合詳細：{lab}", "", *D.HEAD, D.row("基準", B0), D.row("加篩選後", D.stats(mb & m, base, S, spy)), D.row("被篩掉的", D.stats(mb & ~m, base, S, spy)), "",
              "**分年度（基準 vs 加篩選）**", "", "| 年 | 基準 筆／平均 | 加篩選 筆／勝率／平均 |", "|---|---|---|"]
        for yy in sorted(set(yrs[mb])):
            a = D.stats(mb & (yrs == yy), base, S, spy); b = D.stats(mb & m & (yrs == yy), base, S, spy)
            L.append(f"| {yy} | {a['n'] if a else 0}／{D.pc(a['mean'], 2, True) if a else '—'} | {(str(b['n']) + '／' + D.pc(b['win'], 0) + '／' + D.pc(b['mean'], 2, True)) if b else '<5／—'} |")
        L.append("")
        L += ["## 6. 組合層級模擬（91,000 美元、單筆風險 1%、單檔上限 20%、總曝險 ≤100%）", "",
              "| 組別 | 可用訊號 | 平均實際下單 | 總損益（中位／最差種子） | 年均損益 | 最大回撤（中位／最差） | 平均資金使用率 | 最差年度損益 |", "|---|---|---|---|---|---|---|---|"]
        yspan = (last_day - pd.Timestamp("2004-09-01")).days / 365.25
        for nm, mk in [("基準（現行抄底）", mb), (f"加篩選：{lab}", mb & m)]:
            p = D.portfolio(S, base, mk, spy)
            if p is None:
                L.append(f"| {nm} | 0 | — | — | — | — | — | — |"); continue
            res, avail = p
            tot = sorted(r["tot"] for r in res); dd = sorted(r["dd"] for r in res)
            wy = min(min(r["yp"].values()) for r in res)
            L.append(f"| {nm} | {avail} | {np.mean([r['acc'] for r in res]):.0f} | {D.pc(np.median(tot), 1, True)} / {D.pc(tot[0], 1, True)} | {D.pc(np.median(tot) / yspan, 1, True)} | "
                     f"{D.pc(np.median(dd), 1)} / {D.pc(dd[0], 1)} | {D.pc(np.mean([r['avgexp'] for r in res]), 0)} | {D.pc(wy, 1, True)} |")
        L.append("")

    # CRWD 個案
    L += ["## 7. CRWD 個案（Joe 問的那一檔：它每次入選時各項指標長怎樣）", "",
          "| 訊號日 | 5日跌 | 量比 | 收盤位置 | 收紅 | RS60 | 離52週高 | 離200日線 | 20天內結果 |", "|---|---|---|---|---|---|---|---|---|"]
    cr = np.flatnonzero((S["tk"] == "CRWD").values & thr10)
    if len(cr) == 0:
        L.append("| — | 資料中沒有 CRWD 訊號 | | | | | | | |")
    for q in cr:
        res = D.pc(base["ret"][q], 1, True) + ("（停損）" if base["stopped"][q] else "") if base["valid"][q] else "尚未滿 20 天／無資料"
        L.append(f"| {S['date'][q]:%Y-%m-%d} | {D.pc(S['ret5'][q], 1)} | {D.f2(S['volr'][q], 1)}× | {D.f2(S['clpos'][q], 2)} | {'是' if S['red'][q] else '否'} | {D.pc(S['rs60'][q], 0, True)} | {D.pc(S['dist52h'][q], 0)} | {D.pc(S['dist200'][q], 0, True)} | {res} |")
    L.append("")
    L += ["<details><summary>執行紀錄</summary>", "", "```", *LOG[:40], "```", "</details>", "", f"_執行 {time.time() - t0:.0f} 秒；資料 {len(data)} 檔；訊號 {len(S)} 筆。_"]
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
