"""Command line interface for the trading bot."""

import argparse

from tradingbot import __version__


def build_parser() -> argparse.ArgumentParser:
    """Create the parser that reads the command line options."""
    parser = argparse.ArgumentParser(
        prog="tradingbot",
        description="Automated crypto trading bot for backtesting and paper trading.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main() -> None:
    """Read the command line arguments and print the help text."""
    parser = build_parser()
    # With --version, parse_args prints the version and exits, so the help is not printed.
    parser.parse_args()
    parser.print_help()
