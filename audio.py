"""
audio.py — Gravação do microfone em modo push-to-talk.

Mantém a tecla pressionada para falar; ao largar, a gravação pára.
O áudio é gravado a 16 kHz mono (o formato que o Whisper espera),
por isso não é preciso converter nada antes de transcrever.
"""

import time

import keyboard
import numpy as np
import sounddevice as sd

# O Whisper trabalha internamente a 16 kHz — gravamos já nesse formato.
TAXA_AMOSTRAGEM = 16000

# Gravações mais curtas do que isto são quase de certeza um toque acidental.
DURACAO_MINIMA_SEGUNDOS = 0.4


def esperar_comando(tecla_falar: str, tecla_sair: str) -> str:
    """
    Espera até o utilizador pressionar a tecla de falar ou a de sair.
    Devolve "falar" ou "sair".
    """
    while True:
        if keyboard.is_pressed(tecla_sair):
            return "sair"
        if keyboard.is_pressed(tecla_falar):
            return "falar"
        time.sleep(0.05)  # poll leve, sem ocupar o CPU


def gravar_enquanto_pressionado(tecla: str) -> np.ndarray | None:
    """
    Grava o microfone enquanto a tecla estiver pressionada.

    Devolve o áudio como array numpy float32 (mono, 16 kHz),
    ou None se a gravação for demasiado curta para valer a pena transcrever.
    """
    blocos: list[np.ndarray] = []

    def callback(indata, frames, time_info, status):
        # Cada bloco de áudio capturado é copiado para a lista.
        blocos.append(indata.copy())

    with sd.InputStream(
        samplerate=TAXA_AMOSTRAGEM,
        channels=1,
        dtype="float32",
        callback=callback,
    ):
        # Continua a gravar enquanto a tecla estiver em baixo.
        while keyboard.is_pressed(tecla):
            time.sleep(0.05)

    if not blocos:
        return None

    audio = np.concatenate(blocos)[:, 0]  # de (n, 1) para (n,)

    duracao = len(audio) / TAXA_AMOSTRAGEM
    if duracao < DURACAO_MINIMA_SEGUNDOS:
        return None

    return audio


def listar_microfones() -> list[str]:
    """Lista os dispositivos de entrada disponíveis (útil para diagnóstico)."""
    dispositivos = []
    for d in sd.query_devices():
        if d["max_input_channels"] > 0:
            dispositivos.append(d["name"])
    return dispositivos
