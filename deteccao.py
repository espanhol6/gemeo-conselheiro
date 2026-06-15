"""
deteccao.py — Deteta quando começas e quando acabas de falar (VAD).

É isto que permite o modo "chamada" mãos-livres: o servidor recebe o áudio
do telemóvel em contínuo e este detetor, baseado na energia do som, decide
onde começa e acaba cada frase tua.

Funcionamento, em traços largos:
- O áudio é analisado em janelas de 30 ms.
- O detetor aprende o ruído de fundo enquanto estás calado; o limiar de
  "isto é fala" adapta-se a esse ruído.
- Quando a energia sobe acima do limiar durante ~90 ms, começa uma frase
  (incluindo os 300 ms anteriores, para não cortar a primeira sílaba).
- Quando fica abaixo do limiar durante ~750 ms, a frase dá-se por terminada
  e é devolvida para transcrição.
"""

import collections

import numpy as np

TAXA = 16000                # amostras por segundo (igual ao Whisper)
TAM_FRAME = 480             # 30 ms por janela de análise
FRAMES_PRE = 10             # 300 ms guardados antes do arranque da fala
FRAMES_ARRANQUE = 3         # 90 ms acima do limiar para confirmar que é fala
FRAMES_SILENCIO = 25        # 750 ms de silêncio para dar a frase por terminada
FALA_MINIMA_SEGUNDOS = 0.35 # frases mais curtas que isto são descartadas
LIMIAR_MINIMO = 0.006       # piso absoluto do limiar de energia


class DetectorDeFala:
    def __init__(self):
        self._ruido = 0.005  # estimativa inicial do ruído de fundo
        self.reiniciar()

    def reiniciar(self):
        """Esquece tudo menos o ruído aprendido (usar quando a chamada 'reseta')."""
        self._em_fala = False
        self._pre = collections.deque(maxlen=FRAMES_PRE)
        self._arranque: list[np.ndarray] = []
        self._gravacao: list[np.ndarray] = []
        self._frames_silencio = 0
        self._n_pre = 0
        self._resto = np.empty(0, dtype=np.float32)

    def processar(self, pcm: np.ndarray) -> np.ndarray | None:
        """
        Recebe um pedaço de áudio (float32, 16 kHz) e devolve uma frase
        completa (array) assim que detetar que acabaste de falar — ou None.
        """
        self._resto = np.concatenate([self._resto, pcm.astype(np.float32)])

        while len(self._resto) >= TAM_FRAME:
            frame = self._resto[:TAM_FRAME]
            self._resto = self._resto[TAM_FRAME:]
            frase = self._processar_frame(frame)
            if frase is not None:
                return frase
        return None

    # ------------------------------------------------------------- internos

    def _processar_frame(self, frame: np.ndarray) -> np.ndarray | None:
        rms = float(np.sqrt(np.mean(frame**2)))
        limiar = max(self._ruido * 3.0, LIMIAR_MINIMO)

        if not self._em_fala:
            if rms > limiar:
                # Possível início de fala — só confirmamos após alguns frames
                # seguidos, para não disparar com um estalido isolado.
                self._arranque.append(frame)
                if len(self._arranque) >= FRAMES_ARRANQUE:
                    self._em_fala = True
                    self._n_pre = len(self._pre)
                    self._gravacao = list(self._pre) + self._arranque
                    self._arranque = []
                    self._frames_silencio = 0
            else:
                # Continuamos calados: aprende o ruído de fundo devagarinho.
                self._ruido = 0.95 * self._ruido + 0.05 * rms
                self._pre.extend(self._arranque)  # falso alarme volta ao pré-rolo
                self._arranque = []
                self._pre.append(frame)
            return None

        # Estamos a meio de uma frase.
        self._gravacao.append(frame)
        self._frames_silencio = self._frames_silencio + 1 if rms < limiar else 0

        if self._frames_silencio < FRAMES_SILENCIO:
            return None

        # Silêncio suficiente: a frase acabou.
        frase = np.concatenate(self._gravacao)
        frames_de_fala = len(self._gravacao) - self._n_pre - FRAMES_SILENCIO
        duracao_fala = frames_de_fala * TAM_FRAME / TAXA

        # Recomeça a escutar (mantendo o ruído aprendido e o áudio por processar).
        resto = self._resto
        self.reiniciar()
        self._resto = resto

        if duracao_fala < FALA_MINIMA_SEGUNDOS:
            return None  # demasiado curto — provavelmente um ruído

        return frase
