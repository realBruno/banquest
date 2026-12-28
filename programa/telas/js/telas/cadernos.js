// Cadernos e pastas: a lista de pastas, o que há dentro de cada uma e os caminhos para criar cadernos.

import {
  api, avisar, botao, caixa, campo, confirmar, confirmarDigitando, contar, dataHora, h, mostrarErro, opcao, questoes, selecao,
  tentar, trocar,
} from '../base.js';
import { icone } from '../icones.js';
import { escolherNo } from '../pecas/escolher-no.js';
import { Mapa } from '../pecas/arvore.js';
import { caixaDeCriar, criarCaderno } from '../pecas/criar-caderno.js';
import { campoDePasta } from '../pecas/destino.js';
import { atualizarContas } from '../principal.js';

let visao = 'lista';

export async function abrir(raiz, endereco) {
  if (endereco.partes[0]) return abrirPasta(raiz, endereco, Number(endereco.partes[0]));
  return abrirLista(raiz);
}

// Pela folha de estilo do elemento: a regra de segurança da página não aceita estilo escrito no HTML.
const largura = (elemento, pct) => { elemento.style.width = `${pct}%`; return elemento; };

// Desempenho sob demanda: o link vira uma barra, com os números escritos ao lado (não só ao apontar)

function desempenho(tipo, id, rotulo) {
  const lugar = h('div.desempenho', { 'data-desempenho': `${tipo}-${id}` });
  let base = 'resolvidas';
  let dados = null;
  const desenhar = () => {
    if (!dados) { trocar(lugar, botao('Ver desempenho', carregar, { tipo: 'discreto pequeno', 'aria-label': `Ver o desempenho de ${rotulo}` })); return; }
    const d = dados;
    const divisor = base === 'resolvidas' ? d.resolvidas : d.questoes;
    const pct = (n) => (divisor ? Math.round((1000 * n) / divisor) / 10 : 0);
    trocar(lugar,
      h('div.barra-de-desempenho', { 'aria-hidden': 'true' }, largura(h('span.parte-acertos'), pct(d.acertos)), largura(h('span.parte-erros'), pct(d.erros))),
      h('p.apoio.numeros', `${contar(d.acertos, 'acerto', 'acertos')} (${pct(d.acertos).toLocaleString('pt-BR')}%) e ${contar(d.erros, 'erro', 'erros')} (${pct(d.erros).toLocaleString('pt-BR')}%) `,
        base === 'resolvidas' ? `em ${contar(d.resolvidas, 'resolvida', 'resolvidas')}` : `em ${questoes(d.questoes)}`,
        ' · ', h('button.link', { type: 'button', onclick: () => { base = base === 'resolvidas' ? 'total' : 'resolvidas'; desenhar(); } }, base === 'resolvidas' ? 'sobre o total' : 'sobre as resolvidas')));
  };
  async function carregar() {
    const r = await tentar(() => api('POST', '/api/cadernos/desempenho', tipo === 'caderno' ? { cadernos: [id] } : { pastas: [id] }));
    if (!r) return;
    dados = (tipo === 'caderno' ? r.cadernos : r.pastas)[id];
    desenhar();
    lugar.querySelector('button')?.focus();
  }
  desenhar();
  return lugar;
}

// Lista de pastas

