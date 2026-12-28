// Busca de questões (paginas/filtro.md, "Página de busca"): por trecho do enunciado e das
// alternativas, ou pelo código com cerquilha (#123).

import { api, botao, campo, h, numero, questoes, trocar, usarAtalhos } from '../base.js';
import { caixaDeCriar } from '../pecas/criar-caderno.js';
import { montarPrevia } from '../pecas/previa.js';

export async function abrir(raiz, endereco) {
  const entrada = h('input', { type: 'search', maxlength: 200, autocomplete: 'off', value: endereco.consulta.get('texto') ?? '' });
  const buscar = botao('Buscar', null, { type: 'submit', tipo: 'principal' });
  const limpar = botao('Limpar busca', () => { entrada.value = ''; atualizarBotoes(); entrada.focus(); }, { tipo: 'discreto' });
  const gerar = botao('Gerar caderno', () => gerarCaderno());
  const total = h('p.total-do-filtro', { role: 'status', 'aria-live': 'polite' });
  const lugar = h('div.lugar-da-previa');
  let buscado = null; // o texto da última busca feita
  let achadas = 0;

  const previa = montarPrevia({
    rotulo: 'Questões encontradas',
    pedir: (p) => api('POST', '/api/busca', { texto: buscado, ...p }, { quieto: true }),
    aoContar: (r) => escrever(r),
    aoTrocar: () => usarAtalhos(previa.atalhos()),
    lembrarEm: () => `busca:${buscado}`,
  });

  function atualizarBotoes() {
    buscar.disabled = !entrada.value.trim();
    limpar.hidden = !entrada.value;
  }

  function escrever(r) {
    achadas = r.total;
    gerar.disabled = !r.total;
    if (!r.total) {
      total.textContent = r.por_codigo ? `Nenhuma questão com o código ${buscado.replace(/\D/g, '')}.` : `Nenhuma questão encontrada com “${buscado}”.`;
      previa.limpar();
      trocar(lugar, h('div.vazio', h('p', r.por_codigo ? 'Confira o número do código.' : 'Tente outro trecho, com menos palavras.')));
      return;
    }
    total.textContent = r.total === 1 ? '1 questão encontrada' : `${numero(r.total)} questões encontradas`;
    if (!lugar.contains(previa.raiz)) trocar(lugar, previa.raiz);
  }

  async function fazerBusca() {
    const texto = entrada.value.trim();
    if (!texto) return;
    buscado = texto;
    history.replaceState(null, '', `#/busca?texto=${encodeURIComponent(texto)}`);
    total.textContent = 'Buscando…';
    try {
      await previa.retomar();
    } catch (erro) {
      buscado = null;
      total.textContent = '';
      throw erro;
    }
  }

  async function gerarCaderno() {
    const feitos = await caixaDeCriar({
      titulo: 'Gerar caderno com a busca', nome: `Busca: ${buscado}`.slice(0, 120),
      comSemResolvidas: false, comOrganizacao: false, comQuantidade: false,
      apoio: `Entram as ${questoes(achadas)} encontradas.`,
      previa: async () => achadas,
      gerar: async (d) => [(await api('POST', '/api/busca/gerar', { texto: buscado, nome: d.nome, pasta: d.pasta })).caderno],
    });
    if (feitos?.length) location.hash = `#/caderno/${feitos[0]}`;
  }

  const formulario = h('form.pilha', {
    role: 'search',
    onsubmit: async (e) => {
      e.preventDefault();
      try { await fazerBusca(); } catch (erro) { const { mostrarErro } = await import('../base.js'); mostrarErro(erro); }
    },
  },
  campo('Trecho do enunciado ou código', entrada, { apoio: 'Procura no enunciado e nas alternativas, sem contar acentos. Para uma questão exata, escreva # e o código, como #1234.' }),
  h('div.linha', buscar, limpar, gerar));
  entrada.addEventListener('input', atualizarBotoes);
  gerar.disabled = true;
  atualizarBotoes();
  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Busca de questões')), h('a.botao', { href: '#/filtro' }, 'Ir para o filtro')),
    h('section.folha.pilha', formulario, total),
    lugar);
  usarAtalhos([]);
  if (entrada.value.trim()) await fazerBusca().catch(() => {});
  return {
    aoMostrar: () => entrada.focus(),
    sair: () => previa.sair(),
  };
}
