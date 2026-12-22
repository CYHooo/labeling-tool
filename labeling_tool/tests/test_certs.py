"""The packaged Mac app must find CA certificates: Python looks only at the
path OpenSSL was built with, which no user's Mac has, and every urllib
download (update check, dmg, few-shot weights) would fail."""
import os
import ssl
import sys

import certifi
import pytest

from labeling_tool import selftest
from labeling_tool.core import certs


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "x")        # registers the restore
    monkeypatch.delenv("SSL_CERT_FILE")


def _run_as(monkeypatch, platform, frozen):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)


def test_the_mac_app_uses_the_bundled_certificates(monkeypatch):
    _run_as(monkeypatch, "darwin", True)
    certs.use_bundled_certificates()
    assert os.environ["SSL_CERT_FILE"] == certifi.where()
    assert ssl.create_default_context().cert_store_stats()["x509_ca"] > 50
    selftest._check_certificates()


def test_a_certificate_file_the_user_set_wins(monkeypatch):
    _run_as(monkeypatch, "darwin", True)
    monkeypatch.setenv("SSL_CERT_FILE", "/company/ca.pem")
    certs.use_bundled_certificates()
    assert os.environ["SSL_CERT_FILE"] == "/company/ca.pem"


@pytest.mark.parametrize("platform, frozen", [
    ("darwin", False), ("linux", True), ("win32", True)])
def test_nothing_changes_elsewhere(monkeypatch, platform, frozen):
    _run_as(monkeypatch, platform, frozen)
    certs.use_bundled_certificates()
    assert "SSL_CERT_FILE" not in os.environ


def test_the_selftest_notices_missing_certificates(monkeypatch):
    _run_as(monkeypatch, "darwin", True)
    with pytest.raises(RuntimeError):
        selftest._check_certificates()
