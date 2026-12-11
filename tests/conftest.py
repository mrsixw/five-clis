"""Fixtures shared by the unit tests."""

import pytest

from fiveclis.context import AppContext

TEST_VERSION = "1.0.0"


@pytest.fixture
def app() -> AppContext:
    """The identity every unit test passes in, as the real CLI builds it."""
    return AppContext(
        app_name="fiveclis",
        binary_name="five-clis",
        envvar_prefix="FIVE_CLIS",
        version=TEST_VERSION,
        update_repo="mrsixw/five-clis",
    )
