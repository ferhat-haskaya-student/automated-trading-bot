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
| Price download from Alpaca | Live paper trading |
| Backtest with a report | Polish stock backtests |
| Strategy optimizer | Dashboard |
| Settings file with checks | |
| Logging in the terminal and in daily files | |
| Automatic checks on GitHub | |
| Docker image | |

## Requirements

You need one of these two options.

- Python 3.13 or newer and Git
- Git and Docker, without Python (only for the help text and the version, not for the price download, the backtest, or the optimizer)

The price download also needs free API keys for an Alpaca paper trading account.
The backtest and the optimizer need no keys, and you can [try them with sample prices](#try-it-without-an-alpaca-account).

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
| `optimizer` | The window lengths that the optimizer tries, the days of its rounds, and the trades that a pair needs |
| `alpaca` | The limit for requests to Alpaca |

The file `.env` is for the two Alpaca API keys.
The price download needs them to read the details of the coin.
The backtest and the optimizer do not need them.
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

## Find better settings

The optimizer tries many pairs of window lengths for the moving averages and tests the best ones on new prices.
[Download the prices](#download-prices) first, or use the [sample prices](#try-it-without-an-alpaca-account).
Then run this command in the project folder, with the virtual environment activated.

```
tradingbot optimize
```

It needs no API keys and no internet.
All values come from `settings.toml`, and the command never changes this file.
A year of 1-minute bars can take a few minutes.
While it runs, the command shows one line for each trained round.
After Ctrl+C it can take some seconds until it stops.

### How the rounds work

A pair of windows that was good on old prices can be bad on new ones.
So the optimizer never tests a pair on the same days that were used to choose it.

1. It splits the dates of the backtest into rounds. Each round has training days, followed by test days.
2. On the training days it tries every pair and chooses the one with the highest value at the end. Pairs with fewer trades than `min_trades` are ignored.
3. On the test days it trades with the chosen pair. These prices were not used for choosing.
4. The next round starts later by the number of test days, so the tests follow each other without a gap.

Every training starts with the same money.
Every test starts with the money that the test before it had at its end.
Days at the end that are not enough for a complete round are not used.

### The report

This is the report for the made-up sample prices.

```
Optimizer finished
Coin:                SAMPLE/USD
Strategy:            ma_crossover
Bar size:            1Min
Training days:       3 per round
Test days:           1 per round
Window pairs:        27

Round  First test day  Last test day  Windows     Training      Test  Trades
    1  2025-11-04      2025-11-04     20 and 100    -1.40%    -0.29%       7
    2  2025-11-05      2025-11-05     25 and 100    -1.52%    -0.38%       9
    3  2025-11-06      2025-11-06     25 and 80     -1.21%    -0.64%       9
    4  2025-11-07      2025-11-07     30 and 100    -1.00%    -0.29%       7

Tested days:         2025-11-04 to 2025-11-07
Start value:         10,000.00 USD
End value:           9,840.71 USD
Profit or loss:      -159.29 USD (-1.59%)
Test trades:         32
Rounds with a gain:  0 of 4
Average test result: -0.40%
Standard deviation:  0.14%

For comparison, on the same days
Current windows:     10 and 30
Current end value:   9,442.59 USD (-5.57%)
Current trades:      109
Coin price change:   -6.60%

Recommended windows: 30 and 100
You can write these windows into settings.toml, as short_window and long_window.
All results are after fees. Past results are no promise for the future.
Report file:         reports\optimizer_2026-12-31_14-05-09.json
Rounds file:         reports\optimizer_2026-12-31_14-05-09_rounds.csv
Time taken:          0 min 2 s
```

**The recommended windows can still lose money.**
In this example every round ends with a loss, and the recommended windows only lose less than the current ones.

| Part | What it means |
|---|---|
| `Training days`, `Test days` | The number of days in each round |
| `Window pairs` | How many pairs were tried in each training |
| `Windows` | The pair that was chosen in this round, or `none` if no pair had enough trades. Then nothing is traded in the test |
| `Training` | The result of the chosen pair on the training days |
| `Test` | The result of the same pair on the test days. This is the more honest number |
| `Trades` | The number of finished trades on the test days |
| `Tested days` | The first and the last day of all tests |
| `Start value`, `End value` | The money before the first test and after the last one |
| `Profit or loss` | The end value minus the start value |
| `Test trades` | The finished trades of all tests together |
| `Rounds with a gain` | How many tests ended with more money than they started with |
| `Average test result` | The average of the numbers in the column `Test` |
| `Standard deviation` | How different the test results are from each other. A small number means that they are similar |
| `Current windows` | The windows from the `strategy` section of `settings.toml` |
| `Current end value`, `Current trades` | What these windows would have done on all test days in one go |
| `Coin price change` | How much the price of the coin changed on the test days |
| `Recommended windows` | The chosen pair of the last round, because it was trained on the newest prices |
| `Report file` | The same report with exact numbers |
| `Rounds file` | A table with one line for each round |
| `Time taken` | How long the command ran |

Coins that are still held at the end of a test are counted as sold at the last price, with the fee.
The time in the file names is the start of the run in UTC.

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
tradingbot optimize
```

Linux or macOS

```bash
cp sample_data/sample_settings.toml settings.toml
mkdir -p data/history/alpaca
cp sample_data/SAMPLE-USD_1Min.parquet data/history/alpaca/
tradingbot backtest
tradingbot optimize
```

The numbers should be the same as in [Run a backtest](#run-a-backtest) and [Find better settings](#find-better-settings).
Only the run number, the names of the optimizer files, and the time taken can be different.
The sample settings use only 3 training days and 1 test day, because the sample has only seven days.

To use real prices later, copy `settings.example.toml` to `settings.toml` again and follow [Download prices](#download-prices).

## Run with Docker

The Docker image is only for the help text and the version so far.
To download prices, run a backtest, or use the optimizer, use Python.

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
│       ├── optimizer.py           searches for the best windows in rounds
│       ├── optimizer_report.py    creates the report of the optimizer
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
│       │   ├── history.py         gives the saved bars between two dates
│       │   └── memory.py          gives bars from a list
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
│   │   ├── test_engine.py            tests for the engine with all its parts
│   │   ├── test_optimize_command.py  tests for the whole optimize command
│   │   └── test_optimizer.py         tests for the optimizer with the sample prices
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
│       ├── test_optimizer.py         tests for the single steps of the optimizer
│       ├── test_optimizer_report.py  tests for the optimizer report
│       ├── test_ratelimit.py         tests for the pause between requests
│       ├── test_report.py            tests for the backtest report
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