async function abrirLista(raiz) {
  const r = await api('GET', '/api/cadernos');
  const busca = h('input', { type: 'search', placeholder: 'Nome do caderno', 'aria-label': 'Procurar caderno pelo nome' });
  const achados = h('div', { 'aria-live': 'polite' });
  const lista = h('ul', { classe: `pastas-de-cadernos ${visao === 'grade' ? 'em-grade' : 'lista'}` });
  const emGrade = botao('Ver em grade', () => {
    visao = visao === 'grade' ? 'lista' : 'grade';
    lista.className = `pastas-de-cadernos ${visao === 'grade' ? 'em-grade' : 'lista'}`;
    emGrade.setAttribute('aria-pressed', String(visao === 'grade'));
  }, { tipo: 'pequeno', 'aria-pressed': String(visao === 'grade') });

  const desenharPastas = (pastas) => trocar(lista, pastas.map((p) => h('li.pasta-de-cadernos', { 'data-pasta': p.id },
    h('div.linha-de-item', icone('pasta'),
      h('div.nome-e-dados',
        h('h2', h('a', { href: `#/cadernos/${p.id}` }, p.nome)),
        h('p.apoio', `${contar(p.cadernos, 'caderno', 'cadernos')}${p.subpastas ? `, ${contar(p.subpastas, 'subpasta', 'subpastas')}` : ''}`)),
      desempenho('pasta', p.id, `a pasta ${p.nome}`),
      h('div.linha.junta',
        botao('Renomear', () => renomearPasta(p, recarregar), { tipo: 'pequeno discreto', 'aria-label': `Renomear a pasta ${p.nome}` }),
        !p.inicial && botao('Excluir', () => excluirPasta(p, recarregar), { tipo: 'pequeno discreto perigo', 'aria-label': `Excluir a pasta ${p.nome}` }))))));

  async function recarregar() {
    const novo = await api('GET', '/api/cadernos');
    desenharPastas(novo.pastas);
    atualizarContas();
  }

  async function procurar() {
    const texto = busca.value.trim();
    if (!texto) { achados.replaceChildren(); return; }
    const { cadernos } = await api('GET', `/api/cadernos/busca?texto=${encodeURIComponent(texto)}`, undefined, { quieto: true });
    trocar(achados, h('section.folha', h('h2', cadernos.length ? `${contar(cadernos.length, 'caderno encontrado', 'cadernos encontrados')}` : 'Nenhum caderno com esse nome'),
      h('ul.lista', cadernos.map((c) => h('li', h('a', { href: `#/caderno/${c.id}` }, c.nome), h('span.apoio', ` · ${c.caminho.join(' › ')} · ${questoes(c.questoes)}`))))));
  }
  let espera = null;
  busca.addEventListener('input', () => { clearTimeout(espera); espera = setTimeout(procurar, 250); });

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Cadernos'), h('p', 'Um caderno guarda uma seleção de questões para resolver aos poucos, com placar, tempo e estatísticas. Os cadernos ficam em pastas.')),
      h('div.linha', botao('Nova pasta', () => novaPasta(null, recarregar)), botao([icone('novo'), 'Novo caderno'], novoCaderno, { tipo: 'principal' }))),
    r.atalhos.length > 0 && h('section.folha', { 'data-atalhos': '' }, h('h2', 'Atalhos'), h('ul.linha', r.atalhos.map((c) => h('li', h('a.botao', { href: `#/caderno/${c.id}` }, '★ ', c.nome))))),
    h('section.folha.pilha',
      h('div.linha.entre', campo('Procurar caderno', busca), h('div.linha', emGrade, h('a.botao.pequeno', { href: '#/lixeira' }, 'Lixeira'))),
      achados, lista));
  desenharPastas(r.pastas);
  return undefined;
}

async function novaPasta(mae, depois) {
  const entrada = h('input', { type: 'text', maxlength: 120 });
  const feito = await caixa({
    titulo: mae ? 'Nova subpasta' : 'Nova pasta',
    corpo: [campo('Nome', entrada)],
    acoes: [{ texto: 'Cancelar', valor: null }, {
      texto: 'Criar', tipo: 'principal',
      antes: async () => { try { await api('POST', '/api/cadernos/pastas', { nome: entrada.value, mae }); return true; } catch (erro) { await mostrarErro(erro); return false; } },
    }],
    aoAbrir: () => entrada.focus(),
  });
  if (feito) { await depois(); avisar(`${mae ? 'Subpasta' : 'Pasta'} “${entrada.value.trim()}” criada.`); }
}

