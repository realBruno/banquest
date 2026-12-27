// Comemoração da meta diária (conta.md, "Animação da sequência"). Só aparece com a animação ligada.
// PROVISORIO: ver DUVIDAS #43 (um aviso com uma estrela que gira, sem movimento para quem pede menos animação).

import { api, contar, h } from '../base.js';

export async function comemorar(r) {
  if (!r?.meta_cumprida) return;
  const { preferencias } = await api('GET', '/api/estado', undefined, { quieto: true });
  if (!preferencias['sequencia.animacao']) return;
  const lugar = document.getElementById('avisos');
  lugar.querySelector('[data-comemoracao]')?.remove();
  const aviso = h('div.aviso.comemoracao', { 'data-comemoracao': '' },
    h('span.selo-da-meta', { 'aria-hidden': 'true' }, '★'),
    h('span', `Meta do dia cumprida: ${contar(r.meta_cumprida.acertos, 'acerto', 'acertos')}. Mais um dia na sequência!`),
    h('button', { type: 'button', 'aria-label': 'Fechar aviso', onclick: () => aviso.remove() }, 'Fechar'));
  lugar.append(aviso);
  setTimeout(() => aviso.remove(), 9000);
}
