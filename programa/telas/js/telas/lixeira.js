import { api, avisar, botao, caixa, confirmarDigitando, contar, dataHora, h, mostrarErro, questoes, tentar, trocar } from '../base.js';
import { campoDePasta } from '../pecas/destino.js';
import { atualizarContas } from '../principal.js';

export async function abrir(raiz) {
  const lista = h('div.pilha');
  trocar(raiz, h('div.cabeca', h('div', h('h1', { tabindex: -1 }, 'Lixeira'),
    h('p', 'Provas, cadernos e grupos de favoritas ficam aqui por 30 dias. Dá para restaurar ou apagar de vez antes disso.'))),
  lista);

  async function carregar() {
    const dados = await api('GET', '/api/lixeira');
    if (!dados.provas.length && !dados.cadernos.length && !dados.grupos.length) {
      trocar(lista, h('section.folha', h('div.vazio', h('h2', 'A lixeira está vazia'),
        h('p', 'O que você excluir fica aqui por 30 dias e pode ser restaurado nesse prazo.'))));
      return;
    }
    trocar(lista,
      dados.cadernos.length > 0 && h('section.folha', { 'data-secao': 'cadernos' }, h('h2', 'Cadernos'), h('ul.lista', dados.cadernos.map((c) => h('li.linha.entre', { 'data-caderno': c.id },
        h('div.pilha.junta',
          h('h3', c.nome),
          h('p.apoio', `Excluído ${dataHora(c.excluido_em)}. ${questoes(c.perdas.questoes)}, ${contar(c.perdas.respostas, 'resposta', 'respostas')} neste caderno.`),
          c.vence && h('p.apoio.texto-duvida', 'Passou de 30 dias: sai da lixeira na próxima vez que o programa abrir.')),
        h('div.linha',
          botao('Restaurar', () => restaurarCaderno(c), { 'aria-label': `Restaurar o caderno ${c.nome}` }),
          botao('Apagar de vez', () => apagarCaderno(c, dados.palavra), { tipo: 'perigo', 'aria-label': `Apagar de vez o caderno ${c.nome}` })))))),
      dados.grupos.length > 0 && h('section.folha', { 'data-secao': 'grupos' }, h('h2', 'Grupos de favoritas'), h('ul.lista', dados.grupos.map((g) => h('li.linha.entre',
        h('div.pilha.junta', h('h3', g.nome),
          h('p.apoio', `Excluído ${dataHora(g.excluido_em)}. ${contar(g.questoes, 'favorita volta', 'favoritas voltam')} com ele, se você restaurar.`)),
        h('div.linha',
          botao('Restaurar', () => restaurarGrupo(g), { 'aria-label': `Restaurar o grupo ${g.nome}` }),
          botao('Apagar de vez', () => apagarGrupo(g, dados.palavra), { tipo: 'perigo', 'aria-label': `Apagar de vez o grupo ${g.nome}` })))))),
      dados.provas.length > 0 && h('section.folha', { 'data-secao': 'provas' }, h('h2', 'Provas'), h('ul.lista', dados.provas.map((p) => h('li.linha.entre',
        h('div.pilha.junta',
          h('h3', p.nome),
          h('p.apoio', `${p.orgao} · ${p.cargo} · ${p.banca} · ${p.ano}. Excluída ${dataHora(p.excluida_em)}.`),
          h('p.apoio', resumo(p.perdas)),
          p.vencida && h('p.apoio.texto-duvida', 'Passou de 30 dias. Como tem respostas ou anotações, só sai quando você apagar.')),
        h('div.linha',
          botao('Restaurar', () => restaurar(p), { 'aria-label': `Restaurar a prova ${p.nome}` }),
          botao('Apagar de vez', () => apagar(p, dados.palavra), { tipo: 'perigo', 'aria-label': `Apagar de vez a prova ${p.nome}` })))))));
  }

  const resumo = (c) => {
    const juntas = [questoes(c.questoes), contar(c.respostas, 'resposta', 'respostas')];
    if (c.anotacoes) juntas.push(contar(c.anotacoes, 'anotação', 'anotações'));
    if (c.comentarios) juntas.push(contar(c.comentarios, 'comentário', 'comentários'));
    const texto = `Só desta prova: ${juntas.join(', ')}.`;
    return c.mantidas ? `${texto} ${c.mantidas === 1 ? 'Outra questão continua' : `Outras ${questoes(c.mantidas)} continuam`}, porque não ${c.mantidas === 1 ? 'depende' : 'dependem'} só desta prova.` : texto;
  };

  async function depois(texto) {
    await carregar();
    raiz.querySelector('h1').focus();
    atualizarContas();
    if (texto) avisar(texto);
  }

  async function restaurar(p) {
    if (!await tentar(() => api('POST', `/api/provas/${p.id}/restaurar`))) return;
    await depois(`“${p.nome}” voltou para as provas.`);
  }

  async function apagar(p, palavra) {
    const perdas = p.perdas;
    const confirmacao = await confirmarDigitando({
      titulo: `Apagar “${p.nome}” de vez?`,
      corpo: [
        h('p', 'Serão perdidos, sem volta:'),
        h('p', h('strong', `${questoes(perdas.questoes)} e ${contar(perdas.respostas, 'resposta', 'respostas')}`),
          (perdas.anotacoes || perdas.comentarios) ? `, além de ${contar(perdas.anotacoes, 'anotação', 'anotações')} e ${contar(perdas.comentarios, 'comentário', 'comentários')}` : '', '.'),
        perdas.mantidas ? h('p.apoio', `${questoes(perdas.mantidas)} que também estão em outra prova, ou são suas, continuam no programa.`) : null,
      ],
      palavra,
      texto: 'Apagar de vez',
    });
    if (!confirmacao) return;
    const feito = await tentar(() => api('POST', `/api/provas/${p.id}/apagar`, { confirmacao, informado: perdas }));
    await depois(feito ? `“${p.nome}” foi apagada.` : '');
  }

  // Restaurar o caderno é movê-lo para uma pasta escolhida: a original não é sugerida.
  async function restaurarCaderno(c) {
    const destino = await campoDePasta({ semSugerir: true, rotulo: 'Para qual pasta?' });
    const feito = await caixa({
      titulo: `Restaurar “${c.nome}”`,
      corpo: [destino.campo],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Restaurar', tipo: 'principal',
        antes: async () => {
          if (!destino.ler()) { destino.lista.setAttribute('aria-invalid', 'true'); destino.lista.focus(); return false; }
          try { await api('POST', `/api/cadernos/${c.id}/restaurar`, { pasta: destino.ler() }); return true; } catch (erro) { await mostrarErro(erro); return false; }
        },
      }],
      aoAbrir: () => destino.lista.focus(),
    });
    if (feito) await depois(`“${c.nome}” voltou para os cadernos.`);
  }

  async function apagarCaderno(c, palavra) {
    const confirmacao = await confirmarDigitando({
      titulo: `Apagar o caderno “${c.nome}” de vez?`,
      corpo: [h('p', `O caderno some, com o placar e as marcações dele (${contar(c.perdas.respostas, 'resposta ligada', 'respostas ligadas')} a ele).`),
        h('p', 'As questões e o histórico de cada uma continuam no programa.')],
      palavra,
      texto: 'Apagar de vez',
    });
    if (!confirmacao) return;
    const feito = await tentar(() => api('POST', `/api/cadernos/${c.id}/apagar`, { confirmacao, informado: c.perdas }));
    await depois(feito !== undefined ? `“${c.nome}” foi apagado.` : '');
  }

  async function restaurarGrupo(g) {
    const r = await tentar(() => api('POST', `/api/favoritas/grupos/${g.id}/restaurar`, {}));
    if (r) await depois(`O grupo “${g.nome}” voltou, com ${contar(r.voltaram, 'favorita', 'favoritas')}.`);
  }

  async function apagarGrupo(g, palavra) {
    const confirmacao = await confirmarDigitando({
      titulo: `Apagar o grupo “${g.nome}” de vez?`,
      corpo: [h('p', 'As questões continuam favoritas, em “sem grupo”.')],
      palavra,
      texto: 'Apagar de vez',
    });
    if (!confirmacao) return;
    const feito = await tentar(() => api('POST', `/api/favoritas/grupos/${g.id}/apagar`, { confirmacao }));
    await depois(feito !== undefined ? `O grupo “${g.nome}” foi apagado.` : '');
  }

  await carregar();
}
