# portfolio-copilot — Frozen Application Specification V1.5 (SPEC_V1_5.md)

Status: Frozen Baseline — Ready for AG Implementation

Execution Mode: Manual Execution Only (Zero Auto-Orders)

Capital Plan: ₹15,000 Month-1 Live Forward Test (50% of ₹30,000 starter pool; scalable to ₹30,000 → ₹50,000 after Month-1 review)

Isolation Mandate: Standalone repository, Python 3.12 venv, DB, port (8010), and scheduler. Intended to keep zero impact on option-trailing-algo / OpenAlgo / Fyers.

# 1. Product Vision & Core Principle

> Vision: An intelligent, risk-first, low-screen-time portfolio co-pilot that converts complex market information into a small number of clear, explainable, and actionable recommendations—reducing decision fatigue, discouraging impulsive actions, and supporting disciplined capital management.

Core Principle: "Less monitoring. Less confusion. Fewer impulsive decisions. Better discipline. Capital protection first."

# 2. Non-Negotiable Constraints

 - System Isolation: Independent Git repo (portfolio-copilot), Python 3.12 venv, DB (SQLite MVP / isolated Postgres), scheduler, and logging. No live broker API sessions, no OpenAlgo WebSocket dependencies, and no modifications to option-trailing-algo.

 - Trading Safety: Manual execution only (Zerodha Kite / Sahi / Fyers). No forced capital deployment, no automatic averaging down, no bypass of hard risk limits, and no actionable signal generated from invalid or stale data.

 - Protective Priority: Stop-loss / risk reduction alerts trigger immediately without waiting for 2-day regime hysteresis.

 - Frontend Purity: The Angular UI consumes a unified recommendation model from FastAPI and does not duplicate trading or risk rules.

# 3. Architecture & 15-Module Layout

```text
portfolio-copilot/

├── docs/SPEC_V1_5.md

├── backend/

│   ├── app/

│   │   ├── main.py                  # FastAPI (Port 8010)

│   │   ├── config.py                # Capital, risk %, caps, DB URL

│   │   ├── db/                      # session.py, models.py, migrations/

│   │   ├── modules/

│   │   │   ├── ingestion.py         # EOD OHLCV (yfinance/NSE) + AMC iNAV

│   │   │   ├── data_quality.py      # Freshness, schema & missing-bar gate

│   │   │   ├── macro.py             # GC=F, SI=F, DX-Y.NYB, INR=X

│   │   │   ├── regime.py            # NIFTY, SENSEX, Sectors + 2-day hysteresis

│   │   │   ├── etf_intel.py         # Individual regime & Price-vs-iNAV %

│   │   │   ├── stock_intel.py       # Smart Accumulation V1.0 rules

│   │   │   ├── risk.py              # Position, sector, HWM drawdown guards

│   │   │   ├── allocation.py        # Dynamic Stock/ETF/Cash split + drift bands

│   │   │   ├── execution_journal.py # Fills, partial fills, CSV reconciliation

│   │   │   ├── backtesting.py       # Walk-forward & regime-specific validation

│   │   │   ├── paper_trading.py     # Shadow/paper & Month-1 forward-test tracker

│   │   │   ├── decision_intel.py    # Priority ranker, Decision Lock, explainers

│   │   │   ├── discipline.py        # Rule compliance & weekly deviation report

│   │   │   └── reporting.py         # Daily, Weekly (45m), Monthly (60m) digests

│   │   ├── api/                     # dashboard, holdings, actions, settings

│   │   └── jobs/eod_sync.py         # Idempotent 3:45 PM IST cron job

│   └── tests/                       # Unit + 14 acceptance scenario tests

└── frontend/                        # Angular 19/20 mobile-first UI (5 tabs)
```

# 4. Tracked Universe & Dynamic Hybrid Allocation

