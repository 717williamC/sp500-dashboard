# S&P 500 Technical Screen

A dashboard of S&P 500 chart setups, buy candidates, sector and asset-class ETF trends, and market breadth, with backtests of every signal.

- **Daily dashboard** (`.github/workflows/daily.yml`): runs `sp500_screener.py` every weekday after the close and publishes the page to GitHub Pages. Use **Actions → Daily dashboard → Run workflow** to update on demand.
- **Monthly backtests** (`.github/workflows/monthly.yml`): reruns `sp500_backtest.py` and `etf_backtest.py` on the 1st of each month and saves the results here, so the dashboard's backtest boxes stay current.

Data: Yahoo Finance via `yfinance`; historical S&P 500 membership from github.com/fja05680/sp500. Not investment advice.
