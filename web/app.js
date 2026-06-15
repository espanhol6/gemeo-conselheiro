/*
 * app.js — O lado do telemóvel da chamada.
 *
 * O telemóvel é só o "auscultador": capta o microfone, envia o áudio em
 * bruto para o portátil (que ouve, pensa e fala), e toca a resposta nos
 * fones. Toda a inteligência vive no servidor.
 */

const TAXA_ALVO = 16000; // o servidor (Whisper) trabalha a 16 kHz

const botao = document.getElementById("botao");
const estadoEl = document.getElementById("estado");
const conversaEl = document.getElementById("conversa");

let ws = null;            // ligação ao portátil
let contexto = null;      // AudioContext de captura
let processador = null;   // nó que nos entrega o áudio do micro
let micro = null;         // stream do microfone
let leitor = new Audio(); // elemento que toca as respostas
let wakeLock = null;      // impede o ecrã de adormecer durante a chamada
let emChamada = false;

const ESTADOS = {
  a_ouvir: "🟢 A ouvir — fala quando quiseres",
  a_pensar: "🟡 A pensar...",
  a_falar: "🔵 A falar...",
};

botao.addEventListener("click", () => (emChamada ? desligar(true) : ligar()));

// ------------------------------------------------------------------ ligar

async function ligar() {
  try {
    // 1. Microfone (com cancelamento de eco e supressão de ruído do próprio telemóvel)
    micro = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });

    // 2. Contexto de áudio — pedimos logo 16 kHz; se o telemóvel não deixar,
    //    capturamos à taxa nativa e convertemos nós (reamostrar()).
    try {
      contexto = new AudioContext({ sampleRate: TAXA_ALVO });
    } catch {
      contexto = new AudioContext();
    }
    await contexto.resume();

    // 3. Ligação ao portátil
    const codigo = localStorage.getItem("codigo_acesso") || "";
    ws = new WebSocket(`wss://${location.host}/ws?codigo=${encodeURIComponent(codigo)}`);
    ws.binaryType = "arraybuffer";
    ws.onmessage = aoReceber;
    ws.onclose = (e) => {
      if (e.code === 4401) {
        const novo = prompt("Código de acesso:");
        if (novo !== null) localStorage.setItem("codigo_acesso", novo);
      }
      if (emChamada) desligar(false);
    };
    await new Promise((ok, falha) => { ws.onopen = ok; ws.onerror = falha; });

    // 4. Começa a enviar o microfone para o portátil
    const fonte = contexto.createMediaStreamSource(micro);
    processador = contexto.createScriptProcessor(2048, 1, 1);
    processador.onaudioprocess = (e) => {
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      let amostras = e.inputBuffer.getChannelData(0);
      if (contexto.sampleRate !== TAXA_ALVO) {
        amostras = reamostrar(amostras, contexto.sampleRate, TAXA_ALVO);
      }
      ws.send(paraInt16(amostras).buffer);
    };
    // O processador precisa de estar ligado à saída para correr (Chrome),
    // mas com volume zero para não ouvirmos o nosso próprio microfone.
    const silencio = contexto.createGain();
    silencio.gain.value = 0;
    fonte.connect(processador);
    processador.connect(silencio);
    silencio.connect(contexto.destination);

    // 5. Mantém o ecrã aceso durante a chamada (se o telemóvel deixar)
    try { wakeLock = await navigator.wakeLock.request("screen"); } catch {}

    emChamada = true;
    botao.classList.add("ligado");
    botao.textContent = "✕";
    limparDica();
  } catch (erro) {
    definirEstado("");
    adicionarBalao("erro", "Não consegui iniciar a chamada: " + (erro.message || erro));
    desligar(false);
  }
}

// ---------------------------------------------------------------- desligar

function desligar(fecharLigacao) {
  emChamada = false;
  if (fecharLigacao && ws && ws.readyState === WebSocket.OPEN) ws.close();
  ws = null;
  if (processador) { try { processador.disconnect(); } catch {} processador = null; }
  if (contexto) { try { contexto.close(); } catch {} contexto = null; }
  if (micro) { micro.getTracks().forEach((t) => t.stop()); micro = null; }
  if (wakeLock) { try { wakeLock.release(); } catch {} wakeLock = null; }
  try { leitor.pause(); } catch {}
  botao.classList.remove("ligado");
  botao.textContent = "📞";
  definirEstado("");
}

// ------------------------------------------------- mensagens do portátil

function aoReceber(evento) {
  // Binário = a resposta falada (WAV); texto = estado/transcrições.
  if (evento.data instanceof ArrayBuffer) {
    tocar(evento.data);
    return;
  }
  const msg = JSON.parse(evento.data);
  if (msg.tipo === "estado") definirEstado(msg.valor);
  else if (msg.tipo === "tu") adicionarBalao("tu", msg.texto);
  else if (msg.tipo === "gemeo") adicionarBalao("gemeo", msg.texto);
  else if (msg.tipo === "erro") adicionarBalao("erro", msg.texto);
}

function tocar(wavBuffer) {
  const url = URL.createObjectURL(new Blob([wavBuffer], { type: "audio/wav" }));
  const terminou = () => {
    URL.revokeObjectURL(url);
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ tipo: "fim_reproducao" }));
    }
  };
  leitor.src = url;
  leitor.onended = terminou;
  leitor.onerror = terminou; // mesmo que falhe, a chamada não fica presa
  leitor.play().catch(terminou);
}

// ------------------------------------------------------------- utilidades

function reamostrar(amostras, taxaOrigem, taxaDestino) {
  // Interpolação linear simples — suficiente para voz.
  const fator = taxaOrigem / taxaDestino;
  const tamanho = Math.floor(amostras.length / fator);
  const saida = new Float32Array(tamanho);
  for (let i = 0; i < tamanho; i++) {
    const pos = i * fator;
    const j = Math.floor(pos);
    const fracao = pos - j;
    saida[i] = amostras[j] * (1 - fracao) + (amostras[j + 1] ?? amostras[j]) * fracao;
  }
  return saida;
}

function paraInt16(amostras) {
  const saida = new Int16Array(amostras.length);
  for (let i = 0; i < amostras.length; i++) {
    const v = Math.max(-1, Math.min(1, amostras[i]));
    saida[i] = v * 32767;
  }
  return saida;
}

function definirEstado(valor) {
  estadoEl.textContent = ESTADOS[valor] || "";
  estadoEl.className = valor || "";
}

function adicionarBalao(quem, texto) {
  const div = document.createElement("div");
  div.className = "balao " + quem;
  div.textContent = texto;
  conversaEl.appendChild(div);
  conversaEl.scrollTop = conversaEl.scrollHeight;
}

function limparDica() {
  const dica = conversaEl.querySelector(".dica");
  if (dica) dica.remove();
}
