import { api, avisar, botao, caixa, campo, contar, h, mostrarErro, numero, questoes, tamanho, tentar, trocar } from '../base.js';
import { Mapa } from '../pecas/arvore.js';
import { criarCaderno } from '../pecas/criar-caderno.js';
import { formularioDaProva } from '../pecas/dados-da-prova.js';
import { comparacao, pedirGabarito } from '../pecas/gabarito.js';
import { respostaPorExtenso } from '../pecas/questao.js';
import { atualizarContas } from '../principal.js';
import { juntarComOutra, secaoDePecas } from './pecas.js';
import { avisoSemConferencia, nomeDoGabarito } from './provas.js';

const PAPEIS = { prova: 'Prova', gabarito: 'Gabarito', planilha: 'Planilha' };

const OPCIONAIS = { data: 'Data', carreira: 'Carreira', area: 'Área', especialidade: 'Especialidade', escolaridade: 'Escolaridade', formacao: 'Formação', regiao: 'Região', versao: 'Versão' };

export async function abrirProva(raiz, endereco) {
  const id = endereco.partes[0];
  if (id === 'proprias') return abrirProprias(raiz, endereco);
  const { nos } = await api('GET', '/api/arvore');
  const mapa = new Mapa(nos);

  async function carregar() {
    const p = await api('GET', `/api/provas/${id}`);
    endereco.titulo(p.nome);
    const partes = new Map(p.partes.map((x) => [x.id, x.nome]));
    const semMateria = p.questoes.filter((q) => !q.no).length;
    const dados = Object.entries(OPCIONAIS).filter(([c]) => p[c]).map(([c, nome]) => `${nome}: ${c === 'data' ? p.data.split('-').reverse().join('/') : p[c]}`);
    const materiaDe = (q) => (q.no ? (mapa.acima(q.no)[0] ?? mapa.por.get(q.no)) : null);
    const materias = [...new Map(p.questoes.filter((q) => q.no).map((q) => [materiaDe(q).id, materiaDe(q)])).values()];
    const corpoDaGrade = h('tbody');
    // Agrupar a grade (simulados.md): pelas partes da prova, com o total de cada uma; por matéria; ou só uma matéria.
    const agrupar = h('select', { onchange: () => { escolherMateria.hidden = agrupar.value !== 'uma'; desenharGrade(); } },
      h('option', { value: 'parte' }, 'Pelas partes da prova'), h('option', { value: 'materia' }, 'Por matéria'),
      materias.length > 0 && h('option', { value: 'uma' }, 'Só uma matéria'));
    const escolherMateria = h('select', { hidden: true, 'aria-label': 'Matéria', onchange: () => desenharGrade() },
      materias.map((m) => h('option', { value: m.id }, m.nome)));
    function linhaDaQuestao(q) {
      return h('tr',
        h('td.numeros', { 'data-rotulo': 'Número' }, h('a', { href: `#/resolver/${q.codigo}`, 'aria-label': `Resolver a questão ${q.numero}` }, q.numero)),
        h('td', h('a', { href: `#/questao/${q.codigo}?prova=${id}`, 'aria-label': `Editar a questão ${q.numero}: ${q.enunciado || 'só com imagem'}` }, q.enunciado || 'Questão só com imagem'),
          (q.comentada || q.provas > 1) && h('span.marcas-da-questao', Boolean(q.comentada) && h('span.marca-pequena', 'Com comentário'), q.provas > 1 && h('span.marca-pequena', 'Também em outra prova'))),
        h('td', { 'data-rotulo': 'Gabarito', classe: q.situacao === 'anulada' ? 'texto-duvida' : '' }, respostaPorExtenso(q.tipo, q.resposta, q.situacao)),
        h('td', { 'data-rotulo': 'Classificação' }, q.no ? mapa.caminho(q.no) : h('span.apoio', 'Sem matéria')),
        h('td.numeros', { 'data-rotulo': 'Código' }, q.codigo));
    }
    function grupo(titulo, lista) {
      return [h('tr', h('th.titulo-da-parte', { colspan: 5, scope: 'colgroup' }, `${titulo} · ${questoes(lista.length)}`)), ...lista.map(linhaDaQuestao)];
    }
    function desenharGrade() {
      const linhas = [];
      if (agrupar.value === 'materia') {
        for (const m of materias) linhas.push(...grupo(m.nome, p.questoes.filter((q) => q.no && materiaDe(q).id === m.id)));
        const sem = p.questoes.filter((q) => !q.no);
        if (sem.length) linhas.push(...grupo('Sem matéria', sem));
      } else if (agrupar.value === 'uma') {
        const m = Number(escolherMateria.value);
        linhas.push(...grupo(mapa.por.get(m)?.nome ?? '', p.questoes.filter((q) => q.no && materiaDe(q).id === m)));
      } else if (partes.size) {
        let lista = [];
        let parteAtual;
        for (const q of p.questoes) {
          if (lista.length && q.parte !== parteAtual) { linhas.push(...grupo(partes.get(parteAtual) ?? 'Sem parte', lista)); lista = []; }
          parteAtual = q.parte;
          lista.push(q);
        }
        if (lista.length) linhas.push(...grupo(partes.get(parteAtual) ?? 'Sem parte', lista));
      } else linhas.push(...p.questoes.map(linhaDaQuestao));
      corpoDaGrade.replaceChildren(...linhas);
    }
    desenharGrade();
    trocar(raiz,
      h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/provas' }, 'Provas')), h('h1', { tabindex: -1 }, p.nome),
        h('p', `${p.orgao} · ${p.cargo} · ${p.banca} · ${p.ano}`), dados.length > 0 && h('p', dados.join(' · '))),
      h('div.linha',
        // Resolver não cria caderno: abre o filtro com ano e cargo (simulados.md).
        p.questoes.length > 0 && !p.excluida_em && h('a.botao.principal', { href: `#/filtro?prova=${id}` }, 'Resolver'),
        p.questoes.length > 0 && !p.excluida_em && botao('Criar caderno', () => criarCaderno({
          origem: [{ tipo: 'prova', prova: Number(id) }], nome: p.nome, organizacao: 'prova', titulo: 'Caderno com esta prova',
          apoio: 'As questões vão para um caderno novo, onde ficam o placar, o tempo e as estatísticas.',
        })),
        p.questoes.length > 0 && !p.excluida_em && h('a.botao', { href: `#/simulados/novo?prova=${id}` }, 'Fazer simulado'),
        botao('Editar dados', () => editarDados(p), { tipo: 'discreto' }),
        botao('Gabarito', () => trocarGabarito(p), { tipo: 'discreto' }),
        botao('Incluir questões', () => incluirQuestoes(), { tipo: 'discreto' }),
        !p.excluida_em && botao('Juntar com outra prova', () => juntarComOutra(p, carregar), { tipo: 'discreto' }),
        semMateria > 0 && h('a.botao.discreto', { href: `#/classificar?prova=${id}` }, 'Classificar'),
        botao('Excluir', () => excluir(p), { tipo: 'discreto perigo' }))),
      p.excluida_em && h('div.faixa.atencao', h('p', 'Esta prova está na lixeira.'), h('a.botao', { href: '#/lixeira' }, 'Abrir a lixeira')),
      !p.conferida && h('div.faixa.atencao', { 'data-sem-conferencia': '' }, h('p', avisoSemConferencia(p.externa))),
      h('section.folha', h('dl.totais.seis',
        [['Questões', numero(p.questoes.length)], ['Anuladas', p.anuladas], ['Sem gabarito', p.sem_resposta], ['Sem matéria', semMateria], ['Gabarito', nomeDoGabarito(p.gabarito).replace('Gabarito ', '').replace(/^./, (c) => c.toUpperCase())]]
          .map(([r, v]) => h('div', h('dt.apoio', r), h('dd.numeros', v)))),
      p.arquivos.length > 0 && h('p.apoio', 'Arquivos originais: ', p.arquivos.map((a, i) => [i ? ', ' : '', `${PAPEIS[a.papel] ?? 'Arquivo'}: `, h('a', { href: `/api/provas/${id}/arquivos/${a.id}`, download: a.nome }, a.nome), ` (${tamanho(a.tamanho)})`]))),
      ...secaoDePecas(p, carregar),
      h('section.folha.pilha', h('div.linha.entre', h('h2', `Questões · ${numero(p.questoes.length)}`),
        p.questoes.length > 0 && h('div.linha.alinha-embaixo', campo('Agrupar', agrupar), escolherMateria)),
      p.questoes.length ? h('table.vira-lista',
        h('thead', h('tr', ['Número', 'Enunciado', 'Gabarito', 'Matéria e assunto', 'Código'].map((t, i) => h('th', { scope: 'col', classe: i === 0 || i === 4 ? 'numeros' : '' }, t)))),
        corpoDaGrade) : h('p.apoio', 'Esta prova está sem questões.')));
  }

  async function editarDados(p) {
    const formulario = await formularioDaProva(p);
    const feito = await caixa({
      titulo: 'Dados da prova', largo: true, corpo: formulario.caixa,
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Salvar', tipo: 'principal',
        antes: async () => {
          try { await api('PUT', `/api/provas/${id}`, formulario.ler()); return true; } catch (erro) { await mostrarErro(erro); formulario.apontar(erro.erro?.campos); return false; }
        },
      }],
    });
    if (feito) { await carregar(); raiz.querySelector('h1').focus(); }
  }

  async function trocarGabarito(p) {
    const r = await pedirGabarito({ endereco: `/api/provas/${id}`, partes: p.partes, comRespostasAntigas: true, atual: p.gabarito });
    if (!r) return;
    await carregar();
    raiz.querySelector('h1').focus();
    await caixa({
      titulo: 'Gabarito aplicado', largo: true, corpo: comparacao(r, { comRespostasAntigas: true }),
      acoes: [{ texto: 'Fechar', tipo: 'principal', valor: true }],
    });
  }

  async function incluirQuestoes() {
    const escolha = await caixa({
      titulo: 'Incluir questões nesta prova',
      corpo: h('p', 'As questões passam pela conferência antes de entrar. Cada uma entra no lugar certo pelo número.'),
      acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'De uma planilha', valor: 'planilha' }, { texto: 'Digitar', tipo: 'principal', valor: 'digitacao' }],
    });
    if (escolha) location.hash = `#/importar?caminho=${escolha}&prova=${id}`;
  }

  async function excluir(p) {
    if (!await tentar(() => api('DELETE', `/api/provas/${id}`))) return;
    atualizarContas();
    location.hash = '#/provas';
    avisar(`“${p.nome}” foi para a lixeira, com ${questoes(p.questoes.length)}.`, {
      rotulo: 'Desfazer',
      acao: async () => { if (await tentar(() => api('POST', `/api/provas/${id}/restaurar`))) location.hash = `#/provas/${id}`; },
    });
  }

  await carregar();
  return undefined;
}