## 4.1 Seed Instruments

 - Domestic Benchmarks: ^NSEI (NIFTY 50), ^BSESN (BSE Sensex), plus major sector indices (^NSEBANK, ^CNXIT, ^CNXPHARMA, ^CNXAUTO, ^CNXFMCG, ^CNXMETAL, ^CNXREALTY).

 - Global Macro: GC=F (Gold), SI=F (Silver), DX-Y.NYB (DXY), INR=X (USD/INR).

 - Core ETFs (Individual ISIN + iNAV + Regime checks):

   - SENSEXIETF.NS — ICICI Prudential BSE Sensex ETF (Benchmark: ^BSESN)

   - GOLDIETF.NS — ICICI Prudential Gold ETF (Benchmark: GC=F)

   - MAFANG.NS — Mirae Asset NYSE FANG+ ETF (Benchmark: ^NDX)

   - HNGSNGBEES.NS — Nippon India ETF Hang Seng BeES (Benchmark: ^HSI)

 - Satellite Stocks: Liquid NSE cash equity swing setups.

## 4.2 Regime-Adaptive Allocation (2-Day Anti-Whipsaw Hysteresis)

| Regime Mode | EOD Trigger | Target (Stocks : ETFs : Cash) | Month-1 Test (₹15,000) | Full Starter (₹30,000) | Scaled (₹50,000) |

|---|---|---|---|---|---|

| BULLISH (Stock-Heavy) | NIFTY > 20 > 50 EMA (HH_HL) + DXY calm/falling | 60% : 30% : 10% | ₹9k / ₹4.5k / ₹1.5k | ₹18k / ₹9k / ₹3k | ₹30k / ₹15k / ₹5k |

| NEUTRAL (Balanced) | NIFTY chopping between 20 & 50 EMA | 40% : 50% : 10% | ₹6k / ₹7.5k / ₹1.5k | ₹12k / ₹15k / ₹3k | ₹20k / ₹25k / ₹5k |

| BEARISH (ETF-Heavy) | NIFTY < 20 < 50 EMA (LH_LL) OR DXY/INR=X spike | 10% : 70% : 20% | ₹1.5k / ₹10.5k / ₹3k | ₹3k / ₹21k / ₹6k | ₹5k / ₹35k / ₹10k |

## 4.3 Risk & Sizing Guardrails

 - Max Risk / Trade: ~1.0%–1.5% (~₹150–₹225 per stock swing at ₹15k; ~₹300–₹450 at ₹30k).

 - Max Active Stocks: 1–2 at ₹15k, 2 at ₹30k, 3 at ₹50k.

 - Economic Viability: Broker-specific delivery charges (Zerodha/Sahi/Fyers) + net reward-to-risk check; typical minimum viable stock order ~₹2,500 to keep round-trip delivery friction manageable.

 - iNAV Guardrail: BUY_DIP blocked if ETF Market Price exceeds iNAV by more than configured threshold (default 2.0%).

 - Drawdown Guard: Tracks portfolio High-Water Mark (HWM); breach activates Defensive Mode immediately.

# 5. Trader Experience (TEDI) & Daily Operations

## 5.1 Single-Screen Dashboard & 5-Tab Navigation

 - Tabs: Home | Portfolio | Opportunities | History & Analytics | Settings (mobile-first Android + desktop).

 - Home answers 5 questions: Market Condition, Portfolio Safety, Today's Decision (1 primary action or No action required today), Deployable Capital, and What to Avoid.

 - Semantic Colours: Green (eligible/favourable), Red (risk/blocked/urgent), Amber (caution/review), Blue (neutral/info), Grey (inactive/unavailable).

 - Language: Plain English with optional Hinglish explanations; raw indicators (EMA, RSI, ATR, DXY) hidden inside expandable drawers.

## 5.2 Decision Lock & Anti-Impulse Controls

 - Every confirmed recommendation locks Entry Range, Max Qty, Hard SL, Max Risk ₹, Invalidation Condition, and Expiry (2 trading sessions).

 - Blocks buying above entry range, adding to losing positions, executing expired signals, exceeding allocation caps, or bypassing hard risk limits.

 - Tracks compliance via a neutral, non-judgmental weekly discipline report.

