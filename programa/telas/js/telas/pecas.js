// Juntar peças de provas: blocos comuns gravados como provas separadas.
// Fora da especificação: PLANO.md, "Etapa 8 (proposta)", parte 1, aprovada pelo usuário em 22/12/2026.
import { api, avisar, botao, caixa, campo, confirmar, contar, h, listaNoCelular, normalizar, numero, opcao, questoes, tentar, trocar } from '../base.js';

const POR_VEZ = 50;

const faixa = (b) => (b.de === b.ate ? `item ${b.de}` : `itens ${b.de} a ${b.ate}`);
const nomeDaPeca = (b) => `${b.cargo} · ${faixa(b)}`;

// Opções com o mesmo rótulo ganham o nome da prova e, se ainda repetir, o número dela.
function rotulos(opcoes) {
  const contar = (lista) => lista.reduce((m, r) => m.set(r, (m.get(r) ?? 0) + 1), new Map());
  let lista = opcoes.map((pecas) => pecas.map(nomeDaPeca).join(' + '));
  let vezes = contar(lista);
  lista = lista.map((r, i) => (vezes.get(r) > 1 ? `${r} (${opcoes[i].map((b) => b.nome).join(' + ')})` : r));
  vezes = contar(lista);
  return lista.map((r, i) => (vezes.get(r) > 1 ? `${r} · prova nº ${opcoes[i].map((b) => b.id).join(' + ')}` : r));
}