async function abrirProprias(raiz, endereco) {
  endereco.titulo('Questões próprias');
  const lista = h('ul.lista');
  const { nos } = await api('GET', '/api/arvore');
  const mapa = new Mapa(nos);
  const mais = botao('Mostrar mais', () => carregar());
  const titulo = h('p');
  async function carregar() {
    const r = await api('GET', `/api/questoes/proprias?pular=${lista.children.length}`);
    lista.append(...r.questoes.map((q) => h('li.pilha.junta', h('a', { href: `#/questao/${q.codigo}` }, q.enunciado || 'Questão só com imagem'),
      h('p.apoio', `Código ${q.codigo} · Gabarito: ${respostaPorExtenso(q.tipo, q.resposta, q.situacao)} · ${q.no ? mapa.caminho(q.no) : 'Sem matéria'}`))));
    mais.hidden = lista.children.length >= r.total;
    titulo.textContent = r.total ? contar(r.total, 'questão sua', 'questões suas') : 'Você ainda não criou nenhuma.';
  }
  const { comecarPropria } = await import('./importar.js');
  trocar(raiz, h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/provas' }, 'Provas')), h('h1', 'Questões próprias'), titulo),
    botao('Nova questão própria', comecarPropria, { tipo: 'principal' })), h('section.folha.pilha', lista, h('div', mais)));
  await carregar();
}
