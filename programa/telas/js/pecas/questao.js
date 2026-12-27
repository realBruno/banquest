// Como a questão aparece para ler.

import { formatar, h } from '../base.js';

export const LETRAS = 'ABCDEF';
export const TIPOS = { multipla: 'Múltipla escolha', certo_errado: 'Certo ou errado', discursiva: 'Discursiva' };

export function respostaPorExtenso(tipo, resposta, situacao) {
  if (situacao === 'anulada' || resposta === 'X') return 'Anulada';
  if (!resposta) return tipo === 'discursiva' ? 'Não se aplica' : 'Sem gabarito';
  if (tipo === 'certo_errado') return resposta === 'C' ? 'Certo' : 'Errado';
  return resposta;
}

/** Alternativas sem as vazias do fim, que são só espaço na tela de edição. */
export function preenchidas(q) {
  const lista = [...(q.alternativas ?? [])];
  while (lista.length && !lista.at(-1).texto.trim() && !lista.at(-1).imagens?.length) lista.pop();
  return lista;
}

export function mostrarQuestao(q, { texto, comResposta = false } = {}) {
  const certa = (letra) => comResposta && q.situacao !== 'anulada' && q.resposta === letra;
  const item = (letra, conteudo) => h('li', { classe: certa(letra) ? 'correta' : '' },
    h('span.letra', { 'aria-hidden': 'true' }, letra),
    h('div', h('span.so-leitor', `Alternativa ${letra}${certa(letra) ? ', resposta certa' : ''}: `), conteudo));
  let alternativas = null;
  if (q.tipo === 'multipla') alternativas = preenchidas(q).map((a, i) => item(LETRAS[i], formatar(a.texto, a.imagens)));
  if (q.tipo === 'certo_errado') alternativas = [item('C', h('p', 'Certo')), item('E', h('p', 'Errado'))];
  return h('article.leitura',
    q.situacao === 'anulada' && h('p.texto-duvida', h('strong', 'Questão anulada.')),
    texto && (texto.conteudo || texto.imagens?.length) && h('div.texto-associado', formatar(texto.conteudo, texto.imagens)),
    h('div', formatar(q.enunciado, q.imagens)),
    alternativas && h('ul.alternativas', { role: 'list' }, alternativas));
}
