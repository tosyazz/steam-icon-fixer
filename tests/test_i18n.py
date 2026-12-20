"""Tests ensuring English and Chinese translation dictionaries stay in sync."""

from steam_icon_fixer.i18n import TRANSLATIONS, Translator


def test_translation_keys_match_exactly() -> None:
    en_keys = set(TRANSLATIONS["en"].keys())
    zh_keys = set(TRANSLATIONS["zh"].keys())
    assert en_keys == zh_keys


def test_translator_switching() -> None:
    tr = Translator("en")
    assert tr.lang == "en"
    assert "SteamIconFixer" in tr.t("app_title")

    tr.set_lang("zh")
    assert tr.lang == "zh"
    assert "Steam" in tr.t("app_title")
    assert "异常" in tr.t("scan_summary", total=3, broken=2, ok=1)
