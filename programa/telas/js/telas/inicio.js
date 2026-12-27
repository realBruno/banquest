// Painel inicial (paginas/painel.md, com D32 e D33): cadernos recentes ou atalhos, sequência de estudo,
// resumo do dia, desempenho dos últimos 7 dias, acesso rápido, avisos e, no começo, os três passos.

import { api, botao, campo, contar, dataHora, h, mostrarErro, numero, questoes, selecao, tentar, trocar, listaNoCelular } from '../base.js';
import { icone } from '../icones.js';
import { avisoDaCopia } from '../pecas/aviso-copia.js';
import { diaLongo, esconderDica, linhaDoTempo, porcento } from '../pecas/graficos.js';

const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
const SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const deIso = (t) => { const [a, m, d] = t.split('-').map(Number); return new Date(a, m - 1, d); };
const somarDias = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const porExtenso = (t) => { const d = deIso(t); return `${d.getDate()} de ${MESES[d.getMonth()]} de ${d.getFullYear()}`; };

let listaDeCadernos = 'recentes';
let modoDoCalendario = 'mes';

export async function abrir(raiz) {
  const [estado, cadernos] = await Promise.all([api('GET', '/api/estado'), api('GET', '/api/cadernos')]);
  const t = estado.totais;
  const recolhidos = new Set(estado.preferencias['painel.recolhidos']);
  const comecando = t.questoes === 0 || t.cadernos === 0;

  const passo = (feito, titulo, texto, ligacao) => h('li', h('div.linha.entre',
    h('div.pilha.junta',
      h('h3.situacao', { classe: feito ? 'pronta' : '' }, h('span.bolha', { classe: feito ? 'cheia' : '', 'aria-hidden': 'true' }),
        titulo, feito && h('span.so-leitor', '(feito)')),
      h('p.apoio', texto)),
    ligacao));
  const passos = comecando && h('section.folha.pilha.largura-leitura', { 'aria-labelledby': 'titulo-passos', 'data-passos': '' },
    h('h2', { id: 'titulo-passos' }, 'Primeiros passos'),
    h('ol.lista',
      passo(t.questoes > 0, 'Importar uma prova', 'De um PDF, de uma planilha ou digitando uma questão por vez.',
        h('a.botao', { classe: t.questoes ? '' : 'principal', href: '#/importar' }, 'Importar')),
      passo(t.questoes > 0 && !t.sem_materia, 'Classificar por matéria e assunto', 'Monte a sua árvore a partir do edital e diga a que assunto cada questão pertence.',
        h('div.linha', h('a.botao', { href: '#/arvore' }, 'Abrir a árvore'),
          h('a.botao', { classe: t.sem_materia ? 'principal' : '', href: '#/classificar' }, 'Classificar'))),
      passo(t.cadernos > 0, 'Criar o primeiro caderno', 'Escolha as questões no filtro e resolva, com placar, tempo e estatísticas.',
        h('a.botao', { classe: t.questoes && !t.cadernos ? 'principal' : '', href: '#/filtro' }, 'Abrir o filtro'))));

  async function guardarRecolhidos() {
    await tentar(() => api('PUT', '/api/preferencias', { 'painel.recolhidos': [...recolhidos] }));
  }

  /** Bloco com o título que recolhe e expande o conteúdo. */
  function bloco(chave, titulo, montar, { extra } = {}) {
    const corpo = h('div.pilha', { id: `bloco-${chave}` });
    const aberto = () => !recolhidos.has(chave);
    const alternar = botao(titulo, async () => {
      if (aberto()) recolhidos.add(chave); else recolhidos.delete(chave);
      await desenhar();
      guardarRecolhidos();
    }, { tipo: 'titulo-de-bloco', 'aria-controls': corpo.id });
    async function desenhar() {
      alternar.setAttribute('aria-expanded', String(aberto()));
      corpo.hidden = !aberto();
      if (aberto()) {
        try { trocar(corpo, await montar()); } catch (erro) { mostrarErro(erro); }
      } else corpo.replaceChildren();
    }
    const secao = h('section.folha.pilha.bloco-do-painel', { 'data-bloco': chave, 'aria-labelledby': `cabeca-${chave}` },
      h('div.linha.entre', h('h2', { id: `cabeca-${chave}` }, alternar), extra), corpo);
    desenhar();
    return secao;
  }

  // Cadernos: recentes ou atalhos (D32)

  const listaDosCadernos = h('div');
  const escolhaDaLista = h('div.linha.alternar-lista', { role: 'group', 'aria-label': 'Quais cadernos' });
  function desenharCadernos() {
    trocar(escolhaDaLista, [['recentes', 'Abertos por último'], ['atalhos', 'Atalhos']].map(([v, texto]) => botao(texto, () => { listaDeCadernos = v; desenharCadernos(); },
      { tipo: 'pequeno', 'aria-pressed': String(listaDeCadernos === v) })));
    const lista = cadernos[listaDeCadernos];
    const item = (c) => h('li.linha.entre', { 'data-caderno': c.nome },
      h('a.cartao-de-caderno', { href: `#/caderno/${c.id}` }, icone('cadernos'), h('span.nome-e-dados', h('strong', c.nome),
        h('span.apoio', [questoes(c.questoes), listaDeCadernos === 'recentes' && c.aberto_em && `aberto ${dataHora(c.aberto_em)}`].filter(Boolean).join(' · ')))),
      c.pasta_nome && h('a.pasta-do-caderno', { href: `#/cadernos/${c.pasta}`, 'aria-label': `Abrir a pasta ${c.pasta_nome}`, title: `Pasta: ${c.pasta_nome}` }, icone('pasta'), h('span', c.pasta_nome)),
      listaDeCadernos === 'atalhos' && botao('Remover atalho', async () => {
        if (!await tentar(() => api('POST', `/api/cadernos/${c.id}/atalho`, { ligado: false }))) return;
        cadernos.atalhos = cadernos.atalhos.filter((x) => x.id !== c.id);
        desenharCadernos();
      }, { tipo: 'pequeno discreto', 'aria-label': `Remover o atalho de ${c.nome}` }));
    trocar(listaDosCadernos, lista.length
      ? h('ul.lista-do-painel', { [`data-${listaDeCadernos}`]: '' }, lista.map(item))
      : h('p.apoio', { 'data-incentivo': '' }, listaDeCadernos === 'atalhos'
        ? 'Nenhum atalho ainda. Num caderno, use “Criar atalho no início” para ele aparecer aqui. Ou crie um caderno novo pelo filtro.'
        : 'Nenhum caderno aberto ainda. Crie o primeiro pelo filtro de questões.'));
  }
  desenharCadernos();
  const blocoDeCadernos = h('section.folha.pilha.bloco-do-painel', { 'aria-labelledby': 'titulo-cadernos', 'data-bloco': 'cadernos' },
    h('div.linha.entre', h('h2', { id: 'titulo-cadernos' }, 'Cadernos'), escolhaDaLista),
    listaDosCadernos,
    h('div.linha', h('a.botao.principal', { href: '#/filtro' }, icone('novo'), 'Criar caderno'), h('a.botao', { href: '#/cadernos' }, 'Todos os cadernos')));

  // Sequência de estudo

  const resumoDoDia = h('div', { 'aria-live': 'polite' });
  const calendario = h('div.calendario');
  let referencia = new Date();
  let vezDoCalendario = 0;
  async function desenharCalendario() {
    const minha = ++vezDoCalendario;
    const hoje = new Date();
    let de;
    let ate;
    if (modoDoCalendario === 'semana') { de = somarDias(referencia, -referencia.getDay()); ate = somarDias(de, 6); }
    else if (modoDoCalendario === 'mes') { de = new Date(referencia.getFullYear(), referencia.getMonth(), 1); ate = new Date(referencia.getFullYear(), referencia.getMonth() + 1, 0); }
    else { de = new Date(referencia.getFullYear(), 0, 1); ate = new Date(referencia.getFullYear(), 11, 31); }
    const s = await api('GET', `/api/estatisticas/sequencia?de=${iso(de)}&ate=${iso(ate)}`, undefined, { quieto: true });
    if (minha !== vezDoCalendario) return; // já pediu outro período
    const porDia = new Map(s.dias.map((d) => [d.dia, d]));
    const celula = (d) => {
      const x = porDia.get(iso(d));
      const rotulo = `${porExtenso(x.dia)}: ${contar(x.acertos, 'acerto', 'acertos')}${x.cumprida ? ', meta cumprida' : ''}${x.hoje ? ', hoje' : ''}`;
      return h('button.dia-do-calendario', {
        type: 'button', classe: [x.cumprida && 'cumprida', x.hoje && 'hoje', x.futuro && 'futuro'].filter(Boolean).join(' '),
        'aria-label': rotulo, title: rotulo, disabled: x.futuro, 'data-dia': x.dia, onclick: () => verDia(x.dia),
      }, h('span', { 'aria-hidden': 'true' }, d.getDate()));
    };
    const mes = (inicio) => {
      const fim = new Date(inicio.getFullYear(), inicio.getMonth() + 1, 0);
      const vazias = Array.from({ length: inicio.getDay() }, () => h('span.dia-vazio', { 'aria-hidden': 'true' }));
      const dias = [];
      for (let d = inicio; d <= fim; d = somarDias(d, 1)) dias.push(celula(d));
      return h('div.mes-do-calendario', modoDoCalendario === 'ano' && h('h3.apoio', `${MESES[inicio.getMonth()]} de ${inicio.getFullYear()}`),
        h('div.grade-do-calendario', SEMANA.map((n) => h('span.nome-do-dia', { 'aria-hidden': 'true' }, n)), vazias, dias));
    };
    let titulo;
    let corpo;
    if (modoDoCalendario === 'ano') {
      titulo = String(referencia.getFullYear());
      corpo = h('div.ano-do-calendario', MESES.map((_, m) => mes(new Date(referencia.getFullYear(), m, 1))));
    } else if (modoDoCalendario === 'mes') {
      titulo = `${MESES[referencia.getMonth()]} de ${referencia.getFullYear()}`;
      corpo = mes(de);
    } else {
      titulo = `Semana de ${diaLongo(iso(de))} a ${diaLongo(iso(ate))}`;
      const dias = [];
      for (let d = de; d <= ate; d = somarDias(d, 1)) dias.push(celula(d));
      corpo = h('div.grade-do-calendario', SEMANA.map((n) => h('span.nome-do-dia', { 'aria-hidden': 'true' }, n)), dias);
    }
    const andar = (n) => {
      if (modoDoCalendario === 'semana') referencia = somarDias(referencia, 7 * n);
      else if (modoDoCalendario === 'mes') referencia = new Date(referencia.getFullYear(), referencia.getMonth() + n, 1);
      else referencia = new Date(referencia.getFullYear() + n, 0, 1);
      return desenharCalendario();
    };
    const naFrente = ate >= new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate());
    trocar(calendario,
      h('p.seguidos', { classe: s.seguidos ? 'acesa' : '', 'data-seguidos': '' }, icone('chama'), h('span', h('strong', s.seguidos
        ? `${contar(s.seguidos, 'dia seguido', 'dias seguidos')} com a meta cumprida.`
        : 'Nenhum dia seguido com a meta cumprida ainda.'), ' ', h('span.apoio', `Meta: ${contar(s.meta, 'acerto', 'acertos')} por dia.`))),
      h('div.linha.entre.barra-do-calendario',
        h('div.linha.junta', botao(icone('anterior'), () => andar(-1), { tipo: 'discreto pequeno so-icone', 'aria-label': 'Período anterior', title: 'Período anterior' }), h('strong.titulo-do-calendario', titulo),
          botao(icone('proxima'), () => andar(1), { tipo: 'discreto pequeno so-icone', 'aria-label': 'Período seguinte', title: 'Período seguinte', disabled: naFrente })),
        campo('Ver por', selecao([['semana', 'Semana'], ['mes', 'Mês'], ['ano', 'Ano']], modoDoCalendario, (v) => { modoDoCalendario = v; referencia = new Date(); tentar(desenharCalendario); }))),
      corpo,
      h('ul.legenda', h('li', h('span.chave.cumprida', { 'aria-hidden': 'true' }), 'Meta cumprida'), h('li', h('span.chave.hoje', { 'aria-hidden': 'true' }), 'Hoje'),
        h('li', h('span.chave.comum', { 'aria-hidden': 'true' }), 'Sem a meta')));
  }

  // Um dia também pode ser escolhido pelo campo de data: os dias do calendário são alvos pequenos.
  const campoDoDia = h('input', { type: 'date', max: iso(new Date()), value: iso(new Date()) });
  const escolherDia = h('form.linha.escolher-dia', { onsubmit: (e) => { e.preventDefault(); if (campoDoDia.value) verDia(campoDoDia.value); } },
    campo('Ver o resumo de um dia', campoDoDia), botao('Ver o dia', null, { type: 'submit' }));

  async function verDia(dia) {
    const r = await tentar(() => api('GET', `/api/estatisticas/dia?data=${dia}`));
    if (!r) return;
    campoDoDia.value = r.dia;
    const t2 = r.totais;
    trocar(resumoDoDia, h('section.resumo-do-dia.pilha', { 'aria-labelledby': 'titulo-do-dia', 'data-resumo-do-dia': r.dia },
      h('h3', { id: 'titulo-do-dia', tabindex: -1 }, `Resumo de ${porExtenso(r.dia)}`),
      h('p.apoio', r.cumprida ? `Meta de ${contar(r.meta, 'acerto', 'acertos')} cumprida.` : `Meta de ${contar(r.meta, 'acerto', 'acertos')} não cumprida.`),
      h('dl.totais.seis', [['Respostas', t2.resolvidas], ['Acertos', t2.acertos], ['Erros', t2.erros], ['Percentual', null], ['Matérias', t2.materias]]
        .map(([rot, v]) => h('div', h('dt.apoio', rot), h('dd.numeros', { 'data-total': rot }, rot === 'Percentual' ? porcento(t2.geral) : numero(v))))),
      r.linhas.length ? h('div.rolavel', listaNoCelular(h('table.tabela', h('caption.so-leitor', 'Por matéria'),
        h('thead', h('tr', ['Matéria', 'Resolvidas', 'Acertos', 'Erros', 'Percentual'].map((c) => h('th', { scope: 'col' }, c)))),
        h('tbody', r.linhas.map((l) => h('tr', h('th', { scope: 'row' }, l.nome), h('td.numeros', numero(l.resolvidas)), h('td.numeros', numero(l.acertos)),
          h('td.numeros', numero(l.erros)), h('td.numeros', porcento(l.percentual)))))))) : h('p.apoio', 'Nenhuma resposta neste dia.'),
      h('div.linha', botao('Dia anterior', () => verDia(r.anterior), { tipo: 'pequeno' }),
        r.seguinte && botao('Dia seguinte', () => verDia(r.seguinte), { tipo: 'pequeno' }),
        h('a.botao.pequeno', { href: '#/estatisticas/desempenho' }, 'Estatísticas completas'))));
    resumoDoDia.querySelector('h3')?.focus();
  }

  // Desempenho dos últimos 7 dias: os mesmos números da página de desempenho com o período padrão.

  async function seteDias() {
    const [d, e] = await Promise.all([
      api('POST', '/api/estatisticas/desempenho', { recorte: { periodo: '7' } }, { quieto: true }),
      api('POST', '/api/estatisticas/evolucao', { recorte: { periodo: '7' } }, { quieto: true }),
    ]);
    const x = d.totais;
    return [
      h('dl.totais.quatro', { 'data-sete-dias': '' }, [['Acerto', porcento(x.geral)], ['Respostas', numero(x.resolvidas)], ['Acertos', numero(x.acertos)], ['Erros', numero(x.erros)]]
        .map(([r, v]) => h('div', h('dt.apoio', r), h('dd.numeros', { 'data-total': r }, v)))),
      x.resolvidas ? linhaDoTempo(e.dias, 'numero', { largura: 460, altura: 200 }) : h('p.apoio', 'Nenhuma resposta nos últimos 7 dias.'),
      h('div.linha', h('a.botao.pequeno', { href: '#/estatisticas/desempenho' }, 'Ver as estatísticas')),
    ];
  }

  const atalho = (nome, titulo, resto, desenho = nome) => h('li', h('a', { href: `#/${nome}` }, icone(desenho), h('span', h('strong', titulo), resto)));
  const acesso = h('section.acesso-rapido', { 'aria-label': 'Acesso rápido' }, h('ul',
    atalho('filtro', 'Filtro de questões', h('span.apoio', 'Montar cadernos')),
    atalho('revisao', 'Revisão', h('span.apoio', t.revisar_hoje ? contar(t.revisar_hoje, 'questão para hoje', 'questões para hoje')
      : t.pendentes ? contar(t.pendentes, 'errada pendente', 'erradas pendentes') : 'Nada para rever')),
    atalho('estatisticas/desempenho', 'Estatísticas', h('span.apoio', 'Acertos por matéria'), 'estatisticas'),
    atalho('preferencias', 'Preferências', h('span.apoio', 'Meta e aparência'))));

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', t.questoes ? `${questoes(t.questoes)} para estudar` : 'Comece trazendo uma prova'),
      h('p', t.questoes
        ? [`Em ${numero(t.provas)} ${t.provas === 1 ? 'prova' : 'provas'}. `, t.sem_materia ? h('a', { href: '#/classificar' }, `${questoes(t.sem_materia)} sem matéria.`) : 'Todas com matéria.']
        : 'O programa começa vazio. As questões vêm das provas que você importar ou digitar.'))),
    h('div.largura-leitura', { id: 'aviso-copia' }),
    estado.avisos.map((a) => h('div.faixa.largura-leitura', h('p', a))),
    passos,
    acesso,
    h('div.grade-do-painel',
      h('div.coluna-do-painel', blocoDeCadernos, bloco('desempenho', 'Últimos 7 dias', seteDias)),
      h('div.coluna-do-painel', bloco('sequencia', 'Sequência de estudo', async () => { await desenharCalendario(); return [calendario, escolherDia, resumoDoDia]; }))));
  await avisoDaCopia(raiz.querySelector('#aviso-copia'));
  return { sair: esconderDica };
}
