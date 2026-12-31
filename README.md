# Automated Trading Bot

[![CI](https://github.com/ferhat-haskaya-student/automated-trading-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/ferhat-haskaya-student/automated-trading-bot/actions/workflows/ci.yml)

This is a crypto trading bot written in Python, and it is still being built.
It tests a trading strategy on past crypto prices.
Later it will also trade automatically on a paper trading account.
It never uses real money.

The bot makes no promise about profit.
A loss is a normal result of a backtest, and a good result on past prices says nothing certain about the future.

## Current status

| Works now | Planned |
|---|---|
| Price download from Alpaca | Strategy optimizer |
| Backtest with a report | Live paper trading |
| Settings file with checks | Polish stock backtests |
| Logging in the terminal and in daily files | Dashboard |
| Automatic checks on GitHub | |
| Docker image | |

The settings for the optimizer are checked but not used yet.

## Requirements

You need one of these two options.

- Python 3.13 or newer and Git
- Git and Docker, without Python (only for the help text and the version, not for the price download or the backtest)

The price download also needs free API keys for an Alpaca paper trading account.
The backtest needs no keys, and you can [try it with sample prices](#try-it-without-an-alpaca-account).

## Setup

These steps are for running the bot with Python.
If you only want to use Docker, do step 1 and then go to [Run with Docker](#run-with-docker).

### 1. Clone the repository and enter the folder

The commands are the same on Windows, Linux, and macOS.

```
git clone https://github.com/ferhat-haskaya-student/automated-trading-bot.git
cd automated-trading-bot
```

### 2. Create and activate the virtual environment

Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Linux or macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
```

If PowerShell blocks the activation script, run this command and then activate again.
It changes the rule only for the current window.

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

### 3. Install the project

This also installs the tools for tests and code checks.

```
pip install -e ".[dev]"
```

### 4. Check that it works

```
tradingbot --version
```

This prints the version number, for example `0.1.0`.

## Settings

Copy the two example files once.
If you copy them again later, your own changes are replaced.

Windows PowerShell

```powershell
Copy-Item settings.example.toml settings.toml
Copy-Item .env.example .env
```

Linux or macOS

```bash
cp settings.example.toml settings.toml
cp .env.example .env
```

The file `settings.toml` has these sections.
Each value is explained by a comment in the file.

| Section | What it is for |
|---|---|
| `market` | The coin, the length of one price bar, and the source of the prices |
| `strategy` | The trading strategy and its two moving average lengths |
| `risk` | Limits for position size and losses, in percent |
| `fees` | The trading fee, in percent |
| `backtest` | The starting money and the dates of a backtest, which are also the dates of the price download |
| `optimizer` | The values that the optimizer will try |
| `alpaca` | The limit for requests to Alpaca |

The file `.env` is for the two Alpaca API keys.
The price download needs them to read the details of the coin.
The backtest does not need them.
Create the keys in the paper trading account on the Alpaca website and write them into the file.
Use only paper trading keys.

Both copies stay on your computer.
Git ignores them, and they are not copied into the Docker image.

## Download prices

Do the steps in [Setup](#setup) and [Settings](#settings) first.
Then run this command in the project folder, with the virtual environment activated.

```
tradingbot download
```

The coin, the bar size, and the dates come from `settings.toml`.
The end date itself is not included, and it must not be after today in UTC.
One year of 1-minute bars takes about one minute and needs about 23 MB.

While it runs, the command shows one line for each finished month.
At the end it prints a summary like this one.

```
Download finished
Coin:         BTC/USD
Bar size:     1Min
Dates:        2025-11-01 to 2026-11-01 (not included)
Bars saved:   510360
Bars missing: 15240 of 525600
File:         data\history\alpaca\BTC-USD_1Min.parquet
```

| Line | What it means |
|---|---|
| `Dates` | The first day and the end date, which is not included |
| `Bars saved` | The number of price bars in the file |
| `Bars missing` | How many bars a complete period would have in addition. Alpaca did not send them, or they were broken and skipped |
| `File` | Where the prices are saved |

Some missing bars are normal, because Alpaca does not have a bar for every minute.
Each skipped bar is shown as a warning with its time and the reason.

A new download with the same coin and bar size replaces the old file, but only when it is complete.
After an error or Ctrl+C, the old file stays as it was.
All messages are also saved in `data/logs`, with one file per UTC day.

## Run a backtest

[Download the prices](#download-prices) first, or use the [sample prices](#try-it-without-an-alpaca-account).
Then run this command in the project folder, with the virtual environment activated.

```
tradingbot backtest
```

It needs no API keys and no internet.
The coin, the dates, the strategy, the risk limits, and the fee come from `settings.toml`.
At the end it prints a report. This is the report for the made-up sample prices.

```
Backtest finished
Run:                1
Coin:               SAMPLE/USD
Strategy:           ma_crossover (windows 10 and 30)
Bar size:           1Min
First bar:          2025-11-01 00:00 UTC
Last bar:           2025-11-07 23:59 UTC
Start value:        10,000.00 USD
End value:          9,095.74 USD
Profit or loss:     -904.26 USD (-9.04%)
Coin price change:  -2.93%
Finished trades:    188
Trades with profit: 7
Stop-loss sales:    1
Blocked buys:       0
Largest trade loss: 37.91 USD
Largest drop:       9.04%
Fees:               897.15 USD
Open position:      no
Report file:        reports\run_1.json
Trades file:        reports\run_1_trades.csv
```

**A loss like this is a normal result, not an error.**
In this example, almost the whole loss comes from the fees of many small trades.
The bot shows what a strategy would have done with past prices, and it makes no promise about profit.

| Line | What it means |
|---|---|
| `Run` | The number of the run in the database |
| `Coin` | The coin and the currency it is priced in |
| `Strategy` | The strategy and the number of bars in its short and its long moving average |
| `Bar size` | How much time one price bar covers |
| `First bar`, `Last bar` | The start times of the first and the last price bar that was used |
| `Start value` | The money at the start |
| `End value` | The cash and the value of any coins at the end |
| `Profit or loss` | The end value minus the start value. All fees are already included |
| `Coin price change` | How much the price of the coin changed in the same time, for comparison |
| `Finished trades` | The number of buys that were followed by a sale |
| `Trades with profit` | How many of these trades earned money after fees |
| `Stop-loss sales` | How many sales happened because the price fell too far below the buy price |
| `Blocked buys` | How many buys the risk limits did not allow |
| `Largest trade loss` | The most money that was lost on one trade |
| `Largest drop` | The largest fall of the account below its highest value so far, measured once per hour |
| `Fees` | All fees together. Fees that were taken in the coin are turned into the currency |
| `Open position` | Whether coins were still held at the end |
| `Report file` | The same report with exact numbers |
| `Trades file` | A table with one line for each finished trade |

Every run is also saved in the database `data/trades.db`, with its settings, orders, trades, and account values.
The same settings and prices always give the same result.
Run only one backtest at a time, because a second one cannot write to the database until the first one is finished.

## Try it without an Alpaca account

The folder `sample_data` has seven days of made-up prices for a coin that does not exist.
They are only for trying the program and say nothing about real markets.

Do the steps in [Setup](#setup) first.
Then run these commands in the project folder, with the virtual environment activated.

**Warning:** The first command replaces an existing `settings.toml`.
If you already changed that file, make a copy of it first.

Windows PowerShell

```powershell
Copy-Item sample_data\sample_settings.toml settings.toml
New-Item -ItemType Directory -Force data\history\alpaca
Copy-Item sample_data\SAMPLE-USD_1Min.parquet data\history\alpaca
tradingbot backtest
```

Linux or macOS

```bash
cp sample_data/sample_settings.toml settings.toml
mkdir -p data/history/alpaca
cp sample_data/SAMPLE-USD_1Min.parquet data/history/alpaca/
tradingbot backtest
```

The numbers should be the same as in [Run a backtest](#run-a-backtest).
Only the run number is higher if you already ran a backtest before.

To use real prices later, copy `settings.example.toml` to `settings.toml` again and follow [Download prices](#download-prices).

## Run with Docker

The Docker image is only for the help text and the version so far.
To download prices or run a backtest, use Python.

Run these commands in the project folder.
They are the same on Windows, Linux, and macOS.

Build the image.

```
docker build -t tradingbot .
```

Show the help text.

```
docker run --rm tradingbot
```

Show the version.

```
docker run --rm tradingbot --version
```

## Tests and code checks

Activate the virtual environment first.

Run the tests.

```
pytest
```

Check the code for mistakes.

```
ruff check .
```

Check the formatting without changing any files.

```
ruff format --check .
```

GitHub runs the same checks after every push and for every pull request.
It also builds the Docker image and checks that it starts.

## Project structure

```
automated-trading-bot/
├── .github/
│   └── workflows/
│       └── ci.yml                 automatic checks on GitHub
├── sample_data/
│   ├── create_sample.py           creates the made-up sample prices
│   ├── SAMPLE-USD_1Min.parquet    the made-up sample prices
│   └── sample_settings.toml       settings for the sample prices
├── src/
│   └── tradingbot/
│       ├── __init__.py            package version
│       ├── backtest.py            runs a backtest and saves it
│       ├── cli.py                 the tradingbot command
│       ├── config.py              loads and checks settings and keys
│       ├── engine.py              connects the strategy, the risk rules, and the broker
│       ├── indicators.py          moving average
│       ├── logging_setup.py       log messages in the terminal and daily files
│       ├── models.py              data types for coins, prices, orders, and trades
│       ├── numbers.py             exact numbers for prices and amounts
│       ├── ratelimit.py           pause between requests
│       ├── report.py              creates the report of a backtest
│       ├── risk.py                risk rules that are checked before every buy
│       ├── storage.py             saves price bars to files and reads them
│       ├── brokers/
│       │   ├── __init__.py        marks the folder as a package
│       │   ├── base.py            the methods that every broker must have
│       │   └── simulated.py       fills orders and holds the account in a backtest
│       ├── feeds/
│       │   ├── __init__.py        marks the folder as a package
│       │   ├── alpaca_download.py downloads past prices from Alpaca
│       │   ├── bar_checks.py      finds broken price bars
│       │   ├── base.py            what every price feed must have
│       │   └── history.py         gives the saved bars between two dates
│       ├── recorders/
│       │   ├── __init__.py        marks the folder as a package
│       │   ├── base.py            the methods that every recorder must have
│       │   ├── memory.py          keeps the records of a run in memory
│       │   └── sqlite.py          saves the records of a run in a database
│       └── strategies/
│           ├── __init__.py        marks the folder as a package
│           ├── base.py            the methods that every strategy must have
│           └── ma_crossover.py    moving average crossover strategy
├── tests/
│   ├── integration/
│   │   ├── test_backtest.py          tests for a backtest from file to database
│   │   ├── test_backtest_command.py  tests for the whole backtest command
│   │   ├── test_download_command.py  tests for the whole download command
│   │   └── test_engine.py            tests for the engine with all its parts
│   └── unit/
│       ├── test_alpaca_download.py   tests for the download
│       ├── test_bar_checks.py        tests for finding broken bars
│       ├── test_cli.py               tests for the version option
│       ├── test_config.py            tests for settings and keys
│       ├── test_git_commit.py        tests for finding the commit of the code
│       ├── test_history_feed.py      tests for reading bars between two dates
│       ├── test_indicators.py        tests for the moving average
│       ├── test_logging_setup.py     tests for logging
│       ├── test_ma_crossover.py      tests for the strategy
│       ├── test_numbers.py           tests for exact numbers
│       ├── test_ratelimit.py         tests for the pause between requests
│       ├── test_report.py            tests for the report
│       ├── test_risk.py              tests for the risk rules
│       ├── test_simulated_broker.py  tests for the simulated broker
│       ├── test_sqlite_recorder.py   tests for saving runs in the database
│       └── test_storage.py           tests for saving and reading files
├── .dockerignore                  keeps private files out of the image
├── .env.example                   example file for the API keys
├── .gitattributes                 line ending rules for Git
├── .gitignore                     files that Git ignores
├── Dockerfile                     steps to build the Docker image
├── pyproject.toml                 project details, dependencies, and tool settings
├── README.md                      this file
└── settings.example.toml          example settings with comments
```

The commands create the folder `data/` for prices, logs, and the database, and the folder `reports/` for the reports.
Git ignores both folders.
