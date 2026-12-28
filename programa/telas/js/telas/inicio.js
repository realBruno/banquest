// Painel inicial: acesso rápido, desempenho dos últimos 7 dias, sequência de estudo com o resumo do dia e
// avisos. Os cadernos e os primeiros passos saíram a pedido do usuário (DUVIDAS #58).

import { api, botao, campo, contar, h, mostrarErro, numero, questoes, selecao, tentar, trocar, listaNoCelular } from '../base.js';
import { icone } from '../icones.js';
import { avisoDaCopia } from '../pecas/aviso-copia.js';
import { diaLongo, esconderDica, linhaDoTempo, porcento } from '../pecas/graficos.js';

const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
const SEMANA = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'];
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const deIso = (t) => { const [a, m, d] = t.split('-').map(Number); return new Date(a, m - 1, d); };
const somarDias = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const porExtenso = (t) => { const d = deIso(t); return `${d.getDate()} de ${MESES[d.getMonth()]} de ${d.getFullYear()}`; };

let modoDoCalendario = 'mes';

export async function abrir(raiz) {
  const estado = await api('GET', '/api/estado');
  const t = estado.totais;
  const recolhidos = new Set(estado.preferencias['painel.recolhidos']);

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
        : 'O programa começa vazio. As questões vêm das provas que você importar ou digitar.')),
      !t.questoes && h('a.botao.principal', { href: '#/importar' }, 'Importar uma prova')),
    h('div', { id: 'aviso-copia' }),
    estado.avisos.map((a) => h('div.faixa', h('p', a))),
    acesso,
    h('div.grade-do-painel',
      bloco('desempenho', 'Últimos 7 dias', seteDias),
      bloco('sequencia', 'Sequência de estudo', async () => { await desenharCalendario(); return [calendario, escolherDia, resumoDoDia]; })));
  await avisoDaCopia(raiz.querySelector('#aviso-copia'));
  return { sair: esconderDica };
}
