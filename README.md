# Automated Trading Bot

[![CI](https://github.com/ferhat-haskaya-student/automated-trading-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/ferhat-haskaya-student/automated-trading-bot/actions/workflows/ci.yml)

This is a crypto trading bot written in Python, and it is still being built.
It will test trading strategies on past crypto prices and trade automatically on a paper trading account.
It never uses real money.

## Current status

| Works now | Planned |
|---|---|
| The `tradingbot` command, which shows its help text and version | Price download |
| Settings file with checks | Backtest with a report |
| Logging | Strategy optimizer |
| Automatic checks on GitHub | Live paper trading |
| Docker image | Polish stock backtests |
| | Dashboard |

The code for the settings and the logging is built and tested, but the `tradingbot` command does not use it yet.
The first feature that will use it is the price download.

## Requirements

You need one of these two options.

- Python 3.13 or newer and Git
- Git and Docker, without Python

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
| `backtest` | The starting money and the dates of a backtest |
| `optimizer` | The values that the optimizer will try |
| `alpaca` | The limit for requests to Alpaca |

The file `.env` is for the two Alpaca API keys.
The keys are not needed today, because no command uses them yet.
You can leave them empty for now.
When you add keys later, use only paper trading keys.

Both copies stay on your computer.
Git ignores them, and they are not copied into the Docker image.

## Run with Docker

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
│       └── logging_setup.py       log messages in the terminal and daily files
├── tests/
│   └── unit/
│       ├── test_cli.py            tests for the command
│       ├── test_config.py         tests for settings and keys
│       └── test_logging_setup.py  tests for logging
├── .dockerignore                  keeps private files out of the image
├── .env.example                   example file for the API keys
├── .gitattributes                 line ending rules for Git
├── .gitignore                     files that Git ignores
├── Dockerfile                     steps to build the Docker image
├── pyproject.toml                 project details, dependencies, and tool settings
├── README.md                      this file
└── settings.example.toml          example settings with comments
```