async function renomearPasta(p, depois) {
  const entrada = h('input', { type: 'text', maxlength: 120, value: p.nome });
  const feito = await caixa({
    titulo: 'Renomear a pasta',
    corpo: [campo('Nome', entrada)],
    acoes: [{ texto: 'Cancelar', valor: null }, {
      texto: 'Salvar', tipo: 'principal',
      antes: async () => { try { await api('POST', `/api/cadernos/pastas/${p.id}/renomear`, { nome: entrada.value }); return true; } catch (erro) { await mostrarErro(erro); return false; } },
    }],
    aoAbrir: () => { entrada.focus(); entrada.select(); },
  });
  if (feito) await depois();
}

async function excluirPasta(p, depois) {
  const impacto = await tentar(() => api('GET', `/api/cadernos/pastas/${p.id}/impacto`));
  if (!impacto) return;
  const confirmacao = await confirmarDigitando({
    titulo: `Excluir a pasta “${p.nome}”?`,
    corpo: [h('p', 'Tudo o que está dentro dela sai junto:', ' ',
      h('strong', [impacto.subpastas && contar(impacto.subpastas, 'subpasta', 'subpastas'), contar(impacto.cadernos, 'caderno', 'cadernos')].filter(Boolean).join(' e ')), '.'),
    h('p', 'Os cadernos vão para a lixeira, onde ficam 30 dias. As questões e o histórico continuam.')],
    palavra: impacto.palavra,
    texto: 'Excluir a pasta',
  });
  if (!confirmacao) return;
  const r = await tentar(() => api('POST', `/api/cadernos/pastas/${p.id}/excluir`, { confirmacao }));
  if (!r) return;
  await depois();
  avisar(`Pasta excluída. ${contar(r.cadernos, 'caderno foi', 'cadernos foram')} para a lixeira.`, { rotulo: 'Abrir a lixeira', acao: () => { location.hash = '#/lixeira'; } });
}

/** Novo caderno a partir da lista: de uma prova, de uma matéria ou assunto, ou por códigos. */
async function novoCaderno() {
  const de = await caixa({
    titulo: 'Novo caderno',
    corpo: [h('p', 'De onde vêm as questões?'), h('p.apoio', 'O filtro junta banca, matéria, ano e o que mais você quiser. Os outros caminhos são atalhos.')],
    acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Pelos códigos', valor: 'codigos' }, { texto: 'De uma prova', valor: 'prova' }, { texto: 'De uma matéria ou assunto', valor: 'no' }, { texto: 'Pelo filtro', tipo: 'principal', valor: 'filtro' }],
  });
  if (de === 'filtro') { location.hash = '#/filtro'; return; }
  if (de === 'no') {
    const { nos, ordem } = await api('GET', '/api/arvore');
    if (!nos.length) { avisar('Crie primeiro a árvore de matérias e assuntos.'); return; }
    const escolha = await escolherNo({ titulo: 'Escolha a matéria ou o assunto', apoio: 'Os assuntos de dentro entram junto.', mapa: new Mapa(nos, ordem) });
    if (escolha?.no) await criarCaderno({ origem: [{ tipo: 'no', no: escolha.no.id }], nome: escolha.no.nome });
  } else if (de === 'prova') {
    const prova = await escolherProva();
    if (prova) await criarCaderno({ origem: [{ tipo: 'prova', prova: prova.id }], nome: prova.nome, organizacao: 'prova' });
  } else if (de === 'codigos') {
    const entrada = h('textarea', { rows: 4, placeholder: 'Por exemplo: 120 121 305' });
    const codigos = await caixa({
      titulo: 'Caderno pelos códigos',
      corpo: [campo('Códigos das questões, separados por espaço', entrada)],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Continuar', tipo: 'principal',
        antes: () => {
          const lista = entrada.value.split(/[\s,;]+/).filter(Boolean);
          if (lista.length && lista.every((c) => /^\d+$/.test(c))) return lista.map(Number);
          entrada.setAttribute('aria-invalid', 'true');
          entrada.focus();
          return false;
        },
      }],
      aoAbrir: () => entrada.focus(),
    });
    if (Array.isArray(codigos)) await criarCaderno({ origem: [{ tipo: 'codigos', codigos }], nome: 'Questões escolhidas' });
  }
}

