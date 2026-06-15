"""
gemeo.py — O gémeo conselheiro. Ponto de entrada da aplicação.

Como usar:
    python gemeo.py            corre o conselheiro
    python gemeo.py --teste    verifica se está tudo pronto (sem falar)

Fluxo de cada volta:
    1. Esperas no terminal; manténs a tecla ESPAÇO pressionada e falas.
    2. Ao largar a tecla, o áudio é transcrito localmente (Whisper).
    3. O texto vai ao modelo com o carácter definido em caracter.txt.
    4. A resposta aparece no terminal e é lida em voz alta.
    5. Volta ao passo 1. ESC para sair.
"""

import json
import os
import sys
from pathlib import Path

import anthropic

# No Windows, a consola usa por vezes uma codificação antiga (cp1252) que
# rebenta com acentos e emojis. Forçamos UTF-8 para nunca falhar por isso.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Pasta onde este ficheiro vive — config e carácter ficam ao lado.
PASTA = Path(__file__).parent
FICHEIRO_CONFIG = PASTA / "config.json"
FICHEIRO_CARACTER = PASTA / "caracter.txt"


# ---------------------------------------------------------------- configuração


def carregar_config() -> dict:
    if not FICHEIRO_CONFIG.exists():
        sair_com_erro(
            f"Não encontrei o ficheiro de configuração em {FICHEIRO_CONFIG}.\n"
            "Cria um config.json (vê o README.md) e tenta outra vez."
        )
    try:
        return json.loads(FICHEIRO_CONFIG.read_text(encoding="utf-8"))
    except json.JSONDecodeError as erro:
        sair_com_erro(
            f"O config.json tem um erro de formato (linha {erro.lineno}).\n"
            "Confirma que não falta nenhuma vírgula ou aspas."
        )


def carregar_caracter() -> str:
    if not FICHEIRO_CARACTER.exists():
        sair_com_erro(
            f"Não encontrei o ficheiro do carácter em {FICHEIRO_CARACTER}.\n"
            "É esse ficheiro que define quem o conselheiro é — sem ele não avanço."
        )
    return FICHEIRO_CARACTER.read_text(encoding="utf-8").strip()


def obter_api_key(config: dict) -> str:
    """A chave pode vir do config.json ou da variável de ambiente."""
    return config.get("api_key", "") or os.environ.get("ANTHROPIC_API_KEY", "")


def sair_com_erro(mensagem: str) -> None:
    print(f"\n⚠  {mensagem}\n")
    sys.exit(1)


# -------------------------------------------------------------------- arranque


