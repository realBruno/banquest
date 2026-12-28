// Raio-X da banca: o que mais cai nas provas que estão no programa, por matéria e assunto e ano a ano,
// com o acerto do usuário ao lado e um caderno a um clique.

import { api, avisar, botao, caixa, campo, contar, h, listaNoCelular, mostrarErro, numero, questoes, selecao, tentar, trocar, usarAtalhos } from '../base.js';
import { icone } from '../icones.js';
import { campoComLista } from '../pecas/campo-com-lista.js';
import { campoDePasta } from '../pecas/destino.js';
import { porcento } from '../pecas/graficos.js';

let recorte = null; // vale enquanto o programa está aberto
let ordem = 'questoes';
let modo = 'materias';
const QUANTAS_DE_INICIO = 15;

const ORDENS = [['questoes', 'Mais questões'], ['provas', 'Em mais provas'], ['acerto', 'Meu menor acerto']];

function ordenar(linhas) {
  const por = {
    questoes: (a, b) => b.questoes - a.questoes,
    provas: (a, b) => b.provas - a.provas || b.questoes - a.questoes,
    acerto: (a, b) => (a.acerto ?? 999) - (b.acerto ?? 999) || b.questoes - a.questoes,
  }[ordem];
  return [...linhas].sort(por);
}

