import { api, avisar, botao, campo, h, numero, questoes, tentar, trocar } from '../base.js';
import { icone } from '../icones.js';
import { porNoAlto } from '../rolagem.js';

const GABARITO = { sem: 'Sem gabarito', preliminar: 'Gabarito preliminar', definitivo: 'Gabarito definitivo' };

/** Provas trazidas do projeto anterior (DUVIDAS #9). */
export const AVISO_SEM_CONFERENCIA = 'Trazida do projeto anterior, sem conferência. A matéria foi dada por um programa e pode estar errada: se achar um erro, corrija na questão.';
/** Provas lidas por um programa do PDF que a banca publicou (DUVIDAS #17). */
export const AVISO_LIDA_DO_PDF = 'Lida por um programa do PDF oficial da banca, sem conferência. O texto, o gabarito e a matéria podem ter erros: se achar um, corrija na questão.';
export const avisoSemConferencia = (externa) => ((externa || '').startsWith('anterior:') ? AVISO_SEM_CONFERENCIA : AVISO_LIDA_DO_PDF);
export const nomeDoGabarito = (g) => GABARITO[g];

export async function abrir(raiz, endereco) {
  if (endereco.partes[0] === 'pecas') {
    const { abrirPecas } = await import('./pecas.js');
    return abrirPecas(raiz, endereco);
  }
  if (endereco.partes[0]) {
    const { abrirProva } = await import('./prova.js');
    return abrirProva(raiz, endereco);
  }
  const POR_VEZ = 50;
  const corpo = h('tbody');
  const total = h('p.apoio', { role: 'status' });
  // Páginas numeradas: a página e a busca ficam no endereço, e voltar de uma prova abre a mesma página.
  let pagina = Math.max(1, Math.floor(Number(endereco.consulta.get('pagina'))) || 1);
  let paginas = 1;
  const numeroDaPagina = h('input', { type: 'number', min: 1, step: 1, inputmode: 'numeric', 'aria-label': 'Ir para a página', onchange: () => irParaPagina(numeroDaPagina.value) });
  const deQuantas = h('span');
  const paginaAnterior = botao([icone('anterior'), 'Anterior'], () => irParaPagina(pagina - 1), { 'aria-label': 'Página anterior' });
  const paginaSeguinte = botao(['Próxima', icone('proxima')], () => irParaPagina(pagina + 1), { 'aria-label': 'Próxima página' });
  const paginacao = h('nav.paginacao', { 'aria-label': 'Páginas' }, paginaAnterior,
    h('form.linha', { onsubmit: (e) => { e.preventDefault(); irParaPagina(numeroDaPagina.value); } }, h('span', 'Página'), numeroDaPagina, deQuantas), paginaSeguinte);
  async function irParaPagina(n) {
    const pedida = Math.min(paginas, Math.max(1, Math.floor(Number(n)) || 1));
    if (pedida === pagina) { numeroDaPagina.value = pagina; return; }
    pagina = pedida;
    await carregar();
    porNoAlto(tabela);
  }
  const tabela = h('table.vira-lista',
    h('thead', h('tr', ['Prova', 'Órgão e cargo', 'Banca', 'Ano', 'Questões', 'Gabarito'].map((t) => h('th', { scope: 'col', classe: t === 'Questões' || t === 'Ano' ? 'numeros' : '' }, t)), h('th', h('span.so-leitor', 'Ações')))),
    corpo);
  const vazio = h('div.vazio', { hidden: true });
  const busca = h('input', { type: 'search', value: endereco.consulta.get('busca') ?? '', placeholder: 'Nome, órgão, cargo, banca ou ano' });
  let vez = 0;

  async function carregar() {
    const minha = ++vez;
    const procurado = busca.value.trim();
    const dados = await tentar(() => api('GET', `/api/provas?busca=${encodeURIComponent(busca.value)}&pular=${(pagina - 1) * POR_VEZ}`));
    if (!dados || minha !== vez) return;
    paginas = Math.max(1, Math.ceil(dados.total / POR_VEZ));
    if (pagina > paginas) { pagina = paginas; await carregar(); return; }
    trocar(corpo, dados.provas.map(linha));
    const noEndereco = new URLSearchParams({ ...(procurado && { busca: procurado }), ...(pagina > 1 && { pagina }) }).toString();
    history.replaceState(history.state, '', `#/provas${noEndereco ? `?${noEndereco}` : ''}`);
    const n = dados.total;
    total.textContent = !n ? '' : `${numero(n)} ${procurado ? (n === 1 ? 'prova encontrada' : 'provas encontradas') : (n === 1 ? 'prova' : 'provas')}${paginas > 1 ? ` · página ${numero(pagina)} de ${numero(paginas)}` : ''}`;
    numeroDaPagina.value = pagina;
    numeroDaPagina.max = paginas;
    deQuantas.textContent = `de ${numero(paginas)}`;
    paginaAnterior.disabled = pagina <= 1;
    paginaSeguinte.disabled = pagina >= paginas;
    paginacao.hidden = paginas < 2;
    tabela.hidden = !dados.total;
    vazio.hidden = !!dados.total;
    trocar(vazio, busca.value.trim()
      ? [h('h2', `Nenhuma prova com “${busca.value.trim()}”`), h('p', 'A busca olha nome, órgão, cargo, banca, especialidade e ano.')]
      : [h('h2', 'Nenhuma prova gravada'), h('p', 'As provas que você importar aparecem aqui.'), h('a.botao.principal', { href: '#/importar' }, 'Importar uma prova')]);
  }

  function linha(p) {
    const item = h('tr',
      h('th', { scope: 'row' }, h('a', { href: `#/provas/${p.id}` }, p.nome), !p.conferida && h('span.sem-conferencia', 'Sem conferência')),
      h('td', { 'data-rotulo': 'Órgão e cargo' }, `${p.orgao} · ${p.cargo}`),
      h('td', { 'data-rotulo': 'Banca' }, p.banca),
      h('td.numeros', { 'data-rotulo': 'Ano' }, p.ano),
      h('td.numeros', { 'data-rotulo': 'Questões' }, numero(p.questoes)),
      h('td', { 'data-rotulo': 'Gabarito' }, nomeDoGabarito(p.gabarito)),
      h('td.direita', botao('Excluir', () => excluir(p, item), { tipo: 'pequeno discreto', 'aria-label': `Excluir a prova ${p.nome}` })));
    return item;
  }

  async function excluir(p, item) {
    const feito = await tentar(() => api('DELETE', `/api/provas/${p.id}`));
    if (!feito) return;
    const vizinho = item.nextElementSibling ?? item.previousElementSibling;
    await carregar();
    (vizinho?.isConnected ? vizinho.querySelector('a') : busca).focus();
    const { atualizarContas } = await import('../principal.js');
    atualizarContas();
    avisar(`“${p.nome}” foi para a lixeira, com ${questoes(p.questoes)}.`, {
      rotulo: 'Desfazer',
      acao: async () => {
        await tentar(() => api('POST', `/api/provas/${p.id}/restaurar`));
        await carregar();
        atualizarContas();
      },
    });
  }

  // Busca com botão (simulados.md): Enter ou Buscar; desabilitado com o campo vazio. Esvaziar volta à lista toda.
  const buscar = botao('Buscar', null, { type: 'submit' });
  const procurar = () => { pagina = 1; return carregar(); };
  const conferirBotao = () => { buscar.disabled = !busca.value.trim(); };
  busca.addEventListener('input', () => { conferirBotao(); if (!busca.value.trim()) procurar(); });
  conferirBotao();
  const formulario = h('form.linha.alinha-embaixo', { role: 'search', onsubmit: (e) => { e.preventDefault(); if (busca.value.trim()) procurar(); } },
    campo('Buscar prova', busca), buscar);
  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Provas')), h('div.linha', h('a.botao', { href: '#/provas/pecas' }, 'Juntar peças'), h('a.botao', { href: '#/provas/proprias' }, 'Questões próprias'), h('a.botao.principal', { href: '#/importar' }, 'Importar uma prova'))),
    h('section.folha.pilha', formulario, total, h('div', tabela), vazio, paginacao));
  await carregar();
  return undefined;
}