export async function abrirPecas(raiz, endereco) {
  endereco.titulo?.('Juntar peças de provas');
  let dados = await api('GET', '/api/pecas');
  let mostrarSem = POR_VEZ;
  let mostrarCom = POR_VEZ;
  const busca = h('input', { type: 'search', placeholder: 'Órgão, cargo, banca ou ano', autocomplete: 'off' });
  const areaSem = h('section.folha.pilha', { 'aria-labelledby': 'titulo-sem-duvida', 'data-sem-duvida': '' });
  const areaCom = h('section.folha.pilha', { 'aria-labelledby': 'titulo-com-duvida', 'data-com-duvida': '' });
  const vazio = h('div.vazio.folha', { hidden: true }, h('h2', 'Nenhuma prova em peças'),
    h('p', 'Todas as provas começam no item 1, ou as peças que faltam não estão no programa.'));

  const casa = (a) => {
    const termo = normalizar(busca.value);
    if (!termo) return true;
    const p = a.prova;
    return normalizar(`${p.banca} ${p.orgao} ${p.cargo} ${p.ano} ${p.nome}`).includes(termo);
  };
  const par = (a, pecas) => ({ prova: a.prova.id, pecas: pecas.map((b) => b.id) });

  async function juntar(pares, texto) {
    const r = await tentar(() => api('POST', '/api/pecas/juntar', { pares }));
    if (!r) return false;
    await recarregar();
    avisar(texto(r), {
      rotulo: 'Desfazer', daTela: true,
      acao: async () => {
        if (await tentar(() => api('POST', '/api/pecas/separar', { pares }))) { await recarregar(); avisar('As provas voltaram a ficar em peças.'); }
      },
    });
    return true;
  }

  async function recarregar() {
    dados = await api('GET', '/api/pecas');
    desenhar();
  }

  function cabecaDaProva(a) {
    const p = a.prova;
    return [h('a', { href: `#/provas/${p.id}` }, p.cargo), h('span.apoio', ` · ${faixa(p)}`)];
  }

  function desenharSem() {
    const lista = dados.sem_duvida.filter(casa);
    const corpo = h('tbody');
    for (const a of lista.slice(0, mostrarSem)) {
      const pecas = a.opcoes[0];
      corpo.append(h('tr', { 'data-sugestao': a.prova.id },
        h('th', { scope: 'row' }, cabecaDaProva(a)),
        h('td', `${a.prova.banca} · ${a.prova.orgao} · ${a.prova.ano}`),
        h('td', h('ul.pecas-sugeridas', pecas.map((b) => h('li', nomeDaPeca(b))))),
        h('td.numeros', `${numero(a.total)} questões`),
        h('td.direita', botao('Juntar', () => juntar([par(a, pecas)], () => `“${a.prova.cargo}” ficou com ${questoes(a.total)}.`),
          { tipo: 'pequeno', 'aria-label': `Juntar as peças de ${a.prova.cargo}, ${a.prova.orgao} ${a.prova.ano}` }))));
    }
    const todas = botao(`Juntar todas as ${numero(lista.length)}`, async () => {
      const pares = lista.map((a) => par(a, a.opcoes[0]));
      if (!await confirmar('Juntar as peças', [
        `${contar(lista.length, 'prova fica', 'provas ficam')} com as peças sugeridas${busca.value.trim() ? ', só as da busca' : ''}.`,
        'As questões não mudam, e o histórico continua o mesmo. Dá para desfazer logo depois, ou separar cada prova na página dela.'], 'Juntar')) return;
      todas.disabled = true;
      todas.textContent = 'Juntando…';
      await juntar(pares, (r) => `${contar(r.provas.length, 'prova ficou completa', 'provas ficaram completas')}.`);
    }, { tipo: 'principal', 'data-juntar-todas': '' });
    const tabela = h('table',
      h('thead', h('tr', ['Prova', 'Concurso', 'Peças que faltam', 'Total'].map((t) => h('th', { scope: 'col', classe: t === 'Total' ? 'numeros' : '' }, t)), h('th', h('span.so-leitor', 'Ações')))),
      corpo);
    listaNoCelular(tabela);
    trocar(areaSem,
      h('div.linha.entre', h('h2', { id: 'titulo-sem-duvida' }, `Sem dúvida · ${numero(lista.length)}`), lista.length > 0 && todas),
      h('p.apoio', 'Uma só combinação de peças completa a numeração, ou uma combina melhor pelo nome do bloco.'),
      lista.length ? h('div.rolavel', tabela) : h('p.apoio', busca.value.trim() ? 'Nenhuma da busca.' : 'Nenhuma.'),
      lista.length > mostrarSem && h('div', botao('Mostrar mais', () => { mostrarSem += POR_VEZ; desenharSem(); })));
  }

  function desenharCom() {
    const lista = dados.com_duvida.filter(casa);
    const itens = h('ul.lista.sugestoes-com-duvida');
    for (const a of lista.slice(0, mostrarCom)) {
      const nome = `opcoes-${a.prova.id}`;
      const escolhas = h('fieldset.pilha.junta', h('legend.rotulo', 'Qual bloco entra?'),
        rotulos(a.opcoes).map((rotulo, i) => opcao('radio', rotulo, { name: nome, value: String(i), checked: i === 0 })));
      const juntarEscolha = () => {
        const i = Number(escolhas.querySelector('input:checked')?.value ?? 0);
        const total = a.prova.questoes + a.opcoes[i].reduce((s, b) => s + b.questoes, 0);
        return juntar([par(a, a.opcoes[i])], () => `“${a.prova.cargo}” ficou com ${questoes(total)}.`);
      };
      itens.append(h('li.pilha.junta', { 'data-sugestao': a.prova.id },
        h('p', h('strong', cabecaDaProva(a)), h('br'), h('span.apoio', `${a.prova.banca} · ${a.prova.orgao} · ${a.prova.ano}`)),
        escolhas,
        h('div', botao('Juntar a escolhida', juntarEscolha, { tipo: 'pequeno', 'aria-label': `Juntar a escolhida a ${a.prova.cargo}, ${a.prova.orgao} ${a.prova.ano}` }))));
    }
    trocar(areaCom,
      h('h2', { id: 'titulo-com-duvida' }, `Com dúvida · ${numero(lista.length)}`),
      h('p.apoio', 'Mais de um bloco serve para os números que faltam, e o nome não diz qual. O edital do concurso diz: escolha o bloco do cargo e junte.'),
      lista.length ? itens : h('p.apoio', busca.value.trim() ? 'Nenhuma da busca.' : 'Nenhuma.'),
      lista.length > mostrarCom && h('div', botao('Mostrar mais', () => { mostrarCom += POR_VEZ; desenharCom(); })));
  }

  function desenhar() {
    const nada = !dados.sem_duvida.length && !dados.com_duvida.length;
    vazio.hidden = !nada;
    areaSem.hidden = nada;
    areaCom.hidden = nada || !dados.com_duvida.length;
    formulario.hidden = nada;
    if (nada) return;
    desenharSem();
    desenharCom();
  }

  let espera;
  busca.addEventListener('input', () => {
    clearTimeout(espera);
    espera = setTimeout(() => { mostrarSem = POR_VEZ; mostrarCom = POR_VEZ; desenhar(); }, 200);
  });
  const formulario = h('form.linha.alinha-embaixo', { role: 'search', onsubmit: (e) => e.preventDefault() }, campo('Buscar', busca));
  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/provas' }, 'Provas')), h('h1', { tabindex: -1 }, 'Juntar peças de provas'),
      h('p', 'Algumas provas foram gravadas em peças: o bloco comum a vários cargos, como “Conhecimentos básicos”, ficou como uma prova à parte. Juntar põe as questões do bloco na prova do cargo, que fica completa para resolver e fazer simulado. As questões não mudam, e dá para separar depois.'))),
    formulario, vazio, areaSem, areaCom);
  desenhar();
  return undefined;
}

