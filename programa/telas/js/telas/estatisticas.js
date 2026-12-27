// Estatísticas de tudo o que foi respondido (paginas/estatisticas.md): desempenho, evolução, atividades e
// configuração. A barra de filtros vale para as três primeiras e não fica gravada: recarregar volta ao
// padrão (7 dias, tudo marcado).

import { acompanhar, andamento, api, avisar, botao, caixa, campo, confirmar, confirmarDigitando, contar, h, mostrarErro, numero, opcao, selecao, tentar, trocar, listaNoCelular } from '../base.js';
import { caixaDeCriar } from '../pecas/criar-caderno.js';
import { acertoGeral, barras, colunas, diaLongo, esconderDica, linhaDoTempo, porcento, tabelaEquivalente, teia } from '../pecas/graficos.js';

const PAGINAS = [
  ['desempenho', 'Desempenho'], ['evolucao', 'Evolução'], ['atividades', 'Atividades'], ['configuracao', 'Configuração'],
];
const PADRAO = () => ({ periodo: '7', nos: [], bancas: [], pastas: null, dificuldades: [] });
let recorte = PADRAO(); // vale enquanto o programa está aberto; recarregar a página volta ao padrão
let modoDaEvolucao = 'numero';
let ordemDasAtividades = 'decrescente';

const resolvidas = (n) => contar(n, 'resolvida', 'resolvidas');

export async function abrir(raiz, endereco) {
  const pagina = PAGINAS.some(([p]) => p === endereco.partes[0]) ? endereco.partes[0] : 'desempenho';
  const titulo = PAGINAS.find(([p]) => p === pagina)[1];
  endereco.titulo?.(`Estatísticas: ${titulo}`);
  const menu = h('nav.abas', { 'aria-label': 'Páginas das estatísticas' }, h('ul',
    PAGINAS.map(([p, nome]) => h('li', h('a', { href: `#/estatisticas/${p}`, 'aria-current': p === pagina ? 'page' : null }, nome)))));
  const conteudo = h('div.pilha');
  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Estatísticas'), h('p', 'Tudo o que você respondeu, em qualquer caderno e fora deles. Os números mudam na hora.'))),
    menu, conteudo);
  if (pagina === 'configuracao') await configuracao(conteudo);
  else await comFiltros(conteudo, pagina);
  return { sair: esconderDica };
}

// Barra de filtros

async function comFiltros(conteudo, pagina) {
  const valores = await api('GET', '/api/estatisticas/valores');
  const rascunho = structuredClone(recorte);
  const area = h('div.pilha', { 'aria-live': 'polite', 'aria-busy': 'false' });

  const periodo = selecao(valores.periodos.map((p) => [p.valor, p.rotulo]), rascunho.periodo, (v) => { rascunho.periodo = v; datas.hidden = v !== 'intervalo'; });
  const de = h('input', { type: 'date', value: rascunho.de ?? '' });
  const ate = h('input', { type: 'date', value: rascunho.ate ?? '' });
  const datas = h('div.linha', { hidden: rascunho.periodo !== 'intervalo' }, campo('De', de), campo('Até', ate));
  const escolhas = [
    escolhaMultipla('Matéria', 'nos', valores.materias, rascunho),
    escolhaMultipla('Banca', 'bancas', valores.bancas, rascunho),
    escolhaMultipla('Pasta', 'pastas', valores.pastas.flatMap((p) => [p, ...(p.dentro ?? []).map((s) => ({ ...s, rotulo: `${p.rotulo} › ${s.rotulo}`, dentroDe: p.valor }))]), rascunho, { todasPorPadrao: true }),
    escolhaMultipla('Dificuldade', 'dificuldades', valores.dificuldades, rascunho),
  ];
  const barra = h('form.barra-de-filtros', {
    'aria-label': 'Filtros das estatísticas',
    onsubmit: async (e) => {
      e.preventDefault();
      if (rascunho.periodo === 'intervalo') {
        if (!de.value || !ate.value) { avisar('Escolha as duas datas do intervalo.'); (de.value ? ate : de).focus(); return; }
        rascunho.de = de.value; rascunho.ate = ate.value;
      } else { delete rascunho.de; delete rascunho.ate; }
      recorte = structuredClone(rascunho);
      await desenhar();
    },
  },
  h('div.linha.filtros-da-barra', campo('Período', periodo), datas, escolhas.map((e) => e.raiz)),
  h('div.linha', botao('Filtrar', null, { type: 'submit', tipo: 'principal' }),
    botao('Voltar ao padrão', async () => { recorte = PADRAO(); Object.assign(rascunho, PADRAO()); periodo.value = '7'; datas.hidden = true; escolhas.forEach((e) => e.redesenhar()); await desenhar(); }, { tipo: 'discreto' })));
  trocar(conteudo, barra, area);

  let vez = 0;
  async function desenhar() {
    const minha = ++vez;
    area.setAttribute('aria-busy', 'true');
    area.classList.add('recarregando');
    // Desenha à parte e só põe na tela se nenhum outro filtro foi pedido no meio: vale sempre o último.
    const quadro = h('div.pilha');
    try {
      if (pagina === 'desempenho') await desempenho(quadro);
      else if (pagina === 'evolucao') await evolucao(quadro);
      else await atividades(quadro);
      if (minha === vez) trocar(area, quadro);
    } catch (erro) { if (minha === vez) mostrarErro(erro); } finally {
      if (minha === vez) {
        area.setAttribute('aria-busy', 'false');
        area.classList.remove('recarregando');
      }
    }
  }
  await desenhar();
}

