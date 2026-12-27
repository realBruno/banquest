// Prévia de um resultado (filtro ou busca): uma questão por vez, com anterior, próxima e todos os
// recursos de resolver. A resposta dada aqui vale de verdade e entra como "fora de cadernos".

import { api, botao, h, numero, tentar, trocar } from '../base.js';
import { icone } from '../icones.js';
import { montarResolucao } from './resolver.js';

/**
 * `pedir(pedido)`: devolve { total, posicao, codigo } para { posicao } ou { vizinha_de, sentido }.
 * `aoContar(r)`: chamado a cada resposta do programa, para a página atualizar o total.
 * `aoTrocar()`: outra questão foi aberta (as teclas de resolver mudam com ela).
 * Devolve { raiz, abrir(posicao), atalhos, sair }.
 */
// `responderEm` e `aoResponder` vão para a resolução (a sessão de revisão responde no próprio endereço);
// `aviso(codigo)`: o texto acima da questão.
export function montarPrevia({ pedir, aoContar, aoTrocar, rotulo = 'Prévia do resultado', responderEm = null, aoResponder = null, aviso = null }) {
  const posicao = h('p.posicao', { role: 'status' });
  const anterior = botao([icone('anterior'), 'Anterior'], () => andar(-1), { tipo: 'pequeno', 'aria-label': 'Questão anterior da prévia' });
  const proxima = botao(['Próxima', icone('proxima')], () => andar(1), { tipo: 'pequeno', 'aria-label': 'Próxima questão da prévia' });
  const numeroPedido = h('input', { type: 'number', min: 1, step: 1, inputmode: 'numeric', placeholder: 'nº', 'aria-label': 'Ir para a questão de número' });
  const ir = h('form.ir-para.linha.junta', { onsubmit: (e) => { e.preventDefault(); const n = Number(numeroPedido.value); if (n >= 1) tentar(() => abrir(n - 1)); } },
    numeroPedido, botao('Ir', null, { type: 'submit', tipo: 'pequeno discreto' }));
  const lugar = h('div');
  const raiz = h('section.previa-do-filtro', { 'aria-label': rotulo },
    h('div.linha.entre.barra-da-previa', posicao, h('div.linha', anterior, proxima, ir)), lugar);
  let atual = null; // { total, posicao, codigo }
  let resolucao = null;
  let vez = 0;
  let preferencias = null;

  async function mostrar(r, minha) {
    atual = r;
    aoContar?.(r);
    posicao.textContent = r.total ? `Questão ${numero(r.posicao + 1)} de ${numero(r.total)}` : '';
    anterior.disabled = r.posicao <= 0;
    proxima.disabled = r.posicao + 1 >= r.total;
    numeroPedido.max = r.total;
    resolucao?.sair();
    resolucao = null;
    if (!r.codigo) { lugar.replaceChildren(); return; }
    preferencias ??= (await api('GET', '/api/estado', undefined, { quieto: true })).preferencias;
    if (minha !== vez) return; // a página já pediu outra coisa (ou limpou a prévia)
    const ocultar = { placar: preferencias['ocultar.placar'], assunto: preferencias['ocultar.assunto'], origem: preferencias['ocultar.origem'] };
    const area = h('div');
    trocar(lugar, h('p.apoio.aviso-da-previa', aviso ? aviso(r.codigo) : `Código ${r.codigo}. A resposta dada aqui entra no histórico como “fora de cadernos”.`), area);
    resolucao = montarResolucao({ raiz: area, codigo: r.codigo, ocultar, relogio: { pausado: false, porQuestao: new Map() }, responderEm, aoResponder });
    area.querySelector('article')?.setAttribute('tabindex', '-1');
    aoTrocar?.();
  }

  async function abrir(n = 0) {
    const minha = ++vez;
    const r = await pedir({ posicao: n });
    if (minha === vez) await mostrar(r, minha);
  }

  async function andar(sentido) {
    if (!atual?.codigo) return;
    const minha = ++vez;
    const r = await pedir({ vizinha_de: atual.codigo, sentido });
    if (minha !== vez) return;
    await mostrar(r, minha);
    // O foco fica no botão, para andar várias vezes; se ele acabou de ficar desabilitado, vai para a questão.
    if (!raiz.contains(document.activeElement) || document.activeElement.disabled) raiz.querySelector('article')?.focus();
  }

  // As teclas de resolver só valem com o foco dentro da prévia: digitar em outro lugar da página não
  // marca alternativa sem querer.
  const dentro = () => raiz.contains(document.activeElement);
  const atalhos = () => [
    { tecla: 'arrowleft', nome: 'Questão anterior da prévia', mostrar: '←', acao: () => tentar(() => andar(-1)), quando: dentro },
    { tecla: 'arrowright', nome: 'Próxima questão da prévia', mostrar: '→', acao: () => tentar(() => andar(1)), quando: dentro },
    ...(resolucao?.atalhos ?? []).map((a) => ({ ...a, quando: (e) => dentro() && (!a.quando || a.quando(e)) })),
  ];

  return {
    raiz,
    abrir,
    atalhos,
    limpar: () => { ++vez; resolucao?.sair(); resolucao = null; atual = null; lugar.replaceChildren(); posicao.textContent = ''; },
    sair: () => resolucao?.sair(),
  };
}
