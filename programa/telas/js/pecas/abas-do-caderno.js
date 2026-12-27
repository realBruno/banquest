// As abas do caderno, menos a de questões: índice, estatísticas, gabarito, configurações e impressão.

import {
  api, avisar, botao, caixa, campo, confirmar, contar, dataHora, emOrdem, formatar, h, mostrarErro, numero, opcao, questoes,
  selecao, tentar, trocar, listaNoCelular,
} from '../base.js';
import { comemorar } from './comemoracao.js';
import { ORGANIZACOES } from './criar-caderno.js';
import { campoDePasta } from './destino.js';
import { LETRAS, preenchidas, respostaPorExtenso } from './questao.js';
import { porcento, tempoEscrito } from './resolver.js';

const Q = 0; const E = 1; const M = 2; const F = 3; const A = 4; const T = 5;
const SITUACOES = {
  certa: ['✓', 'Acerto'], errada: ['✗', 'Erro'], feita: ['✓', 'Feita'], anulada: ['—', 'Anulada'], sem_gabarito: ['—', 'Sem gabarito'], nao: ['○', 'Não resolvida'],
};
const situacao = (estado) => h('span.situacao-da-questao', { classe: estado }, h('span', { 'aria-hidden': 'true' }, SITUACOES[estado][0]), ' ', SITUACOES[estado][1]);

export async function abrirAba(nome, opcoes) {
  return { indice, estatisticas, gabarito, configuracoes, impressao }[nome](opcoes);
}

/** Nome e pasta para um caderno novo. Devolve o número dele, ou null. */
async function novoCaderno({ titulo, nome, extra = [], quantas, gerar }) {
  const pasta = await campoDePasta();
  const entrada = h('input', { type: 'text', value: nome, maxlength: 120, autocomplete: 'off' });
  let feito = null;
  await caixa({
    titulo,
    corpo: [campo('Nome do caderno', entrada), pasta.campo, extra,
      quantas !== undefined && h('p', { 'data-resumo': '' }, `O caderno vai ter ${questoes(quantas)}.`),
      h('p.apoio', 'O caderno novo começa sem respostas e com o tempo zerado. Favoritas e anotações continuam, porque são da questão.')],
    acoes: [{ texto: 'Cancelar', valor: null }, {
      texto: 'Criar e abrir', tipo: 'principal',
      antes: async () => {
        try { feito = await gerar({ nome: entrada.value, pasta: pasta.ler() }); return true; } catch (erro) { await mostrarErro(erro); return false; }
      },
    }],
    aoAbrir: () => { entrada.focus(); entrada.select(); },
  });
  if (feito) location.hash = `#/caderno/${feito}`;
  return feito;
}

// Índice

