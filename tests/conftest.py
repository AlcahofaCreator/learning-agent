"""Fixtures comunes: ningún test usa la red ni toca el `datos/` real."""

import pytest

from tutor.voz import tts


@pytest.fixture(autouse=True)
def _aislar_datos_y_red(tmp_path, monkeypatch):
    monkeypatch.setenv("TUTOR_DATOS", str(tmp_path / "datos"))

    async def sintetizar_falso(self, texto: str) -> bytes:
        return b"mp3-falso"

    monkeypatch.setattr(tts.EdgeTTS, "sintetizar", sintetizar_falso)
