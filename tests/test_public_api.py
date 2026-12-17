import pycmore


def test_import() -> None:
    assert isinstance(pycmore.__all__, list)