async function indice({ raiz, caderno, irParaQuestoes }) {
  const organizar = selecao(Object.entries(ORGANIZACOES), caderno.organizacao);
  const ordem = selecao([['data', 'Data (mais nova primeiro)'], ['dificuldade', 'Dificuldade']], caderno.ordem_topico);
  let mostrarQuantidade = false;
  let removendo = false;
  const lista = h('div.indice');

  const grupos = [];
  caderno.topicos.forEach((t, i) => {
    const ultimo = grupos.at(-1);
    // As questões direto na matéria ficam no grupo dela, antes dos assuntos.
    const grupo = t.grupo || (caderno.topicos[i + 1]?.grupo === t.rotulo ? t.rotulo : t.grupo);
    if (!ultimo || ultimo.nome !== grupo) grupos.push({ nome: grupo, topicos: [] });
    grupos.at(-1).topicos.push({ ...t, indice: i });
  });

  function numeros(t) {
    const ul = h('ul.numeros-do-topico');
    for (let n = t.primeira; n < t.primeira + t.quantidade; n += 1) {
      const item = caderno.itens[n - 1];
      ul.append(h('li', h('a', {
        href: `#/caderno/${caderno.id}/questoes?n=${n}`, classe: item[E],
        onclick: (e) => { e.preventDefault(); irParaQuestoes(n); },
        'aria-label': `Questão ${n}, ${SITUACOES[item[E]][1].toLowerCase()}`,
      }, n)));
    }
    return ul;
  }
  function linhaDoTopico(t) {
    const caixaDeMarcar = removendo && h('input', { type: 'checkbox', 'data-topico': t.indice, 'aria-label': `Remover as questões de ${t.rotulo}` });
    const detalhes = h('details.topico', { 'data-topico': t.indice },
      h('summary', caixaDeMarcar, h('span.nome-do-topico', t.grupo && t.rotulo.startsWith(`${t.grupo} › `)
        ? [h('span.so-leitor', `${t.grupo} › `), t.rotulo.slice(t.grupo.length + 3)] : t.rotulo),
        h('span.conta', mostrarQuantidade ? questoes(t.quantidade) : `a partir da ${numero(t.primeira)}`)));
    detalhes.addEventListener('toggle', () => { if (detalhes.open && !detalhes.querySelector('ul')) detalhes.append(h('div.pilha.junta', numeros(t), h('div', botao('Resolver a partir daqui', () => irParaQuestoes(t.primeira), { tipo: 'pequeno' })))); }, { once: false });
    if (caixaDeMarcar) caixaDeMarcar.addEventListener('click', (e) => e.stopPropagation());
    return h('li', detalhes);
  }
  function desenhar() {
    trocar(lista, grupos.map((g) => (g.nome
      ? h('section.grupo-do-indice', h('h3', g.nome), h('ul.lista-do-indice', g.topicos.map(linhaDoTopico)))
      : h('ul.lista-do-indice', g.topicos.map(linhaDoTopico)))));
    trocar(acoesDeRemover, removendo
      ? [h('p.apoio', 'Marque os tópicos cujas questões vão sair do caderno.'), botao('Finalizar', remover, { tipo: 'perigo pequeno' }), botao('Cancelar', () => { removendo = false; desenhar(); }, { tipo: 'pequeno' })]
      : botao('Remover questões', () => { removendo = true; desenhar(); }, { tipo: 'pequeno' }));
  }
  const acoesDeRemover = h('div.linha');

  async function remover() {
    const marcados = [...lista.querySelectorAll('input[data-topico]:checked')].map((c) => Number(c.dataset.topico));
    if (!marcados.length) { avisar('Marque pelo menos um tópico.'); return; }
    const codigos = caderno.itens.filter((i) => marcados.includes(i[T])).map((i) => i[Q]);
    if (codigos.length === caderno.itens.length) { avisar('O caderno precisa de pelo menos uma questão.'); return; }
    if (!await confirmar('Remover estas questões?', `${questoes(codigos.length)} ${codigos.length === 1 ? 'sai deste caderno. Ela continua' : 'saem deste caderno. Elas continuam'} no programa, com o histórico.`, 'Remover', { perigo: true })) return;
    if (await tentar(() => api('POST', `/api/cadernos/${caderno.id}/remover`, { codigos })) === undefined) return;
    avisar(`${questoes(codigos.length)} ${codigos.length === 1 ? 'removida' : 'removidas'} do caderno.`);
    location.replace(`#/caderno/${caderno.id}/indice?r=${Date.now()}`);
  }

  async function reorganizar() {
    if (organizar.value === caderno.organizacao && ordem.value === caderno.ordem_topico) { avisar('O caderno já está assim.'); return; }
    if (!await confirmar('Reorganizar o caderno?', 'Os números das questões mudam. As respostas, favoritas e anotações acompanham cada questão.', 'Reorganizar')) return;
    if (await tentar(() => api('POST', `/api/cadernos/${caderno.id}/organizar`, { organizacao: organizar.value, ordem_topico: ordem.value })) === undefined) return;
    avisar('Caderno reorganizado.');
    location.replace(`#/caderno/${caderno.id}/indice?r=${Date.now()}`);
  }

  const numeroAoLado = h('fieldset.linha', h('legend.rotulo', 'Número ao lado do tópico'),
    opcao('radio', 'Posição da primeira', { name: 'numero-do-topico', checked: true, onchange: () => { mostrarQuantidade = false; desenhar(); } }),
    opcao('radio', 'Quantidade', { name: 'numero-do-topico', onchange: () => { mostrarQuantidade = true; desenhar(); } }));
  trocar(raiz,
    h('section.folha.pilha',
      h('div.linha.alinha-embaixo', campo('Organizar por', organizar), campo('Ordem dentro do tópico', ordem), botao('Reorganizar', reorganizar, { tipo: 'principal' })),
      h('div.linha.entre', numeroAoLado, h('div.linha',
        botao('Expandir tudo', () => lista.querySelectorAll('details').forEach((d) => { d.open = true; }), { tipo: 'pequeno' }),
        botao('Retrair tudo', () => lista.querySelectorAll('details').forEach((d) => { d.open = false; }), { tipo: 'pequeno' }))),
      acoesDeRemover),
    h('section.folha', h('h2', `${contar(caderno.topicos.length, 'tópico', 'tópicos')}, ${questoes(caderno.itens.length)}`), lista));
  desenhar();
}

// Estatísticas

const ZERAVEIS = ['todas', 'resolvidas', 'certas', 'erradas', 'feitas'];
const NOMES_DO_RECORTE = { todas: 'Cópia', resolvidas: 'Resolvidas', certas: 'Acertos', erradas: 'Erros', em_branco: 'Em branco', anuladas: 'Anuladas', favoritas: 'Favoritas', anotadas: 'Anotadas', feitas: 'Discursivas feitas', sem_gabarito: 'Sem gabarito' };

