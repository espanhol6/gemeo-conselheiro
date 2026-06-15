"""
conselheiro.py — A ligação ao modelo (Claude) com o carácter do gémeo.

A única coisa que sai do computador é o texto da tua pergunta
(e o histórico da conversa atual), enviado diretamente à API da Anthropic.
O carácter vive em caracter.txt — edita-o à vontade.
"""

from collections.abc import Callable

import anthropic


class Conselheiro:
    def __init__(
        self,
        api_key: str,
        modelo: str,
        caracter: str,
        max_tokens: int = 1024,
    ):
        # Se a chave estiver vazia no config, o SDK tenta a variável
        # de ambiente ANTHROPIC_API_KEY.
        if api_key:
            self.cliente = anthropic.Anthropic(api_key=api_key)
        else:
            self.cliente = anthropic.Anthropic()

        self.modelo = modelo
        self.caracter = caracter
        self.max_tokens = max_tokens

        # Histórico da conversa atual (só desta sessão).
        # Na Fase 2 isto passa a ser guardado em disco.
        self.historico: list[dict] = []

    def aconselhar(
        self,
        texto: str,
        ao_receber_texto: Callable[[str], None] | None = None,
    ) -> str:
        """
        Envia o que disseste ao modelo e devolve o conselho completo.

        ao_receber_texto: função chamada com cada pedaço de texto à medida
        que a resposta chega (para ir aparecendo no terminal em tempo real).
        """
        self.historico.append({"role": "user", "content": texto})

        partes: list[str] = []
        with self.cliente.messages.stream(
            model=self.modelo,
            max_tokens=self.max_tokens,
            system=self.caracter,
            thinking={"type": "adaptive"},  # o modelo pondera antes de responder
            messages=self.historico,
        ) as stream:
            for pedaco in stream.text_stream:
                partes.append(pedaco)
                if ao_receber_texto:
                    ao_receber_texto(pedaco)

        resposta = "".join(partes).strip()
        self.historico.append({"role": "assistant", "content": resposta})
        return resposta
