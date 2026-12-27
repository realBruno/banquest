// Revisão em um só lugar (paginas/revisao-unica.md e revisao.md): erradas pendentes, favoritas e anotadas,
// com filtros, ordem, lista ou questão a questão, caderno, grupos de favoritas e a sessão de revisão.
// No alto, a revisão espaçada: o que voltou hoje (pecas/espacada.js).

import { api, avisar, botao, caixa, campo, confirmar, contar, dataHora, h, mostrarErro, numero, opcao, questoes, selecao, tentar, trocar, usarAtalhos, listaNoCelular } from '../base.js';
import { campoDePasta } from '../pecas/destino.js';
import { abrirEstudo, agir, blocoDeHoje, exportarParaOAnki } from '../pecas/espacada.js';
import { atualizarContas } from '../principal.js';
import { esconderDica } from '../pecas/graficos.js';
import { icone } from '../icones.js';
import { montarPrevia } from '../pecas/previa.js';

const ESTADO_INICIAL = () => ({ recortes: ['pendentes'], todos: false, grupos: null, nos: [], provas: [], de: '', ate: '', erros_min: null, ordem: 'antigo', modo: 'lista' });
let estado = ESTADO_INICIAL(); // vale enquanto o programa está aberto

const hoje = () => new Date().toLocaleDateString('pt-BR');

