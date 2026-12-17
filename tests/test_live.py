import pytest

from tests.conftest import EA_PGM


@pytest.mark.cmore
def test_cmore_is_installed() -> None:
    assert EA_PGM.is_file()