/** Na página da prova: as peças juntas, a prova de que esta é peça e o comando de juntar à mão. */
export function secaoDePecas(p, recarregar) {
  const { juntas, peca_de: pecaDe } = p.pecas;
  const separar = async (b) => {
    const pares = [{ prova: p.id, pecas: [b.id] }];
    if (!await tentar(() => api('POST', '/api/pecas/separar', { pares }))) return;
    await recarregar();
    avisar(`“${b.nome}” saiu desta prova. As questões continuam na prova de origem.`, {
      rotulo: 'Desfazer', daTela: true,
      acao: async () => { if (await tentar(() => api('POST', '/api/pecas/juntar', { pares }))) await recarregar(); },
    });
  };
  return [
    juntas.length > 0 && h('section.folha.pilha', { 'aria-labelledby': 'titulo-pecas-juntas', 'data-pecas-juntas': '' },
      h('h2', { id: 'titulo-pecas-juntas' }, 'Peças juntas nesta prova'),
      h('ul.lista', juntas.map((b) => h('li.linha.entre', { 'data-peca': b.id },
        h('span', h('a', { href: `#/provas/${b.id}` }, b.nome), h('span.apoio', ` · ${faixa(b)} · ${questoes(b.questoes)}`), b.na_lixeira && h('span.apoio', ' · na lixeira')),
        botao('Separar', () => separar(b), { tipo: 'pequeno discreto', 'aria-label': `Separar ${b.nome}` }))))),
    pecaDe.length > 0 && h('p.apoio', { 'data-peca-de': '' }, 'Esta prova é peça de: ',
      pecaDe.map((x, i) => [i ? ', ' : '', h('a', { href: `#/provas/${x.id}` }, x.nome)]), '.'),
  ];
}

export async function juntarComOutra(p, recarregar) {
  const { provas } = await api('GET', `/api/provas/${p.id}/pecas`);
  const caixas = provas.map((b) => {
    const motivo = b.junta ? 'já está junta' : b.repetidos ? `os números ${b.repetidos} já existem nesta prova` : '';
    return opcao('checkbox', `${b.cargo} · ${faixa(b)} · ${questoes(b.questoes)}`, { value: String(b.id), disabled: Boolean(motivo), 'data-candidata': b.id }, motivo || null);
  });
  const corpo = provas.length
    ? [h('p', `Provas do mesmo concurso (${p.banca}, ${p.orgao}, ${p.ano}). As marcadas entram nesta prova, cada uma numa parte nova, com os números que já têm.`),
      h('fieldset.pilha.junta', h('legend.so-leitor', 'Provas do mesmo concurso'), caixas)]
    : [h('p', `Nenhuma outra prova do mesmo concurso (${p.banca}, ${p.orgao}, ${p.ano}) está no programa.`)];
  const escolhidas = await caixa({
    titulo: 'Juntar com outra prova', largo: true, corpo,
    acoes: provas.length
      ? [{ texto: 'Cancelar', valor: null }, { texto: 'Juntar', tipo: 'principal', valor: 'ok' }]
      : [{ texto: 'Fechar', valor: null }],
  });
  if (!escolhidas) return;
  const pecas = caixas.map((c) => c.querySelector('input')).filter((i) => i.checked).map((i) => Number(i.value));
  if (!pecas.length) { avisar('Nenhuma prova foi marcada.'); return; }
  const r = await tentar(() => api('POST', '/api/pecas/juntar', { pares: [{ prova: p.id, pecas }] }));
  if (!r) return;
  await recarregar();
  avisar(`A prova ficou com ${questoes(r.provas[0].questoes)}.`);
}