async function estatisticas({ raiz, caderno, relogio, irParaQuestoes }) {
  let base = 'todas';
  let calculo = 'normal';
  let ordemDaTabela = 'indice';
  const corpo = h('div.pilha');

  async function carregar() {
    const e = await api('GET', `/api/cadernos/${caderno.id}/estatisticas?base=${base}&calculo=${calculo}`);
    desenhar(e);
  }

  function desenhar(e) {
    const p = e.placar;
    const linhas = e.linhas.map((l) => {
      const pode = l.quantidade > 0;
      const zeravel = ZERAVEIS.includes(l.recorte);
      return h('tr', { 'data-recorte': l.recorte },
        h('th', { scope: 'row' }, l.rotulo),
        h('td.numeros', numero(l.quantidade)),
        h('td', h('div.linha',
          botao(l.recorte === 'todas' ? 'Copiar sem respostas' : 'Criar caderno', () => criarDoRecorte(l), { tipo: 'pequeno', disabled: !pode, 'aria-label': `Criar caderno: ${l.rotulo.toLowerCase()}` }),
          zeravel && botao('Zerar', () => zerar(l), { tipo: 'pequeno perigo', disabled: !pode, 'aria-label': `Zerar: ${l.rotulo.toLowerCase()}` }))));
    });
    const tempo = Math.floor(relogio ? relogio.base + (relogio.pausado ? 0 : (Date.now() - relogio.desde) / 1000) : e.tempo);
    trocar(corpo,
      h('section.folha.pilha',
        h('div.linha',
          h('fieldset.linha', h('legend.rotulo', 'Base dos percentuais'),
            opcao('radio', 'Todas', { name: 'base', checked: base === 'todas', onchange: () => { base = 'todas'; carregar(); } }),
            opcao('radio', 'Só as resolvidas', { name: 'base', checked: base === 'resolvidas', onchange: () => { base = 'resolvidas'; carregar(); } })),
          h('fieldset.linha', h('legend.rotulo', 'Cálculo'),
            opcao('radio', 'Normal', { name: 'calculo', checked: calculo === 'normal', onchange: () => { calculo = 'normal'; carregar(); } }),
            opcao('radio', 'Líquida (acertos menos erros)', { name: 'calculo', checked: calculo === 'liquida', onchange: () => { calculo = 'liquida'; carregar(); } }))),
        h('dl.totais',
          h('div', h('dt.apoio', 'Pontuação'), h('dd.numeros', { 'data-percentual': '' }, porcento(e.percentual))),
          h('div', h('dt.apoio', 'Tempo no caderno'), h('dd.numeros', tempoEscrito(tempo))),
          h('div', h('dt.apoio', 'Tempo médio por resolvida'), h('dd.numeros', e.tempo_medio === null ? '—' : tempoEscrito(e.tempo_medio)))),
        h('p.apoio', base === 'todas'
          ? `Sobre ${questoes(p.base_todas)} que aceitam resposta. Anuladas, discursivas e questões sem gabarito ficam fora.`
          : `Sobre ${contar(p.resolvidas, 'questão resolvida', 'questões resolvidas')}.`),
        h('div', botao('Zerar o tempo', zerarTempo, { tipo: 'pequeno' }))),
      h('section.folha', h('h2', 'Totais'), h('div.rolavel', listaNoCelular(h('table.totais-do-caderno',
        h('thead', h('tr', h('th', { scope: 'col' }, 'Situação'), h('th.numeros', { scope: 'col' }, 'Questões'), h('th', { scope: 'col' }, 'Ações'))),
        h('tbody', linhas))))),
      tabelaDeMaterias(e));
  }

  function tabelaDeMaterias(e) {
    if (!e.materias.length) return null;
    const ordenar = (lista) => {
      if (ordemDaTabela === 'indice') return lista;
      const sinal = ordemDaTabela === 'fortes' ? -1 : 1;
      return [...lista].sort((a, b) => (a.percentual === null) - (b.percentual === null) || sinal * ((a.percentual ?? 0) - (b.percentual ?? 0)));
    };
    const linha = (l, nivel, filhos = []) => {
      const marcar = h('input', {
        type: 'checkbox', disabled: !l.pode_marcar, 'data-no': l.no ?? '', 'aria-label': `Marcar o tema ${l.rotulo}`,
        title: l.pode_marcar ? undefined : 'Nenhuma questão deste tema foi resolvida ainda.',
      });
      if (filhos.length) marcar.addEventListener('change', () => filhos.forEach((f) => { if (!f.disabled) f.checked = marcar.checked; }));
      return h('tr', { classe: nivel ? 'assunto' : 'materia' },
        h('td', marcar),
        h(nivel ? 'td' : 'th', { scope: nivel ? undefined : 'row' }, l.rotulo),
        h('td.numeros', numero(l.questoes)), h('td.numeros', numero(l.resolvidas)), h('td.numeros', numero(l.certas)), h('td.numeros', numero(l.erradas)),
        h('td.numeros', porcento(l.percentual)));
    };
    const corpoDaTabela = h('tbody');
    for (const m of ordenar(e.materias)) {
      const deDentro = ordenar(m.assuntos).map((a) => linha(a, 1));
      const caixas = deDentro.map((tr) => tr.querySelector('input'));
      const tr = linha(m, 0, caixas);
      corpoDaTabela.append(tr, ...deDentro);
    }
    const ordem = selecao([['indice', 'Ordem do índice'], ['fortes', 'Pontos fortes primeiro'], ['fracos', 'Pontos fracos primeiro']], ordemDaTabela, (v) => { ordemDaTabela = v; desenhar(e); });
    return h('section.folha.pilha',
      h('div.linha.entre', h('h2', 'Por matéria e assunto'), campo('Ordenar', ordem)),
      h('div.rolavel', listaNoCelular(h('table.por-materia',
        h('thead', h('tr', h('th', h('span.so-leitor', 'Marcar')), ...['Matéria e assunto', 'Questões', 'Resolvidas', 'Acertos', 'Erros', 'Pontuação'].map((t, i) => h('th', { scope: 'col', classe: i ? 'numeros' : '' }, t)))),
        corpoDaTabela))),
      h('div.linha', botao('Criar caderno com os temas marcados', () => criarDosTemas(corpoDaTabela), { tipo: 'principal' }),
        h('p.apoio', 'Só dá para marcar um tema depois de resolver alguma questão dele.')));
  }

  async function criarDoRecorte(l) {
    await novoCaderno({
      titulo: l.recorte === 'todas' ? 'Copiar o caderno sem as respostas' : `Caderno: ${l.rotulo.toLowerCase()}`,
      nome: `${NOMES_DO_RECORTE[l.recorte]} de ${caderno.nome}`.slice(0, 120), quantas: l.quantidade,
      gerar: async (d) => (await api('POST', `/api/cadernos/${caderno.id}/recorte`, { recorte: l.recorte, nome: d.nome, pasta: d.pasta })).caderno,
    });
  }

  async function criarDosTemas(tabela) {
    const nos = [...new Set([...tabela.querySelectorAll('input[data-no]:checked')].map((c) => c.dataset.no).filter(Boolean).map(Number))];
    if (!nos.length) { avisar('Marque pelo menos um tema.'); return; }
    const quais = h('fieldset.pilha.junta', h('legend.rotulo', 'Quais questões'),
      opcao('radio', 'Todas as dos temas', { name: 'quais', value: 'todas', checked: true }),
      opcao('radio', 'Só as erradas', { name: 'quais', value: 'erradas' }),
      opcao('radio', 'Só as não resolvidas', { name: 'quais', value: 'nao_resolvidas' }));
    await novoCaderno({
      titulo: 'Caderno com os temas marcados', nome: `Temas de ${caderno.nome}`.slice(0, 120), extra: quais,
      gerar: async (d) => (await api('POST', `/api/cadernos/${caderno.id}/temas`, {
        nos, quais: quais.querySelector('input:checked').value, nome: d.nome, pasta: d.pasta,
      })).caderno,
    });
  }

  async function zerar(l) {
    const texto = l.recorte === 'todas'
      ? 'Todas as respostas e marcações deste caderno serão apagadas dele.'
      : `As respostas deste caderno em “${l.rotulo}” (${questoes(l.quantidade)}) serão apagadas dele.`;
    if (!await confirmar(`Zerar: ${l.rotulo.toLowerCase()}?`, [texto, 'O histórico de cada questão continua: o desempenho dela ainda mostra a resposta antiga.'], 'Zerar', { perigo: true })) return;
    const r = await tentar(() => api('POST', `/api/cadernos/${caderno.id}/zerar`, { recorte: l.recorte }));
    if (!r) return;
    avisar(`${contar(r.zeradas, 'resposta zerada', 'respostas zeradas')} neste caderno.`);
    irParaQuestoes();
  }

  async function zerarTempo() {
    if (!await confirmar('Zerar o tempo?', 'O tempo total do caderno volta a zero.', 'Zerar', { perigo: true })) return;
    if (await tentar(() => api('POST', `/api/cadernos/${caderno.id}/zerar-tempo`, {})) === undefined) return;
    if (relogio) { relogio.base = 0; relogio.desde = Date.now(); }
    await carregar();
  }

  trocar(raiz, corpo);
  await carregar();
}

