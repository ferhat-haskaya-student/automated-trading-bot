"""Tests for the command line interface."""

import pytest

from tradingbot.cli import main


def test_version_option_prints_version(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Check that "tradingbot --version" prints 0.1.0."""
    monkeypatch.setattr("sys.argv", ["tradingbot", "--version"])

    # argparse exits the program after it prints the version.
    with pytest.raises(SystemExit) as exit_info:
        main()

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == "0.1.0"