def main() -> None:
    config = carregar_config()
    caracter = carregar_caracter()

    if "--teste" in sys.argv:
        modo_teste(config)
        return

    if not obter_api_key(config):
        sair_com_erro(
            "Falta a chave da API.\n"
            "Abre o config.json e preenche o campo \"api_key\" com a tua chave\n"
            "da Anthropic (começa por sk-ant-...). Vê o README.md para mais detalhes."
        )

    # Importados aqui para que um problema de instalação dê uma mensagem clara.
    try:
        import audio
        import transcricao
        import voz
        from conselheiro import Conselheiro
    except ImportError as erro:
        sair_com_erro(
            f"Falta uma biblioteca: {erro.name}.\n"
            "Corre primeiro:  pip install -r requirements.txt"
        )

    print("\n🧠  Gémeo Conselheiro")
    print("─" * 50)
    print(f"A carregar o ouvido (Whisper '{config['whisper_modelo']}', local)...")
    print("Na primeira vez isto descarrega o modelo — pode demorar uns minutos.\n")

    transcritor = transcricao.Transcritor(
        nome_modelo=config["whisper_modelo"],
        idioma=config["idioma"],
    )

    conselheiro = Conselheiro(
        api_key=obter_api_key(config),
        modelo=config["modelo"],
        caracter=caracter,
        max_tokens=config.get("max_tokens", 1024),
    )

    tecla_falar = config["tecla_falar"]
    tecla_sair = config["tecla_sair"]

    print("Pronto. Mantém ESPAÇO pressionado para falar; larga quando acabares.")
    print("ESC para sair.\n")

    # ------------------------------------------------------------ loop principal
    while True:
        comando = audio.esperar_comando(tecla_falar, tecla_sair)
        if comando == "sair":
            print("\nAté já. 👋\n")
            break

        print("🎙  A ouvir... (larga a tecla quando acabares)")
        gravacao = audio.gravar_enquanto_pressionado(tecla_falar)

        if gravacao is None:
            print("   Foi rápido demais — mantém a tecla enquanto falas.\n")
            continue

        print("✍  A transcrever...")
        texto = transcritor.transcrever(gravacao)

        if not texto:
            print("   Não percebi nada — tenta falar um pouco mais perto do micro.\n")
            continue

        print(f'\n   Tu: "{texto}"\n')
        print("💭  ", end="", flush=True)

        try:
            resposta = conselheiro.aconselhar(
                texto,
                ao_receber_texto=lambda pedaco: print(pedaco, end="", flush=True),
            )
        except anthropic.AuthenticationError:
            sair_com_erro(
                "A chave da API foi recusada. Confirma o campo \"api_key\" no config.json."
            )
        except anthropic.RateLimitError:
            print("\n   O modelo está sobrecarregado — espera um minuto e repete.\n")
            continue
        except anthropic.APIConnectionError:
            print("\n   Sem ligação à internet (a transcrição é local, mas o conselho precisa de rede).\n")
            continue
        except anthropic.APIStatusError as erro:
            print(f"\n   A API devolveu um erro ({erro.status_code}). Tenta outra vez.\n")
            continue

        print("\n")
        print("🔊  A ler em voz alta...\n")
        voz.falar(resposta, ritmo=config.get("voz_ritmo", 1.0))

        print("Mantém ESPAÇO para falar outra vez, ou ESC para sair.\n")


# ------------------------------------------------------------------ modo teste


def modo_teste(config: dict) -> None:
    """Verifica cada componente e diz o que falta, sem reproduzir som."""
    print("\n🔍  Teste do Gémeo Conselheiro")
    print("─" * 50)

    # 1. Bibliotecas instaladas
    try:
        import audio
        import voz
        from faster_whisper import WhisperModel  # noqa: F401
        print("✓  Bibliotecas instaladas")
    except ImportError as erro:
        print(f"✗  Falta a biblioteca: {erro.name}")
        print("   Corre:  pip install -r requirements.txt")
        return

    # 2. Microfone
    micros = audio.listar_microfones()
    if micros:
        print(f"✓  Microfone encontrado: {micros[0]}")
    else:
        print("✗  Nenhum microfone encontrado — liga um e tenta de novo.")

    # 3. Vozes do sistema
    vozes = voz.listar_vozes()
    portuguesas = [
        v for v in vozes
        if "pt-pt" in v.lower() or "portug" in v.lower() or "helia" in v.lower()
    ]
    if portuguesas:
        print(f"✓  Voz portuguesa instalada: {portuguesas[0]}")
    elif vozes:
        print(f"⚠  Sem voz portuguesa — vai usar: {vozes[0]}")
        print("   (vê no README.md como instalar a voz pt-PT do Windows)")
    else:
        print("✗  Nenhuma voz de sistema encontrada.")

    # 4. Chave da API
    if obter_api_key(config):
        print("✓  Chave da API configurada")
    else:
        print("✗  Falta a chave da API — preenche \"api_key\" no config.json")

    # 5. Modelo Whisper (descarrega na primeira vez)
    print(f"⏳ A carregar o Whisper '{config['whisper_modelo']}' (na 1.ª vez descarrega)...")
    try:
        import transcricao
        transcricao.Transcritor(config["whisper_modelo"], config["idioma"])
        print("✓  Whisper pronto (transcrição local a funcionar)")
    except Exception as erro:
        print(f"✗  O Whisper não carregou: {erro}")

    print("─" * 50)
    print("Se está tudo ✓, corre:  python gemeo.py\n")


if __name__ == "__main__":
    main()
