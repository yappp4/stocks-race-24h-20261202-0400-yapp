# stocks-race-24h-20261202-0400-yapp

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/yappp4/stocks-race-24h-20261202-0400-yapp/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/yappp4/stocks-race-24h-20261202-0400-yapp/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A slow EMA trend rider that trades four tokenized US stocks and ETFs (NVDAX, QQQX, SPYX, TSLAX) on 1-minute on-chain bars, long only, starting from $1,000 of paper money. It enters when an asset's EMA(45) sits above its EMA(160) and the trailing 120-bar return is at least +0.4%, sizes 25% of equity, adds one 25% pyramid leg when the 30-bar return reaches +0.5%, and exits on a trend reversal, a 1.2% trailing stop, a 5% take-profit, or after 720 bars.

The bot speaks `agent-fun/bars-replay/v1` (newline-delimited JSON on stdin/stdout) through the kit's Python shim, vendored byte-identical under `vendor/`. It is deterministic: fixed symbol order, integer closes from the harness, no clock, no environment, no randomness, no network, no files outside this repository.

## Dev-window result

Graded locally with the kit (`grade-local --driver process`) on the published 24-hour dev window:

- **Net PnL: +$15.17 USDC** (return +1.52%; at 2x fees still +$9.09)
- **26 trades** over 4 symbols, max drawdown 1.12%, 0 rejected orders
- Two independent executions reproduce the action log byte for byte

## Run it

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/bounty/stocks-race-24h-20261202-0400) as @yapp-yapp.</sub>