/** Lista de valores com caixas de marcar, recolhida num botão que diz quantos estão marcados. */
function escolhaMultipla(rotulo, chave, opcoes, rascunho, { todasPorPadrao = false } = {}) {
  const resumo = h('span.resumo-da-escolha');
  const caixas = new Map();
  const marcados = () => (todasPorPadrao && rascunho[chave] === null ? opcoes.map((o) => o.valor) : rascunho[chave]);
  function escrever() {
    const m = marcados();
    resumo.textContent = todasPorPadrao
      ? (m.length === opcoes.length ? 'todas' : m.length === 0 ? 'nenhuma' : numero(m.length))
      : (m.length === 0 ? 'todas' : numero(m.length));
  }
  function mudar() {
    const lista = opcoes.filter((o) => caixas.get(o.valor).checked).map((o) => o.valor);
    rascunho[chave] = todasPorPadrao && lista.length === opcoes.length ? null : lista;
    escrever();
  }
  // Uma opção com contagem zero (`respostas: 0`) fica desligada, com o número à vista.
  const vazia = (o) => o.respostas === 0;
  const itens = opcoes.map((o) => {
    const entrada = h('input', { type: 'checkbox', checked: marcados().includes(o.valor), onchange: mudar, disabled: vazia(o) && !marcados().includes(o.valor) });
    caixas.set(o.valor, entrada);
    return h('li', { classe: o.dentroDe !== undefined ? 'recuado' : '' }, h('label.opcao', entrada, h('span', o.rotulo,
      o.respostas !== undefined && h('span.apoio.nivel', ` ${contar(o.respostas, 'resposta', 'respostas')}`))));
  });
  const comContagem = opcoes.some((o) => o.respostas !== undefined);
  const nenhumaComFaixa = comContagem && chave === 'dificuldades' && opcoes.every((o) => o.valor === 0 || vazia(o));
  const marcarTodas = (sim) => { for (const c of caixas.values()) if (!c.disabled) c.checked = sim; mudar(); };
  const raiz = h('details.escolha-multipla',
    h('summary.botao', `${rotulo}: `, resumo),
    h('fieldset.painel-da-escolha', h('legend.so-leitor', rotulo),
      opcoes.length ? h('ul.lista-de-escolha.rolavel', itens) : h('p.apoio', 'Nada para escolher ainda.'),
      nenhumaComFaixa && h('p.apoio', { 'data-sem-faixa': '' }, 'Nenhuma questão respondida tem faixa de dificuldade. As provas oficiais não trazem essa informação: a faixa é escolhida ao editar a questão.'),
      opcoes.length > 1 && h('div.linha', botao('Marcar todas', () => marcarTodas(true), { tipo: 'pequeno' }), botao('Desmarcar todas', () => marcarTodas(false), { tipo: 'pequeno' })),
      !todasPorPadrao && h('p.apoio', 'Nada marcado é o mesmo que todas.')));
  escrever();
  return {
    raiz,
    redesenhar() { for (const o of opcoes) caixas.get(o.valor).checked = marcados().includes(o.valor); escrever(); },
  };
}

