"""Fixtures shared by the unit tests."""

import pytest

from fiveclis.context import AppContext, override_app

TEST_VERSION = "1.0.0"


@pytest.fixture
def app() -> AppContext:
    """The identity the unit tests run as: the five-clis app."""
    return AppContext(
        app_name="fiveclis",
        binary_name="five-clis",
        envvar_prefix="FIVE_CLIS",
        version=TEST_VERSION,
        update_repo="mrsixw/five-clis",
    )


@pytest.fixture(autouse=True)
def _five_clis_identity(app):
    """Run every test as the five-clis app, and restore afterwards."""
    with override_app(app):
        yield
