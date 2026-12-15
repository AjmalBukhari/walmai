import pytest

from walmai import branding, config


def test_default_name_before_setup():
    assert branding.get_name() == config.DEFAULT_AI_NAME
    assert branding.is_setup() is False


def test_set_name_applies_everywhere():
    branding.set_name("Jarivs")
    assert branding.is_setup() is True
    assert branding.get_name() == "Jarivs"
    # templates
    assert branding.apply("Hello {name}!") == "Hello Jarivs!"
    assert branding.apply("{Name} online") == "Jarivs online"
    assert branding.apply("{NAME} is here") == "JARIVS is here"
    # catalogue
    strings = branding.ui_strings()
    assert strings["name"] == "Jarivs"
    assert "Jarivs" in strings["greeting"]
    assert "Jarivs" in strings["tts_intro"]
    assert "Jarivs" in strings["persona_system_prompt"] if "persona_system_prompt" in strings else True


def test_persona_prompt_uses_name():
    branding.set_name("Friday")
    prompt = branding.persona_system_prompt()
    assert "Friday" in prompt


def test_context_prompt_tracks_master_switch():
    """The chat persona must know the LIVE system-access state + real specs."""
    from walmai import system_access

    cfg = config.load_config()
    cfg.system.access_enabled = False
    config.save_config(cfg)
    p = system_access.context_prompt()
    assert "DISABLED" in p

    cfg.system.access_enabled = True
    config.save_config(cfg)
    p = system_access.context_prompt()
    assert "ENABLED" in p
    assert "screenshot" in p.lower()
    # live readings are part of the prompt (real values or honest 'unavailable')
    assert "master volume" in p.lower()

    # the persona wires it in — every chat request sees the live state
    persona = branding.persona_system_prompt()
    assert "SYSTEM ACCESS is ENABLED" in persona
    # and the answer guide keeps identity answers short
    assert "Answer guide" in persona


def test_tts_line_prefix():
    branding.set_name("Jarivs")
    assert branding.tts_line("hello", name_it=True).startswith("Jarivs")
    assert branding.tts_line("hello") == "hello"


def test_validate_name_rules():
    assert branding.validate_name("  jarivs  ") == "jarivs"
    assert branding.validate_name("") == config.DEFAULT_AI_NAME
    with pytest.raises(ValueError):
        branding.validate_name("x" * 30)
    with pytest.raises(ValueError):
        branding.validate_name("12345")  # no letters
    with pytest.raises(ValueError):
        branding.validate_name("bad!name@")


def test_branding_payload():
    branding.set_name("Ultron")
    payload = branding.branding_payload()
    assert payload["name"] == "Ultron"
    assert "version" in payload
    assert payload["app_title"].startswith("WalmAI") or "Ultron" in payload["app_title"]