export async function abrir(raiz, endereco) {
  if (endereco.partes[0] === 'sessao') return abrirSessao(raiz, endereco);
  if (endereco.partes[0] === 'estudar') return abrirEstudo(raiz, endereco);
  usarAtalhos([]);
  let dados = await api('GET', '/api/revisao');
  // No celular, a sessão é o uso principal: a revisão abre direto em "revisar agora" (revisao-unica.md,
  // "Responsividade"). A lista e os filtros continuam a um toque: a sessão leva a #/revisao?lista.
  // PROVISORIO: ver DUVIDAS #55 (com questões da revisão espaçada para hoje, ela vem antes)
  const estreita = window.matchMedia('(max-width: 719px)').matches;
  if (estreita && !endereco.consulta.has('lista')) {
    if (dados.sessao && !dados.sessao.terminada) { location.replace('#/revisao/sessao'); return null; }
    if (Object.values(dados.programada.hoje).some(Boolean)) { location.replace('#/revisao/estudar'); return null; }
    if (estado.recortes.length) {
      const r = await api('POST', '/api/revisao/lista', estado, { quieto: true });
      const codigos = r.questoes.map((q) => q.codigo);
      if (codigos.length) {
        await api('POST', '/api/revisao/sessao', { codigos, descartar: false });
        location.replace('#/revisao/sessao');
        return null;
      }
    }
  }
  let lista = { questoes: [], total: 0, sem_filtro: 0 };
  const marcadas = new Set();
  let previa = null;
  let vez = 0;

  const faixaDaSessao = h('div');
  const hojeNaEspacada = h('div');
  const recortes = h('fieldset.pilha.junta.recortes', { 'aria-describedby': 'apoio-recortes' });
  const filtros = h('div.linha.filtros-da-revisao');
  const total = h('p.total-do-filtro', { role: 'status', 'aria-live': 'polite', 'data-total': '' });
  const contaMarcadas = h('p.apoio', { role: 'status', 'data-marcadas': '' });
  const revisar = botao('Revisar agora', () => revisarAgora(), { tipo: 'principal' });
  const criar = botao('Criar caderno', () => criarCaderno());
  const motivoDesligado = h('p.apoio', { hidden: true }, 'Não há nada para rever, então não dá para começar uma sessão nem criar caderno.');
  const modo = h('fieldset.linha.modo-da-revisao', h('legend.rotulo', 'Mostrar'),
    [['lista', 'Em lista'], ['questoes', 'Uma questão por vez']].map(([valor, texto]) => opcao('radio', texto, {
      name: 'modo-da-revisao', value: valor, checked: estado.modo === valor, onchange: () => { estado.modo = valor; desenharLista(); },
    })));
  const areaDaLista = h('div');
  const naEspacada = h('details.mais-acoes', { 'data-acoes-da-espacada': '' }, h('summary.botao', icone('revisao'), 'Revisão espaçada'),
    h('ul.menu-suspenso', [['por', 'Pôr na revisão'], ['adiar', 'Deixar para amanhã'], ['suspender', 'Suspender'], ['voltar', 'Tirar a suspensão'], ['recomecar', 'Recomeçar do zero'], ['tirar', 'Tirar da revisão']]
      .map(([acao, nome]) => h('li', botao(nome, async () => { naEspacada.open = false; if (await agir(acao, escolhidas())) atualizarTudo(); }, { tipo: 'discreto', 'data-na-espacada': acao }))),
      h('li', botao('Exportar para o Anki', () => { naEspacada.open = false; exportarParaOAnki(escolhidas()); }, { tipo: 'discreto', 'data-exportar-anki': '' }))));

  function nadaParaRever() { return !dados.pendentes && !dados.favoritas && !dados.anotadas && !dados.espacada; }
  const desenharHoje = () => trocar(hojeNaEspacada, blocoDeHoje(dados.programada, atualizarTudo));
  async function atualizarTudo() {
    dados = await api('GET', '/api/revisao');
    desenharHoje();
    desenharRecortes();
    await recarregar();
    atualizarContas();
  }

  function desenharFaixa() {
    const s = dados.sessao;
    trocar(faixaDaSessao, s && !s.terminada && h('div.faixa.linha.entre', { 'data-sessao': '' },
      h('p', `Sessão de revisão em andamento: questão ${numero(s.posicao + 1)} de ${numero(s.total)}, ${contar(s.respondidas, 'respondida', 'respondidas')}.`),
      h('div.linha', h('a.botao.principal', { href: '#/revisao/sessao' }, 'Retomar a sessão'),
        botao('Descartar a sessão', async () => {
          if (!await confirmar('Descartar a sessão', 'A sessão sai, mas as respostas dadas nela continuam no histórico.', 'Descartar')) return;
          if (await tentar(() => api('DELETE', '/api/revisao/sessao'))) { dados.sessao = null; desenharFaixa(); avisar('Sessão descartada. As respostas continuam no histórico.'); }
        }))));
  }

  function desenharRecortes() {
    const marcar = (r, sim) => {
      estado.recortes = sim ? [...new Set([...estado.recortes, r])] : estado.recortes.filter((x) => x !== r);
      desenharRecortes();
      recarregar();
    };
    const caixaDe = (r, nome, quantas, apoio) => opcao('checkbox', `${nome} (${numero(quantas)})`, {
      checked: estado.recortes.includes(r), 'data-recorte': r, onchange: (e) => marcar(r, e.target.checked),
    }, apoio);
    const grupos = [...dados.grupos, dados.sem_grupo].filter((g) => g.questoes > 0 || g.id !== 0);
    // Um grupo excluído (aqui ou em outra tela) não pode continuar filtrando sem aparecer na lista.
    if (estado.grupos) {
      const existem = new Set(grupos.map((g) => g.id));
      const validos = estado.grupos.filter((id) => existem.has(id));
      if (validos.length !== estado.grupos.length) estado.grupos = validos.length ? validos : null;
    }
    const grupoMarcado = (g) => estado.grupos === null || estado.grupos.includes(g.id);
    trocar(recortes,
      h('legend.rotulo', 'O que rever'),
      h('p.apoio', { id: 'apoio-recortes' }, 'Marque um ou mais. Juntos, eles somam, sem repetir questão.'),
      caixaDe('pendentes', 'Erradas pendentes', dados.pendentes, 'A última resposta, em qualquer lugar, foi errada. Um acerto tira da lista.'),
      caixaDe('favoritas', 'Favoritas', dados.favoritas),
      estado.recortes.includes('favoritas') && grupos.length > 0 && h('ul.grupos-da-revisao', { 'aria-label': 'Grupos de favoritas' }, grupos.map((g) => h('li', opcao('checkbox', g.nome, {
        checked: grupoMarcado(g), 'data-grupo': g.nome,
        onchange: (e) => {
          const todos = grupos.map((x) => x.id);
          const atuais = estado.grupos ?? todos;
          estado.grupos = e.target.checked ? [...new Set([...atuais, g.id])] : atuais.filter((x) => x !== g.id);
          if (estado.grupos.length === todos.length) estado.grupos = null;
          recarregar();
        },
      }, `${questoes(g.questoes)} · ${contar(g.anotacoes, 'anotação', 'anotações')}`)))),
      caixaDe('anotadas', 'Anotadas', dados.anotadas),
      caixaDe('espacada', 'Na revisão espaçada', dados.espacada),
      opcao('checkbox', 'Só as que estão em todos os marcados', {
        checked: estado.todos, disabled: estado.recortes.length < 2,
        onchange: (e) => { estado.todos = e.target.checked; recarregar(); },
      }, 'Com dois ou mais recortes.'),
      h('div.linha', botao('Grupos de favoritas', () => gerenciarGrupos(), { tipo: 'pequeno' })));
  }

  function desenharFiltros() {
    const de = h('input', { type: 'date', value: estado.de, onchange: () => { estado.de = de.value; recarregar(); } });
    const ate = h('input', { type: 'date', value: estado.ate, onchange: () => { estado.ate = ate.value; recarregar(); } });
    const minimo = h('input', { type: 'number', min: 1, step: 1, inputmode: 'numeric', value: estado.erros_min ?? '', placeholder: 'Qualquer',
      onchange: () => { estado.erros_min = Number(minimo.value) >= 1 ? Math.floor(Number(minimo.value)) : null; recarregar(); } });
    trocar(filtros,
      campo('Matéria ou assunto', selecao([['', 'Todas'], ...dados.materias.map((m) => [m.valor, m.rotulo])], estado.nos[0] ?? '',
        (v) => { estado.nos = v === '' ? [] : [Number(v)]; recarregar(); })),
      campo('Prova', selecao([['', 'Todas'], ...dados.provas.map((p) => [p.valor, p.rotulo])], estado.provas[0] ?? '',
        (v) => { estado.provas = v === '' ? [] : [Number(v)]; recarregar(); })),
      campo('Errada de', de), campo('até', ate),
      campo('Mínimo de erros', minimo),
      campo('Ordem', selecao(Object.entries(dados.ordens), estado.ordem, (v) => { estado.ordem = v; recarregar(); })),
      h('div.campo', h('span.rotulo', { 'aria-hidden': 'true' }, ' '), botao('Limpar filtros', () => limparFiltros(), { tipo: 'discreto' })));
  }

  function limparFiltros() {
    Object.assign(estado, { nos: [], provas: [], de: '', ate: '', erros_min: null });
    desenharFiltros();
    recarregar();
  }

  async function recarregar() {
    const minha = ++vez;
    if (!estado.recortes.length) {
      lista = { questoes: [], total: 0, sem_filtro: 0 };
    } else {
      try {
        const r = await api('POST', '/api/revisao/lista', estado, { quieto: true });
        if (minha !== vez) return;
        lista = r;
      } catch (erro) { mostrarErro(erro); return; }
    }
    const naLista = new Set(lista.questoes.map((q) => q.codigo));
    for (const c of [...marcadas]) if (!naLista.has(c)) marcadas.delete(c);
    desenharLista();
  }

  const escolhidas = () => (marcadas.size ? lista.questoes.filter((q) => marcadas.has(q.codigo)).map((q) => q.codigo) : lista.questoes.map((q) => q.codigo));

  function atualizarAcoes() {
    const vazio = lista.total === 0;
    revisar.disabled = vazio;
    criar.disabled = vazio;
    naEspacada.hidden = vazio;
    motivoDesligado.hidden = !nadaParaRever();
    contaMarcadas.textContent = marcadas.size
      ? `${contar(marcadas.size, 'marcada', 'marcadas')}: as ações valem só para elas.`
      : 'Nenhuma marcada: as ações valem para a lista inteira.';
    contaMarcadas.hidden = vazio || estado.modo !== 'lista';
  }

  function desenharLista() {
    previa?.sair();
    previa = null;
    usarAtalhos([]);
    total.textContent = estado.recortes.length ? questoes(lista.total) : 'Nenhum recorte marcado';
    atualizarAcoes();
    if (nadaParaRever()) {
      trocar(areaDaLista, h('div.vazio.folha', { 'data-nada': '' }, h('h2', 'Nada a rever por enquanto'),
        h('p', 'Nenhuma errada pendente, favorita ou anotada. Bom sinal. Para estudar mais, monte um caderno pelo filtro.'),
        h('a.botao', { href: '#/filtro' }, 'Abrir o filtro de questões')));
      return;
    }
    if (!estado.recortes.length) { trocar(areaDaLista, h('div.vazio.folha', h('p', 'Marque ao menos um recorte para ver a lista.'))); return; }
    if (!lista.total) {
      trocar(areaDaLista, lista.sem_filtro
        ? h('div.vazio.folha', { role: 'status', 'data-sem-resultado': '' }, h('h2', 'Nenhuma questão com estes filtros'), h('p', `Sem os filtros, são ${questoes(lista.sem_filtro)}.`), botao('Limpar filtros', () => limparFiltros()))
        : h('div.vazio.folha', { role: 'status' }, h('h2', 'Nada nos recortes marcados'), h('p', 'Marque outro recorte.')));
      return;
    }
    if (estado.modo === 'questoes') {
      const codigos = lista.questoes.map((q) => q.codigo);
      previa = montarPrevia({
        rotulo: 'Questões da revisão',
        pedir: async (p) => {
          const posicao = p.vizinha_de !== undefined ? Math.max(0, Math.min(codigos.length - 1, codigos.indexOf(p.vizinha_de) + p.sentido)) : Math.min(p.posicao, codigos.length - 1);
          return { total: codigos.length, posicao, codigo: codigos[posicao] };
        },
        aoTrocar: () => usarAtalhos(previa.atalhos()),
        aviso: (codigo) => `Código ${codigo}. A questão aparece sem resposta, mesmo que já tenha sido respondida. A resposta dada aqui entra no histórico como “fora de cadernos”.`,
      });
      trocar(areaDaLista, previa.raiz);
      previa.abrir(0);
      return;
    }
    const todasMarcadas = lista.questoes.every((q) => marcadas.has(q.codigo));
    trocar(areaDaLista, h('div.rolavel', listaNoCelular(h('table.tabela.lista-da-revisao',
      h('thead', h('tr',
        h('th', h('input', { type: 'checkbox', checked: todasMarcadas, 'aria-label': 'Marcar todas', onchange: (e) => { for (const q of lista.questoes) { if (e.target.checked) marcadas.add(q.codigo); else marcadas.delete(q.codigo); } desenharLista(); } })),
        ['Código', 'Matéria', 'Prova', 'Por que está aqui', 'Último erro', 'Erros', 'Anotação'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', lista.questoes.map((q) => h('tr', { 'data-codigo': q.codigo },
        h('td', h('input', { type: 'checkbox', checked: marcadas.has(q.codigo), 'aria-label': `Marcar a questão ${q.codigo}`, onchange: (e) => { if (e.target.checked) marcadas.add(q.codigo); else marcadas.delete(q.codigo); atualizarAcoes(); } })),
        h('th', { scope: 'row' }, h('a', { href: `#/resolver/${q.codigo}`, title: q.inicio }, `Questão ${q.codigo}`)),
        h('td', q.materia), h('td', q.prova), h('td', h('ul.motivos', q.motivos.map((m) => h('li', m)), q.prazo && h('li', { 'data-prazo': '' }, `${q.prazo.texto}${q.prazo.nao_fixa ? ', não fixa' : ''}`))),
        h('td', q.ultimo_erro ? dataHora(q.ultimo_erro) : '—'), h('td.numeros', numero(q.erros)),
        h('td.anotacao-da-lista', q.anotacao ?? ''))))))));
  }

  async function revisarAgora() {
    const codigos = escolhidas();
    if (!codigos.length) return;
    const s = dados.sessao;
    let descartar = false;
    if (s && !s.terminada) {
      descartar = await confirmar('Começar outra sessão',
        [`Já há uma sessão em andamento, na questão ${numero(s.posicao + 1)} de ${numero(s.total)}.`, 'Começar outra descarta a atual. As respostas dadas nela continuam no histórico.'],
        'Descartar e começar');
      if (!descartar) return;
    }
    const r = await tentar(() => api('POST', '/api/revisao/sessao', { codigos, descartar }));
    if (r) location.hash = '#/revisao/sessao';
  }

  // PROVISORIO: ver DUVIDAS #40 (a lista inteira ou só as marcadas; com nenhuma marcada, criar fica desligado).
  async function criarCaderno() {
    const pasta = await campoDePasta();
    const nome = h('input', { type: 'text', maxlength: 120, value: `Revisão de ${hoje()}`, autocomplete: 'off' });
    const daLista = lista.questoes.map((q) => q.codigo);
    const soMarcadas = daLista.filter((c) => marcadas.has(c));
    let quais = soMarcadas.length ? 'marcadas' : 'lista';
    const resumo = h('p', { role: 'status', 'data-resumo': '' });
    const escrever = () => {
      const n = quais === 'marcadas' ? soMarcadas.length : daLista.length;
      resumo.textContent = n ? `O caderno vai ter ${questoes(n)}, sem respostas.` : 'Nenhuma questão marcada. Marque linhas na lista ou escolha a lista inteira.';
      const botaoCriar = resumo.closest('dialog')?.querySelector('[data-acao="criar"]');
      if (botaoCriar) botaoCriar.disabled = !n;
    };
    const escolha = h('fieldset.pilha.junta', h('legend.rotulo', 'Quais questões'),
      [['lista', `A lista inteira (${numero(daLista.length)})`], ['marcadas', `Só as marcadas (${numero(soMarcadas.length)})`]].map(([v, t]) => opcao('radio', t, {
        name: 'quais-do-caderno', value: v, checked: quais === v, onchange: () => { quais = v; escrever(); },
      })));
    let feito = null;
    await caixa({
      titulo: 'Criar caderno com a revisão',
      corpo: [campo('Nome do caderno', nome), pasta.campo, escolha, resumo],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Criar e abrir', tipo: 'principal', valor: 'criar',
        antes: async () => {
          if (!nome.value.trim()) { nome.setAttribute('aria-invalid', 'true'); nome.focus(); return false; }
          try {
            feito = await api('POST', '/api/revisao/caderno', { codigos: quais === 'marcadas' ? soMarcadas : daLista, nome: nome.value, pasta: pasta.ler() });
            return true;
          } catch (erro) { await mostrarErro(erro); return false; }
        },
      }],
      aoAbrir: () => { escrever(); nome.focus(); nome.select(); },
    });
    if (feito) location.hash = `#/caderno/${feito.caderno}`;
  }

  async function gerenciarGrupos() {
    const corpo = h('div.pilha');
    const desenhar = () => trocar(corpo,
      dados.grupos.length ? h('ul.lista.grupos-de-favoritas', dados.grupos.map((g) => h('li.linha.entre', { 'data-grupo': g.nome },
        h('div', h('strong', g.nome), h('p.apoio', `${questoes(g.questoes)} · ${contar(g.anotacoes, 'anotação', 'anotações')}`)),
        h('div.linha', botao('Renomear', () => renomear(g), { tipo: 'pequeno', 'aria-label': `Renomear ${g.nome}` }),
          botao('Excluir', () => excluir(g), { tipo: 'pequeno perigo', 'aria-label': `Excluir ${g.nome}` }))))) : h('p.apoio', 'Nenhum grupo ainda.'),
      h('p.apoio', `Sem grupo: ${questoes(dados.sem_grupo.questoes)}.`),
      h('div.linha', botao('Novo grupo', () => novo(), { tipo: 'principal' })));
    const atualizar = async () => { dados = await api('GET', '/api/revisao'); desenhar(); desenharRecortes(); recarregar(); };
    async function pedirNome(titulo, valor = '') {
      const entrada = h('input', { type: 'text', maxlength: 120, value: valor, autocomplete: 'off' });
      return caixa({
        titulo, corpo: [campo('Nome do grupo', entrada)],
        acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Salvar', tipo: 'principal', enviar: true, antes: () => entrada.value.trim() || (entrada.focus(), false) }],
        aoAbrir: () => { entrada.focus(); entrada.select(); },
      }).then((r) => (r ? entrada.value : null));
    }
    async function novo() { const n = await pedirNome('Novo grupo'); if (n && await tentar(() => api('POST', '/api/favoritas/grupos', { nome: n }))) await atualizar(); }
    async function renomear(g) { const n = await pedirNome('Renomear o grupo', g.nome); if (n && await tentar(() => api('POST', `/api/favoritas/grupos/${g.id}/renomear`, { nome: n }))) await atualizar(); }
    async function excluir(g) {
      if (!await confirmar('Excluir o grupo', [`O grupo “${g.nome}” vai para a lixeira, por 30 dias.`, `As ${questoes(g.questoes)} dele ficam em “sem grupo”. Restaurar o grupo as traz de volta.`], 'Excluir')) return;
      if (await tentar(() => api('DELETE', `/api/favoritas/grupos/${g.id}`))) await atualizar();
    }
    desenhar();
    await caixa({ titulo: 'Grupos de favoritas', corpo: [corpo], acoes: [{ texto: 'Fechar', valor: null }] });
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Revisão'), h('p', 'O que volta hoje, e as erradas pendentes, favoritas e anotadas, num lugar só.'))),
    hojeNaEspacada,
    faixaDaSessao,
    // No celular, recortes e filtros ficam num painel que abre com um toque.
    h('details.filtros-recolhiveis', { open: !estreita, 'data-filtros-da-revisao': '' },
      h('summary.botao', 'O que rever e filtros'),
      h('div.paineis-da-revisao',
        h('section.folha.pilha', { 'aria-label': 'Recortes' }, recortes),
        h('section.folha.pilha', { 'aria-label': 'Filtros e ordem' }, h('h2', 'Filtros'), filtros))),
    h('section.folha.pilha', { 'aria-label': 'Lista' },
      h('div.linha.entre', total, modo),
      h('div.linha', revisar, criar, naEspacada), motivoDesligado, contaMarcadas,
      areaDaLista));
  desenharHoje();
  desenharFaixa();
  desenharRecortes();
  desenharFiltros();
  await recarregar();
  return { sair: () => { previa?.sair(); esconderDica(); } };
}

