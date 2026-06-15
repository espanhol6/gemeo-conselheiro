"""
servidor.py — Modo chamada: o telemóvel liga-se ao cérebro no portátil.

Como usar:
    python servidor.py

Depois, no telemóvel (mesma rede Wi-Fi), abre o endereço que aparece no
terminal, aceita o aviso do certificado (só na primeira vez) e carrega
em "Ligar". A partir daí é mãos-livres: falas, ele ouve, pensa e responde
nos teus fones.

O que viaja pela rede: o áudio vai do telemóvel para ESTE portátil (nunca
para fora), a transcrição é local (Whisper) e a voz é local (Hélia).
Só o texto da conversa sai — diretamente para o modelo da Anthropic.

Protocolo da ligação (WebSocket):
    telemóvel → portátil:  áudio PCM (int16, 16 kHz, mono) em frames binários
                           e mensagens JSON ({"tipo": "fim_reproducao"})
    portátil → telemóvel:  mensagens JSON (estado, transcrições, erros)
                           e a resposta falada como um ficheiro WAV binário
"""

import asyncio
import io
import json
import socket
import time
import wave
from pathlib import Path

import anthropic
import numpy as np
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

# A ordem destes imports importa: transcricao/voz tratam do conflito
# nativo ctranslate2 ↔ WinRT (ver nota em voz.py).
import transcricao
import voz
from conselheiro import Conselheiro
from certificado import garantir_certificado
from deteccao import DetectorDeFala
from gemeo import carregar_caracter, carregar_config, obter_api_key, sair_com_erro

PASTA = Path(__file__).parent

config = carregar_config()
caracter = carregar_caracter()

print("\n📞  Gémeo Conselheiro — modo chamada")
print("─" * 50)
print(f"A carregar o ouvido (Whisper '{config['whisper_modelo']}', local)...")
transcritor = transcricao.Transcritor(
    nome_modelo=config["whisper_modelo"],
    idioma=config["idioma"],
)
print("Ouvido pronto.\n")

app = FastAPI()


# ------------------------------------------------------------------- a chamada


@app.websocket("/ws")
async def chamada(ws: WebSocket):
    await ws.accept()

    # Código de acesso opcional (config.json) — para ninguém na tua rede
    # poder falar com o teu gémeo sem saber o código.
    codigo_esperado = config.get("codigo_acesso", "")
    if codigo_esperado and ws.query_params.get("codigo") != codigo_esperado:
        await ws.close(code=4401)
        return

    # Cada chamada é uma conversa nova, com o seu próprio histórico.
    conselheiro = Conselheiro(
        api_key=obter_api_key(config),
        modelo=config["modelo"],
        caracter=caracter,
        max_tokens=config.get("max_tokens", 1024),
    )
    detector = DetectorDeFala()

    estado = "a_ouvir"
    fim_previsto = 0.0  # plano B caso o telemóvel nunca avise que acabou de tocar

    async def mudar_estado(novo: str):
        nonlocal estado
        estado = novo
        await ws.send_text(json.dumps({"tipo": "estado", "valor": novo}))

    await mudar_estado("a_ouvir")
    print("📲  Chamada iniciada.")

    try:
        while True:
            mensagem = await ws.receive()
            if mensagem["type"] == "websocket.disconnect":
                break

            # ---- áudio do microfone do telemóvel -------------------------
            if mensagem.get("bytes"):
                if estado == "a_falar" and time.monotonic() > fim_previsto:
                    # O telemóvel não avisou que acabou de tocar — recupera.
                    detector.reiniciar()
                    await mudar_estado("a_ouvir")

                if estado != "a_ouvir":
                    continue  # enquanto pensa ou fala, ignora o microfone

                pcm = np.frombuffer(mensagem["bytes"], dtype=np.int16)
                frase_audio = detector.processar(pcm.astype(np.float32) / 32768.0)
                if frase_audio is None:
                    continue

                # Acabaste de falar: transcreve, aconselha, responde.
                await mudar_estado("a_pensar")

                texto = await asyncio.to_thread(transcritor.transcrever, frase_audio)
                if not texto:
                    await mudar_estado("a_ouvir")
                    continue

                await ws.send_text(json.dumps({"tipo": "tu", "texto": texto}))
                print(f'   Tu: "{texto}"')

                try:
                    resposta = await asyncio.to_thread(conselheiro.aconselhar, texto)
                except anthropic.AuthenticationError:
                    await enviar_erro(ws, "A chave da API foi recusada — confirma o config.json.")
                    await mudar_estado("a_ouvir")
                    continue
                except anthropic.APIConnectionError:
                    await enviar_erro(ws, "O portátil ficou sem internet — o conselho precisa de rede.")
                    await mudar_estado("a_ouvir")
                    continue
                except anthropic.APIStatusError as erro:
                    await enviar_erro(ws, f"O modelo devolveu um erro ({erro.status_code}) — tenta repetir.")
                    await mudar_estado("a_ouvir")
                    continue

                await ws.send_text(json.dumps({"tipo": "gemeo", "texto": resposta}))
                print(f'   Gémeo: "{resposta[:80]}{"..." if len(resposta) > 80 else ""}"')

                wav = await voz.sintetizar(resposta, config.get("voz_ritmo", 1.0))
                fim_previsto = time.monotonic() + _duracao_wav(wav) + 8.0
                await mudar_estado("a_falar")
                await ws.send_bytes(wav)

            # ---- mensagens de controlo do telemóvel ----------------------
            elif mensagem.get("text"):
                dados = json.loads(mensagem["text"])
                if dados.get("tipo") == "fim_reproducao" and estado == "a_falar":
                    detector.reiniciar()
                    await mudar_estado("a_ouvir")

    except WebSocketDisconnect:
        pass
    finally:
        print("📴  Chamada terminada.")


async def enviar_erro(ws: WebSocket, texto: str):
    await ws.send_text(json.dumps({"tipo": "erro", "texto": texto}))


def _duracao_wav(wav_bytes: bytes) -> float:
    """Duração (segundos) de um WAV em memória."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        return w.getnframes() / w.getframerate()


# A página do telemóvel (vai buscar tudo à pasta web/).
app.mount("/", StaticFiles(directory=PASTA / "web", html=True), name="web")


# -------------------------------------------------------------------- arranque


def ip_local() -> str:
    """Descobre o IP deste portátil na rede local."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))  # não envia nada — só escolhe a interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    if not obter_api_key(config):
        sair_com_erro(
            "Falta a chave da API.\n"
            "Abre o config.json e preenche o campo \"api_key\" com a tua chave\n"
            "da Anthropic (começa por sk-ant-...). Vê o README.md."
        )

    ip = ip_local()
    porta = config.get("porta", 8443)
    cert, chave = garantir_certificado(PASTA / "certs", ip)

    print("─" * 50)
    print(f"📱  No telemóvel (mesma rede Wi-Fi) abre:\n")
    print(f"        https://{ip}:{porta}\n")
    print("    1.ª vez: aceita o aviso de segurança (Avançadas → Continuar)")
    print("    — é o teu próprio certificado, criado agora na pasta certs/.")
    print("    Se o Windows perguntar pela firewall, permite em redes privadas.")
    print("─" * 50)
    print("Ctrl+C para desligar o servidor.\n")

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=porta,
        ssl_certfile=str(cert),
        ssl_keyfile=str(chave),
        log_level="warning",
    )


if __name__ == "__main__":
    main()
