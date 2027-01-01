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
| All commands in Docker | |

## Requirements

You need one of these two options.

- Python 3.13 or newer and Git
- Git and Docker with Docker Compose 2.24 or newer, without Python. Docker Desktop already contains Docker Compose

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
| `market` | The coin, the size of the price bars that the strategy trades on, and the source of the prices |
| `strategy` | The trading strategy and its two moving average lengths |
| `risk` | Limits for position size and losses, in percent |
| `fees` | The trading fee, in percent |
| `backtest` | The starting money and the dates of a backtest, which are also the dates of the price download |
| `optimizer` | The bar sizes and window lengths that the optimizer tries, the days of its rounds, the trades that a result needs, and whether the bot may stay out |
| `alpaca` | The limit for requests to Alpaca |

### Change the bar size

The strategy can trade on bars of `1Min`, `5Min`, `15Min`, `1Hour`, `2Hour`, or `1Day`.
To change the size, write another one into `settings.toml`, for example like this.

```toml
bar_size = "1Hour"
```

You do not need a new download for this.
The price file always holds 1-minute bars, and the bot builds the longer bars from them.
The two window lengths of the strategy count bars, so with `1Hour` a window of 30 means 30 hours.

### API keys

The file `.env` is for the two Alpaca API keys.
The price download needs them to read the details of the coin.
The backtest and the optimizer do not need them.
Create the keys in the paper trading account on the Alpaca website and write them into the file.
Use only paper trading keys.

Both `settings.toml` and `.env` stay on your computer.
Git ignores them, and they are not copied into the Docker image.

## Download prices

