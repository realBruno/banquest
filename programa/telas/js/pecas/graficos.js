// Gráficos das estatísticas, desenhados aqui mesmo em SVG. Cada um tem uma tabela equivalente (os números
// não dependem de ver a cor nem de passar o ponteiro). Cores: classes .serie-1 (acertos, azul) e .serie-2
// (erros, laranja, com linha tracejada como segunda pista), validadas para daltonismo nos dois temas.

import { h, numero, listaNoCelular } from '../base.js';

const NS = 'http://www.w3.org/2000/svg';

export function s(etiqueta, atributos = {}, ...filhos) {
  const e = document.createElementNS(NS, etiqueta);
  for (const [nome, valor] of Object.entries(atributos)) {
    if (valor === undefined || valor === null || valor === false) continue;
    if (nome === 'classe') e.setAttribute('class', valor);
    else if (nome.startsWith('on')) e.addEventListener(nome.slice(2), valor);
    else e.setAttribute(nome, valor);
  }
  for (const f of filhos.flat(Infinity)) if (f !== null && f !== undefined && f !== false) e.append(f instanceof Node ? f : document.createTextNode(String(f)));
  return e;
}

export const porcento = (v, casas = 2) => (v === null || v === undefined ? '—' : `${v.toLocaleString('pt-BR', { maximumFractionDigits: casas })}%`);
const diaCurto = (iso) => { const [, m, d] = iso.split('-'); return `${d}/${m}`; };
export const diaLongo = (iso) => { const [a, m, d] = iso.split('-'); return `${d}/${m}/${a}`; };

/** Tabela dos números de um gráfico, recolhida num "Ver os números em tabela". */
export function tabelaEquivalente(titulo, cabecalhos, linhas) {
  return h('details.tabela-equivalente',
    h('summary', 'Ver os números em tabela'),
    h('div.rolavel', listaNoCelular(h('table.tabela', h('caption.so-leitor', titulo),
      h('thead', h('tr', cabecalhos.map((c) => h('th', { scope: 'col' }, c)))),
      h('tbody', linhas.map((l) => h('tr', l.map((c, i) => (i === 0 ? h('th', { scope: 'row' }, c) : h('td.numeros', c))))))))));
}

// Dica que acompanha o ponteiro (e o foco). Uma só por página.
let dica = null;
function mostrarDica(alvo, linhas) {
  dica ??= document.body.appendChild(h('div.dica-do-grafico', { role: 'tooltip', hidden: true }));
  dica.replaceChildren(...linhas.map(([valor, rotulo, serie]) => h('div.linha-da-dica',
    serie && h('span.chave-da-dica', { classe: serie, 'aria-hidden': 'true' }), h('strong', valor), rotulo && h('span.apoio', rotulo))));
  dica.hidden = false;
  const r = alvo.getBoundingClientRect();
  const largura = dica.offsetWidth;
  dica.style.left = `${Math.min(window.innerWidth - largura - 8, Math.max(8, r.left + r.width / 2 - largura / 2)) + window.scrollX}px`;
  dica.style.top = `${r.top + window.scrollY - dica.offsetHeight - 8}px`;
}
export function esconderDica() { if (dica) dica.hidden = true; }

