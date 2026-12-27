import { acompanhar, andamento, api, avisar, botao, caixa, campo, confirmar, contar, h, mostrarErro, numero, questoes, selecao, tentar, trocar, usarAtalhos } from '../base.js';
import { Mapa, seletor } from '../pecas/arvore.js';
import { criarNo, escolherNo } from '../pecas/escolher-no.js';
import { mostrarQuestao } from '../pecas/questao.js';
import { atualizarContas } from '../principal.js';

const RECORTES = { sem_materia: 'Sem matéria', so_materia: 'Só com matéria', conferir: 'Para conferir' };
const NA_LISTA = 50;

// Lembrada enquanto o programa está aberto, para "Repetir a última".
let ultima = null;

export async function abrir(raiz, endereco) {
  const pedido = endereco.consulta;
  const escopo = {
    recorte: RECORTES[pedido.get('recorte')] ? pedido.get('recorte') : 'sem_materia',
    prova: Number(pedido.get('prova')) || null,
    parte: Number(pedido.get('parte')) || null,
  };
  let modo = pedido.get('modo') === 'lista' ? 'lista' : 'uma';
  let prova = null;
  let mapa;
  let atual = null; // questão aberta, no modo uma a uma
  let itens = []; // questões mostradas, no modo lista
  let marcadas = new Set();
  let restam = 0;
  let ocupado = false;
  const feitas = []; // para desfazer enquanto a página estiver aberta

  const arvore = await api('GET', '/api/arvore');
  mapa = new Mapa(arvore.nos, arvore.ordem);

  // Partes fixas da tela

  const total = h('p', { role: 'status' });
  const centro = h('section.folha', { 'aria-label': 'Questões da fila' });
  const filtros = h('div.linha');
  const escolha = seletor({
    mapa, rotulo: 'Matéria ou assunto', altura: 'min(28rem, calc(100vh - 21rem))',
    aoEscolher: (no) => classificar(no),
    aoCriar: (nome) => criar(nome),
  });
  const recadoDaArvore = h('p.apoio');
  const lembrete = h('div.pilha.junta');
  const painel = h('section.folha.pilha.so-larga', { 'aria-label': 'Classificar em' }, escolha.caixa, recadoDaArvore, lembrete);
  const barra = h('div.barra-de-baixo');
  const colunas = h('div.duas-colunas', centro, painel);
  const modos = h('div.linha.alternar-lista', { role: 'group', 'aria-label': 'Como classificar' },
    botao('Uma a uma', () => trocarModo('uma'), { 'data-modo': 'uma' }),
    botao('Em lista', () => trocarModo('lista'), { 'data-modo': 'lista' }));

  // Fila

  const consulta = (extra = {}) => {
    const c = new URLSearchParams();
    for (const [nome, valor] of Object.entries({ ...escopo, ...extra })) if (valor) c.set(nome, valor);
    return c;
  };
  const buscar = (extra) => api('GET', `/api/fila?${consulta({ ...extra, sugestoes: 1 })}`);

  function guardarEndereco() {
    const c = consulta({ modo: modo === 'lista' ? 'lista' : '' });
    if (escopo.recorte === 'sem_materia') c.delete('recorte');
    history.replaceState(null, '', `#/classificar${c.size ? `?${c}` : ''}`);
  }

  async function recomecar({ depois, focar = true } = {}) {
    marcadas = new Set();
    guardarEndereco();
    if (modo === 'uma') await mostrarProxima(depois);
    else {
      const r = await buscar({ limite: NA_LISTA });
      itens = r.questoes;
      restam = r.restam;
      desenharLista(r.mais);
    }
    desenharFora();
    limparBusca();
    if (focar) focarNaBusca();
  }

  async function mostrarProxima(depois) {
    const r = await buscar({ depois, completas: 1 });
    restam = r.restam;
    atual = r.questoes[0] ?? null;
    if (atual) desenharQuestao();
    else if (restam) desenharFim();
    else desenharVazia();
  }

  const titulo = (q) => (q.numero ? `Questão ${q.numero}` : 'Questão própria');
  const ondeEsta = (q) => [q.nome, q.parte].filter(Boolean).join(' · ');

  // Sugestão pelas questões parecidas já classificadas (pedido do usuário em 22/12/2026). Só grava se aceitar.
  const sugerida = (q) => (q?.sugestao && mapa.por.get(q.sugestao.no) ? q.sugestao : null);
  const confianca = (s) => (s.segura ? 'confiança alta' : s.confianca >= 0.5 ? 'confiança média' : 'confiança baixa');

  function blocoDaSugestao(q) {
    const s = sugerida(q);
    if (!s) return null;
    return h('div.sugestao-da-fila', { 'data-sugestao': '' },
      h('div', h('p', 'Sugestão: ', h('strong', mapa.caminho(s.no)), ` · ${confianca(s)}`),
        h('p.apoio', 'Vem das questões parecidas que já têm matéria.')),
      botao('Aceitar a sugestão', () => aceitar(), { tipo: s.segura ? 'principal' : '', tecla: 'Alt+S', atalho: 'Alt+S' }));
  }

  // A matéria que o programa escolheu com pouca certeza (pedido do usuário em 23/12/2026).
  const porCento = (chance) => `${Math.max(1, Math.round(chance * 100))}%`;

  function blocoDaConferencia(q) {
    if (escopo.recorte !== 'conferir' || !q.no) return null;
    return h('div.sugestao-da-fila', { 'data-conferir': '' },
      h('div', h('p', 'O programa escolheu: ', h('strong', mapa.caminho(q.no))),
        h('p.apoio', `Chance de estar certa: ${porCento(q.chance)}. Se não for esta, escolha a certa ao lado.`)),
      botao('Está certa', () => conferidas([atual]), { tipo: 'principal', tecla: 'Alt+S', atalho: 'Alt+S' }));
  }

  /** Confirma a matéria que cada uma já tem. */
  const conferidas = (lista) => sozinha(async () => {
    if (!lista.length) { avisar('Marque ao menos uma questão da lista.'); return; }
    const grupos = new Map();
    for (const q of lista) grupos.set(q.no, [...(grupos.get(q.no) ?? []), q]);
    for (const [no, dela] of grupos) {
      const { anteriores } = await api('POST', '/api/classificacao', { questoes: dela.map((q) => q.codigo), no });
      feitas.push({ anteriores, no, lugar: dela[0].lugar, modo });
    }
    if (modo === 'uma') await recomecar({ depois: atual.lugar });
    else await tirarDaLista(lista, null);
    anunciar(`${contar(lista.length, 'questão conferida', 'questões conferidas')}.`);
  });

  const classificarTodas = () => sozinha(async () => {
    if (!await confirmar('Classificar todas as questões sem matéria?', [
      `O programa aprende com as que já têm matéria e escolhe a mais provável para as ${numero(restam)} que não têm. As que só têm a matéria ganham o assunto, quando dá para saber.`,
      'Leva cerca de 7 minutos e usa bastante o computador. As escolhas com pouca certeza ficam em “Para conferir”. Não dá para desfazer todas de uma vez, só corrigir as que estiverem erradas.',
    ], 'Classificar todas')) return;
    const { tarefa } = await api('POST', '/api/classificacao/todas');
    const barra = andamento('Classificando todas');
    const cancelar = botao('Cancelar', async () => { cancelar.disabled = true; await tentar(() => api('POST', `/api/tarefas/${tarefa}/cancelar`)); });
    trocar(centro, h('section.pilha', { 'aria-label': 'Classificar todas' }, h('h2', 'Classificando todas as questões'), barra.caixa,
      h('p.apoio', 'Nada muda antes do fim. Cancelar não grava nada.'), h('div.linha', cancelar)));
    cancelar.focus();
    let feito;
    try { feito = await acompanhar(tarefa, barra.atualizar); } catch (erro) { await recomecar(); await mostrarErro(erro); return; }
    const { nos } = await api('GET', '/api/arvore');
    mapa = new Mapa(nos, mapa.ordem);
    if (feito?.conferir) escopo.recorte = 'conferir';
    await recomecar();
    atualizarContas();
    if (!feito) { avisar('Cancelado. Nenhuma questão mudou.'); return; }
    if (!feito.materia && !feito.assunto) { avisar('Ainda não há questões classificadas que bastem para o programa aprender. Classifique ao menos 200.'); return; }
    avisar(`${contar(feito.materia, 'questão ganhou matéria', 'questões ganharam matéria')} e ${contar(feito.assunto, 'ganhou assunto', 'ganharam assunto')}. ${feito.conferir ? `${contar(feito.conferir, 'ficou', 'ficaram')} para conferir.` : ''}`, { tempo: 20000 });
  });

  const aceitar = () => {
    if (escopo.recorte === 'conferir') { conferidas(alvos()); return; }
    const s = modo === 'uma' && sugerida(atual);
    if (s) classificar(mapa.por.get(s.no));
  };

  const aceitarSeguras = () => sozinha(async () => {
    const seguras = itens.filter((q) => sugerida(q)?.segura);
    if (!seguras.length) return;
    const grupos = new Map();
    for (const q of seguras) grupos.set(q.sugestao.no, [...(grupos.get(q.sugestao.no) ?? []), q]);
    for (const [id, lista] of grupos) {
      const { anteriores } = await api('POST', '/api/classificacao', { questoes: lista.map((q) => q.codigo), no: id });
      for (const [, antes] of anteriores) { if (antes) mapa.contar(antes, -1); mapa.contar(id, 1); }
      feitas.push({ anteriores, no: id, lugar: lista[0].lugar, modo });
    }
    const saem = new Set(seguras.map((q) => q.codigo));
    itens = itens.filter((q) => !saem.has(q.codigo));
    marcadas = new Set();
    restam -= saem.size;
    if (!itens.length && restam) await recomecar({ focar: false }); else desenharLista(restam > itens.length);
    desenharFora();
    limparBusca();
    focarNaBusca();
    anunciar(`${contar(seguras.length, 'questão classificada', 'questões classificadas')} pelas sugestões de confiança alta.`);
    atualizarContas();
  });

  // A fila toda (ou a da prova): olha as sugestões em segundo plano e classifica as de confiança alta.
  const aceitarTodas = () => sozinha(async () => {
    const onde = prova ? ` de ${prova.nome}` : '';
    if (!await confirmar('Aceitar as sugestões de confiança alta da fila toda?', [
      `O programa vai olhar as ${contar(restam, 'questão', 'questões')} sem matéria${onde} e classificar as que têm sugestão de confiança alta. Nos testes com os seus dados, 97 de cada 100 ficaram na matéria certa.`,
      'Leva cerca de 1 minuto para cada 2.000 questões. Nada muda antes do fim, e depois dá para desfazer tudo de uma vez.',
    ], 'Começar')) return;
    const r = await api('POST', '/api/classificacao/aceitar-seguras', { prova: escopo.prova, parte: escopo.parte });
    const barra = andamento('Olhando as sugestões');
    const cancelar = botao('Cancelar', async () => { cancelar.disabled = true; await tentar(() => api('POST', `/api/tarefas/${r.tarefa}/cancelar`)); });
    trocar(centro, h('section.pilha', { 'aria-label': 'Sugestões da fila toda' }, h('h2', 'Olhando as sugestões da fila'), barra.caixa,
      h('p.apoio', 'Nada muda antes do fim. Cancelar não grava nada.'), h('div.linha', cancelar)));
    cancelar.focus();
    let feito;
    try { feito = await acompanhar(r.tarefa, barra.atualizar); } catch (erro) { await recomecar(); await mostrarErro(erro); return; }
    const { nos } = await api('GET', '/api/arvore');
    mapa = new Mapa(nos, mapa.ordem);
    await recomecar();
    atualizarContas();
    if (!feito) { avisar('Cancelado. Nenhuma questão mudou.'); return; }
    avisar(`${contar(feito.classificadas, 'questão classificada', 'questões classificadas')} de ${contar(feito.olhadas, 'olhada', 'olhadas')}. As outras continuam na fila, com a sugestão ao lado.`,
      feito.classificadas ? { acao: () => sozinha(() => desfazerTodas(feito.desfazer)), rotulo: 'Desfazer', tempo: 60000 } : {});
  });

  async function desfazerTodas(grupos) {
    let voltaram = 0;
    for (const g of grupos) voltaram += (await api('POST', '/api/classificacao/desfazer', g)).voltaram;
    const { nos } = await api('GET', '/api/arvore');
    mapa = new Mapa(nos, mapa.ordem);
    await recomecar();
    atualizarContas();
    avisar(`${contar(voltaram, 'questão voltou', 'questões voltaram')} para a fila.`);
  }

  function desenharQuestao() {
    trocar(centro,
      h('div.linha.entre', h('h2', titulo(atual)), h('a', { href: `#/questao/${atual.codigo}${atual.prova ? `?prova=${atual.prova}` : ''}` }, 'Abrir a questão')),
      h('div.sob-o-titulo', ondeEsta(atual) && h('p.apoio', ondeEsta(atual)), atual.no && escopo.recorte !== 'conferir' && h('p', 'Matéria atual: ', h('strong', mapa.caminho(atual.no)))),
      blocoDaSugestao(atual), blocoDaConferencia(atual),
      mostrarQuestao(atual.questao, { texto: atual.questao.texto }));
    window.scrollTo(0, 0);
  }

  function desenharFim() {
    trocar(centro, h('div.vazio', h('h2', 'Você chegou ao fim da fila'),
      h('p', `${contar(restam, 'questão pulada continua', 'questões puladas continuam')} aqui para depois.`),
      botao('Voltar ao começo', () => tentar(() => recomecar()), { tipo: 'principal', 'data-voltar': '1' })));
  }

  function desenharVazia() {
    const limitada = escopo.prova || escopo.recorte !== 'sem_materia';
    trocar(centro, h('div.vazio',
      h('h2', { so_materia: 'Nenhuma questão só com matéria', conferir: 'Nada para conferir' }[escopo.recorte] ?? 'Tudo classificado'),
      h('p', limitada ? 'Nada ficou para trás neste recorte.' : 'As questões novas aparecem aqui depois de importadas.'),
      h('div.linha',
        escopo.prova && botao('Ver a fila de todas as provas', () => limitar(null), { tipo: 'principal', 'data-voltar': '1' }),
        h('a.botao', { href: '#/arvore' }, 'Ver matérias e assuntos'),
        !escopo.prova && h('a.botao', { href: '#/importar' }, 'Importar uma prova'))));
  }

  function desenharLista(mais) {
    if (!itens.length) { desenharVazia(); return; }
    let ultimaMarcada = null;
    const todas = h('input', { type: 'checkbox', onchange: () => {
      for (const c of centro.querySelectorAll('tbody input')) marcar(c, todas.checked);
      contarMarcadas();
    } });
    const quantas = h('p', { role: 'status', 'data-marcadas': '1' });
    const marcar = (caixinha, sim) => {
      caixinha.checked = sim;
      if (sim) marcadas.add(Number(caixinha.value)); else marcadas.delete(Number(caixinha.value));
    };
    const contarMarcadas = () => {
      quantas.textContent = marcadas.size ? `${contar(marcadas.size, 'questão marcada', 'questões marcadas')}. Escolha a matéria ou o assunto.` : 'Marque as questões e escolha a matéria ou o assunto.';
      todas.checked = marcadas.size === itens.length;
      todas.indeterminate = marcadas.size > 0 && marcadas.size < itens.length;
    };
    const linha = (q) => h('tr',
      h('td', h('input', {
        type: 'checkbox', value: q.codigo, id: `marcar-${q.codigo}`, checked: marcadas.has(q.codigo),
        onclick: (e) => {
          const caixinhas = [...centro.querySelectorAll('tbody input')];
          const aqui = caixinhas.indexOf(e.target);
          // Com Shift, marca do último clique até aqui.
          const de = e.shiftKey && ultimaMarcada !== null ? ultimaMarcada : aqui;
          for (const c of caixinhas.slice(Math.min(de, aqui), Math.max(de, aqui) + 1)) marcar(c, e.target.checked);
          ultimaMarcada = aqui;
          contarMarcadas();
        },
      })),
      h('td', h('label', { for: `marcar-${q.codigo}` }, q.enunciado || 'Questão só com imagem'),
        h('p.apoio', [titulo(q), ondeEsta(q)].filter(Boolean).join(' · '), q.no ? ` · ${mapa.caminho(q.no)}` : ''),
        escopo.recorte === 'conferir' && h('p.apoio', { 'data-chance': '' }, `Chance de estar certa: ${porCento(q.chance)}`),
        sugerida(q) && h('p.apoio', { 'data-sugestao': '' }, 'Sugestão: ', h('strong', mapa.caminho(q.sugestao.no)), ` · ${confianca(q.sugestao)}`)),
      h('td.direita', h('a', { href: `#/questao/${q.codigo}${q.prova ? `?prova=${q.prova}` : ''}`, 'aria-label': `Abrir a questão de código ${q.codigo}` }, 'Abrir')));
    const corpo = h('tbody', itens.map(linha));
    const maisBotao = botao('Mostrar mais', () => tentar(async () => {
      const r = await buscar({ limite: NA_LISTA, depois: itens.at(-1).lugar });
      itens.push(...r.questoes);
      corpo.append(...r.questoes.map(linha));
      maisBotao.hidden = !r.mais;
      contarMarcadas();
      corpo.querySelector(`#marcar-${r.questoes[0]?.codigo}`)?.focus();
    }), { hidden: !mais });
    const seguras = itens.filter((q) => sugerida(q)?.segura).length;
    trocar(centro, h('div.linha.entre', h('label.opcao', todas, 'Marcar todas as mostradas'), quantas),
      seguras > 0 && h('div.linha.sugestao-da-fila', { 'data-seguras': '' },
        h('p', `${contar(seguras, 'questão mostrada tem', 'questões mostradas têm')} sugestão de confiança alta.`),
        botao(`Aceitar ${seguras === 1 ? 'a sugestão' : `as ${numero(seguras)} sugestões`}`, aceitarSeguras, { tipo: 'principal' })),
      escopo.recorte === 'conferir' && h('div.linha.sugestao-da-fila', { 'data-conferir': '' },
        h('p', 'Marque as que estão na matéria certa. Para corrigir, marque e escolha a matéria ao lado.'),
        botao('As marcadas estão certas', () => conferidas(alvos()), { tipo: 'principal' })),
      escopo.recorte === 'sem_materia' && h('div.linha.entre', { 'data-fila-toda': '' },
        h('p.apoio', `Na fila toda${prova ? ' desta prova' : ''}: ${contar(restam, 'questão sem matéria', 'questões sem matéria')}.`),
        botao('Aceitar todas as de confiança alta', aceitarTodas)),
      h('table.lista-da-fila', h('thead.so-leitor', h('tr', h('th', 'Marcar'), h('th', 'Questão'), h('th', 'Abrir'))), corpo), maisBotao);
    contarMarcadas();
  }

  /** Tudo o que fica em volta da questão. */
  function desenharFora() {
    total.textContent = restam ? `${restam === 1 ? 'Resta' : 'Restam'} ${questoes(restam)}${prova ? ' nesta prova' : ''}.` : 'Nenhuma questão na fila.';
    for (const b of modos.children) b.setAttribute('aria-pressed', String(b.dataset.modo === modo));
    trocar(filtros,
      campo('Mostrar', selecao(Object.entries(RECORTES), escopo.recorte, (v) => mudarRecorte(v))),
      prova && prova.partes.length > 1 && campo('Parte da prova', selecao([['', 'Todas'], ...prova.partes.map((p) => [p.id, p.nome])], escopo.parte ?? '', (v) => mudarParte(v))),
      h('div.campo', h('span.rotulo', 'Prova'), h('div.linha', h('span', { 'data-prova': prova?.id ?? '' }, prova?.nome ?? 'Todas'),
        botao(prova ? 'Trocar' : 'Escolher uma', escolherProva, { tipo: 'pequeno' }),
        prova && botao('Ver todas', () => limitar(null), { tipo: 'pequeno' }))),
      escopo.recorte === 'sem_materia' && !prova && restam > 0 && botao('Classificar todas', classificarTodas, { 'data-todas': '' }));

    const uma = modo === 'uma';
    const podeRepetir = ultima !== null && mapa.por.has(ultima);
    trocar(lembrete,
      podeRepetir && h('p.apoio', 'Última: ', h('strong', { 'data-ultima': '1' }, mapa.caminho(ultima))),
      h('div.linha',
        botao('Repetir a última', repetir, { tecla: 'Alt R', atalho: 'Alt+R', disabled: !podeRepetir || !temQuestao() }),
        uma && botao('Pular', pular, { tecla: 'Alt P', atalho: 'Alt+P', disabled: !atual }),
        botao('Desfazer', desfazer, { tecla: 'Alt Z', atalho: 'Alt+Z', disabled: !feitas.length })));
    trocar(barra,
      botao('Escolher matéria e assunto', escolherEmTelaCheia, { tipo: 'principal', disabled: !temQuestao() }),
      botao('Repetir', repetir, { disabled: !podeRepetir || !temQuestao(), 'aria-label': 'Repetir a última' }),
      uma && botao('Pular', pular, { disabled: !atual }),
      botao('Desfazer', desfazer, { disabled: !feitas.length }));
    recadoDaArvore.textContent = mapa.por.size ? 'Digite para buscar. Enter classifica.' : 'A árvore está vazia. Digite o nome da primeira matéria e aperte Enter para criar.';
    if (escolha.lista.mapa !== mapa) escolha.lista.trocarMapa(mapa);
  }

  const temQuestao = () => (modo === 'uma' ? !!atual : itens.length > 0);

  function limparBusca() {
    escolha.entrada.value = '';
    escolha.lista.buscar('');
    if (modo === 'uma' && atual?.no) escolha.lista.abrirEm(atual.no);
  }

  function focarNaBusca() {
    const saida = centro.querySelector('[data-voltar]');
    const primeira = modo === 'lista' && centro.querySelector('tbody input');
    if (saida) saida.focus();
    else if (primeira) primeira.focus({ preventScroll: true });
    else if (painel.offsetParent && temQuestao()) escolha.entrada.focus({ preventScroll: true });
    else raiz.querySelector('h1').focus({ preventScroll: true });
  }

  // Ações. Uma por vez: um segundo toque enquanto a primeira grava não vale.

  async function sozinha(acao) {
    if (ocupado) return;
    ocupado = true;
    try { await tentar(acao); } finally { ocupado = false; }
  }

  const alvos = () => (modo === 'uma' ? [atual].filter(Boolean) : itens.filter((q) => marcadas.has(q.codigo)));

  const classificar = (no) => sozinha(async () => {
    const escolhidas = alvos();
    if (!escolhidas.length) {
      if (modo === 'lista' && itens.length) avisar('Marque ao menos uma questão da lista.');
      return;
    }
    const { anteriores } = await api('POST', '/api/classificacao', { questoes: escolhidas.map((q) => q.codigo), no: no.id });
    for (const [, antes] of anteriores) { if (antes) mapa.contar(antes, -1); mapa.contar(no.id, 1); }
    ultima = no.id;
    feitas.push({ anteriores, no: no.id, lugar: escolhidas[0].lugar, modo });
    if (modo === 'uma') await recomecar({ depois: atual.lugar });
    else await tirarDaLista(escolhidas, no);
    anunciar(`${contar(escolhidas.length, 'questão classificada', 'questões classificadas')} em ${mapa.caminho(no.id)}.`);
    atualizarContas();
  });

  async function tirarDaLista(escolhidas, no) {
    const saem = new Set(escolhidas.filter(() => escopo.recorte !== 'so_materia' || no.pai !== null).map((q) => q.codigo));
    const onde = itens.findIndex((q) => saem.has(q.codigo));
    itens = itens.filter((q) => !saem.has(q.codigo));
    for (const q of itens) if (marcadas.has(q.codigo)) q.no = no.id;
    marcadas = new Set();
    restam -= saem.size;
    if (!itens.length && restam) { await recomecar({ focar: false }); } else desenharLista(restam > itens.length);
    desenharFora();
    limparBusca();
    focarNaBusca();
    const caixinhas = centro.querySelectorAll('tbody input');
    caixinhas[Math.min(Math.max(onde, 0), caixinhas.length - 1)]?.focus();
  }

  const repetir = () => { const no = mapa.por.get(ultima); if (no) classificar(no); };

  const pular = () => sozinha(async () => {
    if (modo !== 'uma' || !atual) return;
    await recomecar({ depois: atual.lugar });
  });

  const desfazer = () => sozinha(async () => {
    const ultimaFeita = feitas.at(-1);
    if (!ultimaFeita) return;
    const { voltaram } = await api('POST', '/api/classificacao/desfazer', ultimaFeita);
    feitas.pop();
    const { nos } = await api('GET', '/api/arvore');
    mapa = new Mapa(nos, mapa.ordem);
    // O lugar logo antes da questão, para ela voltar a ser a mostrada.
    const [a, b, codigo] = ultimaFeita.lugar.split('-').map(Number);
    await recomecar({ depois: `${a}-${b}-${codigo - 1}` });
    anunciar(voltaram ? `${contar(voltaram, 'questão voltou', 'questões voltaram')} a como ${voltaram === 1 ? 'estava' : 'estavam'}.` : 'A questão já tinha sido mudada em outro lugar, e continua como está.');
    atualizarContas();
  });

  const anunciar = (texto) => avisar(texto, { tempo: 4000, unico: 'classificar' });

  async function criar(nome) {
    if (!alvos().length && modo === 'lista') { avisar('Marque ao menos uma questão da lista.'); return; }
    const r = await criarNo({ mapa, nome });
    if (!r) return;
    mapa = r.mapa;
    desenharFora();
    await classificar(r.no);
  }

  async function escolherEmTelaCheia() {
    if (!alvos().length) { avisar('Marque ao menos uma questão da lista.'); return; }
    const r = await escolherNo({ titulo: 'Matéria e assunto', mapa, abrirEm: modo === 'uma' ? atual.no : null });
    if (!r) return;
    mapa = r.mapa;
    await classificar(r.no);
  }

  // Recortes

  const trocarModo = (novo) => { if (novo !== modo) { modo = novo; atual = null; itens = []; tentar(() => recomecar()); } };
  const mudarRecorte = (v) => { escopo.recorte = v; tentar(async () => { await recomecar({ focar: false }); filtros.querySelector('select').focus(); }); };
  const mudarParte = (v) => { escopo.parte = Number(v) || null; tentar(async () => { await recomecar({ focar: false }); filtros.querySelectorAll('select')[1].focus(); }); };

  async function limitar(id) {
    await tentar(async () => {
      prova = id ? await api('GET', `/api/provas/${id}`) : null;
      escopo.prova = id;
      escopo.parte = null;
      await recomecar();
    });
  }

  function escolherProva() {
    const busca = h('input', { type: 'search', placeholder: 'Nome, órgão, cargo, banca ou ano' });
    const lista = h('ul.lista');
    let vez = 0;
    caixa({
      titulo: 'Classificar as questões de uma prova',
      corpo: (fechar) => {
        const carregar = async () => {
          const minha = ++vez;
          const r = await tentar(() => api('GET', `/api/provas?busca=${encodeURIComponent(busca.value)}`));
          if (!r || minha !== vez) return;
          trocar(lista, r.provas.map((p) => h('li.linha.entre', h('div', h('strong', p.nome), h('p.apoio', `${p.orgao} · ${p.ano} · ${p.sem_materia ? `${questoes(p.sem_materia)} sem matéria` : 'tudo com matéria'}`)),
            botao('Escolher', () => { fechar('feito'); limitar(p.id); }, { tipo: 'pequeno', 'aria-label': `Escolher ${p.nome}` }))),
          !r.provas.length && h('li.apoio', 'Nenhuma prova encontrada.'));
        };
        busca.addEventListener('input', carregar);
        carregar();
        return [campo('Buscar prova', busca), lista];
      },
      acoes: [{ texto: 'Cancelar', valor: null }],
      aoAbrir: () => busca.focus(),
    });
  }

  // Digitar em qualquer ponto da página já busca na árvore.
  const digitou = (e) => {
    if (e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey || e.key.length !== 1 || e.key === ' ' || e.key === '?') return;
    if (document.querySelector('dialog[open]') || !painel.offsetParent) return;
    if (e.target.matches?.('input:not([type=checkbox]), textarea, select')) return;
    escolha.entrada.focus();
  };
  document.addEventListener('keydown', digitou);

  const semRepeticao = (acao) => (e) => { if (!e.repeat) acao(); };
  usarAtalhos([
    { tecla: 'alt+r', nome: 'Repetir a última classificação', acao: semRepeticao(repetir) },
    { tecla: 'alt+s', nome: 'Aceitar a sugestão de matéria', acao: semRepeticao(aceitar) },
    { tecla: 'alt+p', nome: 'Pular a questão', acao: semRepeticao(pular) },
    { tecla: 'alt+z', nome: 'Desfazer a última classificação', acao: semRepeticao(desfazer) },
    { tecla: 'alt+l', nome: 'Trocar entre uma a uma e lista', acao: semRepeticao(() => trocarModo(modo === 'uma' ? 'lista' : 'uma')) },
  ]);

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', { tabindex: -1 }, 'Classificar'), total), modos),
    h('div.filtros-da-fila', filtros), colunas, barra);
  if (escopo.prova) prova = await api('GET', `/api/provas/${escopo.prova}`);
  await recomecar({ focar: false });
  return { aoMostrar: focarNaBusca, sair: () => document.removeEventListener('keydown', digitou) };
}