// Gabarito

async function gabarito({ raiz, caderno, irParaQuestoes }) {
  let dados = await api('GET', `/api/cadernos/${caderno.id}/gabarito`);
  let recorte = 'todas';
  let achados = null;
  let mostrando = 300;
  const marcarEmOrdem = emOrdem();
  const corpo = h('tbody');
  const enviar = botao('', enviarTodas, { tipo: 'principal', 'data-enviar': '' });
  const resumo = h('p.apoio', { role: 'status' });
  const mais = botao('Mostrar mais', () => { mostrando += 300; desenhar(); });
  const RECORTES = { todas: () => true, nao: (l) => l.estado === 'nao', resolvidas: (l) => ['certa', 'errada'].includes(l.estado), certas: (l) => l.estado === 'certa', erradas: (l) => l.estado === 'errada' };

  const marcadas = () => dados.linhas.filter((l) => l.marcada && l.estado === 'nao').length;
  function atualizarEnviar() {
    const n = marcadas();
    trocar(enviar, n ? `Enviar ${contar(n, 'resposta marcada', 'respostas marcadas')}` : 'Enviar respostas');
    enviar.disabled = !n; // nada marcado: desabilitado
  }

  function linha(l) {
    const aberta = l.estado === 'nao' && l.letras.length;
    const alternativas = aberta
      ? h('div.linha.junta', { role: 'group', 'aria-label': `Alternativas da questão ${l.numero}` }, l.letras.map((letra) => h('button.bolha-do-gabarito', {
        type: 'button', 'aria-pressed': String(l.marcada === letra), 'aria-label': `Marcar ${letra} na questão ${l.numero}`,
        onclick: () => marcar(l, letra),
      }, letra)))
      : h('span', l.alternativa ? respostaPorExtenso(l.tipo, l.alternativa, 'valida') : '—');
    return h('tr', { 'data-numero': l.numero, id: `gabarito-${l.numero}` },
      h('td.numeros', h('a', { href: `#/caderno/${caderno.id}/questoes?n=${l.numero}`, onclick: (e) => { e.preventDefault(); irParaQuestoes(l.numero); } }, l.numero)),
      h('td', { 'data-rotulo': 'Resposta' }, alternativas),
      h('td', { 'data-rotulo': 'Situação' }, situacao(l.estado)),
      h('td', { 'data-rotulo': 'Data' }, l.data ? dataHora(l.data) : '—'),
      h('td.numeros', { 'data-rotulo': 'Código' }, l.codigo),
      h('td', { 'data-rotulo': 'Marcas' }, l.favorita && h('span', { title: 'Favorita' }, '★', h('span.so-leitor', 'favorita')), l.anotada && h('span', { title: 'Anotada' }, ' ✎', h('span.so-leitor', 'anotada'))));
  }

  function desenhar() {
    const visiveis = dados.linhas.filter((l) => RECORTES[recorte](l) && (!achados || achados.has(l.numero)));
    trocar(corpo, visiveis.slice(0, mostrando).map(linha));
    mais.hidden = visiveis.length <= mostrando;
    resumo.textContent = `${questoes(visiveis.length)} nesta lista${achados ? ', pela busca' : ''}.`;
    atualizarEnviar();
  }

  function marcar(l, letra) {
    l.marcada = l.marcada === letra ? null : letra;
    const tr = corpo.querySelector(`[data-numero="${l.numero}"]`);
    tr?.querySelectorAll('.bolha-do-gabarito').forEach((b) => b.setAttribute('aria-pressed', String(b.textContent === l.marcada)));
    atualizarEnviar();
    marcarEmOrdem(() => api('PUT', `/api/cadernos/${caderno.id}/questoes/${l.codigo}/marca`, { alternativa: l.marcada }, { quieto: true })).catch(mostrarErro);
  }

  async function enviarTodas() {
    await marcarEmOrdem(() => Promise.resolve());
    const r = await tentar(() => api('POST', `/api/cadernos/${caderno.id}/enviar`, {}));
    if (!r) return;
    dados = await api('GET', `/api/cadernos/${caderno.id}/gabarito`);
    desenhar();
    comemorar(r);
    avisar(`${contar(Object.keys(r.respostas).length, 'resposta enviada', 'respostas enviadas')}.`);
  }

  const irPara = h('input', { type: 'number', min: 1, inputmode: 'numeric', 'aria-label': 'Número da questão' });
  const busca = h('input', { type: 'search', placeholder: 'Palavra ou código', 'aria-label': 'Buscar no caderno' });
  trocar(raiz,
    h('section.folha.pilha',
      h('fieldset.linha', h('legend.rotulo', 'Mostrar'),
        Object.entries({ todas: 'Todas', nao: 'Não resolvidas', resolvidas: 'Resolvidas', certas: 'Acertadas', erradas: 'Erradas' })
          .map(([v, t]) => opcao('radio', t, { name: 'recorte-gabarito', checked: v === recorte, onchange: () => { recorte = v; mostrando = 300; desenhar(); } }))),
      h('div.linha.alinha-embaixo',
        h('form.linha.alinha-embaixo', { onsubmit: (e) => { e.preventDefault(); irParaNumero(); } }, campo('Ir para a questão', irPara), h('button.botao', { type: 'submit' }, 'Ir')),
        h('form.linha.alinha-embaixo', { onsubmit: (e) => { e.preventDefault(); buscar(); } }, campo('Buscar', busca), h('button.botao', { type: 'submit' }, 'Buscar'),
          botao('Limpar', () => { achados = null; busca.value = ''; desenhar(); }, { tipo: 'discreto' })))),
    h('section.folha.pilha',
      h('div.linha.entre', resumo, enviar),
      h('div.rolavel', h('table.vira-lista.gabarito-do-caderno',
        h('thead', h('tr', ['Nº', 'Resposta', 'Situação', 'Data', 'Código', 'Marcas'].map((t, i) => h('th', { scope: 'col', classe: i === 0 || i === 4 ? 'numeros' : '' }, t)))),
        corpo)),
      h('div', mais),
      h('p.apoio', 'As respostas enviadas por aqui entram no histórico sem tempo.')));

  function irParaNumero() {
    const n = Number(irPara.value);
    if (!Number.isInteger(n) || n < 1 || n > dados.linhas.length) { avisar(`Digite um número de 1 a ${numero(dados.linhas.length)}.`); return; }
    recorte = 'todas'; achados = null; mostrando = Math.max(mostrando, n + 50);
    raiz.querySelector('input[name="recorte-gabarito"]').checked = true;
    desenhar();
    const tr = corpo.querySelector(`[data-numero="${n}"]`);
    tr?.scrollIntoView({ block: 'center' });
    tr?.querySelector('a')?.focus();
  }
  async function buscar() {
    if (!busca.value.trim()) { achados = null; desenhar(); return; }
    const r = await tentar(() => api('GET', `/api/cadernos/${caderno.id}/busca?texto=${encodeURIComponent(busca.value)}`));
    if (!r) return;
    achados = new Set(r.numeros);
    mostrando = dados.linhas.length;
    desenhar();
  }
  desenhar();
}