/** Acerto geral: o número grande e a barra dividida entre acertos e erros. */
export function acertoGeral({ geral, acertos, erros, pontuacao }) {
  const total = acertos + erros;
  const barra = h('div.barra-dividida', { role: 'img', 'aria-label': total ? `${numero(acertos)} acertos e ${numero(erros)} erros` : 'Sem respostas' });
  for (const [valor, serie, nome] of [[acertos, 'serie-1', 'acertos'], [erros, 'serie-2', 'erros']]) {
    if (!valor) continue;
    const parte = h('span.parte-da-barra', { classe: serie, tabindex: 0, 'aria-label': `${numero(valor)} ${nome}` });
    parte.style.width = `${(100 * valor) / total}%`;
    const fatia = Math.round((100 * valor) / total);
    if ((100 * valor) / total >= 12) parte.append(h('span.rotulo-da-parte', `${fatia}%`));
    const mostrar = () => mostrarDica(parte, [[numero(valor), nome, serie], [`${fatia}%`, 'do total']]);
    parte.addEventListener('pointerenter', mostrar);
    parte.addEventListener('focus', mostrar);
    parte.addEventListener('pointerleave', esconderDica);
    parte.addEventListener('blur', esconderDica);
    barra.append(parte);
  }
  return h('div.acerto-geral',
    h('p.numero-grande', { 'data-geral': '' }, porcento(geral)),
    h('p.apoio', pontuacao === 'liquida' ? 'Acerto geral, pontuação líquida' : 'Acerto geral'),
    barra,
    h('ul.legenda', h('li', h('span.chave.serie-1', { 'aria-hidden': 'true' }), `Acertos: ${numero(acertos)}`),
      h('li', h('span.chave.serie-2', { 'aria-hidden': 'true' }), `Erros: ${numero(erros)}`)));
}

/** Um nome comprido em até duas linhas de no máximo `maximo` letras. */
function emLinhas(nome, maximo) {
  const linhas = [''];
  for (const palavra of nome.split(' ')) {
    const junta = linhas.at(-1) ? `${linhas.at(-1)} ${palavra}` : palavra;
    if (junta.length <= maximo || !linhas.at(-1)) linhas[linhas.length - 1] = junta;
    else linhas.push(palavra);
  }
  const duas = linhas.length > 2 ? [linhas[0], linhas.slice(1).join(' ')] : linhas;
  return duas.map((l) => (l.length > maximo ? `${l.slice(0, maximo - 1).trimEnd()}…` : l));
}

/** Teia: um eixo por matéria, de 0 a 100% de acerto. Com menos de 3 matérias, não há teia. */
export function teia(linhas, { grande = false } = {}) {
  const pontos = linhas.filter((l) => l.resolvidas > 0);
  if (pontos.length < 3) return h('p.apoio.sem-teia', 'A teia aparece quando houver respostas em 3 matérias ou mais. Os números estão na tabela abaixo.');
  // Mais larga que alta: os nomes das matérias ficam dos lados, em até duas linhas, dentro da moldura.
  const L = grande ? 760 : 400;
  const A = grande ? 520 : 290;
  const cx = L / 2;
  const cy = A / 2;
  const raio = grande ? 190 : 100;
  const angulo = (i) => -Math.PI / 2 + (2 * Math.PI * i) / pontos.length;
  const em = (i, v) => [cx + Math.cos(angulo(i)) * raio * v, cy + Math.sin(angulo(i)) * raio * v];
  const grade = [0.25, 0.5, 0.75, 1].map((v) => s('polygon', { classe: 'grade-do-grafico', points: pontos.map((_, i) => em(i, v).join(',')).join(' ') }));
  const eixos = pontos.map((_, i) => s('line', { classe: 'grade-do-grafico', x1: cx, y1: cy, x2: em(i, 1)[0], y2: em(i, 1)[1] }));
  const valor = (l) => Math.max(0, Math.min(100, l.percentual ?? 0)) / 100;
  const forma = s('polygon', { classe: 'serie-1 area-da-teia', points: pontos.map((l, i) => em(i, valor(l)).join(',')).join(' ') });
  const marcas = pontos.map((l, i) => {
    const [x, y] = em(i, valor(l));
    const alvo = s('circle', { classe: 'alvo-do-grafico', cx: x, cy: y, r: 12, tabindex: 0, 'aria-label': `${l.nome}: ${porcento(l.percentual)}` });
    const mostrar = () => mostrarDica(alvo, [[porcento(l.percentual), l.nome, 'serie-1'], [numero(l.resolvidas), 'resolvidas']]);
    alvo.addEventListener('pointerenter', mostrar);
    alvo.addEventListener('focus', mostrar);
    alvo.addEventListener('pointerleave', esconderDica);
    alvo.addEventListener('blur', esconderDica);
    return [s('circle', { classe: 'serie-1 ponto-do-grafico', cx: x, cy: y, r: 4 }), alvo];
  });
  const nomes = pontos.map((l, i) => {
    const [x, y] = em(i, 1);
    const [dx, dy] = [Math.cos(angulo(i)), Math.sin(angulo(i))];
    const noMeio = Math.abs(dx) < 0.15;
    const lugar = noMeio ? L * 0.6 : (dx > 0 ? L - x : x) - 14;
    const linhasDoNome = emLinhas(l.nome, Math.max(8, Math.floor(lugar / 6.6)));
    const x0 = noMeio ? cx : x + dx * 10;
    // A primeira linha sobe metade da altura do bloco; em cima e embaixo, o bloco inteiro fica para fora.
    const y0 = y + dy * 12 - (linhasDoNome.length - 1) * (noMeio ? (dy < 0 ? 14 : 0) : 7);
    return s('text', { classe: 'texto-do-grafico', x: x0, y: y0, 'text-anchor': noMeio ? 'middle' : dx > 0 ? 'start' : 'end', 'dominant-baseline': 'middle' },
      linhasDoNome.map((texto, n) => s('tspan', { x: x0, dy: n ? 14 : 0 }, texto)));
  });
  return s('svg', { classe: 'grafico teia', viewBox: `0 0 ${L} ${A}`, role: 'img', 'aria-label': `Teia de acerto por matéria, ${pontos.length} matérias. Os números estão na tabela.` },
    grade, eixos, forma, marcas, nomes);
}

