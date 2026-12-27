// Respostas guardadas no aparelho quando a conexão cai (regras-gerais.md, "Espera, erro e perda de dados").
// PROVISORIO: ver DUVIDAS #51 (só a resposta de questão tem fila)
// Cada resposta leva uma chave criada aqui. Se a resposta chegou ao computador mas a confirmação se
// perdeu, o reenvio com a mesma chave não grava outra: ela entra uma única vez no histórico.

import { api, avisar, contar, ErroDoPrograma } from './base.js';

const LUGAR = 'respostas.guardadas';
let enviandoAgora = null;
let relogio = null;

/** Chave aleatória de 24 letras e números. Funciona também fora de https (o celular usa http na rede de casa). */
export function novaChave() {
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function ler() {
  try {
    const lista = JSON.parse(localStorage.getItem(LUGAR) || '[]');
    return Array.isArray(lista) ? lista : [];
  } catch { return []; }
}

function escrever(lista) {
  if (lista.length) localStorage.setItem(LUGAR, JSON.stringify(lista));
  else localStorage.removeItem(LUGAR);
}

/** A resposta guardada para este endereço, se houver. */
export function guardadaEm(caminho) {
  return ler().find((g) => g.caminho === caminho) ?? null;
}

export const quantasGuardadas = () => ler().length;

/** A resposta foi registrada por outro caminho (o usuário respondeu de novo com a conexão de volta). */
export function descartarGuardada(caminho) {
  const lista = ler();
  if (lista.some((g) => g.caminho === caminho)) escrever(lista.filter((g) => g.caminho !== caminho));
}

/** Guarda (ou troca, se já havia uma para a mesma questão, mantendo a chave) e agenda o envio. */
export function guardar({ caminho, corpo, codigo }) {
  const lista = ler();
  const ja = lista.find((g) => g.caminho === caminho);
  if (ja) ja.corpo = { ...corpo, chave: ja.corpo.chave };
  else lista.push({ caminho, corpo, codigo, quando: new Date().toISOString() });
  escrever(lista);
  agendar();
  return ja ? ja.corpo : corpo;
}

const semConexao = (erro) => erro instanceof ErroDoPrograma && erro.erro.codigo === 'sem_resposta';

/** Envia o que está guardado, na ordem. Para na primeira falta de conexão e tenta de novo depois. */
export function enviarGuardadas() {
  // A trava só é solta depois de guardada (com a fila vazia, a função termina sem esperar nada).
  if (!enviandoAgora) enviandoAgora = enviar().finally(() => { enviandoAgora = null; agendar(); });
  return enviandoAgora;
}

async function enviar() {
  let enviadas = 0;
  for (;;) {
    const [primeira] = ler();
    if (!primeira) break;
    let r;
    try {
      r = await api('POST', primeira.caminho, primeira.corpo, { quieto: true, limite: 8000 });
    } catch (erro) {
      if (semConexao(erro)) break;
      // O computador recusou (a questão foi anulada, por exemplo): sai da fila e o usuário fica sabendo.
      escrever(ler().filter((g) => g.corpo.chave !== primeira.corpo.chave));
      avisar(`Uma resposta guardada não pôde ser registrada: ${erro.erro?.houve ?? 'erro inesperado.'}`, { tempo: 15000 });
      continue;
    }
    escrever(ler().filter((g) => g.corpo.chave !== primeira.corpo.chave));
    enviadas += 1;
    window.dispatchEvent(new CustomEvent('resposta-enviada', { detail: { caminho: primeira.caminho, codigo: primeira.codigo, r } }));
  }
  if (enviadas) avisar(`A conexão voltou. ${contar(enviadas, 'resposta guardada foi enviada', 'respostas guardadas foram enviadas')}.`, { unico: 'fila' });
}

function agendar() {
  clearTimeout(relogio);
  if (ler().length) relogio = setTimeout(enviarGuardadas, 5000);
}

window.addEventListener('online', () => enviarGuardadas());
enviarGuardadas();