// Configurações

async function configuracoes({ raiz, caderno }) {
  const dados = await api('GET', `/api/cadernos/${caderno.id}/dados`);
  const nome = h('input', { type: 'text', value: dados.nome, maxlength: 120 });
  const mensagem = h('div', { role: 'status', 'data-mensagem': '' });
  const verificacao = h('div.pilha');
  const codigos = h('input', { type: 'text', inputmode: 'numeric', placeholder: 'Por exemplo: 120 121 305' });
  let atalho = dados.atalho;
  const botaoDoAtalho = botao('', trocarAtalho, { 'data-atalho': '' });
  const pasta = await campoDePasta({ valor: dados.pasta });
  const desenharAtalho = () => trocar(botaoDoAtalho, atalho ? 'Tirar o atalho do início' : 'Criar atalho no início');
  desenharAtalho();

  const dizer = (texto, tipo = 'boa') => trocar(mensagem, h('p.faixa', { classe: tipo }, texto));

  async function trocarAtalho() {
    if (await tentar(() => api('POST', `/api/cadernos/${caderno.id}/atalho`, { ligado: !atalho })) === undefined) return;
    atalho = !atalho;
    desenharAtalho();
    avisar(atalho ? `Atalho criado. “${dados.nome}” aparece no início.` : 'Atalho tirado do início.');
  }

  async function verificar() {
    const r = await tentar(() => api('GET', `/api/cadernos/${caderno.id}/verificar`));
    if (!r) return;
    if (!r.entram.length && !r.saem.length) { trocar(verificacao, h('p.faixa', 'Nada mudou: o caderno já tem todas as questões da origem.')); return; }
    trocar(verificacao,
      h('p', h('strong', `${questoes(r.entram.length)} para entrar`), ` e ${questoes(r.saem.length)} para sair. Nada muda até você concluir.`),
      h('div.rolavel', listaNoCelular(h('table',
        h('thead', h('tr', h('th', { scope: 'col' }, 'Matéria'), h('th.numeros', { scope: 'col' }, 'Entram'), h('th.numeros', { scope: 'col' }, 'Saem'))),
        h('tbody', r.por_materia.map((m) => h('tr', h('th', { scope: 'row' }, m.materia), h('td.numeros', numero(m.entram)), h('td.numeros', numero(m.saem)))))))),
      h('div.linha',
        botao('Concluir', async () => {
          const feito = await tentar(() => api('POST', `/api/cadernos/${caderno.id}/verificar`, { entram: r.entram, saem: r.saem }));
          if (!feito) return;
          verificacao.replaceChildren();
          dizer(`Pronto: entraram ${questoes(feito.entraram)} e saíram ${questoes(feito.sairam)}. O caderno tem ${questoes(feito.total)}.`);
        }, { tipo: 'principal' }),
        botao('Cancelar', () => { verificacao.replaceChildren(); dizer('Nada mudou no caderno.', ''); })));
    verificacao.querySelector('strong').scrollIntoView({ block: 'nearest' });
  }

  async function importar() {
    if (!await confirmar('Importar respostas?', [
      'Para cada questão, a resposta mais recente dada fora deste caderno substitui a deste caderno. Um erro pode virar acerto.',
      'A mudança é permanente e altera as estatísticas do caderno.'], 'Importar')) return;
    const r = await tentar(() => api('POST', `/api/cadernos/${caderno.id}/importar-respostas`, {}));
    if (r) dizer(r.importadas ? `${contar(r.importadas, 'resposta importada', 'respostas importadas')}.` : 'Nenhuma resposta para importar: o caderno já tem as mais recentes.');
  }

  async function adicionar() {
    const lista = codigos.value.split(/[\s,;]+/).filter(Boolean);
    if (!lista.length || lista.some((c) => !/^\d+$/.test(c))) { codigos.setAttribute('aria-invalid', 'true'); avisar('Digite só números, separados por espaço.'); return; }
    codigos.removeAttribute('aria-invalid');
    const r = await tentar(() => api('POST', `/api/cadernos/${caderno.id}/adicionar`, { codigos: lista.map(Number) }));
    if (!r) return;
    const partes = [`Entraram ${questoes(r.entraram.length)}.`];
    if (r.ja_estavam.length) partes.push(`Já estavam no caderno: ${r.ja_estavam.join(', ')}.`);
    if (r.nao_existem.length) partes.push(`Estes códigos não existem: ${r.nao_existem.join(', ')}.`);
    dizer(partes.join(' '), r.nao_existem.length ? 'atencao' : 'boa');
    if (r.entraram.length) codigos.value = '';
  }

  async function excluir() {
    if (!await confirmar('Mandar o caderno para a lixeira?', 'Ele fica 30 dias na lixeira e pode ser restaurado. As questões e o histórico continuam.', 'Excluir', { perigo: true })) return;
    if (await tentar(() => api('POST', '/api/cadernos/excluir', { cadernos: [caderno.id] })) === undefined) return;
    location.hash = `#/cadernos/${dados.pasta}`;
    avisar(`“${dados.nome}” foi para a lixeira.`, { rotulo: 'Abrir a lixeira', acao: () => { location.hash = '#/lixeira'; } });
  }

  trocar(raiz,
    mensagem,
    h('section.folha.pilha',
      h('h2', 'Caderno'),
      h('form.linha.alinha-embaixo', {
        onsubmit: async (e) => {
          e.preventDefault();
          if (await tentar(() => api('POST', `/api/cadernos/${caderno.id}/renomear`, { nome: nome.value })) === undefined) return;
          dados.nome = nome.value.trim();
          raiz.closest('[data-tela]')?.querySelector('h1')?.replaceChildren(dados.nome);
          avisar('Nome salvo.');
        },
      }, campo('Nome', nome), h('button.botao', { type: 'submit' }, 'Salvar o nome')),
      h('div.linha.alinha-embaixo', pasta.campo, botao('Mover para esta pasta', async () => {
        if (await tentar(() => api('POST', '/api/cadernos/mover', { cadernos: [caderno.id], pasta: pasta.ler() })) === undefined) return;
        dados.pasta = pasta.ler();
        avisar('Caderno movido.');
      })),
      h('div.linha', botaoDoAtalho, botao('Mandar para a lixeira', excluir, { tipo: 'perigo' }))),
    h('section.folha.pilha',
      h('h2', 'De onde vieram as questões'),
      h('ul.lista-simples', dados.origem.map((f, i) => h('li', f, dados.filtros.includes(i) && h('div.linha',
        h('a.botao.pequeno', { href: `#/filtro?caderno=${caderno.id}&grupo=${i}` }, 'Editar filtros'),
        h('a.botao.pequeno', { href: `#/filtro?caderno=${caderno.id}&grupo=${i}&copiar=1`, 'aria-label': 'Copiar os filtros para um caderno novo' }, 'Copiar filtros'))))),
      h('div.linha', botao('Verificar questões novas', verificar, { tipo: 'principal' }),
        h('p.apoio', 'Refaz a origem sem o corte de quantidade e mostra o que entraria e o que sairia.')),
      verificacao),
    h('section.folha.pilha',
      h('h2', 'Respostas dadas em outros lugares'),
      h('div.linha', botao('Importar respostas', importar), h('p.apoio', 'Traz para este caderno a resposta mais recente de cada questão.'))),
    h('section.folha.pilha',
      h('h2', 'Adicionar questões pelo código'),
      h('form.linha.alinha-embaixo', { onsubmit: (e) => { e.preventDefault(); adicionar(); } },
        campo('Códigos, separados por espaço', codigos), h('button.botao', { type: 'submit' }, 'Adicionar'))));
}

