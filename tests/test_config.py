from walmai import config


def test_default_config_created(tmp_path):
    cfg = config.load_config()
    assert cfg.ai_name is None
    assert config.config_path().exists()
    # second load reads the same file
    cfg2 = config.load_config()
    assert cfg2.ai_name is None


def test_set_ai_name_roundtrip():
    config.set_ai_name("Jarivs")
    cfg = config.load_config()
    assert cfg.ai_name == "Jarivs"
    assert cfg.name_locked is True
    assert config.get_ai_name() == "Jarivs"


def test_save_preserves_voice_settings():
    cfg = config.load_config()
    cfg.voice.tts_voice = "en-GB-RyanNeural"
    cfg.voice.fx = 2.0
    config.save_config(cfg)
    again = config.load_config()
    assert again.voice.tts_voice == "en-GB-RyanNeural"
    assert again.voice.fx == 2.0


def test_server_settings_roundtrip():
    cfg = config.load_config()
    cfg.server.port = 8123
    cfg.server.hud_port = 5199
    config.save_config(cfg)
    again = config.load_config()
    assert again.server.port == 8123
    assert again.server.hud_port == 5199


def test_identity_fields_roundtrip():
    cfg = config.load_config()
    cfg.theme = "light"
    cfg.voice.language = "hi-IN"
    config.save_config(cfg)
    again = config.load_config()
    assert again.theme == "light"
    assert again.voice.language == "hi-IN"


def test_invalid_theme_falls_back_to_dark():
    # Hand-corrupt the config with a bogus theme; load must not crash.
    config.load_config()  # create defaults
    p = config.config_path()
    text = p.read_text(encoding="utf-8").replace('theme = "dark"', 'theme = "neon"')
    p.write_text(text, encoding="utf-8")
    cfg = config.load_config()
    assert cfg.theme == "dark"
