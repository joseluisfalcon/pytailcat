"""Tests for pytailcat CLI and Python API."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import pytailcat
from pytailcat import ServerProcess, get_bin_path, run


def test_get_bin_path():
    bin_path = get_bin_path()
    assert bin_path is not None
    p = Path(bin_path)
    assert p.is_file()
    assert os.access(p, os.X_OK)


def test_run_readme():
    res = run(["--readme"], capture_output=True, text=True)
    assert res.returncode == 0
    assert "Tailcat" in res.stdout
    assert "WireGuard" in res.stdout


def test_module_execution():
    res = subprocess.run(
        [sys.executable, "-m", "pytailcat", "--readme"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert "Tailcat" in res.stdout


def test_cli_parse_token():
    # Test parse mode with a dummy or malformed token to check argument handling
    res = run(["parse", "invalid_token"], capture_output=True, text=True)
    # tailcat exits non-zero for invalid token
    assert res.returncode != 0


def test_server_process_lifecycle():
    # Test starting an ephemeral server on a random port
    # Note: On CI / test machines without internet or with firewalls,
    # it auto-probes DERP region.
    server = ServerProcess(serve="54321", key="new")
    try:
        token = server.start(timeout=15.0)
        assert token is not None
        assert token.startswith("tc")
        assert server.is_running
        assert server.token == token
    finally:
        server.stop()

    assert not server.is_running