const temFiltro = () => recorte.nos.length || recorte.bancas.length || recorte.dificuldades.length || recorte.pastas !== null;

// Desempenho

async function desempenho(area) {
  const d = await api('POST', '/api/estatisticas/desempenho', { recorte }, { quieto: true });
  const t = d.totais;
  const vazio = !t.resolvidas && !t.feitas && !t.anuladas;
  if (vazio && temFiltro()) {
    trocar(area, h('div.vazio.folha', { role: 'status', 'data-sem-resultado': '' }, h('h2', 'Nenhuma resposta com estes filtros'),
      h('p', 'Tire ou troque algum filtro, ou escolha outro período.')),
    acoesDaTabela(null).raiz);
    return;
  }
  const totais = h('dl.totais.totais-grandes', { 'data-totais': '' }, [
    ['Resolvidas', t.resolvidas], ['Acertos', t.acertos], ['Erros', t.erros], ['Matérias', t.materias],
    ...(t.feitas ? [['Discursivas feitas', t.feitas]] : []), ...(t.anuladas ? [['Anuladas', t.anuladas]] : []),
  ].map(([r, v]) => h('div', h('dt.apoio', r), h('dd.numeros', { 'data-total': r }, numero(v)))));
  if (vazio) {
    trocar(area, totais, h('p.apoio', { role: 'status' }, 'Nenhuma resposta neste período. Os gráficos aparecem quando houver respostas.'));
    return;
  }
  const ampliar = botao('Ampliar a teia', () => caixa({
    titulo: 'Teia de acerto por matéria', largo: true,
    corpo: [teia(d.linhas, { grande: true }), tabelaDaTeia(d.linhas)],
    acoes: [{ texto: 'Fechar', valor: null }],
  }), { tipo: 'pequeno', disabled: d.linhas.filter((l) => l.resolvidas).length < 3 });
  trocar(area,
    totais,
    h('div.graficos-do-desempenho',
      h('section.folha.pilha', { 'aria-label': 'Acerto geral' }, acertoGeral({ ...t, pontuacao: d.pontuacao }),
        d.pontuacao === 'liquida' && h('p.apoio', 'Líquida: acertos menos erros, dividido pelas resolvidas. Pode ficar negativa.')),
      h('section.folha.pilha', { 'aria-label': 'Teia por matéria' }, h('div.linha.entre', h('h2', 'Por matéria'), ampliar), teia(d.linhas), tabelaDaTeia(d.linhas))),
    tabelaDoDesempenho(d));
}

const tabelaDaTeia = (linhas) => tabelaEquivalente('Acerto por matéria', ['Matéria', 'Resolvidas', 'Percentual'],
  linhas.filter((l) => l.resolvidas).map((l) => [l.nome, numero(l.resolvidas), porcento(l.percentual)]));

