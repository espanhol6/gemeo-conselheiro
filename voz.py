"""
voz.py — Leitura da resposta em voz alta, 100% local.

Usa a API moderna de síntese de voz do Windows (WinRT), que tem acesso às
vozes "OneCore" — incluindo a Microsoft Hélia (português de Portugal), que
já vem com o pacote de idioma Português (Portugal) do Windows.
Nada sai do computador.

Se a API moderna não estiver disponível, recorre ao pyttsx3
(vozes SAPI clássicas) como plano B.
"""

import asyncio
import io
import wave

import numpy as np
import sounddevice as sd

# Nota técnica importante: o motor do Whisper (ctranslate2) e o WinRT não se
# dão bem se o WinRT for carregado primeiro — o programa morre com um crash
# nativo, sem mensagem de erro. Importar o ctranslate2 AQUI, antes do winrt,
# garante a ordem certa de carregamento, faça o resto do programa o que fizer.
try:
    import ctranslate2  # noqa: F401
except ImportError:
    pass

try:
    from winrt.windows.media.speechsynthesis import SpeechSynthesizer
    from winrt.windows.storage.streams import DataReader
    _WINRT_DISPONIVEL = True
except ImportError:
    _WINRT_DISPONIVEL = False


def falar(texto: str, ritmo: float = 1.0) -> None:
    """
    Lê o texto em voz alta nas colunas do PC e só devolve quando terminar.
    ritmo: 1.0 é a velocidade normal; 1.2 é ~20% mais rápido, 0.8 mais lento.
    """
    if not texto:
        return

    if _WINRT_DISPONIVEL:
        wav = asyncio.run(sintetizar(texto, ritmo))
        _tocar_wav(wav)
    else:
        _falar_pyttsx3(texto)


def listar_vozes() -> list[str]:
    """Lista as vozes instaladas no sistema (útil para diagnóstico)."""
    if _WINRT_DISPONIVEL:
        return [f"{v.display_name} ({v.language})" for v in SpeechSynthesizer.all_voices]
    return _listar_vozes_pyttsx3()


# ------------------------------------------------------- caminho principal (WinRT)


def _escolher_voz_portuguesa():
    """Devolve a melhor voz portuguesa instalada, ou None se não houver."""
    vozes = SpeechSynthesizer.all_voices

    # 1.ª preferência: português de Portugal (ex.: Microsoft Hélia)
    for v in vozes:
        if v.language.lower().startswith("pt-pt"):
            return v

    # 2.ª preferência: qualquer voz portuguesa (ex.: pt-BR)
    for v in vozes:
        if v.language.lower().startswith("pt"):
            return v

    return None


async def sintetizar(texto: str, ritmo: float = 1.0) -> bytes:
    """
    Sintetiza o texto e devolve os bytes de um ficheiro WAV completo.
    Usado pelo modo terminal (falar) e pelo modo chamada (servidor.py),
    que envia o WAV ao telemóvel para ser tocado lá.
    """
    if not _WINRT_DISPONIVEL:
        raise RuntimeError(
            "A síntese de voz moderna (WinRT) não está disponível — "
            "corre: pip install -r requirements.txt"
        )
    sintetizador = SpeechSynthesizer()

    voz = _escolher_voz_portuguesa()
    if voz is not None:
        sintetizador.voice = voz
    sintetizador.options.speaking_rate = ritmo

    stream = await sintetizador.synthesize_text_to_stream_async(texto)
    tamanho = stream.size
    leitor = DataReader(stream.get_input_stream_at(0))
    await leitor.load_async(tamanho)
    dados = bytearray(tamanho)
    leitor.read_bytes(dados)
    return bytes(dados)


def _tocar_wav(wav_bytes: bytes) -> None:
    """Reproduz um WAV em memória nas colunas e espera até acabar."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        taxa = w.getframerate()
        canais = w.getnchannels()
        largura = w.getsampwidth()
        frames = w.readframes(w.getnframes())

    if largura != 2:
        raise RuntimeError(f"Formato de áudio inesperado ({largura * 8} bits).")

    audio = np.frombuffer(frames, dtype=np.int16)
    if canais > 1:
        audio = audio.reshape(-1, canais)

    sd.play(audio, samplerate=taxa)
    sd.wait()


# ------------------------------------------------------------ plano B (pyttsx3)


def _falar_pyttsx3(texto: str) -> None:
    import pyttsx3

    motor = pyttsx3.init()
    try:
        for voz in motor.getProperty("voices"):
            nome = (voz.name or "").lower()
            if "portug" in nome or "helia" in nome or "maria" in nome:
                motor.setProperty("voice", voz.id)
                break
        motor.say(texto)
        motor.runAndWait()
    finally:
        motor.stop()


def _listar_vozes_pyttsx3() -> list[str]:
    import pyttsx3

    motor = pyttsx3.init()
    try:
        return [voz.name for voz in motor.getProperty("voices")]
    finally:
        motor.stop()