async function escolherProva() {
  const busca = h('input', { type: 'search', placeholder: 'Órgão, cargo, banca ou ano', 'aria-label': 'Procurar prova' });
  const lista = h('ul.lista.lista-de-escolha');
  let escolhida = null;
  async function procurar(fechar) {
    const r = await api('GET', `/api/provas?busca=${encodeURIComponent(busca.value)}`, undefined, { quieto: true });
    trocar(lista, r.provas.length ? r.provas.map((p) => h('li', h('button.item-de-pasta', {
      type: 'button', onclick: () => { escolhida = p; fechar('feito'); },
    }, h('span', h('strong', p.nome), h('span.apoio.nivel', `${p.orgao} · ${p.cargo} · ${p.banca} · ${p.ano} · ${questoes(p.questoes)}`)))))
      : h('li.apoio', 'Nenhuma prova encontrada.'));
  }
  await caixa({
    titulo: 'Escolha a prova', largo: true, cheia: true,
    corpo: (fechar) => {
      let espera = null;
      busca.addEventListener('input', () => { clearTimeout(espera); espera = setTimeout(() => procurar(fechar), 250); });
      procurar(fechar);
      return [campo('Procurar', busca), h('div.rolagem.previa-caixa', lista)];
    },
    acoes: [{ texto: 'Cancelar', valor: null }],
    aoAbrir: () => busca.focus(),
  });
  return escolhida;
}

// Dentro da pasta