// Impressão. PROVISORIO: ver DUVIDAS #28 (sem o código de leitura por câmera)

async function impressao({ raiz, caderno }) {
  const quantidade = h('input', { type: 'number', min: 1, max: 200, value: Math.min(200, caderno.itens.length), inputmode: 'numeric' });
  const inicio = h('input', { type: 'number', min: 1, max: caderno.itens.length, value: 1, inputmode: 'numeric' });
  const escolha = (nome, valores, marcado) => h('fieldset.pilha.junta', h('legend.rotulo', nome),
    Object.entries(valores).map(([v, t]) => opcao('radio', t, { name: `imp-${nome}`, value: v, checked: v === marcado })));
  const comeco = escolha('Começar', { numero: 'Em um número', sorteio: 'Ao acaso' }, 'numero');
  const letra = escolha('Tamanho da letra', { pequena: 'Pequena', media: 'Média', grande: 'Grande' }, 'media');
  const gab = escolha('Gabarito', { fim: 'No fim', junto: 'Junto de cada questão', sem: 'Sem gabarito' }, 'fim');
  const excluir = escolha('Deixar de fora', { nenhuma: 'Nenhuma', resolvidas: 'As resolvidas', acertadas: 'As acertadas', nao_favoritas: 'As que não são favoritas' }, 'nenhuma');
  const rascunho = escolha('Espaço para rascunho', { nenhum: 'Nenhum', lateral: 'Na lateral', questoes: 'Entre as questões', alternativas: 'Entre as alternativas' }, 'nenhum');
  const texto = h('input', { type: 'checkbox', checked: true });
  const assunto = h('input', { type: 'checkbox', checked: true });
  const resumo = h('p', { role: 'status', 'data-resumo-impressao': '' }, 'Contando…');
  const valor = (grupo) => grupo.querySelector('input:checked').value;
  const contarEmOrdem = emOrdem();
  let dados = null;

  async function carregar() {
    const consulta = new URLSearchParams({
      quantidade: quantidade.value || '', inicio: inicio.value || '1', sorteio: valor(comeco) === 'sorteio' ? '1' : '0', excluir: valor(excluir),
    });
    try {
      dados = await contarEmOrdem(() => api('GET', `/api/cadernos/${caderno.id}/impressao?${consulta}`, undefined, { quieto: true }));
      resumo.textContent = dados.questoes.length
        ? `Serão impressas ${questoes(dados.questoes.length)}, de ${numero(dados.disponiveis)} possíveis. O máximo por vez é ${dados.maximo}.`
        : 'Nenhuma questão com estas opções.';
    } catch (erro) { resumo.textContent = erro.erro?.houve ?? 'Não deu para contar.'; }
  }
  raiz.addEventListener('change', carregar);
  quantidade.addEventListener('input', carregar);
  inicio.addEventListener('input', carregar);

  function imprimir() {
    if (!dados?.questoes.length) { avisar('Nenhuma questão para imprimir.'); return; }
    const opcoes = { gabarito: valor(gab), rascunho: valor(rascunho), texto: texto.checked, assunto: assunto.checked };
    const area = h('div.area-de-impressao', { classe: `letra-${valor(letra)} rascunho-${opcoes.rascunho}` },
      h('h1', dados.nome),
      dados.questoes.map((q) => questaoImpressa(q, opcoes)),
      opcoes.gabarito === 'fim' && h('section.gabarito-impresso', h('h2', 'Gabarito'),
        h('p', dados.questoes.map((q) => `${q.numero}: ${respostaPorExtenso(q.tipo, q.resposta, q.situacao)}`).join(' · '))));
    document.body.append(area);
    const limpar = () => { area.remove(); window.removeEventListener('afterprint', limpar); };
    window.addEventListener('afterprint', limpar);
    window.print();
  }

  trocar(raiz, h('section.folha.pilha',
    h('div.grade', campo('Quantidade máxima', quantidade, { apoio: 'Até 200 por vez.' }), comeco, campo('Número da primeira', inicio, { apoio: 'Vale para “Em um número”.' })),
    h('div.grade', letra, gab, excluir, rascunho),
    h('label.opcao', texto, h('span', 'Incluir o texto associado')),
    h('label.opcao', assunto, h('span', 'Cabeçalho com a matéria e o assunto')),
    resumo,
    h('div.linha', botao('Imprimir', imprimir, { tipo: 'principal' }), h('p.apoio', 'Abre a janela de impressão do navegador. Dá para salvar em PDF por lá.'))));
  await carregar();
}

