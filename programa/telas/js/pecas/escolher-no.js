// Escolher uma matéria ou um assunto em uma caixa, e criar o que a busca não achou.

import { api, caixa, campo, h, tentar } from '../base.js';
import { Mapa, seletor } from './arvore.js';

/** Cria um nó com o nome digitado. Devolve { no, mapa }, ou null se a pessoa desistir. */
export async function criarNo({ mapa, nome }) {
  let criado = null;
  const gravar = (valor, pai) => tentar(async () => {
    const r = await api('POST', '/api/arvore', { nome: valor, pai: pai?.id ?? null });
    const novo = new Mapa(r.nos, mapa.ordem);
    criado = { no: novo.por.get(r.no), mapa: novo };
    return true;
  });
  if (!mapa.por.size) { await gravar(nome, null); return criado; }
  const entrada = h('input', { type: 'text', value: nome, maxlength: 300 });
  await caixa({
    titulo: 'Criar matéria ou assunto',
    corpo: (fechar) => {
      const s = seletor({
        mapa, rotulo: 'Dentro de', altura: '16rem', topo: 'Nenhum: é uma matéria nova',
        aoEscolher: async (pai) => { if (await gravar(entrada.value, pai)) fechar('feito'); },
      });
      s.entrada.dataset.dentro = '1';
      return [campo('Nome', entrada), s.caixa, h('p.apoio', 'Escolha o lugar para criar. Use as setas e Enter, ou clique.')];
    },
    acoes: [{ texto: 'Cancelar', valor: null }],
    aoAbrir: (janela) => janela.querySelector('[data-dentro]').focus(),
  });
  return criado;
}

/**
 * Caixa com a árvore. Devolve { no, mapa }; `no` é null quando a opção `topo` foi escolhida.
 * Devolve null se a pessoa desistir.
 */
export function escolherNo({ titulo, apoio, mapa, topo, abrirEm }) {
  let escolhido = null;
  return caixa({
    titulo,
    cheia: true,
    corpo: (fechar) => {
      const s = seletor({
        mapa, topo,
        aoEscolher: (no) => { escolhido = { no, mapa }; fechar('feito'); },
        aoCriar: async (nome) => { const r = await criarNo({ mapa, nome }); if (r) { escolhido = r; fechar('feito'); } },
      });
      if (abrirEm) s.lista.abrirEm(abrirEm);
      return [apoio && h('p', apoio), s.caixa];
    },
    acoes: [{ texto: 'Cancelar', valor: null }],
    aoAbrir: (janela) => janela.querySelector('input').focus(),
  }).then(() => escolhido);
}