Do the steps in [Setup](#setup) and [Settings](#settings) first.
Then run this command in the project folder, with the virtual environment activated.

```
tradingbot download
```

The coin and the dates come from `settings.toml`.
The command always downloads 1-minute bars, whatever `bar_size` is.
So one download is enough for every bar size.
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
| `Bar size` | The size of the saved bars, which is always one minute |
| `Dates` | The first day and the end date, which is not included |
| `Bars saved` | The number of price bars in the file |
| `Bars missing` | How many bars a complete period would have in addition. Alpaca did not send them, or they were broken and skipped |
| `File` | Where the prices are saved |

Some missing bars are normal, because Alpaca does not have a bar for every minute.
Each skipped bar is shown as a warning with its time and the reason.

A new download of the same coin replaces the old file, but only when it is complete.
After an error or Ctrl+C, the old file stays as it was.
All messages are also saved in `data/logs`, with one file per UTC day.

## Run a backtest

[Download the prices](#download-prices) first, or use the [sample prices](#try-it-without-an-alpaca-account).
Then run this command in the project folder, with the virtual environment activated.

```
tradingbot backtest
```

It needs no API keys and no internet.
The coin, the bar size, the dates, the strategy, the risk limits, and the fee come from `settings.toml`.
You can [change the bar size](#change-the-bar-size) and run the command again without a new download.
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
| `Bar size` | The size of the bars that the strategy traded on |
| `First bar`, `Last bar` | The start times of the first and the last saved 1-minute bar that was used |
| `Start value` | The money at the start |
| `End value` | The cash and the value of any coins at the end |
| `Profit or loss` | The end value minus the start value. All fees are already included |
| `Coin price change` | How much the price of the coin changed in the same time. The bot puts only a part of its money into the coin (`max_position_pct`), so this number is for orientation and not a direct comparison |
| `Finished trades` | The number of buys that were followed by a sale |
| `Trades with profit` | How many of these trades earned money after fees |
| `Stop-loss sales` | How many sales happened because the price fell too far below the buy price |
| `Blocked buys` | How many buys the risk limits did not allow |
| `Largest trade loss` | The most money that was lost on one trade |
| `Largest drop` | The largest fall of the account below its highest value so far, measured once per hour, or once per bar if the bars are longer |
| `Fees` | All fees together. Fees that were taken in the coin are turned into the currency |
| `Open position` | Whether coins were still held at the end |
| `Report file` | The same report with exact numbers |
| `Trades file` | A table with one line for each finished trade |

Every run is also saved in the database `data/trades.db`, with its settings, orders, trades, and account values.
The same settings and prices always give the same result.
Run only one backtest at a time, because a second one cannot write to the database until the first one is finished.

## Find better settings

The optimizer tries many combinations of a bar size and two window lengths, and tests the best ones on new prices.
It also decides if it is better not to trade at all.
[Download the prices](#download-prices) first, or use the [sample prices](#try-it-without-an-alpaca-account).
Then run this command in the project folder, with the virtual environment activated.

```
tradingbot optimize
```

It needs no API keys and no internet.
All values come from `settings.toml`, and the command never changes this file.
A year of 1-minute bars can take a few minutes.
While it runs, the command shows one line for each trained round.
You can stop it with Ctrl+C.

### How the rounds work

A combination that was good on old prices can be bad on new ones.
So the optimizer never tests a combination on the same days that were used to choose it.

1. It splits the dates of the backtest into rounds. Each round has training days, followed by test days.
2. On the training days it tries every combination and makes the two decisions below.
3. On the test days it trades with the best combination, or it does not trade. These prices were not used for the decisions.
4. The next round starts later by the number of test days, so the tests follow each other without a gap.

Every training starts with the same money.
Every test starts with the money that the test before it had at its end.
Days at the end that are not enough for a complete round are not used.

### The two decisions

**Which combination is the best?**
The optimizer tries every size from `bar_sizes` with all window lengths.
The best combination is the one with the most money at the end of the training days, after fees.
Combinations with fewer trades than `min_trades` are ignored, because a few trades can be good only by luck.

**Is it better to trade or to stay out?**
Even the best combination can lose money.
If it made no profit on the training days, the bot does not trade on the test days and keeps its money.
If no combination had enough trades, it does not trade either.

Staying out protects against settings that already lost money.
But it can also miss good days, because a loss on the training days does not mean a loss on the next days.
To always trade with the best combination, write `can_stay_out = false` into `settings.toml`.

### The report

This is the report for the made-up sample prices.

```
Optimizer finished
Coin:                SAMPLE/USD
Strategy:            ma_crossover
Training days:       3 per round
Test days:           1 per round
Bar sizes:           1Min, 5Min, 15Min
Combinations:        81
Staying out:         allowed

Round  Test from   Test to     Bar size  Windows     Training      Test  Trades  Reason
    1  2025-11-04  2025-11-04  5Min      25 and 40     -0.33%  no trade       0  no profit
    2  2025-11-05  2025-11-05  5Min      5 and 80      -0.52%  no trade       0  no profit
    3  2025-11-06  2025-11-06  5Min      5 and 60      -0.34%  no trade       0  no profit
    4  2025-11-07  2025-11-07  5Min      20 and 40     -0.39%  no trade       0  no profit
"no profit" means: Even the best combination made no profit on the training days.

Tested days:         2025-11-04 to 2025-11-07
Start value:         10,000.00 USD
End value:           10,000.00 USD
Profit or loss:      0.00 USD (0.00%)
Test trades:         0
Rounds with a gain:  0 of 4
Rounds not traded:   4 of 4
Traded bar sizes:    1Min 0, 5Min 0, 15Min 0
Average test result: 0.00%
Standard deviation:  0.00%

For comparison, on the same days
Current bar size:    1Min
Current windows:     10 and 30
Current end value:   9,442.59 USD (-5.57%)
Current trades:      109
Coin price change:   -6.60%

Recommendation:      do not trade now
Even the best combination made no profit on the training days of the last round.
All results are after fees. Past results are no promise for the future.
Report file:         reports\optimizer_2026-12-31_14-05-09.json
Rounds file:         reports\optimizer_2026-12-31_14-05-09_rounds.csv
Time taken:          0 min 2 s
```

In this example the bot never trades, because even the best combinations lost money on the training days.

If the bot traded in the last round, the recommendation shows the values to change instead, like in this example.

```
Recommendation:      write these values into settings.toml
  bar_size = "5Min"
  short_window = 20
  long_window = 40
```

**Recommended values can still lose money.**

| Part | What it means |
|---|---|
| `Training days`, `Test days` | The number of days in each round |
| `Bar sizes` | The bar sizes that were tried |
| `Combinations` | How many combinations of a bar size and two windows were tried in each training |
| `Staying out` | Whether the bot may decide not to trade, from `can_stay_out` |
| `Test from`, `Test to` | The first and the last test day of the round |
| `Bar size`, `Windows` | The best combination of the training, or `none` if no combination had enough trades. It is also shown when the bot stayed out |
| `Training` | The result of the best combination on the training days |
| `Test` | The result of the same combination on the test days, or `no trade` if the bot stayed out. This is the more honest number |
| `Trades` | The number of finished trades on the test days |
| `Reason` | Why the bot stayed out. The meaning is explained below the table |
| `Tested days` | The first and the last day of all tests |
| `Start value`, `End value` | The money before the first test and after the last one |
| `Profit or loss` | The end value minus the start value |
| `Test trades` | The finished trades of all tests together |
| `Rounds with a gain` | How many tests ended with more money than they started with |
| `Rounds not traded` | In how many rounds the bot stayed out |
| `Traded bar sizes` | In how many rounds each bar size was traded |
| `Average test result` | The average of all test results. A round without trading counts as 0% |
| `Standard deviation` | How different the test results are from each other. A small number means that they are similar |
| `Current bar size`, `Current windows` | The values from the sections `market` and `strategy` of `settings.toml` |
| `Current end value`, `Current trades` | What these values would have done on all test days in one go, without staying out |
| `Coin price change` | How much the price of the coin changed on the test days. The bot puts only a part of its money into the coin (`max_position_pct`), so this number is for orientation and not a direct comparison |
| `Recommendation` | The decision of the last round, because it was trained on the newest prices |
| `Report file` | The same report with exact numbers |
| `Rounds file` | A table with one line for each round |
| `Time taken` | How long the command ran |

Coins that are still held at the end of a test are counted as sold at the last price, with the fee.
The time in the file names is the start of the run in UTC.

## Try it without an Alpaca account

The folder `sample_data` has seven days of made-up prices for a coin that does not exist.
They are only for trying the program and say nothing about real markets.

These steps are for Python. For Docker, see [Sample prices in Docker](#sample-prices-in-docker).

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
They also leave out the longer bar sizes, because three days of long bars give too few trades.

To use real prices later, copy `settings.example.toml` to `settings.toml` again and follow [Download prices](#download-prices).

## Run with Docker

All commands of the bot also work in Docker, without Python on your computer.
Run the Docker commands in the project folder.
They are the same on Windows, Linux, and macOS.

### 1. Prepare the files

Create `settings.toml` and `.env` as described in [Settings](#settings).
Only the price download needs `.env`.
To try the bot without an Alpaca account, do the steps in [Sample prices in Docker](#sample-prices-in-docker) instead.

**Create `settings.toml` before you start the bot.**
If the file is missing, Docker on Linux stops with the error `bind source path does not exist`.
Docker Desktop on Windows can create an empty folder with the name `settings.toml` instead, and the bot then shows `Settings file not found`.
In this case, delete the folder before you copy the file.

On Linux, the folders `data` and `reports` must also exist, and the user in the container must be able to write to them.
This user has the number 1000.
These commands create the folders and allow every user of the computer to write to them.

```bash
mkdir -p data reports
chmod -R a+rwX data reports
```

Without this, the bot stops with `Permission denied`.
With Docker Desktop on Windows or macOS, this step is not needed.

### 2. Build the image

```
docker compose build
```

Build the image again after every change of the code.
A change in `settings.toml` needs no new build.

Every backtest saves the commit of the code in the database.
In Docker it is `unknown`, unless you give it to the build like this.

Windows PowerShell

```powershell
$env:GIT_COMMIT = git rev-parse HEAD
docker compose build
```

Linux or macOS

```bash
GIT_COMMIT=$(git rev-parse HEAD) docker compose build
```

### 3. Run the commands

| Command | What it does |
|---|---|
| `docker compose run --rm bot download` | [Downloads prices](#download-prices) |
| `docker compose run --rm bot backtest` | [Runs a backtest](#run-a-backtest) |
| `docker compose run --rm bot optimize` | [Finds better settings](#find-better-settings) |
| `docker compose run --rm bot --version` | Shows the version |
| `docker compose run --rm bot` | Shows the help text |

With `--rm`, Docker deletes the container after the command.
The prices, logs, the database, and the reports are not deleted, because they are saved in the folders `data` and `reports` on your computer.
So you can use Python and Docker with the same files.

To stop a command, press Ctrl+C.

The bot does not run as root in the container.
It can read `settings.toml` but not change it.
The keys from `.env` are given to the container only when it starts, and they are never copied into the image.

### Sample prices in Docker

These steps need no Alpaca account and no `.env` file.
[Build the image](#2-build-the-image) first.

**Warning:** The first command replaces an existing `settings.toml`.
If you already changed that file, make a copy of it first.

Windows PowerShell

```powershell
Copy-Item sample_data\sample_settings.toml settings.toml
New-Item -ItemType Directory -Force data\history\alpaca
Copy-Item sample_data\SAMPLE-USD_1Min.parquet data\history\alpaca
docker compose run --rm bot backtest
docker compose run --rm bot optimize
```

Linux or macOS

```bash
cp sample_data/sample_settings.toml settings.toml
mkdir -p data/history/alpaca reports
cp sample_data/SAMPLE-USD_1Min.parquet data/history/alpaca/
chmod -R a+rwX data reports
docker compose run --rm bot backtest
docker compose run --rm bot optimize
```

The numbers should be the same as in [Run a backtest](#run-a-backtest) and [Find better settings](#find-better-settings).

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
It also builds the Docker image and runs the backtest and the optimizer in a container with the sample prices.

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
│       ├── optimizer.py           searches for the best bar size and windows in rounds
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
│       │   ├── bar_builder.py     builds longer bars from 1-minute bars
│       │   ├── bar_checks.py      finds broken price bars
│       │   ├── base.py            what every price feed must have
│       │   ├── history.py         gives the bars between two dates in the wanted size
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
│       ├── test_bar_builder.py       tests for building longer bars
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
├── docker-compose.yml             connects the container with the settings, prices, and reports
├── Dockerfile                     steps to build the Docker image
├── pyproject.toml                 project details, dependencies, and tool settings
├── README.md                      this file
└── settings.example.toml          example settings with comments
```

The commands create the folder `data/` for prices, logs, and the database, and the folder `reports/` for the reports.
Git ignores both folders.