function questaoImpressa(q, opcoes) {
  let alternativas = null;
  if (q.tipo === 'multipla') alternativas = preenchidas(q).map((a, i) => h('li', h('strong', `${LETRAS[i]}) `), formatar(a.texto, a.imagens)));
  if (q.tipo === 'certo_errado') alternativas = [h('li', '( ) Certo'), h('li', '( ) Errado')];
  return h('section.questao-impressa',
    h('h2', `Questão ${q.numero}`, opcoes.assunto && q.assunto && h('span.assunto-impresso', ` · ${q.assunto}`)),
    h('p.apoio', `Código ${q.codigo}${q.provas[0] ? ` · ${[q.provas[0].banca, q.provas[0].ano, q.provas[0].orgao].join(' · ')}` : ''}`),
    opcoes.texto && q.texto?.conteudo && h('div.texto-associado', formatar(q.texto.conteudo, q.texto.imagens)),
    h('div', formatar(q.enunciado, q.imagens)),
    alternativas && h('ol.alternativas-impressas', alternativas),
    q.tipo === 'discursiva' && h('div.espaco-de-resposta'),
    opcoes.gabarito === 'junto' && h('p.gabarito-junto', `Gabarito: ${respostaPorExtenso(q.tipo, q.resposta, q.situacao)}`));
}
