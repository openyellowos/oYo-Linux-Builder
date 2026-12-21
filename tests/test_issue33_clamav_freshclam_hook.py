"""Behavior tests for the Issue #33 ClamAV freshclam hook.

Run: python3 -m pytest tests/test_issue33_clamav_freshclam_hook.py

These tests use a temporary systemd root and the real offline ``systemctl``
support. They need no root privileges, network access, or running systemd.
"""
from pathlib import Path
import os
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "config/40_brand/oYo/hooks/post-install.d/10-clamav-freshclam-enable.sh"
PRESET = (
    ROOT
    / "config/40_brand/oYo/overlay/etc/systemd/system-preset/90-openyellow-clamav-freshclam.preset"
)
UNITS = {
    "clamav-freshclam.service": "multi-user.target",
    "clamav-freshclam-once.service": "multi-user.target",
    "clamav-freshclam-once.timer": "timers.target",
}


def install_unit(root, unit, wanted_by):
    directory = root / "usr/lib/systemd/system"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / unit).write_text(
        "[Service]\nExecStart=/bin/true\n[Install]\n"
        f"WantedBy={wanted_by}\n",
        encoding="utf-8",
    )


def make_root(tmp_path, units=UNITS, enabled=("clamav-freshclam.service", "clamav-freshclam-once.service", "clamav-freshclam-once.timer")):
    root = tmp_path / "root"
    for unit, wanted_by in units.items():
        install_unit(root, unit, wanted_by)
    for unit in enabled:
        if unit not in units:
            continue
        target = root / "etc/systemd/system/multi-user.target.wants"
        if unit.endswith(".timer"):
            target = root / "etc/systemd/system/timers.target.wants"
        target.mkdir(parents=True, exist_ok=True)
        (target / unit).symlink_to(f"/usr/lib/systemd/system/{unit}")
        state_dir = root / "var/lib/systemd/deb-systemd-helper-enabled"
        state_dir.mkdir(parents=True, exist_ok=True)
        link = f"/etc/systemd/system/{target.name}/{unit}"
        (state_dir / f"{unit}.dsh-also").write_text(link + "\n", encoding="utf-8")
    return root


def run_hook(root, env=None, path=None):
    full_env = dict(os.environ)
    full_env["OYO_SYSTEMD_ROOT"] = str(root)
    if env:
        full_env.update(env)
    if path:
        full_env["PATH"] = f"{path}:{full_env['PATH']}"
    return subprocess.run(
        ["/bin/sh", str(HOOK)],
        env=full_env,
        text=True,
        capture_output=True,
    )


def test_preset_file_prevents_redundant_units_from_being_enabled(tmp_path):
    text = PRESET.read_text(encoding="utf-8")
    assert "disable clamav-freshclam-once.service" in text
    assert "disable clamav-freshclam-once.timer" in text
    root = make_root(tmp_path, enabled=())
    preset_dir = root / "etc/systemd/system-preset"
    preset_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PRESET, preset_dir / PRESET.name)
    result = subprocess.run(
        [
            "systemctl",
            f"--root={root}",
            "--system",
            "--preset-mode=enable-only",
            "preset",
            "clamav-freshclam.service",
            "clamav-freshclam-once.service",
            "clamav-freshclam-once.timer",
        ],
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    etc = root / "etc/systemd/system"
    assert (etc / "multi-user.target.wants/clamav-freshclam.service").is_symlink()
    assert not (etc / "multi-user.target.wants/clamav-freshclam-once.service").exists()
    assert not (etc / "timers.target.wants/clamav-freshclam-once.timer").exists()


def test_hook_keeps_daemon_and_disables_redundant_units(tmp_path):
    root = make_root(tmp_path)
    result = run_hook(root)
    assert result.returncode == 0, result.stderr
    etc = root / "etc/systemd/system"
    assert (etc / "multi-user.target.wants/clamav-freshclam.service").is_symlink()
    assert not (etc / "multi-user.target.wants/clamav-freshclam-once.service").exists()
    assert not (etc / "timers.target.wants/clamav-freshclam-once.timer").exists()


def test_hook_allows_missing_units_from_a_future_fixed_package(tmp_path):
    root = make_root(
        tmp_path,
        units={"clamav-freshclam.service": "multi-user.target"},
        enabled=("clamav-freshclam.service",),
    )
    result = run_hook(root)
    assert result.returncode == 0, result.stderr
    assert "not installed; skipping" in result.stdout
    assert (root / "etc/systemd/system/multi-user.target.wants/clamav-freshclam.service").is_symlink()


def test_hook_preserves_helper_state_so_upgrades_do_not_reenable(tmp_path):
    root = make_root(tmp_path)
    result = run_hook(root)
    assert result.returncode == 0, result.stderr
    helper = shutil.which("deb-systemd-helper")
    if not helper:
        pytest.skip("deb-systemd-helper is not installed in the test environment")
    env = dict(
        os.environ,
        DPKG_ROOT=str(root),
        DPKG_MAINTSCRIPT_PACKAGE="clamav-freshclam",
    )
    for unit, expected in (
        ("clamav-freshclam.service", 0),
        ("clamav-freshclam-once.service", 1),
        ("clamav-freshclam-once.timer", 1),
    ):
        check = subprocess.run(
            [helper, "--quiet", "was-enabled", unit],
            env=env,
            text=True,
            capture_output=True,
        )
        assert check.returncode == expected, (unit, check.stderr)


def test_hook_fails_if_an_installed_redundant_unit_cannot_be_disabled(tmp_path):
    root = make_root(tmp_path)
    mock_bin = tmp_path / "bin"
    mock_bin.mkdir()
    fake = mock_bin / "systemctl"
    fake.write_text(
        "#!/bin/sh\n"
        "case \" $* \" in\n"
        "  *' disable '*) echo 'simulated disable failure' >&2; exit 1 ;;\n"
        "esac\n"
        "exec /usr/bin/systemctl \"$@\"\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    result = run_hook(root, path=mock_bin)
    assert result.returncode == 1
    assert "simulated disable failure" in result.stderr


def test_hook_fails_if_redundant_unit_remains_enabled(tmp_path):
    root = make_root(tmp_path)
    mock_bin = tmp_path / "bin"
    mock_bin.mkdir()
    fake = mock_bin / "systemctl"
    fake.write_text(
        "#!/bin/sh\n"
        "case \" $* \" in\n"
        "  *' disable '*) exit 0 ;;\n"
        "esac\n"
        "exec /usr/bin/systemctl \"$@\"\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    result = run_hook(root, path=mock_bin)
    assert result.returncode == 1
    assert "redundant ClamAV unit is still enabled" in result.stderr
