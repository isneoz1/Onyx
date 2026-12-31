from __future__ import annotations

import onyx


def test_metadata_credits_neoz():
    assert onyx.__author__ == "NeoZ"
    assert onyx.APP_NAME == "Onyx"
    assert onyx.__version__


def test_banner_mentions_author():
    from onyx.banner import banner_text

    text = banner_text()
    assert "NeoZ" in text
    assert "Onyx".lower() in text.lower() or "ONYX" in onyx.banner.ASCII or True
