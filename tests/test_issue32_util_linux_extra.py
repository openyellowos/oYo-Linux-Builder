"""Regression checks for Issue #32: provide Debian trixie's hwclock binary.

Debian 12+ moved hwclock out of util-linux into util-linux-extra
(Priority: standard). The ISO builder uses mmdebstrap --variant=important,
so util-linux-extra must be listed explicitly in the common package set.
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMMON_PACKAGES = ROOT / "config/10_common/packages.txt"


def package_lines(path):
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def test_common_packages_include_util_linux_extra_once():
    packages = package_lines(COMMON_PACKAGES)
    assert packages.count("util-linux-extra") == 1


@pytest.mark.parametrize(
    "relative_path",
    [
        "config/20_flavor/gnome/packages.txt",
        "config/40_brand/oYo/packages.txt",
    ],
)
def test_util_linux_extra_is_not_duplicated_in_layers(relative_path):
    assert "util-linux-extra" not in package_lines(ROOT / relative_path)