// Sessão de revisão: lista fixa, posição guardada, uma por vez

async function abrirSessao(raiz, endereco) {
  endereco.titulo?.('Sessão de revisão');
  let { sessao: s } = await api('GET', '/api/revisao/sessao');
  let previa = null;
  const progresso = h('p.progresso-da-sessao', { role: 'status', 'data-progresso': '' });
  const voltar = h('a.botao', { href: '#/revisao?lista' }, 'Voltar à revisão');

  const escreverProgresso = () => {
    progresso.textContent = `${contar(s.respondidas, 'respondida', 'respondidas')} de ${numero(s.total)} · ${contar(s.acertos, 'acerto', 'acertos')} · ${numero(s.sairam)} ${s.sairam === 1 ? 'saiu' : 'saíram'} das pendentes`;
  };

  function resumo() {
    previa?.sair();
    usarAtalhos([]);
    const repetir = s.erradas_de_novo.length > 0 && botao(`Repetir as ${numero(s.erradas_de_novo.length)} que errei de novo`, async () => {
      const r = await tentar(() => api('POST', '/api/revisao/sessao/repetir'));
      if (r) { s = r.sessao; sessaoAberta(); }
    }, { tipo: 'principal' });
    trocar(raiz,
      h('div.cabeca', h('div', h('h1', 'Sessão terminada'), h('p', 'As respostas já estão no histórico, como fora de cadernos.'))),
      h('section.folha.pilha.largura-leitura', { 'data-resumo-da-sessao': '' },
        h('dl.totais', [['Questões', s.total], ['Respondidas', s.respondidas], ['Acertos', s.acertos], ['Erros', s.erros],
          ['Saíram das pendentes', s.sairam], ['Continuam pendentes', s.restam]].map(([r, v]) => h('div', h('dt.apoio', r), h('dd.numeros', numero(v))))),
        h('div.linha', repetir, voltar)));
    raiz.querySelector('h1')?.focus();
  }

  function sessaoAberta() {
    const codigos = s.questoes;
    const terminar = botao('Terminar a sessão', async () => {
      const faltam = s.total - s.respondidas;
      if (faltam && !await confirmar('Terminar a sessão', `Ainda ${faltam === 1 ? 'falta 1 questão' : `faltam ${numero(faltam)} questões`}. Terminar mesmo assim?`, 'Terminar')) return;
      const r = await tentar(() => api('POST', '/api/revisao/sessao/terminar'));
      if (r) { s = r.sessao; resumo(); }
    });
    previa = montarPrevia({
      rotulo: 'Questão da sessão',
      pedir: async (p) => {
        const posicao = p.vizinha_de !== undefined ? Math.max(0, Math.min(codigos.length - 1, codigos.indexOf(p.vizinha_de) + p.sentido)) : Math.min(p.posicao, codigos.length - 1);
        const r = await api('PUT', '/api/revisao/sessao/posicao', { posicao }, { quieto: true });
        s = r.sessao;
        escreverProgresso();
        return { total: codigos.length, posicao: s.posicao, codigo: codigos[s.posicao] };
      },
      responderEm: (codigo) => `/api/revisao/sessao/${codigo}`,
      aoResponder: (r) => { if (r.sessao) { s = r.sessao; escreverProgresso(); } },
      aoTrocar: () => usarAtalhos(previa.atalhos()),
      aviso: (codigo) => `Código ${codigo}. A questão aparece sem resposta. A resposta entra no histórico como fora de cadernos, e um acerto tira a questão das pendentes.`,
    });
    trocar(raiz,
      h('div.cabeca', h('div', h('h1', 'Sessão de revisão'), h('p', 'A lista ficou fixa no começo. Fechar o programa guarda a posição.'))),
      h('div.linha.entre.barra-da-sessao', progresso, h('div.linha', terminar, voltar)),
      previa.raiz);
    escreverProgresso();
    previa.abrir(s.posicao);
  }

  if (!s) {
    trocar(raiz, h('div.cabeca', h('div', h('h1', 'Sessão de revisão'))),
      h('div.vazio.folha', h('h2', 'Nenhuma sessão em andamento'), h('p', 'Comece uma pela página de revisão, com “Revisar agora”.'), voltar));
    return undefined;
  }
  if (s.terminada) resumo(); else sessaoAberta();
  return { sair: () => previa?.sair() };
}
