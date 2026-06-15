"""
transcricao.py — Transcrição de voz para texto, 100% local e offline.

Usa o faster-whisper (implementação eficiente do Whisper da OpenAI).
O modelo é descarregado uma única vez na primeira utilização e fica
guardado em cache local. Depois disso, nada sai do computador.
"""

import os

# Silencia avisos inofensivos do descarregador de modelos (símlinks no Windows).
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import numpy as np
from faster_whisper import WhisperModel


class Transcritor:
    def __init__(self, nome_modelo: str = "small", idioma: str = "pt"):
        """
        nome_modelo: "tiny", "base", "small", "medium" ou "large-v3".
          - "small" é um bom equilíbrio entre qualidade e velocidade em CPU.
          - Se as transcrições saírem fracas, experimenta "medium" no config.json.
        idioma: código do idioma falado ("pt" para português).
        """
        self.idioma = idioma
        # int8 em CPU: mais rápido e leve, com perda de qualidade negligenciável.
        self.modelo = WhisperModel(nome_modelo, device="cpu", compute_type="int8")

    def transcrever(self, audio: np.ndarray) -> str:
        """
        Recebe áudio (numpy float32, 16 kHz mono) e devolve o texto transcrito.
        Devolve string vazia se não tiver percebido nada.
        """
        segmentos, _info = self.modelo.transcribe(
            audio,
            language=self.idioma,
            vad_filter=True,  # ignora silêncio e ruído de fundo
        )
        texto = " ".join(seg.text.strip() for seg in segmentos)
        return texto.strip()