export async function abrir(raiz) {
  usarAtalhos([]);
  const { bancas, quais } = await api('GET', '/api/raio-x/valores');
  if (!bancas.length) {
    trocar(raiz, h('div.cabeca', h('div', h('h1', 'Raio-X da banca'))),
      h('div.vazio.folha', h('h2', 'Ainda não há provas'), h('p', 'O raio-X conta o que cai nas provas que estão no programa. Importe a primeira para começar.'), h('a.botao.principal', { href: '#/importar' }, 'Importar uma prova')));
    return undefined;
  }
  recorte ??= { banca: bancas[0].nome, cargo: '', orgao: '', de: null, ate: null };
  if (recorte.banca && !bancas.some((b) => b.nome === recorte.banca)) recorte.banca = bancas[0].nome;
  const anos = [];
  for (let a = Math.max(...bancas.map((b) => b.ate)); a >= Math.min(...bancas.map((b) => b.de)); a -= 1) anos.push(a);
  let dados = null;
  let vez = 0;
  let todas = false;
  const abertas = new Set();

  // Cargo e órgão: dá para escolher na lista, que segue a banca e os anos, ou digitar um trecho.
  const porNome = (chave, rotulo, dica) => campoComLista({
    rotulo, dica, valor: recorte[chave], exato: recorte[`${chave}_exato`],
    pedir: (trecho) => api('POST', '/api/raio-x/nomes', { campo: chave, trecho, recorte }, { quieto: true }),
    aoMudar: (valor, exato) => { recorte[chave] = valor; recorte[`${chave}_exato`] = exato; carregar(); },
  });
  const listaDeAnos = (chave, texto) => selecao([['', texto], ...anos.map((a) => [a, a])], recorte[chave] ?? '', (v) => { recorte[chave] = v ? Number(v) : null; carregar(); });
  const filtros = h('form.linha.filtros-do-raio-x', { onsubmit: (e) => e.preventDefault() },
    campo('Banca', selecao([['', 'Todas as bancas'], ...bancas.map((b) => [b.nome, `${b.nome} (${numero(b.provas)} ${b.provas === 1 ? 'prova' : 'provas'})`])], recorte.banca, (v) => { recorte.banca = v; carregar(); })),
    porNome('cargo', 'Cargo', 'Escolha ou digite'), porNome('orgao', 'Órgão', 'Escolha ou digite'),
    campo('De', listaDeAnos('de', 'Início')), campo('Até', listaDeAnos('ate', 'Hoje')));
  const area = h('div', { 'aria-live': 'polite', 'data-raio-x': '' });

  async function carregar() {
    const minha = ++vez;
    area.setAttribute('aria-busy', 'true');
    if (!dados) trocar(area, h('p.apoio', 'Contando as questões…'));
    try {
      const r = await api('POST', '/api/raio-x', recorte);
      if (minha !== vez) return;
      dados = r;
      todas = false;
      abertas.clear();
      desenhar();
    } catch (erro) { if (minha === vez) mostrarErro(erro); } finally { if (minha === vez) area.removeAttribute('aria-busy'); }
  }

  const nomeDoRecorte = () => [recorte.banca || 'Todas as bancas', recorte.cargo, recorte.orgao].filter(Boolean).join(', ');
  const medida = (l) => (ordem === 'provas' ? (100 * l.provas) / dados.provas : l.parte);

  function linhaDaMateria(l, maximo, dentroDe = null) {
    const parte = medida(l);
    const barra = h('span.barra-deitada.serie-1');
    barra.style.width = `${Math.max(0.5, (100 * parte) / maximo)}%`;
    const abre = !dentroDe && l.assuntos.length > 0;
    const aberta = abertas.has(l.id);
    const nome = abre
      ? h('button.abrir-materia', { type: 'button', 'aria-expanded': String(aberta), onclick: () => { if (aberta) abertas.delete(l.id); else abertas.add(l.id); desenharLista(); lista.querySelector(`[data-no="${l.id}"] .abrir-materia`)?.focus(); } }, icone('proxima'), h('span', l.nome))
      : h('span.sem-abrir', l.nome);
    return h('li.linha-do-raio-x', { classe: dentroDe ? 'assunto' : '', 'data-no': l.id },
      h('div.nome-do-raio-x', nome),
      h('span.trilho-da-barra', { 'aria-hidden': 'true' }, barra),
      h('strong.numeros.parte-do-raio-x', porcento(parte, 1)),
      h('span.detalhe-do-raio-x', `${questoes(l.questoes)} · em ${numero(l.provas)} de ${numero(dados.provas)} provas · ${l.por_prova.toLocaleString('pt-BR')} por prova`),
      h('span.meu-acerto.numeros', { 'data-acerto': '' }, l.acerto === null ? (dados.linhas.some((x) => x.acerto !== null) && h('span.apoio', 'sem respostas')) : [`${porcento(l.acerto, 0)}`, h('span.apoio', ` em ${numero(l.respostas)}`)]),
      l.id ? botao('Caderno', () => criarCaderno(l), { tipo: 'pequeno', 'aria-label': `Criar caderno de ${l.nome}` }) : h('span'));
  }

  const lista = h('ul.raio-x', { 'aria-label': 'Matérias' });
  function desenharLista() {
    const linhas = ordenar(dados.linhas);
    const visiveis = todas ? linhas : linhas.slice(0, QUANTAS_DE_INICIO);
    const maximo = Math.max(0.1, ...linhas.map(medida));
    trocar(lista, visiveis.map((l) => {
      const linha = linhaDaMateria(l, maximo);
      if (abertas.has(l.id)) {
        const daMateria = ordenar(l.assuntos);
        linha.append(h('ul.raio-x.assuntos-do-raio-x', { 'aria-label': `Assuntos de ${l.nome}` },
          daMateria.map((a) => linhaDaMateria(a, Math.max(0.1, ...daMateria.map(medida)), l))));
      }
      return linha;
    }));
  }

  function tabelaPorAno() {
    const linhas = ordenar(dados.linhas).slice(0, todas ? undefined : QUANTAS_DE_INICIO);
    const maximo = Math.max(1, ...linhas.flatMap((l) => l.anos));
    const celula = (v) => {
      const td = h('td.numeros', v ? porcento(v, v < 10 ? 1 : 0) : '—');
      if (v) td.style.setProperty('--forca', `${Math.round(6 + (44 * v) / maximo)}%`);
      return td;
    };
    return [h('p.apoio', 'De cada 100 questões do ano, quantas foram da matéria. Quanto mais forte a cor, mais caiu.'),
      h('div.rolavel', { tabindex: 0, role: 'region', 'aria-label': 'Matérias por ano' }, listaNoCelular(h('table.tabela.por-ano', h('caption.so-leitor', 'Percentual das questões de cada ano, por matéria'),
        h('thead', h('tr', h('th', { scope: 'col' }, 'Matéria'), dados.anos.map((a) => h('th.numeros', { scope: 'col', title: questoes(a.questoes) }, a.ano)))),
        h('tbody', linhas.map((l) => h('tr', h('th', { scope: 'row' }, l.nome), l.anos.map(celula)))),
        h('tfoot', h('tr', h('th', { scope: 'row' }, 'Questões no ano'), dados.anos.map((a) => h('td.numeros', numero(a.questoes))))))))];
  }

  function desenhar() {
    if (!dados.questoes) {
      trocar(area, h('div.vazio.folha', { 'data-vazio': '' }, h('h2', 'Nenhuma prova com este recorte'), h('p', 'Tente menos palavras no cargo ou no órgão, ou outros anos.')));
      return;
    }
    const temAssunto = Math.round((100 * dados.com_assunto) / dados.questoes);
    const resto = dados.linhas.length - QUANTAS_DE_INICIO;
    const conteudo = modo === 'materias' ? lista : h('div.pilha', tabelaPorAno());
    trocar(area,
      h('dl.totais.totais-grandes', [['Provas', numero(dados.provas)], ['Questões', numero(dados.questoes)], ['Por prova', dados.por_prova.toLocaleString('pt-BR')],
        ['Anos', dados.de === dados.ate ? dados.de : `${dados.de} a ${dados.ate}`]].map(([t, v]) => h('div', h('dt.apoio', t), h('dd', { 'data-numero': t }, v)))),
      dados.provas < 5 && h('p.faixa.atencao', `São só ${contar(dados.provas, 'prova', 'provas')}: os percentuais mudam muito com poucas provas.`),
      h('section.folha.pilha', { 'aria-label': 'O que cai' },
        h('div.linha.entre',
          h('h2', modo === 'materias' ? 'O que mais cai' : 'Ano a ano'),
          h('div.linha.controles-do-raio-x',
            campo('Ordem', selecao(ORDENS, ordem, (v) => { ordem = v; desenhar(); })),
            campo('Mostrar', selecao([['materias', 'Matérias e assuntos'], ['anos', 'Ano a ano']], modo, (v) => { modo = v; desenhar(); })),
            h('div.campo', h('span.rotulo', { 'aria-hidden': 'true' }, ' '), botao('Caderno com tudo', () => criarCaderno(null))))),
        conteudo,
        resto > 0 && botao(todas ? 'Mostrar menos' : `Mostrar mais ${numero(resto)} matérias`, () => { todas = !todas; desenhar(); }, { tipo: 'discreto', 'data-mais-materias': '' })),
      h('p.apoio.nota-do-raio-x', `Contam as provas que estão no programa, com cada questão uma vez só. A matéria e o assunto foram dados pelo programa, com base no texto e nos títulos das provas: ${temAssunto}% destas questões têm assunto. Matérias com poucos assuntos na árvore dizem pouco sobre o que cai dentro delas.`));
    if (modo === 'materias') desenharLista();
  }

  async function criarCaderno(linha) {
    const pasta = await campoDePasta();
    const no = linha?.id ?? null;
    const nome = h('input', { type: 'text', maxlength: 120, value: `${linha ? `${linha.nome}: ` : ''}${nomeDoRecorte()}`.slice(0, 120), autocomplete: 'off' });
    const quantidade = h('input', { type: 'number', min: 1, step: 1, inputmode: 'numeric', value: 30 });
    const resumo = h('p', { role: 'status', 'data-resumo': '' });
    let vezDaConta = 0;
    let total = 0;
    const escrever = () => {
      const n = Math.min(total, Math.floor(Number(quantidade.value) || 0));
      resumo.textContent = total ? `O caderno vai ter ${questoes(n)}, sorteadas entre ${numero(total)}.` : 'Nenhuma questão com esta escolha.';
      const criar = resumo.closest('dialog')?.querySelector('[data-acao="criar"]');
      if (criar) criar.disabled = n < 1;
    };
    const contarQuantas = async () => {
      const minha = ++vezDaConta;
      const r = await tentar(() => api('POST', '/api/raio-x/quantas', { recorte, no, quais: escolha.value }, { quieto: true }));
      if (r && minha === vezDaConta) { total = r.total; escrever(); }
    };
    const escolha = selecao(Object.entries(quais), 'nao_resolvidas', contarQuantas);
    quantidade.addEventListener('input', escrever);
    let feito = null;
    await caixa({
      titulo: linha ? `Caderno de ${linha.nome}` : 'Caderno com tudo do recorte',
      corpo: [campo('Quais questões', escolha), campo('Quantas', quantidade), resumo, campo('Nome do caderno', nome), pasta.campo],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Criar e abrir', tipo: 'principal', valor: 'criar',
        antes: async () => {
          if (!nome.value.trim()) { nome.setAttribute('aria-invalid', 'true'); nome.focus(); return false; }
          feito = await api('POST', '/api/raio-x/caderno', { recorte, no, quais: escolha.value, quantidade: Math.floor(Number(quantidade.value) || 0), nome: nome.value, pasta: pasta.ler() });
          return true;
        },
      }],
      aoAbrir: () => { contarQuantas(); quantidade.focus(); quantidade.select(); },
    });
    if (feito) { avisar(`Caderno criado com ${questoes(feito.questoes)}.`); location.hash = `#/caderno/${feito.caderno}`; }
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Raio-X da banca'), h('p', 'O que mais cai, contado nas provas que você tem.'))),
    h('section.folha.escolhas-do-raio-x', { 'aria-label': 'Escolher as provas' }, filtros),
    area);
  // A página aparece logo; a conta das bancas grandes chega em seguida.
  await Promise.race([carregar(), new Promise((r) => { setTimeout(r, 200); })]);
  return undefined;
}
