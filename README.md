# Automated Trading Bot

[![CI](https://github.com/ferhat-haskaya-student/automated-trading-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/ferhat-haskaya-student/automated-trading-bot/actions/workflows/ci.yml)

This is a crypto trading bot written in Python, and it is still being built.
It will test trading strategies on past crypto prices and trade automatically on a paper trading account.
It never uses real money.

## Current status

| Works now | Planned |
|---|---|
| Price download from Alpaca | Backtest with a report |
| Settings file with checks | Strategy optimizer |
| Logging in the terminal and in daily files | Live paper trading |
| Automatic checks on GitHub | Polish stock backtests |
| Docker image | Dashboard |

The price download already uses the settings and the logging.
Some settings, such as the strategy and the risk limits, are checked but not used yet.

## Requirements

You need one of these two options.

- Python 3.13 or newer and Git
- Git and Docker, without Python (only for the help text and the version, not for the price download)

The price download also needs free API keys for an Alpaca paper trading account.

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

## Run with Docker

The Docker image is only for the help text and the version so far.
To download prices, use Python.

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
├── src/
│   └── tradingbot/
│       ├── __init__.py            package version
│       ├── cli.py                 the tradingbot command
│       ├── config.py              loads and checks settings and keys
│       ├── logging_setup.py       log messages in the terminal and daily files
│       ├── models.py              data types for coins and price bars
│       ├── numbers.py             exact numbers for prices and amounts
│       ├── ratelimit.py           pause between requests
│       ├── storage.py             saves price bars to files and reads them
│       └── feeds/
│           ├── __init__.py        marks the folder as a package
│           ├── alpaca_download.py downloads past prices from Alpaca
│           └── bar_checks.py      finds broken price bars
├── tests/
│   ├── integration/
│   │   └── test_download_command.py  tests for the whole download command
│   └── unit/
│       ├── test_alpaca_download.py   tests for the download
│       ├── test_bar_checks.py     tests for finding broken bars
│       ├── test_cli.py            tests for the version option
│       ├── test_config.py         tests for settings and keys
│       ├── test_logging_setup.py  tests for logging
│       ├── test_numbers.py        tests for exact numbers
│       ├── test_ratelimit.py      tests for the pause between requests
│       └── test_storage.py        tests for saving and reading files
├── .dockerignore                  keeps private files out of the image
├── .env.example                   example file for the API keys
├── .gitattributes                 line ending rules for Git
├── .gitignore                     files that Git ignores
├── Dockerfile                     steps to build the Docker image
├── pyproject.toml                 project details, dependencies, and tool settings
├── README.md                      this file
└── settings.example.toml          example settings with comments
```

The download creates the folder `data/` for prices and logs.
Git ignores this folder.