async function abrirPasta(raiz, endereco, id) {
  let ordem = 'nome';
  let selecionando = false;
  const selecionados = new Set();
  let p = null;
  const corpo = h('div.pilha');
  const barra = h('div.barra-de-selecao', { hidden: true, role: 'region', 'aria-label': 'Itens selecionados' });

  async function carregar() {
    p = await api('GET', `/api/cadernos/pastas/${id}?ordem=${ordem}`);
    endereco.titulo(p.nome);
    desenhar();
  }

  function linhaDoCaderno(c) {
    const marcar = selecionando && h('input', {
      type: 'checkbox', checked: selecionados.has(c.id), 'aria-label': `Selecionar ${c.nome}`,
      onchange: (e) => { if (e.target.checked) selecionados.add(c.id); else selecionados.delete(c.id); desenharBarra(); },
    });
    const menu = h('details.mais-acoes', h('summary.botao.pequeno.discreto', { 'aria-label': `Ações do caderno ${c.nome}` }, icone('mais'), 'Ações'),
      h('ul.menu-suspenso',
        h('li', botao('Renomear', () => { menu.open = false; renomearCaderno(c); }, { tipo: 'discreto' })),
        h('li', botao(c.atalho ? 'Tirar o atalho' : 'Criar atalho', () => { menu.open = false; atalho(c); }, { tipo: 'discreto' })),
        h('li', botao('Unir', () => { menu.open = false; ligarSelecao(c.id); }, { tipo: 'discreto' })),
        h('li', botao('Mover', () => { menu.open = false; ligarSelecao(c.id); }, { tipo: 'discreto' })),
        h('li', h('a.botao.discreto', { href: `#/caderno/${c.id}/impressao` }, 'Imprimir')),
        h('li', botao('Excluir', () => { menu.open = false; ligarSelecao(c.id); }, { tipo: 'discreto perigo' }))));
    return h('li.caderno-na-lista', { 'data-caderno': c.id },
      h('div.linha-de-item', marcar, icone('cadernos'),
        h('div.nome-e-dados',
          h('h3', h('a', { href: `#/caderno/${c.id}` }, c.nome), c.atalho && h('span.marca-de-atalho', { title: 'Tem atalho' }, ' ★', h('span.so-leitor', ' (com atalho)'))),
          h('p.apoio', `${questoes(c.questoes)} · criado ${dataHora(c.criado_em)}${c.aberto_em ? ` · aberto ${dataHora(c.aberto_em)}` : ''}`)),
        desempenho('caderno', c.id, c.nome), menu));
  }

  function desenhar() {
    const subpastas = p.subpastas.map((s) => h('li.subpasta', { 'data-subpasta': s.id },
      h('details', { open: true },
        h('summary', h('span.linha', h('span', { 'aria-hidden': 'true' }, '▸ '), h('strong', s.nome), h('span.apoio', contar(s.cadernos.length, 'caderno', 'cadernos')))),
        h('div.linha.acoes-da-subpasta',
          botao('Renomear', () => renomearPasta(s, carregar), { tipo: 'pequeno discreto', 'aria-label': `Renomear a subpasta ${s.nome}` }),
          botao('Excluir', () => excluirPasta(s, carregar), { tipo: 'pequeno discreto perigo', 'aria-label': `Excluir a subpasta ${s.nome}` })),
        desempenho('pasta', s.id, `a subpasta ${s.nome}`),
        s.cadernos.length ? h('ul.lista', s.cadernos.map(linhaDoCaderno)) : h('p.apoio', 'Nenhum caderno nesta subpasta.'))));
    const vazia = !p.cadernos.length && !p.subpastas.length;
    trocar(corpo,
      h('div.cabeca', h('div',
        h('p.migalha', h('a', { href: '#/cadernos' }, 'Cadernos'), p.mae && [' › ', h('a', { href: `#/cadernos/${p.mae.id}` }, p.mae.nome)]),
        h('h1', { tabindex: -1 }, p.nome)),
      h('div.linha',
        !p.mae && botao('Nova subpasta', () => novaPasta(id, carregar), { tipo: 'discreto' }),
        botao('Renomear', () => renomearPasta(p, carregar), { tipo: 'discreto' }),
        !p.inicial && botao('Excluir', () => excluirPasta(p, async () => { location.hash = '#/cadernos'; }), { tipo: 'discreto perigo' }),
        botao('Criar caderno a partir da pasta', criarDaPasta, { tipo: 'principal' }))),
      h('section.folha.pilha',
        h('div.linha.entre',
          campo('Ordenar por', selecao([['nome', 'Nome'], ['criacao', 'Criação'], ['acesso', 'Último acesso']], ordem, (v) => { ordem = v; carregar(); })),
          h('div.linha', botao(selecionando ? 'Parar de selecionar' : 'Selecionar', () => (selecionando ? desligarSelecao() : ligarSelecao()), { tipo: 'pequeno', 'aria-pressed': String(selecionando) }),
            desempenho('pasta', id, `a pasta ${p.nome}`))),
        barra,
        vazia ? h('div.vazio', h('h2', 'Pasta vazia'), h('p', 'Crie um caderno a partir de uma prova, de um assunto ou pela lista de cadernos.'), h('a.botao', { href: '#/cadernos' }, 'Voltar aos cadernos'))
          : h('ul.lista.itens-da-pasta', subpastas, p.cadernos.map(linhaDoCaderno))));
    desenharBarra();
  }

  function desenharBarra() {
    barra.hidden = !selecionando;
    if (!selecionando) return;
    const n = selecionados.size;
    trocar(barra, h('div.faixa',
      h('p', { role: 'status' }, n ? `${contar(n, 'caderno selecionado', 'cadernos selecionados')}.` : 'Marque os cadernos.'),
      h('div.linha',
        botao('Mover', mover, { tipo: 'pequeno', disabled: !n }),
        botao('Unir', unir, { tipo: 'pequeno', disabled: n < 2, title: 'Escolha 2 ou mais cadernos' }),
        botao('Excluir', excluir, { tipo: 'pequeno perigo', disabled: !n }),
        botao('Cancelar', desligarSelecao, { tipo: 'pequeno discreto' }))));
  }
  function ligarSelecao(marcado) {
    selecionando = true;
    if (marcado) selecionados.add(marcado);
    desenhar();
    barra.querySelector('button:not([disabled])')?.focus();
  }
  function desligarSelecao() { selecionando = false; selecionados.clear(); desenhar(); }

  const nomeDe = (cid) => [...p.cadernos, ...p.subpastas.flatMap((s) => s.cadernos)].find((c) => c.id === cid)?.nome ?? '';

  async function mover() {
    const destino = await campoDePasta({ semSugerir: true });
    const feito = await caixa({
      titulo: `Mover ${contar(selecionados.size, 'caderno', 'cadernos')}`,
      corpo: [destino.campo],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Mover', tipo: 'principal',
        antes: async () => {
          if (!destino.ler()) { destino.lista.focus(); return false; }
          try { await api('POST', '/api/cadernos/mover', { cadernos: [...selecionados], pasta: destino.ler() }); return true; } catch (erro) { await mostrarErro(erro); return false; }
        },
      }],
      aoAbrir: () => destino.lista.focus(),
    });
    if (!feito) return;
    avisar(`${contar(selecionados.size, 'caderno movido', 'cadernos movidos')}.`);
    desligarSelecao();
    await carregar();
  }

  async function unir() {
    const lista = [...selecionados];
    const importar = h('input', { type: 'checkbox' });
    const apagar = h('input', { type: 'checkbox' });
    const aviso = h('p.texto-erro', { hidden: true }, 'Os originais vão para a lixeira. Dá para restaurar por 30 dias, mas a união não se desfaz.');
    apagar.addEventListener('change', () => { aviso.hidden = !apagar.checked; });
    const feitos = await caixaDeCriar({
      titulo: 'Unir cadernos', nome: lista.map(nomeDe).join(' + ').slice(0, 120), comSemResolvidas: false, comQuantidade: false, comOrganizacao: false,
      apoio: 'As questões repetidas entram uma vez só.',
      previa: async () => (await api('POST', '/api/cadernos/da-pasta/previa', { incluir: { cadernos: lista }, remover: {} }, { quieto: true })).questoes,
      gerar: async (d) => [(await api('POST', '/api/cadernos/unir', {
        cadernos: lista, nome: d.nome, pasta: d.pasta, importar_respostas: importar.checked, excluir_originais: apagar.checked,
      })).caderno],
      extra: [h('label.opcao', importar, h('span', 'Trazer as respostas dos originais')), h('label.opcao', apagar, h('span', 'Excluir os originais')), aviso],
    });
    if (feitos?.length) { avisar('Cadernos unidos.'); location.hash = `#/caderno/${feitos[0]}`; }
  }

  async function excluir() {
    const n = selecionados.size;
    if (!await confirmar(`Mandar ${contar(n, 'caderno', 'cadernos')} para a lixeira?`, 'Ficam 30 dias na lixeira e podem ser restaurados. As questões e o histórico continuam.', 'Excluir', { perigo: true })) return;
    if (await tentar(() => api('POST', '/api/cadernos/excluir', { cadernos: [...selecionados] })) === undefined) return;
    desligarSelecao();
    await carregar();
    atualizarContas();
    avisar(`${contar(n, 'caderno foi', 'cadernos foram')} para a lixeira.`, { rotulo: 'Abrir a lixeira', acao: () => { location.hash = '#/lixeira'; } });
  }

  async function renomearCaderno(c) {
    const entrada = h('input', { type: 'text', maxlength: 120, value: c.nome });
    const feito = await caixa({
      titulo: 'Renomear o caderno', corpo: [campo('Nome', entrada)],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Salvar', tipo: 'principal',
        antes: async () => { try { await api('POST', `/api/cadernos/${c.id}/renomear`, { nome: entrada.value }); return true; } catch (erro) { await mostrarErro(erro); return false; } },
      }],
      aoAbrir: () => { entrada.focus(); entrada.select(); },
    });
    if (feito) await carregar();
  }

  async function atalho(c) {
    if (await tentar(() => api('POST', `/api/cadernos/${c.id}/atalho`, { ligado: !c.atalho })) === undefined) return;
    avisar(c.atalho ? `Atalho de “${c.nome}” tirado.` : `Atalho criado. “${c.nome}” aparece no alto desta página.`);
    await carregar();
  }

  async function criarDaPasta() {
    const itens = [...p.subpastas.map((s) => ({ tipo: 'pastas', id: s.id, nome: `Subpasta ${s.nome}`, dentro: s.cadernos.length })),
      ...p.cadernos.map((c) => ({ tipo: 'cadernos', id: c.id, nome: c.nome, dentro: c.questoes })),
      ...p.subpastas.flatMap((s) => s.cadernos.map((c) => ({ tipo: 'cadernos', id: c.id, nome: `${s.nome} › ${c.nome}`, dentro: c.questoes, pasta: s.id })))];
    if (!itens.length) { avisar('A pasta está vazia.'); return; }
    const chave = (i) => `${i.tipo}-${i.id}`;
    const juntar = (marcados) => {
      const r = { cadernos: [], pastas: [] };
      for (const i of itens) if (marcados.has(chave(i))) r[i.tipo].push(i.id);
      return r;
    };
    const incluidos = new Set();
    const removidos = new Set();
    // 1. incluir
    const passo1 = await caixa({
      titulo: 'Criar a partir da pasta: 1. Incluir',
      corpo: [h('p', 'Escolha os cadernos e subpastas cujas questões entram.'),
        h('ul.pilha.junta', itens.map((i) => h('li', opcao('checkbox', i.nome, { onchange: (e) => (e.target.checked ? incluidos.add(chave(i)) : incluidos.delete(chave(i))) },
          i.tipo === 'pastas' ? contar(i.dentro, 'caderno', 'cadernos') : questoes(i.dentro)))))],
      acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Continuar', tipo: 'principal', antes: () => (incluidos.size ? true : (avisar('Escolha pelo menos um.'), false)) }],
    });
    if (!passo1) return;
    // 2. remover: o que foi incluído fica travado
    const passo2 = await caixa({
      titulo: 'Criar a partir da pasta: 2. Remover',
      corpo: [h('p', 'Se quiser, escolha cadernos cujas questões saem do resultado. Os incluídos ficam travados.'),
        h('ul.pilha.junta', itens.map((i) => h('li', opcao('checkbox', i.nome, {
          disabled: incluidos.has(chave(i)), checked: false,
          onchange: (e) => (e.target.checked ? removidos.add(chave(i)) : removidos.delete(chave(i))),
        }, incluidos.has(chave(i)) ? 'incluído' : undefined))))],
      acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Continuar', tipo: 'principal', valor: true }],
    });
    if (!passo2) return;
    // 3. quantidades e nome
    const incluir = juntar(incluidos);
    const remover = juntar(removidos);
    const feitos = await caixaDeCriar({
      titulo: 'Criar a partir da pasta: 3. Gerar', nome: `Da pasta ${p.nome}`.slice(0, 120), comSemResolvidas: false, comOrganizacao: false,
      previa: async () => (await api('POST', '/api/cadernos/da-pasta/previa', { incluir, remover }, { quieto: true })).questoes,
      gerar: async (d) => (await api('POST', '/api/cadernos/da-pasta', {
        nome: d.nome, incluir, remover, pasta: d.pasta, quantidade: d.quantidade, sorteio: d.sorteio, serie: d.serie,
      })).cadernos,
    });
    if (feitos?.length) location.hash = `#/caderno/${feitos[0]}`;
  }

  trocar(raiz, corpo);
  await carregar();
  return { aoMostrar: () => raiz.querySelector('h1')?.focus({ preventScroll: true }) };
}

