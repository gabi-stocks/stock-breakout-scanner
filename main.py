import yfinance as yf
import pandas as pd
import datetime
import requests
import sys

from universe import get_universe

def get_detailed_info(ticker):
    """משיכת חדשות ונתוני אינסיידרים"""
    try:
        stock = yf.Ticker(ticker)
        news_link = f"https://www.google.com/search?q={ticker}+stock+news&tbm=nws"
        news_html = f"<a href='{news_link}' target='_blank' style='text-decoration:none;'>🔍 News</a>"
        
        insider = stock.insider_transactions
        ins_val = "No Data"
        if insider is not None and not insider.empty:
            text = str(insider.iloc[0].get('Text', ''))
            if "Purchase" in text or "Buy" in text:
                ins_val = "<span style='color:#27ae60; font-weight:bold;'>🟢 Buy</span>"
            elif "Sale" in text or "Sell" in text:
                ins_val = "<span style='color:#e74c3c;'>🔴 Sell</span>"
            else: ins_val = text[:15]
        return news_html, ins_val
    except: return "No News", "No Data"

# The dashboard itself first (always current), then the copy kept on GitHub.
REMOVED_LIVE = "https://stock-dashboard-709ed.web.app/api/removed"
REMOVED_COPY = "https://raw.githubusercontent.com/gabi-stocks/onestockbreakup/main/removed.txt"


def drop_removed(tickers):
    """Drop stocks the user deleted on the stock dashboard. If the list can't be read, keep all."""
    symbols = None
    for url in (REMOVED_LIVE, REMOVED_COPY):
        try:
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            symbols = resp.json()["tickers"] if url == REMOVED_LIVE else resp.text.splitlines()
            break
        except Exception as e:
            print(f"WARNING: deleted-stocks list not read from {url} ({type(e).__name__})")
    if symbols is None:
        return tickers
    gone = {s.split("#")[0].strip().upper().replace(".", "-") for s in symbols} - {""}
    kept = [t for t in tickers if str(t).upper().replace(".", "-") not in gone]
    print(f"Deleted on the dashboard: {len(tickers) - len(kept)} stocks skipped")
    return kept


def run_scanner():
    print("Starting Focused Scan (Approaching MA150 from Below)...")
    tickers, list_notes = get_universe()
    tickers = drop_removed(tickers)
    failures = 0
    results = []
    print(f"Scanning {len(tickers)} stocks...")

    for i, ticker in enumerate(tickers):
        try:
            if i % 50 == 0: print(f"Progress: {i}/{len(tickers)}")
            df = yf.download(ticker, period="1y", interval="1d", progress=False, timeout=10)
            
            if df is None or df.empty:
                failures += 1
                continue
            if len(df) < 151: continue
            if isinstance(df.columns, pd.MultiIndex): df.columns = df.columns.get_level_values(0)

            price = float(df['Close'].iloc[-1])
            ma150 = df['Close'].rolling(window=150).mean().iloc[-1]
            
            # ביצועים ל-6 חודשים (Recovery)
            price_6m_ago = float(df['Close'].iloc[-126])
            perf_6m = ((price - price_6m_ago) / price_6m_ago) * 100
            
            # חישוב RVOL
            avg_vol = df['Volume'].rolling(window=20).mean().iloc[-1]
            rvol = float(df['Volume'].iloc[-1] / avg_vol) if avg_vol > 0 else 0
            
            # תנאי: מתקרב ל-MA150 מלמטה (מתחת לממוצע ועד 5% ממנו)
            dist_from_below = (ma150 - price) / ma150
            
            if 0 < dist_from_below <= 0.05:
                news, insider = get_detailed_info(ticker)
                
                rvol_str = f"{rvol:.2f}"
                if rvol > 1.5: rvol_str = f"<b style='color:#27ae60;'>{rvol:.2f} 🔥</b>"

                status = "BULLISH"
                if perf_6m < -30:
                    status = "<span style='background:#fce8e6; color:#d93025; padding:4px; border-radius:4px; font-weight:bold;'>💎 RECOVERY</span>"

                results.append({
                    "Ticker": f"<b>{ticker}</b>",
                    "Price": f"{price:.2f}$",
                    "Status": status,
                    "Condition": f"Below MA150 ({dist_from_below*100:.1f}%)",
                    "RVOL": rvol_str,
                    "Insider": insider,
                    "News": news
                })
        except Exception as e:
            failures += 1
            print(f"{ticker}: error ({e})")

    # Too many failures = blocked data source. Fail instead of publishing a partial result.
    print(f"Data failures: {failures}/{len(tickers)}")
    if failures > 0.10 * len(tickers):
        print("ERROR: too many data failures - aborting")
        sys.exit(1)
    print(f"Found {len(results)} matching stocks")

    # בניית ה-HTML
    if results:
        df_res = pd.DataFrame(results).sort_values(by="RVOL", ascending=False)
        table_html = df_res.to_html(escape=False, index=False)
    else:
        table_html = "<h3 style='text-align:center;'>No stocks currently approaching MA150 from below (0-5% range).</h3>"

    list_note = "".join(f"<br>{n} list not updated today; using the copy saved on {d}" for n, d in list_notes)

    full_html = f"""
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: 'Segoe UI', Arial; background: #f4f7f9; padding: 20px; }}
            .card {{ background: white; padding: 25px; border-radius: 15px; box-shadow: 0 10px 20px rgba(0,0,0,0.05); }}
            h1 {{ color: #1a73e8; text-align: center; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
            th {{ background: #1a73e8; color: white; padding: 15px; text-align: left; }}
            td {{ padding: 15px; border-bottom: 1px solid #eee; }}
            tr:hover {{ background: #f1f8ff; }}
        </style>
    </head>
    <body>
        <div class="card">
            <h1>📉 Under-MA150 Recovery Scanner</h1>
            <p style="text-align:center; color:#666;">Showing stocks approaching MA150 from below (within 5% range)<br>
            Scanned {len(tickers)} stocks · Last Scan: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} UTC{list_note}</p>
            {table_html}
        </div>
    </body>
    </html>
    """
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(full_html)

if __name__ == "__main__":
    run_scanner()
