// As questões que o usuário reportou: as que esperam correção e as já resolvidas, com o que foi feito.

import { api, avisar, botao, caixa, campo, confirmar, contar, dataHora, h, questoes, tentar, trocar } from '../base.js';
import { atualizarContas } from '../principal.js';

export async function abrir(raiz) {
  const lista = h('div.pilha');
  trocar(raiz, h('div.cabeca', h('div', h('h1', { tabindex: -1 }, 'Questões reportadas'),
    h('p', 'As questões em que você viu algo errado ficam aqui até serem corrigidas. Para reportar, abra a questão e use o botão Reportar.'))),
  lista);

  async function carregar() {
    const { motivos, abertos, resolvidos } = await api('GET', '/api/reportes');
    const escrito = (r) => r.motivos.map((m) => motivos[m] ?? m).join(' · ');
    const dados = (r) => h('div.pilha.junta',
      h('h3', h('a', { href: `#/resolver/${r.questao}` }, `Questão ${r.questao}`)),
      h('p.apoio', r.prova_id ? h('a', { href: `#/provas/${r.prova_id}` }, r.prova) : r.prova, r.numero && `, questão ${r.numero}`),
      h('p', r.inicio),
      r.motivos.length > 0 && h('p', h('strong', escrito(r))),
      r.texto && h('p.texto-do-reporte', r.texto));
    trocar(lista,
      h('section.folha.pilha', { 'data-secao': 'abertos' }, h('h2', 'À espera de correção'),
        abertos.length ? [
          h('p.apoio', questoes(abertos.length)),
          h('ul.lista', abertos.map((r) => h('li.linha.entre', { 'data-reporte': r.questao },
            h('div.pilha.junta', dados(r), h('p.apoio', `Reportada ${dataHora(r.criado_em)}.`)),
            h('div.linha',
              h('a.botao.pequeno', { href: `#/questao/${r.questao}?voltar=reportadas`, 'aria-label': `Editar a questão ${r.questao}` }, 'Editar'),
              botao('Marcar como resolvida', () => resolver(r), { tipo: 'pequeno', 'aria-label': `Marcar a questão ${r.questao} como resolvida` }),
              botao('Retirar', () => retirar(r), { tipo: 'pequeno', 'aria-label': `Retirar o reporte da questão ${r.questao}` })))))]
          : h('p.apoio', 'Nenhuma questão à espera de correção.')),
      resolvidos.length > 0 && h('section.folha', { 'data-secao': 'resolvidos' },
        h('details', h('summary', contar(resolvidos.length, 'reporte resolvido', 'reportes resolvidos')),
          h('ul.lista', resolvidos.map((r) => h('li.linha.entre', { 'data-reporte': r.questao },
            h('div.pilha.junta', dados(r),
              h('p', h('strong', 'O que foi feito: '), r.solucao || 'não informado.'),
              h('p.apoio', `Resolvida ${dataHora(r.resolvido_em)}.`)),
            botao('Reabrir', () => reabrir(r), { tipo: 'pequeno', 'aria-label': `Reabrir o reporte da questão ${r.questao}` })))))));
  }

  async function depois(texto) {
    await carregar();
    raiz.querySelector('h1').focus();
    atualizarContas();
    avisar(texto);
  }

  async function resolver(r) {
    const feito = h('textarea', { rows: 3, maxlength: 5000 });
    const ok = await caixa({
      titulo: `Questão ${r.questao} resolvida`,
      corpo: [campo('O que foi feito (opcional)', feito, { apoio: 'Por exemplo: a resposta foi trocada de B para D, ou a questão estava certa.' })],
      acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Marcar como resolvida', tipo: 'principal', valor: true }],
      aoAbrir: () => feito.focus(),
    });
    if (ok && await tentar(() => api('POST', `/api/reportes/${r.id}/resolver`, { solucao: feito.value }))) await depois('Reporte resolvido.');
  }

  async function retirar(r) {
    if (!await confirmar('Retirar o reporte?', `A questão ${r.questao} sai desta lista, e o que você escreveu some. A questão continua no programa.`, 'Retirar')) return;
    if (await tentar(async () => { await api('DELETE', `/api/resolver/${r.questao}/reporte`); return true; })) await depois('Reporte retirado.');
  }

  async function reabrir(r) {
    if (await tentar(() => api('POST', `/api/reportes/${r.id}/reabrir`))) await depois('O reporte voltou para a espera.');
  }

  await carregar();
}
