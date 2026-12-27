// Edição de quantidades do filtro: quantas questões de cada matéria vão para o caderno.

import { api, avisar, botao, campo, h, mostrarErro, numero, selecao, trocar, listaNoCelular } from '../base.js';

export const ORGANIZACOES_DA_TABELA = [
  ['hierarquia', 'Hierarquia das matérias'],
  ['relevancia', 'Relevância, com a matéria'],
  ['assuntos', 'Relevância, só com os assuntos'],
];
const ESCOLHAS = [['acaso', 'Ao acaso'], ['recentes', 'As mais recentes']];

/**
 * Reparte `alvo` entre as linhas na proporção do total de cada uma, arredondando pelo maior resto.
 * Matérias pequenas podem ficar com zero.
 */
export function repartir(linhas, alvo) {
  const soma = linhas.reduce((s, l) => s + l.total, 0);
  if (!soma) return linhas.map(() => 0);
  const cotas = linhas.map((l, i) => ({ i, exata: (l.total * alvo) / soma }));
  const partes = cotas.map((c) => Math.floor(c.exata));
  let falta = alvo - partes.reduce((s, n) => s + n, 0);
  const ordem = [...cotas].sort((a, b) => (b.exata % 1) - (a.exata % 1) || linhas[b.i].total - linhas[a.i].total || a.i - b.i);
  for (const c of ordem) {
    if (falta <= 0) break;
    partes[c.i] += 1;
    falta -= 1;
  }
  return partes;
}

const porcento = (parte, todo) => `${(todo ? (100 * parte) / todo : 0).toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`;

/**
 * Mostra a tabela em `raiz`. `atual`: as quantidades já aplicadas, para continuar a edição.
 * `aoFechar(resultado)`: { organizacao, escolha, linhas: {id: n}, total } ou null (cancelar).
 */
