"""Tests for finding the commit of the running code."""

import subprocess
from pathlib import Path

import pytest

from tradingbot.backtest import get_git_commit


def fake_git_answer(*arguments: object, **options: object) -> subprocess.CompletedProcess:
    """Answer like git in a folder with a commit."""
    return subprocess.CompletedProcess(args=[], returncode=0, stdout="abc123\n")


def test_environment_variable_comes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that git is not asked when the variable is set."""
    monkeypatch.setattr(subprocess, "run", fake_git_answer)
    monkeypatch.setenv("GIT_COMMIT", "def456")
    assert get_git_commit() == "def456"


@pytest.mark.parametrize("value", ["", "unknown"])
def test_git_is_asked_without_a_useful_variable(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """Check that the answer of git is used without the line break."""
    monkeypatch.setattr(subprocess, "run", fake_git_answer)
    monkeypatch.setenv("GIT_COMMIT", value)
    assert get_git_commit() == "abc123"


def test_folder_without_git_gives_unknown(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Check the real git program in a folder that is not a repository."""
    monkeypatch.delenv("GIT_COMMIT", raising=False)
    monkeypatch.chdir(tmp_path)
    assert get_git_commit() == "unknown"


@pytest.mark.parametrize("error", [FileNotFoundError(), subprocess.TimeoutExpired("git", 10)])
def test_git_problem_gives_unknown(monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
    """Check that a missing or very slow git does not stop the backtest."""

    def raise_error(*arguments: object, **options: object) -> None:
        raise error

    monkeypatch.delenv("GIT_COMMIT", raising=False)
    monkeypatch.setattr(subprocess, "run", raise_error)
    assert get_git_commit() == "unknown"
