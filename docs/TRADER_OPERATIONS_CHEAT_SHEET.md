# portfolio-copilot — Trader Operations Cheat Sheet

**Mode:** Manual Execution Only (Zero Auto-Orders)  
**Month-1 Capital:** ₹15,000 (50% of ₹30,000 starter pool)  
**Daily Time Cap:** ≤ 45 minutes/day (~1.75–4.25 hrs/week)  
**Core Rule:** *"Less monitoring. Less confusion. Fewer impulsive decisions. Capital protection first."*

---

## 1. Daily Operating Rhythm (Mon–Fri)

### Morning Review (`9:30–10:30 AM IST` | Max 15 min)
1. Start the dashboard (`http://127.0.0.1:8010/`) and open **Tab 1: Home**.
2. Check **Portfolio Risk**:
   - Green (`Within Limits`) → No urgent drawdown action.
   - Red (`DEFENSIVE`) → Drawdown ≥ `8.0%` from HWM; pause all fresh stock buys.
3. Open **Tab 2: Portfolio** to check existing holdings:
   - Verify your broker GTT / hard stop-loss orders are active for every open stock.
   - If any holding hit its `hard_sl` or `trailing_sl`, **exit manually in your broker app immediately** (protective exits never wait for regime hysteresis).
4. Close the dashboard.

### No-Touch Mode (`10:30 AM–3:00 PM IST` | 0 min)
- Do **not** watch portfolio P&L or intraday candles during this window.

### Afternoon Entry Review (`3:00–3:30 PM IST` | Max 20–25 min)
1. Open **Tab 1: Home** → read **Today's Decision**:
   - If it says **`No action required today.`** → Close the app. No-trade days are valid and expected.
2. If active setups exist, open **Tab 3: Locks** and verify:
   - Price is **inside** the locked Entry Range (`entry_low – entry_high`).
   - Lock has **not expired** (valid for 2 trading sessions).
   - For ETFs (`SENSEXIETF.NS`, `GOLDIETF.NS`, `MAFANG.NS`, `HNGSNGBEES.NS`), confirm `iNAV` premium is **≤ `2.0%`** and data is fresh.
3. Place **manual LIMIT order** in your broker app (Zerodha Kite / Sahi / Fyers) for no more than `max_qty`.
4. Immediately set the locked **hard stop-loss GTT** once filled.
5. Close the dashboard.

### Automated Post-Market Sync (`3:45 PM IST` | 0 min manual)
- `run_eod_sync.sh` fetches finalized EOD candles & iNAV snapshots automatically at `3:45 PM IST`.
- `backup_db.sh` creates a clean SQLite backup at `3:50 PM IST`.

### Weekend & Monthly Reviews
- **Weekly Review (Weekend | 45 min):** Reconcile broker holdings CSV against local DB, review `logs/eod_sync.log`, and check weekly rule compliance.
- **Monthly Review (Last Weekend | 60 min):** Complete `docs/MONTH_1_REVIEW_CHECKLIST.md` before changing `TOTAL_CAPITAL`.

---

## 2. Feature-by-Feature Quick Steps

| Feature / Tab | When to Use | What to Do |
| :--- | :--- | :--- |
| **Tab 1: Home** | Morning & Afternoon | Read 5 answers: Portfolio Value, Cash, Regime, Risk Status, Today's Decision / What to Avoid. |
| **Tab 2: Portfolio** | Morning Review | Check open personal holdings, qty, avg price, and verify GTT SLs in broker. |
| **Tab 3: Locks** | Afternoon (`3:00–3:30 PM`) | Review active Decision Locks (`Entry`, `Max Qty`, `SL`). Never chase above range or after expiry. |
| **Tab 4: Audit (3rd-Party)** | Anytime (ad-hoc) | Upload **anyone's** holdings CSV (`symbol,qty,avg_price` + optional `market_price,sector,sl,broker`). Generates a read-only JSON/Markdown Audit Report in memory with **zero effect** on your ₹15,000 DB. |
| **Tab 5: Settings** | Weekend Review | Confirm locked Month-1 guardrails (`₹15,000` capital, `1.25%` risk, `max 2 stocks`, `₹2,500` stock min / `₹1,000` ETF min, `2.0%` iNAV cap). |

---

## 3. Non-Negotiable Anti-Impulse Rules
- **Never average down** on a losing position (`market_price < avg_price`).
- **Never chase** a price above the locked Entry Range or after the 2-session expiry.
- **Never split** stock orders below `₹2,500` (fixed sell-side DP charges eat into returns).
- **Never force** cash deployment just to match target allocation percentages.
- **Never bypass** a `STALE` / `MISSING` iNAV block on `MAFANG.NS` or `HNGSNGBEES.NS`.