function escala(maximo) {
  if (maximo <= 0) return { topo: 1, marcas: [0, 1] };
  const passo = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000].find((p) => maximo / p <= 5) ?? Math.ceil(maximo / 5);
  const topo = Math.ceil(maximo / passo) * passo;
  const marcas = [];
  for (let v = 0; v <= topo; v += passo) marcas.push(v);
  return { topo, marcas };
}

// O desenho encolhe junto com a tela; no celular ele já nasce estreito, para as letras não ficarem miúdas.
const larguraDoDesenho = () => (window.matchMedia('(max-width: 719px)').matches ? 360 : 720);
const ALTURA = 240;
const MARGEM = { esquerda: 44, direita: 70, topo: 14, base: 30 };

function eixoX(dias, x, A, L) {
  const cada = Math.max(1, Math.ceil(dias.length / (L < 500 ? 4 : 8)));
  return dias.map((d, i) => ((i % cada === 0 && (i + cada <= dias.length - 1 || cada === 1)) || i === dias.length - 1
    ? s('text', { classe: 'texto-do-grafico eixo', x: x(i), y: A - 8, 'text-anchor': 'middle' }, diaCurto(d.dia)) : null));
}

function eixoY(marcas, y, sufixo, L) {
  return marcas.map((v) => [
    s('line', { classe: 'grade-do-grafico', x1: MARGEM.esquerda, x2: L - MARGEM.direita, y1: y(v), y2: y(v) }),
    s('text', { classe: 'texto-do-grafico eixo', x: MARGEM.esquerda - 6, y: y(v), 'text-anchor': 'end', 'dominant-baseline': 'middle' }, `${numero(v)}${sufixo}`),
  ]);
}