export async function editarQuantidades({ raiz, criterios, sem, atual, aoFechar }) {
  let organizacao = atual?.organizacao ?? 'hierarquia';
  let escolha = atual?.escolha ?? 'acaso';
  let dados = null;
  let valores = new Map();
  const corpo = h('tbody');
  const totalEncontrado = h('td.numeros');
  const totalCampo = h('input', { type: 'number', min: 0, step: 1, inputmode: 'numeric', 'aria-label': 'Total do caderno', disabled: true });
  const situacao = h('p.apoio', { role: 'status' });
  const organizar = selecao(ORGANIZACOES_DA_TABELA, organizacao, (v) => { organizacao = v; carregar(false); });
  const escolher = selecao(ESCOLHAS, escolha, (v) => { escolha = v; });
  const tabela = listaNoCelular(h('table.tabela-de-quantidades',
    h('thead', h('tr', h('th', { scope: 'col' }, 'Matéria ou assunto'), h('th.numeros', { scope: 'col' }, 'Encontradas'),
      h('th.numeros', { scope: 'col' }, 'Percentual'), h('th.numeros', { scope: 'col' }, 'No caderno'))),
    corpo,
    h('tfoot', h('tr', h('th', { scope: 'row' }, 'Total'), totalEncontrado, h('td.numeros', '100%'), h('td.numeros', totalCampo)))));

  function somar() {
    const soma = [...valores.values()].reduce((s, n) => s + n, 0);
    totalCampo.value = soma;
    totalCampo.max = dados.total;
    situacao.textContent = `O caderno vai ter ${numero(soma)} de ${numero(dados.total)} questões.`;
  }

  function desenhar() {
    corpo.replaceChildren();
    for (const linha of dados.linhas) {
      const entrada = h('input', {
        type: 'number', min: 0, max: linha.total, step: 1, inputmode: 'numeric', value: valores.get(linha.id),
        'aria-label': `Quantas questões de ${linha.nome}`,
        onchange: () => {
          const n = Math.min(Math.max(Math.floor(Number(entrada.value) || 0), 0), linha.total);
          entrada.value = n;
          valores.set(linha.id, n);
          somar();
        },
      });
      const assuntos = linha.assuntos?.length ? linha.assuntos : null;
      const filhas = assuntos ? assuntos.map((a) => h('tr.assunto-da-tabela', { hidden: true },
        h('th', { scope: 'row' }, h('span.recuo', a.nome)), h('td.numeros', numero(a.total)), h('td.numeros', porcento(a.total, dados.total)), h('td'))) : [];
      const abrir = assuntos && h('button.botao.pequeno.discreto', {
        type: 'button', 'aria-expanded': 'false', 'aria-label': `Mostrar os assuntos de ${linha.nome}`,
        onclick: () => {
          const aberto = abrir.getAttribute('aria-expanded') !== 'true';
          abrir.setAttribute('aria-expanded', String(aberto));
          abrir.textContent = aberto ? '−' : '+';
          for (const f of filhas) f.hidden = !aberto;
        },
      }, '+');
      corpo.append(h('tr', h('th', { scope: 'row' }, h('span.linha.junta', abrir, linha.nome)),
        h('td.numeros', numero(linha.total)), h('td.numeros', porcento(linha.total, dados.total)), h('td.numeros', entrada)), ...filhas);
    }
    totalEncontrado.textContent = numero(dados.total);
    somar();
  }

  async function carregar(continuar) {
    situacao.textContent = 'Contando por matéria…';
    totalCampo.disabled = true;
    try {
      dados = await api('POST', '/api/filtro/quantidades', { criterios, organizacao, sem }, { quieto: true });
    } catch (erro) { mostrarErro(erro); return; }
    totalCampo.disabled = false;
    const antes = continuar && atual?.organizacao === organizacao ? atual.linhas : null;
    valores = new Map(dados.linhas.map((l) => [l.id, antes && l.id in antes ? Math.min(antes[l.id], l.total) : l.total]));
    desenhar();
  }

  // Mudar o total reparte de novo; acima do disponível, vale o máximo (filtro.md, critérios 7 e 8).
  totalCampo.addEventListener('change', () => {
    if (!dados) return;
    const alvo = Math.min(Math.max(Math.floor(Number(totalCampo.value) || 0), 0), dados.total);
    const partes = repartir(dados.linhas, alvo);
    dados.linhas.forEach((l, i) => valores.set(l.id, partes[i]));
    desenhar();
    totalCampo.value = alvo;
  });

  async function baixar() {
    try {
      const linhas = dados.linhas.map((l) => ({ nome: l.nome, total: l.total, quantidade: valores.get(l.id) }));
      await api('POST', '/api/filtro/planilha', { linhas, total: Number(totalCampo.value) || 0 });
      const ligacao = h('a', { href: '/api/filtro/planilha', download: '' });
      document.body.append(ligacao);
      ligacao.click();
      ligacao.remove();
      avisar('Planilha pronta, na pasta de downloads.');
    } catch (erro) { mostrarErro(erro); }
  }

  const titulo = h('h2', { tabindex: -1 }, 'Quantidades por matéria');
  trocar(raiz, h('section.folha.pilha.quantidades', { 'aria-label': 'Quantidades por matéria' },
    titulo,
    h('p.apoio', 'Escreva quantas questões de cada matéria vão para o caderno. Mudar o total reparte de novo, na proporção de cada matéria.'),
    h('div.grade', campo('Organizar a tabela', organizar), campo('Escolher as questões', escolher)),
    h('div.rolavel', tabela), situacao,
    h('div.linha',
      botao('Usar estas quantidades', () => {
        if (!dados) return;
        const linhas = Object.fromEntries([...valores].map(([id, n]) => [String(id), n]));
        aoFechar({ organizacao, escolha, linhas, total: [...valores.values()].reduce((s, n) => s + n, 0) });
      }, { tipo: 'principal' }),
      botao('Baixar planilha', baixar),
      botao('Cancelar', () => aoFechar(null)))));
  await carregar(true);
  titulo.focus();
}
