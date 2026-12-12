import pytest

from walmai import branding, namesetup


def test_needs_setup_initially():
    assert namesetup.needs_setup() is True
    assert branding.is_setup() is False


def test_env_setup(monkeypatch):
    monkeypatch.setenv("WALMAI_AI_NAME", "Jarivs")
    stored = namesetup.setup_from_env()
    assert stored == "Jarivs"
    assert branding.get_name() == "Jarivs"
    assert branding.is_setup() is True


def test_rename_cli():
    namesetup.rename_cli("Friday")
    assert branding.get_name() == "Friday"


def test_rename_invalid_falls_back():
    # rename_cli goes through branding.set_name which validates; invalid -> raise
    with pytest.raises(ValueError):
        branding.set_name("!!!")
