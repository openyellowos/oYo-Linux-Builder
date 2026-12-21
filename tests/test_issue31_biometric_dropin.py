"""Regression checks for Issue #31: biometric-authentication SIGSEGV workaround.

The temporary systemd drop-in sets the driver's default log level so the
0.9.72-1 community driver does not dereference a missing BIO_PRINT_LEVEL in
community_ops_discover(). Remove it when Debian 13 ships the NULL-check fix.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DROPIN = (
    ROOT
    / "config/10_common/overlay/etc/systemd/system/"
    "biometric-authentication.service.d/10-bio-print-level.conf"
)


def test_dropin_sets_default_non_debug_print_level():
    lines = [
        line.strip()
        for line in DROPIN.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert lines == ["[Service]", "Environment=BIO_PRINT_LEVEL=5"]