function tabelaDoDesempenho(d) {
  const colunas = { grafico: true, texto: true, peso: false };
  let ordem = 'indice';
  const abertas = new Set();
  const marcadas = new Map(); // no -> linha (matéria ou assunto)
  const acoes = acoesDaTabela(d, marcadas);
  const corpo = h('tbody');
  const cabeca = h('thead');
  const somas = acoes.somas;

  const ordenar = (lista) => {
    if (ordem === 'indice') return lista;
    const sinal = ordem === 'fortes' ? -1 : 1;
    return [...lista].sort((a, b) => (a.percentual === null) - (b.percentual === null) || sinal * ((a.percentual ?? 0) - (b.percentual ?? 0)));
  };

  function marcar(linha, materia, sim) {
    if (sim) marcadas.set(linha.no, { ...linha, materia: materia.nome, assunto: linha === materia ? '' : linha.nome, eMateria: linha === materia });
    else marcadas.delete(linha.no);
    if (linha === materia) for (const a of materia.assuntos) marcadas.delete(a.no); // a matéria inteira já leva os assuntos
    desenharTabela();
  }

  function celulas(linha) {
    return [
      h('td.numeros', numero(linha.resolvidas)), h('td.numeros', numero(linha.acertos)), h('td.numeros', numero(linha.erros)),
      colunas.texto && h('td.numeros', { 'data-percentual': '' }, porcento(linha.percentual)),
      colunas.grafico && h('td', miniBarra(linha)),
      colunas.peso && h('td.numeros', linha.peso ?? ''),
    ];
  }

  function desenharTabela() {
    trocar(cabeca, h('tr', h('th', h('span.so-leitor', 'Marcar')), h('th', { scope: 'col' }, 'Matéria ou assunto'),
      h('th', { scope: 'col' }, 'Resolvidas'), h('th', { scope: 'col' }, 'Acertos'), h('th', { scope: 'col' }, 'Erros'),
      colunas.texto && h('th', { scope: 'col' }, 'Percentual'), colunas.grafico && h('th', { scope: 'col' }, 'Gráfico'),
      colunas.peso && h('th', { scope: 'col' }, 'Peso')));
    trocar(corpo, ordenar(d.linhas).map((m) => {
      const aberta = abertas.has(m.no);
      const caixaDaMateria = h('input', { type: 'checkbox', checked: marcadas.has(m.no), 'aria-label': `Marcar ${m.nome}`, onchange: (e) => marcar(m, m, e.target.checked) });
      const expandir = m.assuntos.length > 0 && botao(aberta ? '−' : '+', () => { if (aberta) abertas.delete(m.no); else abertas.add(m.no); desenharTabela(); },
        { tipo: 'pequeno discreto ramo', 'aria-expanded': String(aberta), 'aria-label': `${aberta ? 'Fechar' : 'Mostrar'} os assuntos de ${m.nome}` });
      return [
        h('tr', { 'data-materia': m.nome }, h('td', caixaDaMateria), h('th', { scope: 'row' }, h('div.linha.junta', expandir, m.nome)), celulas(m)),
        aberta && ordenar(m.assuntos).map((a) => h('tr.assunto-da-tabela', { 'data-assunto': a.nome },
          h('td', h('input', { type: 'checkbox', checked: marcadas.has(m.no) || marcadas.has(a.no), disabled: marcadas.has(m.no), 'aria-label': `Marcar ${a.nome}`, onchange: (e) => marcar(a, m, e.target.checked) })),
          h('th.recuado', { scope: 'row' }, a.nome), celulas(a))),
      ];
    }));
    acoes.atualizar();
  }

  const escolherColunas = h('fieldset.linha.colunas-da-tabela', h('legend.rotulo', 'Colunas'),
    [['grafico', 'Gráfico'], ['texto', 'Texto'], ['peso', 'Peso']].map(([c, nome]) => opcao('checkbox', nome, {
      checked: colunas[c], onchange: (e) => { colunas[c] = e.target.checked; desenharTabela(); },
    })));
  const secao = h('section.folha.pilha', { 'aria-labelledby': 'titulo-da-tabela' },
    h('div.linha.entre', h('h2', { id: 'titulo-da-tabela' }, 'Matérias e assuntos'),
      h('div.linha', campo('Ordem', selecao([['indice', 'Índice'], ['fortes', 'Pontos fortes'], ['fracos', 'Pontos fracos']], ordem, (v) => { ordem = v; desenharTabela(); })), escolherColunas)),
    h('div.rolavel', listaNoCelular(h('table.tabela.tabela-do-desempenho', cabeca, corpo))),
    somas, acoes.raiz);
  desenharTabela();
  return secao;
}

