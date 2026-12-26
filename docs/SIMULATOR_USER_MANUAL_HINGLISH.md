# Simulator Tab — User Manual (Hinglish)

Bottom navigation bar mein **Simulator** tab open karein (`frontend/index.html`). Ismein trade lifecycle ke 3 sections hain:

---

## 1. Pre-Trade Setup Validator (Entry se pehle check)

Trade lene se pehle apna setup validate karne ke liye:

- **Strategy & Direction:** `OPTIONS_INTRADAY`, `OPTIONS_SCALPING`, ya `EQUITY_POSITIONAL` aur `CE` / `PE` / `BUY` select karein.
- **Price Levels:** `Entry Price`, `Stop-Loss`, `Swing Level` (structural swing low), aur `Target Price` dalein.
- **Risk & Daily Limits:** `Capital (₹)` (default `15000`), `Risk / Trade (%)` (default `0.5%`), `Trades Taken Today`, aur `Max Trades / Day` (default `2`) check/update karein.
- **Checkboxes:**
  - **HTF EMA Aligned:** Bada timeframe EMA 9/21/45 aapke direction mein hai toh tick rakhein.
  - **VWAP OK:** `OPTIONS_INTRADAY` ke liye price VWAP ke sahi side ho toh tick rakhein.
  - **Confirmation Candle Closed:** Candle close hone ke baad hi tick karein.
  - **Extended / Late Entry:** Agar price zone se kaafi door nikal gaya hai toh tick karein.
  - **Daily Loss Limit Hit:** Agar aaj ka daily loss limit hit ho chuka hai toh tick karein.
- **Validate Setup** button dabayein (`POST /api/v1/simulator/validate`):
  - **`TRADE VALIDATED` (Green):** Saare gates pass hain. Output mein **`Qty`**, **`Max Risk (₹)`**, **`SL%`**, aur **`RR`** dikhega—tabhi broker app mein manually limit order aur hard SL lagayein.
  - **`WAIT` / `REVISE ENTRY` / `REVISE STOP-LOSS` (Amber):** Abhi entry mat lein; output ke `Abhi kya karein` aur `Next trigger` follow karein.
  - **`AVOID` / `RISK BLOCKED` / `DATA UNAVAILABLE` (Red):** Setup skip karein ya missing fields bharein (e.g. daily loss hit, overtrading, ya SL > 20%).

---

## 2. Active Trade Advisor (Trade chalte waqt)

Entry ke baad trade manage aur SL trail karne ke liye:

- `Entry Price`, `Initial SL`, `Current Price`, aur optional `Target Price` dalein.
- **Checkboxes:**
  - **Near Session Close:** Agar intraday market close ke paas hai toh tick karein (`EXIT_TIME` milega).
  - **Structure Broken:** Agar trend structure toot gaya hai toh tick karein (`EXIT_STRUCTURE` milega).
- **Check Active Trade** button dabayein (`POST /api/v1/simulator/active-trade`):
  - **`HOLD`:** Abhi 1R se kam hai; initial SL maintain karein.
  - **`TRAIL_SL` (1R+):** SL ko Entry (cost) par trail karein (risk-free).
  - **`PARTIAL_BOOK_AND_TRAIL` (2R+ / 3R+):** Partial profit book karein aur SL ko `1R` ya `2R` par trail karein.
  - **`EXIT_SL` / `EXIT_TARGET` / `EXIT_TIME` / `EXIT_STRUCTURE`:** Turant exit ya target booking lein.

---

## 3. Post-Trade Recap (Trade close hone ke baad)

Trade band karne ke baad apna performance aur discipline log check karne ke liye:

- `Entry Price`, `Initial SL`, `Exit Price`, `Qty`, aur `Charges (₹)` dalein.
- **Followed Plan:** Agar aapne entry, SL aur exit rules follow kiye toh checked rakhein; rule toda ho toh uncheck karein.
- **Build Trade Recap** button dabayein (`POST /api/v1/simulator/recap`):
  - Output mein **`FOLLOWED`** ya **`DEVIATION`** badge ke saath **`Actual R`**, **`P&L/unit`**, **`Net P&L`**, aur **`Coaching Note`** milega.
