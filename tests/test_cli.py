"""Smoke tests for the Click CLI surface."""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from click.testing import CliRunner

from lutron_cli import config as config_module
from lutron_cli import main
from lutron_cli.main import cli

EXPECTED_COMMANDS = {
    "all",
    "area",
    "areas",
    "away",
    "battery",
    "buttons",
    "config",
    "cover",
    "devices",
    "export",
    "fan",
    "info",
    "level",
    "move",
    "occupancy",
    "off",
    "on",
    "pair",
    "rename",
    "scan",
    "scene",
    "scenes",
    "status",
    "tap",
    "warm",
}


def test_help_lists_every_command() -> None:
    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    commands = set(re.findall(r"^  (\S+)\s", result.output.split("Commands:\n")[1], re.M))
    assert EXPECTED_COMMANDS <= commands


@pytest.mark.parametrize("command", sorted(EXPECTED_COMMANDS))
def test_help_detects_removed_command(monkeypatch, command):
    monkeypatch.delitem(cli.commands, command)
    with pytest.raises(AssertionError):
        test_help_lists_every_command()


@pytest.mark.parametrize("body", [None, {}, {"Area": None}, {"Area": {"Name": "New room"}}])
def test_area_rename_rejects_missing_readback(monkeypatch, body):
    bridge = SimpleNamespace(_request=AsyncMock(side_effect=[
        SimpleNamespace(Body={"Area": {"Name": "Old room"}}),
        SimpleNamespace(Body=None),
        SimpleNamespace(Body=body),
    ]))

    @asynccontextmanager
    async def fake_bridge(host):
        yield bridge

    monkeypatch.setattr(main, "open_bridge", fake_bridge)
    result = CliRunner().invoke(
        cli, ["--host", "192.0.2.1", "area", "rename", "5", "New room"]
    )
    if body and body.get("Area"):
        assert result.exit_code == 0, result.output
        assert json.loads(result.output) == {
            "area_id": "5", "renamed": True,
            "before": {"Name": "Old room"}, "after": {"Name": "New room"},
        }
    else:
        assert result.exit_code != 0
        assert "Area 5 missing from read-back" in result.output
    assert bridge._request.call_count == 3


def test_config_on_empty_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path / "lutron-cli")
    monkeypatch.setattr(
        config_module, "CONFIG_FILE", tmp_path / "lutron-cli" / "config.json"
    )

    result = CliRunner().invoke(cli, ["config"])
    assert result.exit_code == 0
    assert json.loads(result.output) == {"default_host": None}


def test_config_set_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path / "lutron-cli")
    monkeypatch.setattr(
        config_module, "CONFIG_FILE", tmp_path / "lutron-cli" / "config.json"
    )

    result = CliRunner().invoke(cli, ["config", "--host", "10.0.0.5"])
    assert result.exit_code == 0
    assert json.loads(result.output) == {"default_host": "10.0.0.5", "updated": True}
    assert config_module.get_default_host() == "10.0.0.5"


def test_devices_without_host_fails_clearly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_module, "CONFIG_DIR", tmp_path / "lutron-cli")
    monkeypatch.setattr(
        config_module, "CONFIG_FILE", tmp_path / "lutron-cli" / "config.json"
    )

    result = CliRunner().invoke(cli, ["devices"])
    assert result.exit_code != 0
    assert "No bridge host" in result.output


@pytest.mark.parametrize(
    "argv",
    [
        ["on", "--help"],
        ["level", "--help"],
        ["fan", "--help"],
        ["cover", "--help"],
        ["warm", "--help"],
        ["buttons", "--help"],
        ["tap", "--help"],
        ["battery", "--help"],
        ["all", "--help"],
        ["info", "--help"],
        ["export", "--help"],
    ],
)
def test_new_commands_help(argv: list[str]) -> None:
    """Every new Phase 1/2/4 command should render its --help cleanly."""
    result = CliRunner().invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output


def test_all_requires_action() -> None:
    """`lutron all` with no action should fail cleanly, not crash."""
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "all"])
    assert result.exit_code != 0


def test_all_rejects_unknown_action() -> None:
    """Only 'off' is valid today — 'on' should be rejected at parse time."""
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "all", "on"])
    assert result.exit_code != 0
    assert "Invalid value" in result.output or "'on'" in result.output


def test_level_rejects_out_of_range() -> None:
    """Client-side guardrail: level must be 0..100."""
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "level", "5", "200"])
    assert result.exit_code != 0
    assert "between 0 and 100" in result.output


def test_on_rejects_level_zero() -> None:
    """`on --level 0` should be rejected; use `off` instead."""
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "on", "5", "--level", "0"])
    assert result.exit_code != 0
    assert "between 1 and 100" in result.output or "off" in result.output.lower()


def test_on_rejects_level_over_100() -> None:
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "on", "5", "--level", "150"])
    assert result.exit_code != 0


def test_cover_action_is_case_insensitive() -> None:
    """Accept 'UP' / 'Up' / 'up' before we even hit bridge connection."""
    # Missing certs should be the failure mode, not Click arg parsing.
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "cover", "5", "UP"])
    assert "Invalid value" not in result.output


def test_fan_rejects_unknown_speed() -> None:
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "fan", "5", "turbo"])
    assert result.exit_code != 0
    assert "Invalid value" in result.output or "'turbo'" in result.output


def test_rename_rejects_empty_name() -> None:
    """Empty new_name must be rejected before any bridge contact."""
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "rename", "5", ""])
    assert result.exit_code != 0
    assert "must not be empty" in result.output


def test_rename_rejects_whitespace_only_name() -> None:
    """Whitespace-only new_name must also be rejected."""
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "rename", "5", "   "])
    assert result.exit_code != 0
    assert "must not be empty" in result.output


# ---------------------------------------------------------------------------
# area subcommand + move tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "argv",
    [
        ["area", "--help"],
        ["area", "list", "--help"],
        ["area", "rename", "--help"],
        ["area", "delete", "--help"],
        ["area", "create", "--help"],
        ["move", "--help"],
    ],
)
def test_area_and_move_help(argv: list[str]) -> None:
    """Every area subcommand + the move command renders its --help cleanly."""
    result = CliRunner().invoke(cli, argv)
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output


def test_area_rename_rejects_empty_name() -> None:
    """Empty area name must be rejected before any bridge contact."""
    result = CliRunner().invoke(
        cli, ["--host", "1.2.3.4", "area", "rename", "5", ""]
    )
    assert result.exit_code != 0
    assert "must not be empty" in result.output


def test_area_rename_rejects_whitespace_only_name() -> None:
    """Whitespace-only area name must also be rejected."""
    result = CliRunner().invoke(
        cli, ["--host", "1.2.3.4", "area", "rename", "5", "   "]
    )
    assert result.exit_code != 0
    assert "must not be empty" in result.output


def test_area_create_rejects_empty_name() -> None:
    """Empty area name on create must be rejected before any bridge contact."""
    result = CliRunner().invoke(cli, ["--host", "1.2.3.4", "area", "create", ""])
    assert result.exit_code != 0
    assert "must not be empty" in result.output