function miniBarra(linha) {
  const trilho = h('span.trilho-da-barra.mini', { 'aria-hidden': 'true' });
  const total = linha.acertos + linha.erros;
  if (total) {
    const certa = h('span.barra-deitada.serie-1'); certa.style.width = `${(100 * linha.acertos) / total}%`;
    const errada = h('span.barra-deitada.serie-2'); errada.style.width = `${(100 * linha.erros) / total}%`;
    trilho.append(certa, errada);
  }
  return trilho;
}

/** Soma da seleção e as ações: usar como filtro, criar caderno (todas ou erradas) e exportar. */
function acoesDaTabela(d, marcadas = new Map()) {
  const somas = h('p.somas-da-selecao', { role: 'status', 'data-somas': '' });
  const usar = botao('Usar como filtro', () => usarComoFiltro(marcadas));
  const todas = botao('Criar caderno com todas', () => criarCaderno(marcadas, 'todas'));
  const erradas = botao('Criar caderno com as erradas', () => criarCaderno(marcadas, 'erradas'));
  const exportar = botao('Exportar para planilha', () => exportarPlanilha(marcadas));
  const motivo = h('p.apoio', 'Marque uma ou mais linhas da tabela para usar as ações.');
  function atualizar() {
    const lista = [...marcadas.values()];
    const soma = (campo) => lista.reduce((n, l) => n + l[campo], 0);
    somas.textContent = `Marcadas: ${resolvidas(soma('resolvidas'))}, ${contar(soma('acertos'), 'acerto', 'acertos')}, ${contar(soma('erros'), 'erro', 'erros')}.`;
    for (const b of [usar, todas, erradas, exportar]) b.disabled = lista.length === 0;
    erradas.disabled ||= soma('erros') === 0;
    motivo.hidden = lista.length > 0;
  }
  atualizar();
  return { raiz: h('div.pilha.junta', h('div.linha.acoes-da-tabela', usar, todas, erradas, exportar), motivo), somas, atualizar };
}

async function usarComoFiltro(marcadas) {
  // A linha "Sem assunto" (número negativo) vira a matéria inteira: o filtro de questões não separa as duas.
  const semAssunto = [...marcadas.keys()].some((n) => n < 0);
  const nos = [...new Set([...marcadas.keys()].filter((n) => n).map(Math.abs))];
  const semMateria = marcadas.has(0);
  if (!nos.length) { avisar('O filtro de questões não tem a opção "sem matéria". Marque uma matéria ou um assunto.'); return; }
  const ok = await confirmar('Usar como filtro', [
    'O filtro de questões vai abrir só com a matéria ou o assunto marcado.',
    'Período, banca, pasta e dificuldade não acompanham.',
    ...(semMateria ? ['A linha "Sem matéria" fica de fora: o filtro não tem essa opção.'] : []),
    ...(semAssunto ? ['A linha "Sem assunto" entra como a matéria inteira: o filtro não separa as duas.'] : []),
  ], 'Abrir o filtro');
  if (ok) location.hash = `#/filtro?nos=${nos.join(',')}`;
}

async function criarCaderno(marcadas, quais) {
  const nos = [...marcadas.keys()];
  const nomes = [...marcadas.values()].map((l) => l.assunto || l.materia);
  const feitos = await caixaDeCriar({
    titulo: quais === 'erradas' ? 'Caderno com as erradas' : 'Caderno com todas',
    nome: `${quais === 'erradas' ? 'Erradas' : 'Revisão'}: ${nomes.join(', ')}`.slice(0, 120),
    comSemResolvidas: false, comOrganizacao: false, comQuantidade: false,
    apoio: 'Cada questão entra uma vez, mesmo que tenha sido respondida mais de uma vez. Por isso o caderno pode ter menos questões do que a tabela mostra. Ele nasce sem respostas.',
    previa: async () => (await api('POST', '/api/estatisticas/caderno/previa', { recorte, nos, quais }, { quieto: true })).questoes,
    gerar: async (dados) => [(await api('POST', '/api/estatisticas/caderno', { recorte, nos, quais, nome: dados.nome, pasta: dados.pasta })).caderno],
  });
  if (feitos?.length) location.hash = `#/caderno/${feitos[0]}`;
}