/** Linha do tempo de acertos e erros (ou do percentual de acerto). A linha vertical acha o dia. */
export function linhaDoTempo(dias, modo = 'numero', { largura: L = larguraDoDesenho(), altura: A = ALTURA } = {}) {
  const series = modo === 'percentual'
    ? [{ nome: 'Acerto', campo: 'percentual', classe: 'serie-1', sufixo: '%' }]
    : [{ nome: 'Acertos', campo: 'acertos', classe: 'serie-1' }, { nome: 'Erros', campo: 'erros', classe: 'serie-2 tracejada' }];
  const maximo = modo === 'percentual' ? 100 : Math.max(0, ...dias.flatMap((d) => [d.acertos, d.erros]));
  const { topo, marcas } = modo === 'percentual' ? { topo: 100, marcas: [0, 25, 50, 75, 100] } : escala(maximo);
  const largura = L - MARGEM.esquerda - MARGEM.direita;
  const x = (i) => MARGEM.esquerda + (dias.length > 1 ? (largura * i) / (dias.length - 1) : largura / 2);
  const y = (v) => MARGEM.topo + (A - MARGEM.topo - MARGEM.base) * (1 - v / topo);
  const linhas = series.map((se) => {
    // No percentual, um dia sem resposta não tem valor: a linha se interrompe nele.
    const trechos = [];
    let atual = [];
    dias.forEach((d, i) => {
      const v = d[se.campo];
      if (v === null || v === undefined) { if (atual.length) trechos.push(atual); atual = []; } else atual.push(`${x(i)},${y(v)}`);
    });
    if (atual.length) trechos.push(atual);
    return trechos.map((t) => (t.length === 1
      ? s('circle', { classe: `${se.classe} ponto-do-grafico`, cx: t[0].split(',')[0], cy: t[0].split(',')[1], r: 4 })
      : s('polyline', { classe: `${se.classe} linha-do-grafico`, points: t.join(' ') })));
  });
  // Nome e valor no fim de cada linha.
  const fins = series.map((se) => {
    const i = dias.map((d) => d[se.campo]).findLastIndex((v) => v !== null && v !== undefined);
    if (i < 0) return null;
    return s('text', { classe: 'texto-do-grafico', x: L - MARGEM.direita + 8, y: y(dias[i][se.campo]), 'dominant-baseline': 'middle' },
      `${se.nome} ${se.sufixo ? porcento(dias[i][se.campo], 0) : numero(dias[i][se.campo])}`);
  });
  // Separa os nomes do fim se ficarem um em cima do outro.
  if (fins.length === 2 && fins[0] && fins[1]) {
    const y0 = Number(fins[0].getAttribute('y')); const y1 = Number(fins[1].getAttribute('y'));
    if (Math.abs(y0 - y1) < 14) { fins[0].setAttribute('y', Math.min(y0, y1) - 7); fins[1].setAttribute('y', Math.max(y0, y1) + 7); }
  }
  const mira = s('line', { classe: 'mira-do-grafico', y1: MARGEM.topo, y2: A - MARGEM.base, visibility: 'hidden' });
  const area = s('rect', { classe: 'alvo-do-grafico', x: MARGEM.esquerda - 10, y: 0, width: largura + 20, height: A, tabindex: 0,
    'aria-label': 'Linha do tempo. Use as setas para andar pelos dias; os números também estão na tabela.' });
  let focado = dias.length - 1;
  const mostrar = (i) => {
    focado = i;
    const d = dias[i];
    mira.setAttribute('x1', x(i)); mira.setAttribute('x2', x(i)); mira.setAttribute('visibility', 'visible');
    const linhasDaDica = series.map((se) => [se.sufixo ? porcento(d[se.campo]) : numero(d[se.campo]), se.nome, se.classe.split(' ')[0]]);
    mostrarDica(mira, [[diaLongo(d.dia), ''], ...linhasDaDica]);
  };
  const perto = (evento) => {
    const r = area.getBoundingClientRect();
    const px = ((evento.clientX - r.left) / r.width) * (largura + 20) + MARGEM.esquerda - 10;
    return Math.max(0, Math.min(dias.length - 1, Math.round(((px - MARGEM.esquerda) / largura) * (dias.length - 1))));
  };
  area.addEventListener('pointermove', (e) => mostrar(perto(e)));
  area.addEventListener('pointerleave', () => { mira.setAttribute('visibility', 'hidden'); esconderDica(); });
  area.addEventListener('focus', () => mostrar(focado));
  area.addEventListener('blur', () => { mira.setAttribute('visibility', 'hidden'); esconderDica(); });
  area.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); mostrar(Math.max(0, Math.min(dias.length - 1, focado + (e.key === 'ArrowLeft' ? -1 : 1)))); }
  });
  return h('figure.figura',
    s('svg', { classe: 'grafico', viewBox: `0 0 ${L} ${A}`, role: 'group', 'aria-label': modo === 'percentual' ? 'Percentual de acerto por dia' : 'Acertos e erros por dia' },
      eixoY(marcas, y, modo === 'percentual' ? '%' : '', L), eixoX(dias, x, A, L), linhas, mira, fins, area),
    series.length > 1 && h('ul.legenda', series.map((se) => h('li', h('span.chave-de-linha', { classe: se.classe, 'aria-hidden': 'true' }), se.nome))));
}

