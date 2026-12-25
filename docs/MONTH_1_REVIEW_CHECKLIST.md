# portfolio-copilot — Month-1 Forward-Test Review Checklist (₹15,000)

**Test Window:** ~4 weeks (50% of ₹30,000 starter pool)  
**Target Scale-Up:** ₹15,000 → ₹30,000 (Month 2) → ₹50,000 (future)

## 4 Objective Go/No-Go Gates

| # | Gate | Target | Result (Pass / Fail) | Notes |
| :---: | :--- | :--- | :---: | :--- |
| 1 | **Operational Discipline** | Stayed within `≤ 45 min/day`; respected `10:30 AM–3:00 PM` No-Touch Mode | ☐ Pass / ☐ Fail | |
| 2 | **Rule Compliance** | `≥ 80%–90%` of trades followed Decision Lock (no chasing, no averaging down, no skipped SLs) | ☐ Pass / ☐ Fail | |
| 3 | **System & Data Integrity** | Clean post-3:45 PM `eod_sync.log`, zero duplicate signals, clean broker CSV reconciliation, zero impact on `option-trailing-algo` | ☐ Pass / ☐ Fail | |
| 4 | **Friction & Risk Control** | Real brokerage/DP/STT charges matched estimates; drawdown stayed within `8.0%` HWM limit | ☐ Pass / ☐ Fail | |

## Scaling Decision
- **All 4 Gates Passed:** Update `TOTAL_CAPITAL=30000` in `.env`, verify `test_config.py`, and begin Month 2.
- **Any Gate Failed:** Keep `TOTAL_CAPITAL=15000`, fix the single root cause, and run 1 additional forward-test month before adding capital.