async function exportarPlanilha(marcadas) {
  const linhas = [...marcadas.values()].map((l) => ({ materia: l.materia, assunto: l.assunto, resolvidas: l.resolvidas, acertos: l.acertos, erros: l.erros, percentual: l.percentual }));
  const r = await tentar(() => api('POST', '/api/estatisticas/planilha', { linhas }));
  if (!r) return;
  const ligacao = h('a', { href: '/api/estatisticas/planilha', download: '' });
  document.body.append(ligacao);
  ligacao.click();
  ligacao.remove();
  avisar('Planilha pronta, na pasta de downloads.');
}

// Evolução

async function evolucao(area) {
  const { dias } = await api('POST', '/api/estatisticas/evolucao', { recorte }, { quieto: true });
  if (!dias.length || dias.every((d) => !d.resolvidas)) {
    trocar(area, h('div.vazio.folha', { role: 'status', 'data-sem-resultado': '' }, h('h2', temFiltro() ? 'Nenhuma resposta com estes filtros' : 'Nenhuma resposta neste período'),
      h('p', 'Os dias aparecem aqui quando houver respostas.')));
    return;
  }
  const lugar = h('div');
  const desenharLinha = () => trocar(lugar, linhaDoTempo(dias, modoDaEvolucao));
  desenharLinha();
  trocar(area,
    h('section.folha.pilha', { 'aria-labelledby': 'titulo-acertos-erros' },
      h('div.linha.entre', h('h2', { id: 'titulo-acertos-erros' }, 'Acertos e erros por dia'),
        campo('Mostrar', selecao([['numero', 'Número de respostas'], ['percentual', 'Percentual de acerto']], modoDaEvolucao, (v) => { modoDaEvolucao = v; desenharLinha(); }))),
      lugar),
    h('section.folha.pilha', { 'aria-labelledby': 'titulo-total-por-dia' }, h('h2', { id: 'titulo-total-por-dia' }, 'Total resolvido por dia'), colunas(dias)),
    tabelaEquivalente('Evolução por dia', ['Dia', 'Resolvidas', 'Acertos', 'Erros', 'Percentual'],
      dias.map((x) => [diaLongo(x.dia), numero(x.resolvidas), numero(x.acertos), numero(x.erros), porcento(x.percentual)])));
}

// Atividades

async function atividades(area) {
  const a = await api('POST', '/api/estatisticas/atividades', { recorte }, { quieto: true });
  if (!a.linhas.length) {
    trocar(area, h('div.vazio.folha', { role: 'status', 'data-sem-resultado': '' }, h('h2', temFiltro() ? 'Nenhuma resposta com estes filtros' : 'Nenhuma resposta neste período'),
      h('p', 'Aqui aparece como o seu esforço se divide entre as matérias.')));
    return;
  }
  const lugar = h('div');
  const desenhar = () => {
    const lista = [...a.linhas].sort((x, y) => (ordemDasAtividades === 'crescente' ? x.total - y.total : y.total - x.total) || x.ordem - y.ordem);
    trocar(lugar, barras(lista, { rotulo: (l) => `${numero(l.total)} · ${porcento(l.parte, 0)}` }),
      tabelaEquivalente('Respostas por matéria', ['Matéria', 'Respostas', 'Parte do total'], lista.map((l) => [l.nome, numero(l.total), porcento(l.parte)])));
  };
  desenhar();
  trocar(area, h('section.folha.pilha', { 'aria-labelledby': 'titulo-atividades' },
    h('div.linha.entre', h('div', h('h2', { id: 'titulo-atividades' }, 'Como o esforço se divide'),
      h('p.apoio', `${contar(a.total, 'resposta', 'respostas')}, contando as discursivas feitas. Aqui não entra acerto.`)),
    campo('Ordem', selecao([['decrescente', 'Mais respondidas primeiro'], ['crescente', 'Menos respondidas primeiro']], ordemDasAtividades, (v) => { ordemDasAtividades = v; desenhar(); }))),
    lugar));
}