/** Colunas: um total por dia (uma série só). */
export function colunas(dias, { nome = 'resolvidas', rotulo = 'Total resolvido por dia. Os números estão na tabela.' } = {}) {
  const L = larguraDoDesenho();
  const { topo, marcas } = escala(Math.max(0, ...dias.map((d) => d.resolvidas)));
  const largura = L - MARGEM.esquerda - MARGEM.direita;
  const faixa = largura / Math.max(dias.length, 1);
  const grossura = Math.max(2, Math.min(24, faixa - 2));
  const x = (i) => MARGEM.esquerda + faixa * i + faixa / 2;
  const y = (v) => MARGEM.topo + (ALTURA - MARGEM.topo - MARGEM.base) * (1 - v / topo);
  const base = y(0);
  const barras = dias.map((d, i) => {
    const alto = base - y(d.resolvidas);
    const r = Math.min(4, grossura / 2, alto);
    const x0 = x(i) - grossura / 2;
    // Ponta arredondada em cima, reta na base.
    const caminho = alto > 0
      ? `M${x0},${base} V${base - alto + r} Q${x0},${base - alto} ${x0 + r},${base - alto} H${x0 + grossura - r} Q${x0 + grossura},${base - alto} ${x0 + grossura},${base - alto + r} V${base} Z`
      : '';
    const alvo = s('rect', { classe: 'alvo-do-grafico', x: x(i) - faixa / 2, y: MARGEM.topo, width: faixa, height: base - MARGEM.topo });
    const mostrar = () => mostrarDica(alvo, [[diaLongo(d.dia), ''], [numero(d.resolvidas), nome, 'serie-1']]);
    alvo.addEventListener('pointerenter', mostrar);
    alvo.addEventListener('pointerleave', esconderDica);
    return [caminho && s('path', { classe: 'serie-1 coluna-do-grafico', d: caminho }), alvo];
  });
  return h('figure.figura', s('svg', { classe: 'grafico', viewBox: `0 0 ${L} ${ALTURA}`, role: 'img', 'aria-label': rotulo },
    eixoY(marcas, y, '', L), eixoX(dias, x, ALTURA, L), barras));
}

/** Barras deitadas: uma por matéria, com o total na ponta (atividades). */
export function barras(linhas, { rotulo = (l) => numero(l.total), valor = (l) => l.total } = {}) {
  const maximo = Math.max(1, ...linhas.map(valor));
  return h('ul.barras-deitadas', { 'aria-label': 'Total por matéria' }, linhas.map((l) => {
    const barra = h('span.barra-deitada.serie-1', { 'aria-hidden': 'true' });
    barra.style.width = `${(100 * valor(l)) / maximo}%`;
    return h('li', h('span.nome-da-barra', l.nome), h('span.trilho-da-barra', barra), h('span.numeros.valor-da-barra', rotulo(l)));
  }));
}
