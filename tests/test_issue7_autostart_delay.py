"""Regression checks for Issue #7: delayed Calamares autostart and launch guard.

The live image autostarts Calamares from /etc/xdg/autostart. A short delay
gives the user time to attach the target USB storage before Calamares scans
devices. The delayed launcher must skip the automatic launch when a manual
Calamares is already running, and it must align its session environment with
the manual pkexec launcher so KDSingleApplication uses the same lock name.
"""
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUTOSTART = (
    ROOT
    / "config/10_common/overlay/etc/xdg/autostart/calamares.desktop"
)


def exec_command():
    lines = AUTOSTART.read_text(encoding="utf-8").splitlines()
    values = [line.split("=", 1)[1] for line in lines if line.startswith("Exec=")]
    assert len(values) == 1
    parts = shlex.split(values[0])
    assert len(parts) == 3 and parts[:2] == ["sh", "-c"], parts
    return parts


def write_mock(bin_dir, name, body):
    path = bin_dir / name
    path.write_text("#!/bin/sh\nset -eu\n" + body + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def make_env(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    sleep_log = tmp_path / "sleep.log"
    pgrep_log = tmp_path / "pgrep.log"
    sudo_log = tmp_path / "sudo.log"
    calamares_env = tmp_path / "calamares.env"

    write_mock(bin_dir, "sleep", 'printf "%s\\n" "$*" >> "$MOCK_SLEEP_LOG"')
    write_mock(
        bin_dir,
        "pgrep",
        'printf "%s\\n" "$*" >> "$MOCK_PGREP_LOG"\nexit "${MOCK_PGREP_RC:-1}"',
    )
    write_mock(
        bin_dir,
        "sudo",
        'printf "%s\\n" "$*" >> "$MOCK_SUDO_LOG"\n'
        'if [ "${1:-}" = "-E" ]; then shift; fi\n'
        'exec "$@"',
    )
    write_mock(
        bin_dir,
        "calamares",
        '{\n'
        '  printf "XDG_SESSION_ID=%s\\n" "${XDG_SESSION_ID-<unset>}"\n'
        '  printf "TMPDIR=%s\\n" "${TMPDIR-<unset>}"\n'
        '  printf "QT_QPA_PLATFORM=%s\\n" "${QT_QPA_PLATFORM-<unset>}"\n'
        '  printf "QT_AUTO_SCREEN_SCALE_FACTOR=%s\\n" "${QT_AUTO_SCREEN_SCALE_FACTOR-<unset>}"\n'
        '  printf "QT_SCALE_FACTOR=%s\\n" "${QT_SCALE_FACTOR-<unset>}"\n'
        '} > "$MOCK_CALAMARES_ENV"\n',
    )

    env = dict(
        os.environ,
        PATH=f"{bin_dir}:{os.environ['PATH']}",
        MOCK_SLEEP_LOG=str(sleep_log),
        MOCK_PGREP_LOG=str(pgrep_log),
        MOCK_SUDO_LOG=str(sudo_log),
        MOCK_CALAMARES_ENV=str(calamares_env),
        XDG_SESSION_ID="test-session",
        TMPDIR=str(tmp_path),
    )
    return env, sleep_log, pgrep_log, sudo_log, calamares_env


def test_autostart_desktop_entry_is_valid_and_delays_five_seconds():
    validator = shutil.which("desktop-file-validate")
    if not validator:
        pytest.skip("desktop-file-validate not installed")
    result = subprocess.run(
        [validator, str(AUTOSTART)],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr

    command = exec_command()[2]
    assert "sleep 5;" in command
    assert "pgrep -x -u root calamares >/dev/null && exit 0;" in command
    assert "exec sudo -E env -u XDG_SESSION_ID -u TMPDIR" in command
    assert "QT_QPA_PLATFORM=xcb" in command
    assert "QT_AUTO_SCREEN_SCALE_FACTOR=0" in command
    assert "QT_SCALE_FACTOR=1" in command
    assert command.rstrip().endswith("calamares")


def test_delayed_launch_skips_when_calamares_is_already_running(tmp_path):
    env, sleep_log, pgrep_log, sudo_log, calamares_env = make_env(tmp_path)
    env["MOCK_PGREP_RC"] = "0"

    result = subprocess.run(exec_command(), env=env, text=True, capture_output=True)

    assert result.returncode == 0, result.stderr
    assert sleep_log.read_text(encoding="utf-8").splitlines() == ["5"]
    assert pgrep_log.read_text(encoding="utf-8").splitlines() == [
        "-x -u root calamares"
    ]
    assert not sudo_log.exists()
    assert not calamares_env.exists()


def test_delayed_launch_clears_session_env_and_preserves_qt_env(tmp_path):
    env, sleep_log, pgrep_log, sudo_log, calamares_env = make_env(tmp_path)
    env["MOCK_PGREP_RC"] = "1"

    result = subprocess.run(exec_command(), env=env, text=True, capture_output=True)

    assert result.returncode == 0, result.stderr
    assert sleep_log.read_text(encoding="utf-8").splitlines() == ["5"]
    assert pgrep_log.read_text(encoding="utf-8").splitlines() == [
        "-x -u root calamares"
    ]
    assert sudo_log.read_text(encoding="utf-8").splitlines() == [
        "-E env -u XDG_SESSION_ID -u TMPDIR "
        "QT_QPA_PLATFORM=xcb QT_AUTO_SCREEN_SCALE_FACTOR=0 "
        "QT_SCALE_FACTOR=1 calamares"
    ]
    assert calamares_env.read_text(encoding="utf-8").splitlines() == [
        "XDG_SESSION_ID=<unset>",
        "TMPDIR=<unset>",
        "QT_QPA_PLATFORM=xcb",
        "QT_AUTO_SCREEN_SCALE_FACTOR=0",
        "QT_SCALE_FACTOR=1",
    ]