// Configuração

async function configuracao(conteudo) {
  const c = await api('GET', '/api/estatisticas/configuracao');
  const grupo = (titulo, chave, opcoes, apoio) => h('fieldset.pilha.junta', h('legend.rotulo', titulo), apoio && h('p.apoio', apoio),
    h('div.pilha.junta', opcoes.map(([valor, texto]) => opcao('radio', texto, {
      name: chave, value: valor, checked: c[chave] === valor,
      onchange: () => tentar(async () => { await api('PUT', '/api/estatisticas/configuracao', { [chave]: valor }); avisar('Guardado. Toda a área de estatísticas já usa a escolha nova.'); }),
    }))));
  const pesos = c.materias.map((m) => ({
    m,
    peso: h('input', { type: 'number', min: 0, max: 10, step: 1, inputmode: 'numeric', value: m.peso, id: `peso-${m.no}`, 'aria-label': `Peso de ${m.nome}` }),
    visivel: h('input', { type: 'checkbox', checked: !m.oculta, 'aria-label': `Mostrar ${m.nome} nas estatísticas` }),
  }));
  const salvar = botao('Salvar pesos e visibilidade', async () => {
    for (const p of pesos) {
      const v = Number(p.peso.value);
      if (p.peso.value === '' || !Number.isInteger(v) || v < 0 || v > 10) {
        p.peso.setAttribute('aria-invalid', 'true');
        p.peso.focus();
        avisar(`O peso de ${p.m.nome} precisa ser um número inteiro de 0 a 10.`);
        return;
      }
      p.peso.removeAttribute('aria-invalid');
    }
    const r = await tentar(() => api('PUT', '/api/estatisticas/configuracao', { materias: pesos.map((p) => ({ no: p.m.no, peso: Number(p.peso.value), oculta: !p.visivel.checked })) }));
    if (r) avisar('Pesos e visibilidade guardados.');
  }, { tipo: 'principal' });

  trocar(conteudo,
    h('section.folha.pilha.largura-leitura', { 'aria-labelledby': 'titulo-calculo' }, h('h2', { id: 'titulo-calculo' }, 'Cálculo'),
      grupo('Pontuação', 'pontuacao', [['normal', 'Normal: acertos ÷ resolvidas'], ['liquida', 'Líquida: (acertos − erros) ÷ resolvidas']],
        'Na líquida, cada erro desconta um acerto, e o resultado pode ficar negativo.'),
      grupo('Contagem', 'contagem', [['todas', 'Todas as respostas'], ['ultima', 'Só a última resposta de cada questão']],
        'Em "todas", uma questão respondida duas vezes conta duas vezes.')),
    h('section.folha.pilha.largura-leitura', { 'aria-labelledby': 'titulo-pesos' }, h('h2', { id: 'titulo-pesos' }, 'Pesos e visibilidade das matérias'),
      h('p.apoio', 'O peso vai de 0 a 10 e muda o acerto geral. Peso 0 tira a matéria do geral. Uma matéria escondida some das outras páginas das estatísticas.'),
      pesos.length ? h('div.rolavel', listaNoCelular(h('table.tabela', h('thead', h('tr', h('th', { scope: 'col' }, 'Matéria'), h('th', { scope: 'col' }, 'Peso'), h('th', { scope: 'col' }, 'Mostrar'))),
        h('tbody', pesos.map((p) => h('tr', h('th', { scope: 'row' }, p.m.nome), h('td', p.peso), h('td', p.visivel))))))) : h('p.apoio', 'Ainda não há matérias na árvore.'),
      pesos.length > 0 && h('div.linha', salvar)),
    await apagarHistorico(() => configuracao(conteudo)));
}