## 5.3 Operating Schedule (~1.75–4.25 hrs/week, max 45 min/day)

 - Morning Review (9:30–10:30 AM IST, max 15 min): Existing holding risks, urgent exits, GTT verification.

 - No-Touch Mode (10:30 AM–3:00 PM IST, 0 min): Zero portfolio screen monitoring.

 - Afternoon Entry (3:00–3:30 PM IST, max 20–25 min): Finalized signals, iNAV check, manual limit orders, Mark Executed.

 - Automated Sync (3:45 PM IST, 0 min): Idempotent eod_sync.py cron run.

 - Reviews: Weekly (Weekend, 45 min) & Monthly (Last weekend, 60 min).

 - Notifications (3 tiers only): Critical (holding risk / data failure), Action Required (valid lock / expiry), Daily Summary.

# 6. Acceptance Gate (14 Mandatory Demo Scenarios)

Before scaling past Month-1 forward testing, tests must pass all 14 scenarios:

 - Bullish NIFTY + bearish stock sector (BUY blocked).

 - Bearish NIFTY + bullish GOLDIETF (eligible independently).

 - MAFANG above permitted iNAV premium (BUY blocked).

 - Missing/stale data (NO ACTION safe mode).

 - Portfolio drawdown > HWM threshold (Defensive Mode).

 - Stock at allocation ceiling (ADD blocked).

 - Attempted add to a losing position (blocked).

 - Attempted execution of an expired Decision Lock (rejected).

 - Broker CSV with unexpected holding (reconciliation flag).

 - eod_sync.py executed twice (idempotent; zero duplicates).

 - Partially filled order (accurate open qty tracking).

 - No eligible setup all day (No action required today).

 - Unexpected shutdown/restart + DB backup/restore.

 - option-trailing-algo runs concurrently with zero impact.

# 7. Month-1 Live Forward-Test Plan (50% Capital — ₹15,000)

## 7.1 Initial Config (portfolio_settings Defaults for Month 1)

| Parameter | Value | Purpose |

|---|---|---|

| total_capital | ₹15,000 (remaining ₹15,000 kept idle) | Limits live exposure while validating real execution & friction. |

| max_active_stocks | 1–2 stocks (₹3,000–₹6,000 each) | Avoids over-splitting ₹6,000 into tiny, DP-heavy orders. |

| max_risk_per_trade_pct | 1.0%–1.5% (~₹150–₹225/trade) | Keeps per-trade loss small during validation. |

| min_order_value | ₹2,500 (for stocks) | Keeps round-trip delivery charges typically under ~0.7%. |

| inav_max_premium_pct | 2.0% | Blocks chasing MAFANG / HNGSNGBEES at high premiums. |

## 7.2 Month-1 Baseline Allocation (Neutral / Illustrative Split)

 - Domestic Index ETF (SENSEXIETF): ₹4,500 (30%)

 - Gold & Global ETFs (GOLDIETF ₹1,800 + HNGSNGBEES ₹1,200): ₹3,000 (20%)

 - Active Swing Stocks (1–2 slots max): ₹6,000 (40%)

 - Cash / Dip Reserve: ₹1,500 (10%)

## 7.3 Month-1 Go/No-Go Review Gate (Scale-Up to ₹30,000)

During the end-of-month 60-minute review (after 4 weeks), evaluate 4 objective gates:

 - Operational Discipline: Stayed within the ≤ 45 min/day cap (9:30–10:30 AM exits + 3:00–3:30 PM entries) with no impulsive mid-day terminal watching.

 - Rule Compliance (Behavioural Engine): ≥ 80%–90% of executed trades matched Decision Lock parameters (no chasing expired entries, no adding to losing positions, no skipped hard SLs).

 - System & Data Integrity: eod_sync.py ran cleanly post-3:45 PM IST with zero duplicate signals, clean broker CSV reconciliation, and no impact on option-trailing-algo / OpenAlgo.

 - Friction & Risk Control: Actual brokerage/DP/STT charges aligned reasonably with app estimates, and drawdown stayed within configured HWM limits.

 - Decision Rule: Pass all 4 gates → scale total_capital to ₹30,000 for Month 2 (and consider ₹50,000 after a subsequent clean review). Breach any gate → hold at ₹15,000, fix the root cause, and run 1 more forward-test month before adding capital.

Ready for AG: On your laptop, ask AG to "scaffold portfolio-copilot repo following docs/SPEC_V1_5.md Phase 1 (config with ₹15,000 Month-1 defaults, SQLite models, seed instruments, and unit test suite)".