async function apagarHistorico(recarregar) {
  const d = await api('POST', '/api/estatisticas/desempenho', { recorte: { periodo: 'tudo' } });
  const marcados = new Set();
  const lista = h('ul.lista-de-escolha');
  const apagar = botao('Apagar o histórico marcado', () => confirmarApagar(), { tipo: 'perigo', disabled: true });
  function desenhar() {
    trocar(lista, d.linhas.map((m) => h('li',
      h('label.opcao', h('input', { type: 'checkbox', checked: marcados.has(m.no), onchange: (e) => { if (e.target.checked) { marcados.add(m.no); m.assuntos.forEach((a) => marcados.delete(a.no)); } else marcados.delete(m.no); desenhar(); } }),
        h('span', m.nome, h('span.apoio.nivel', resolvidas(m.resolvidas + m.feitas + m.anuladas)))),
      m.assuntos.length > 0 && h('ul', m.assuntos.map((a) => h('li.recuado', h('label.opcao',
        h('input', { type: 'checkbox', checked: marcados.has(m.no) || marcados.has(a.no), disabled: marcados.has(m.no), onchange: (e) => { if (e.target.checked) marcados.add(a.no); else marcados.delete(a.no); desenhar(); } }),
        h('span', a.nome))))))));
    apagar.disabled = marcados.size === 0;
  }
  desenhar();

  async function confirmarApagar() {
    const nos = [...marcados];
    const previa = await tentar(() => api('POST', '/api/estatisticas/apagar/previa', { nos }));
    if (!previa) return;
    if (!previa.respostas) { avisar('Nada para apagar: as linhas marcadas não têm respostas.'); return; }
    // D27: oferece uma cópia de segurança antes.
    const antes = await caixa({
      titulo: 'Fazer uma cópia antes?',
      corpo: [h('p', `Vão ser apagadas ${contar(previa.respostas, 'resposta', 'respostas')}, sem volta.`),
        h('p', 'Uma cópia de segurança feita agora permite recuperar o histórico depois, restaurando a cópia.')],
      acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Seguir sem cópia', valor: 'sem' }, { texto: 'Fazer a cópia e seguir', tipo: 'principal', valor: 'copia' }],
    });
    if (!antes) return;
    if (antes === 'copia') {
      const pedido = await tentar(() => api('POST', '/api/copia'));
      if (!pedido) return;
      const barra = andamento('Copiando');
      lugarDaCopia.replaceChildren(barra.caixa);
      try { await acompanhar(pedido.tarefa, barra.atualizar); avisar('Cópia feita e conferida.'); } catch (erro) { await mostrarErro(erro); lugarDaCopia.replaceChildren(); return; }
      lugarDaCopia.replaceChildren();
    }
    const palavra = await confirmarDigitando({
      titulo: 'Apagar o histórico',
      corpo: h('p', `Vão ser apagadas ${contar(previa.respostas, 'resposta', 'respostas')} das linhas marcadas. Os cadernos continuam, com essas questões sem resposta. Não tem volta.`),
      palavra: 'APAGAR', texto: 'Apagar',
    });
    if (!palavra) return;
    const r = await tentar(() => api('POST', '/api/estatisticas/apagar', { nos, confirmacao: palavra }));
    if (!r) return;
    avisar(`${contar(r.apagadas, 'resposta apagada', 'respostas apagadas')}.`);
    await recarregar();
  }
  const lugarDaCopia = h('div');
  return h('section.folha.pilha.largura-leitura', { 'aria-labelledby': 'titulo-apagar' }, h('h2', { id: 'titulo-apagar' }, 'Apagar histórico'),
    h('p.apoio', 'Apaga as respostas das matérias e dos assuntos marcados, em qualquer caderno e fora deles. Zerar um caderno não apaga nada daqui; isto apaga.'),
    d.linhas.length ? lista : h('p.apoio', 'Ainda não há respostas.'),
    d.linhas.length > 0 && h('div.linha', apagar), lugarDaCopia);
}
