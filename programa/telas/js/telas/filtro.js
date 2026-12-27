// Filtro de questões (paginas/filtro.md, com D6 e D10 a D13). Tudo funciona pelo teclado: as
// dimensões são botões, e os valores, caixas de marcar.

import { api, avisar, botao, caixa, campo, confirmar, h, mostrarErro, normalizar, numero, questoes, tentar, trocar, usarAtalhos } from '../base.js';
import { Mapa } from '../pecas/arvore.js';
import { campoDePasta } from '../pecas/destino.js';
import { simuladoDoFiltro } from './simulados.js';
import { montarPrevia } from '../pecas/previa.js';
import { editarQuantidades } from '../pecas/quantidades.js';

const FORMATOS = [
  ['objetivas', 'Objetivas', 'Múltipla escolha e certo ou errado.'],
  ['proprias', 'Objetivas próprias', 'Só as que você digitou.'],
  ['discursivas', 'Discursivas', ''],
];
const DIMENSOES = [
  ['nos', 'Matéria e assunto'], ['bancas', 'Banca'], ['orgaos', 'Órgão e cargo'], ['anos', 'Ano'],
  ['carreiras', 'Carreira'], ['escolaridades', 'Escolaridade'], ['formacoes', 'Formação'], ['regioes', 'Região'],
  ['grupos', 'Favoritas'], ['termos', 'Enunciado'], ['avancadas', 'Opções avançadas'],
];
const ROTULOS = {
  nos: 'Matéria e assunto', bancas: 'Banca', orgaos: 'Órgão', cargos: 'Cargo', anos: 'Ano', carreiras: 'Carreira',
  escolaridades: 'Escolaridade', formacoes: 'Formação', regioes: 'Região', grupos: 'Favoritas', termos: 'Enunciado',
};
const ORDEM_DOS_ATIVOS = ['nos', 'bancas', 'orgaos', 'cargos', 'anos', 'carreiras', 'escolaridades', 'formacoes', 'regioes', 'grupos', 'termos',
  'tipos', 'respostas', 'dificuldades', 'solucoes', 'excluir', 'somente'];
const HISTORICO = { acertadas: 'Sem as acertadas', erradas: 'Sem as erradas', resolvidas: 'Sem as resolvidas', nao_resolvidas: 'Sem as não resolvidas' };
const AVANCADAS = {
  objetivas: [
    { titulo: 'Comentário da solução', chave: 'solucoes', valores: [['com', 'Com comentário'], ['sem', 'Sem comentário']] },
    { titulo: 'Dificuldade', chave: 'dificuldades', valores: [[1, 'Muito fácil'], [2, 'Fácil'], [3, 'Média'], [4, 'Difícil'], [5, 'Muito difícil'], [0, 'Sem dificuldade']] },
    { titulo: 'Tipo', chave: 'tipos', valores: [['multipla', 'Múltipla escolha'], ['certo_errado', 'Certo ou errado']] },
    { titulo: 'Gabarito das de certo ou errado', chave: 'respostas', valores: [['C', 'Gabarito certo'], ['E', 'Gabarito errado']] },
    { titulo: 'Seu histórico', chave: 'excluir', valores: Object.entries(HISTORICO) },
    { titulo: 'Características', chave: 'excluir', valores: [['anuladas', 'Sem as anuladas'], ['desatualizadas', 'Sem as desatualizadas'], ['sem_materia', 'Sem as que não têm matéria'], ['proprias', 'Sem as próprias']] },
    { titulo: 'Sua atividade', chave: 'somente', valores: [['anotadas', 'Só as anotadas'], ['favoritas', 'Só as favoritas']] },
  ],
  discursivas: [
    { titulo: 'Seu histórico', chave: 'excluir', valores: [['resolvidas', 'Sem as feitas'], ['nao_resolvidas', 'Sem as não feitas']] },
    { titulo: 'Características', chave: 'excluir', valores: [['desatualizadas', 'Sem as desatualizadas'], ['sem_materia', 'Sem as que não têm matéria']] },
  ],
};
AVANCADAS.proprias = AVANCADAS.objetivas.map((g) => ({ ...g, valores: g.valores.filter(([v]) => v !== 'proprias') }));
const MINIMO_NA_PESQUISA = 3;
const GUARDADO = 'filtro.criterios';

const igual = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const contarAtivos = (c) => Object.entries(c).reduce((s, [k, v]) => s + (k === 'formato' ? 0 : v.length), 0);
const hoje = () => new Date().toLocaleDateString('pt-BR');

export async function abrir(raiz, endereco) {
  const consulta = endereco.consulta;
  const [{ nos, ordem }, { valores: gruposDeFavoritas }] = await Promise.all([
    api('GET', '/api/arvore'), api('GET', '/api/filtro/valores?dimensao=grupos'),
  ]);
  const mapa = new Mapa(nos, ordem);
  let criterios = { formato: 'objetivas' };
  // Editar (ou copiar) os filtros de um caderno: a página abre preenchida (cadernos.md, D16).
  const doCaderno = consulta.get('caderno') ? await api('GET', `/api/cadernos/${Number(consulta.get('caderno'))}/filtros/${Number(consulta.get('grupo') || 0)}`) : null;
  const editandoCaderno = doCaderno && !consulta.get('copiar') ? doCaderno : null;
  if (doCaderno) criterios = structuredClone(doCaderno.criterios);
  if (editandoCaderno) endereco.titulo('Editar os filtros do caderno');
  else if (consulta.get('prova')) criterios = (await api('GET', `/api/filtro/da-prova/${Number(consulta.get('prova'))}`)).criterios;
  else if (consulta.get('formato')) criterios = { formato: consulta.get('formato') };
  else if (consulta.get('nos')) { // "Usar como filtro", das estatísticas: só a matéria ou o assunto
    criterios = { formato: 'objetivas', nos: consulta.get('nos').split(',').map(Number).filter((n) => Number.isInteger(n) && n > 0) };
  }
  else {
    try { criterios = JSON.parse(sessionStorage.getItem(GUARDADO)) || criterios; } catch { /* começa limpo */ }
  }
  if (!FORMATOS.some(([f]) => f === criterios.formato)) criterios = { formato: 'objetivas' };

  let aberta = 'nos';
  let usadas = []; // questões já postas em cadernos desta série (D13)
  let numeroDaSerie = 0;
  let quantidades = null; // { organizacao, escolha, linhas, total }
  let editando = false;
  let ultimo = null; // { total, ... } da última contagem
  const termos = (criterios.termos ?? []).map((t) => ({ termo: t, total: null }));
  const abertosNaArvore = new Set();
  const abertosOrgaos = new Set();
  const valoresCache = new Map();
  const cargosCache = new Map();
  let pesquisa = '';

  // Formato
  const nomeDoGrupo = `formato-${Math.random().toString(36).slice(2, 7)}`;
  const formatos = h('fieldset.formatos', h('legend', 'Formato'),
    h('div.linha', FORMATOS.map(([valor, rotulo, apoio]) => h('label.opcao',
      h('input', { type: 'radio', name: nomeDoGrupo, value: valor, checked: criterios.formato === valor, onchange: () => trocarFormato(valor) }),
      h('span', rotulo, apoio && h('span.apoio.nivel', apoio))))));

  // Dimensões, valores e ativos
  const listaDeDimensoes = h('ul.dimensoes');
  const avisoAvancadas = h('p.apoio', 'As opções avançadas abrem depois de escolher algum filtro.');
  const tituloDosValores = h('h2', { id: 'titulo-dos-valores', tabindex: -1 });
  const areaDePesquisa = h('div');
  const valores = h('div.valores-do-filtro.rolavel', { role: 'group', 'aria-labelledby': 'titulo-dos-valores' });
  const alargar = botao('Alargar', () => {
    const largo = paineis.classList.toggle('valores-largos');
    alargar.textContent = largo ? 'Estreitar' : 'Alargar';
    alargar.setAttribute('aria-pressed', String(largo));
  }, { tipo: 'pequeno discreto', 'aria-pressed': 'false', 'aria-label': 'Alargar a área dos valores' });
  const listaDeAtivos = h('ul.ativos');
  // O total também no alto da coluna dos ativos, à vista enquanto escolhe (o leitor de tela já ouve o de baixo).
  const totalCurto = h('p.total-curto', { 'aria-hidden': 'true' });
  const semAtivos = h('p.apoio', 'Nenhum filtro escolhido. O total é o do acervo inteiro neste formato.');
  const botoesDosAtivos = h('div.linha');
  const paineis = h('div.paineis-do-filtro',
    h('nav.folha.coluna-dimensoes', { 'aria-label': 'Dimensões do filtro' }, h('h2', 'Dimensões'), listaDeDimensoes, avisoAvancadas),
    h('section.folha.coluna-valores', { 'aria-labelledby': 'titulo-dos-valores' }, h('div.linha.entre', tituloDosValores, alargar), areaDePesquisa, valores),
    h('section.folha.coluna-ativos', { 'aria-label': 'Filtros ativos' }, h('h2', 'Filtros ativos'), totalCurto, semAtivos, listaDeAtivos, botoesDosAtivos));
  const recolher = botao('Recolher os filtros', () => {
    const recolhido = blocoDosFiltros.hidden = !blocoDosFiltros.hidden;
    recolher.textContent = recolhido ? 'Mostrar os filtros' : 'Recolher os filtros';
    recolher.setAttribute('aria-expanded', String(!recolhido));
  }, { tipo: 'pequeno', 'aria-expanded': 'true', 'aria-controls': 'bloco-dos-filtros', hidden: true });
  const blocoDosFiltros = h('div.pilha', { id: 'bloco-dos-filtros' }, formatos, paineis);

  // PROVISORIO: ver DUVIDAS #52
  // No celular, o filtro vai em etapas: dimensão, valores e resumo (regras-gerais.md, "Telas"). A barra
  // fica embaixo, ao alcance do polegar. No computador ela some e tudo aparece junto.
  const contaDaEtapa = h('span.conta-da-etapa', { 'data-conta-da-etapa': '' });
  const ETAPAS = [['dimensao', 'Dimensão'], ['valores', 'Valores'], ['resumo', 'Resumo']];
  const botoesDasEtapas = ETAPAS.map(([nome, rotulo], i) => h('button.botao.etapa', {
    type: 'button', 'data-etapa': nome, onclick: () => irParaEtapa(nome, true),
  }, h('span.numero-da-etapa', { 'aria-hidden': 'true' }, String(i + 1)), h('span', rotulo), nome === 'resumo' ? contaDaEtapa : null));
  const barraDasEtapas = h('nav.etapas-do-filtro.so-estreita', { 'aria-label': 'Etapas do filtro' }, botoesDasEtapas);
  function irParaEtapa(nome, focar) {
    raiz.dataset.etapa = nome;
    for (const b of botoesDasEtapas) {
      if (b.dataset.etapa === nome) b.setAttribute('aria-current', 'step');
      else b.removeAttribute('aria-current');
    }
    if (!focar || !window.matchMedia('(max-width: 719px)').matches) return;
    window.scrollTo(0, 0);
    const alvo = { dimensao: listaDeDimensoes.querySelector('button'), valores: tituloDosValores, resumo: total }[nome];
    if (alvo) { if (!alvo.hasAttribute('tabindex') && alvo.tagName !== 'BUTTON') alvo.tabIndex = -1; alvo.focus({ preventScroll: true }); }
  }

  // Resumo
  const total = h('p.total-do-filtro', { role: 'status', 'aria-live': 'polite' }, 'Contando…');
  // Enquanto recalcula, o número que está na tela é o anterior: fica marcado como desatualizado (regras-gerais.md, critério 7).
  const recalculando = h('span.recalculando', { hidden: true, 'data-recalculando': '' }, 'Desatualizado. Recalculando…');
  const editarBotao = botao('Editar quantidades', () => abrirQuantidades());
  const dificuldadeBotao = botao('Calcular dificuldade', () => calcularDificuldade());
  const dificuldade = h('div.dificuldade', { role: 'status' });
  const quantidadesAplicadas = h('p', { hidden: true });

  // Geração
  const nome = h('input', { type: 'text', maxlength: 120, value: `Caderno de ${hoje()}`, autocomplete: 'off' });
  const pasta = await campoDePasta();
  const serie = h('input', { type: 'checkbox', onchange: () => trocarSerie() });
  const porCaderno = h('input', { type: 'number', min: 1, step: 1, value: 20, inputmode: 'numeric' });
  const campoPorCaderno = campo('Questões por caderno', porCaderno, { apoio: 'Cada clique em gerar cria um caderno desse tamanho, sem repetir questões.' });
  campoPorCaderno.hidden = true;
  const gerarBotao = botao('Gerar caderno', () => gerar(), { tipo: 'principal' });
  const simuladoBotao = botao('Fazer simulado', () => simuladoDoFiltro(criterios));
  const motivoDeNaoGerar = h('p.apoio');
  const mudancaNoCaderno = h('p', { role: 'status' });
  const salvarBotao = botao('Salvar alterações', () => salvarNoCaderno(), { tipo: 'principal' });

  // Prévia, aviso ou quantidades
  const areaDeBaixo = h('div.area-de-baixo-do-filtro');
  const semResultado = h('div.vazio', { role: 'status' }, h('h2', 'Nenhuma questão com esta combinação'),
    h('p', 'Os filtros continuam ativos. Tire ou troque algum deles para ver questões.'));
  const comoComecar = h('div.vazio', h('h2', 'Escolha os filtros'), h('p', 'Escolha uma dimensão e marque os valores. O total e a primeira questão aparecem aqui.'));
  let vezDaContagem = 0;
  const previa = montarPrevia({
    pedir: (p) => api('POST', '/api/filtro/previa', { criterios, sem: usadas, ...p }, { quieto: true }),
    aoContar: (r) => escreverTotal(r),
    aoTrocar: () => usarAtalhos(atalhos()),
  });

  const ativos = () => contarAtivos(criterios);
  const comPrevia = () => ativos() > 0 || criterios.formato === 'proprias';
  const lista = (chave) => criterios[chave] ?? [];
  const ter = (chave, valor) => lista(chave).some((v) => igual(v, valor));

  function guardar() {
    if (editandoCaderno) return;
    try { sessionStorage.setItem(GUARDADO, JSON.stringify(criterios)); } catch { /* sem guardar */ }
  }

  function por(chave, valores) {
    if (valores.length) criterios[chave] = valores;
    else delete criterios[chave];
  }

  function alternar(chave, valor, ligar) {
    por(chave, lista(chave).filter((v) => !igual(v, valor)));
    if (ligar) {
      // Escolher o ramo inteiro substitui os de dentro (filtro.md, critério 3).
      if (chave === 'nos') por('nos', lista('nos').filter((id) => !mapa.ramo(valor).includes(id)));
      if (chave === 'orgaos') por('cargos', lista('cargos').filter(([o]) => o !== valor));
      por(chave, [...lista(chave), valor]);
    }
    mudou();
  }

  function mudou({ desenharValores = true } = {}) {
    if (quantidades) {
      quantidades = null;
      avisar('Os filtros mudaram: as quantidades por matéria voltaram ao total.', { daTela: true });
    }
    dificuldade.replaceChildren();
    if (!ativos() && aberta === 'avancadas') aberta = 'nos';
    desenharDimensoes();
    if (desenharValores) desenharValoresDaDimensao(false);
    desenharAtivos();
    recontar();
  }

  // Contagem

  async function recontar() {
    guardar();
    const minha = ++vezDaContagem;
    recalculando.hidden = false;
    total.setAttribute('aria-busy', 'true');
    for (const n of [total, totalCurto, contaDaEtapa]) n.classList.add('desatualizado');
    try {
      if (comPrevia() && !editando) {
        await previa.abrir(0);
      } else {
        const r = await api('POST', '/api/filtro/previa', { criterios, sem: usadas }, { quieto: true });
        if (minha === vezDaContagem) escreverTotal(r);
      }
    } catch (erro) {
      mostrarErro(erro);
    } finally {
      if (minha === vezDaContagem) {
        recalculando.hidden = true;
        total.removeAttribute('aria-busy');
        for (const n of [total, totalCurto, contaDaEtapa]) n.classList.remove('desatualizado');
      }
    }
  }

  function escreverTotal(r) {
    ultimo = r;
    const n = r.total;
    if (serie.checked && usadas.length) total.textContent = n === 1 ? 'Resta 1 questão' : `Restam ${numero(n)} questões`;
    else total.textContent = n === 1 ? '1 questão encontrada' : `${numero(n)} questões encontradas`;
    totalCurto.textContent = total.textContent;
    contaDaEtapa.textContent = numero(n);
    recolher.hidden = !n || !ativos();
    editarBotao.disabled = !n || serie.checked;
    dificuldadeBotao.disabled = !n;
    dificuldadeBotao.hidden = criterios.formato === 'discursivas';
    const podeGerar = n > 0 && (ativos() > 0 || criterios.formato === 'proprias');
    gerarBotao.disabled = !podeGerar;
    simuladoBotao.disabled = !podeGerar || serie.checked;
    simuladoBotao.hidden = criterios.formato === 'discursivas'; // o simulado só tem objetivas
    salvarBotao.disabled = !ativos() && criterios.formato !== 'proprias';
    if (editandoCaderno) contarMudancaNoCaderno();
    motivoDeNaoGerar.textContent = !n ? 'Não há questões para o caderno.' : podeGerar ? '' : 'Escolha ao menos um filtro para gerar o caderno.';
    if (!editando) {
      if (!n) { previa.limpar(); trocar(areaDeBaixo, semResultado); } else if (!comPrevia()) { previa.limpar(); trocar(areaDeBaixo, comoComecar); } else if (!areaDeBaixo.contains(previa.raiz)) trocar(areaDeBaixo, h('div.folha', previa.raiz));
    }
    escreverQuantidades();
  }

  // Dimensões

  function desenharDimensoes() {
    const semAvancadas = !ativos();
    trocar(listaDeDimensoes, DIMENSOES.map(([chave, rotulo]) => {
      const quantos = chave === 'orgaos' ? lista('orgaos').length + lista('cargos').length
        : chave === 'avancadas' ? ['tipos', 'respostas', 'dificuldades', 'solucoes', 'excluir', 'somente'].reduce((s, k) => s + lista(k).length, 0)
          : lista(chave).length;
      return h('li', h('button.botao.dimensao', {
        type: 'button', 'aria-pressed': String(aberta === chave), 'data-dimensao': chave,
        disabled: chave === 'avancadas' && semAvancadas,
        onclick: () => { aberta = chave; pesquisa = ''; desenharDimensoes(); desenharValoresDaDimensao(true); irParaEtapa('valores', true); },
      }, h('span', rotulo), quantos ? h('span.conta', { 'aria-label': `${quantos} escolhidos` }, numero(quantos)) : null));
    }));
    avisoAvancadas.hidden = !semAvancadas;
  }

  let pesquisaDe = null; // a dimensão cujo campo de pesquisa está na tela

  function desenharPesquisa(rotulo) {
    const longa = ['nos', 'bancas', 'orgaos'].includes(aberta) || (valoresCache.get(aberta)?.length ?? 0) > 15;
    const quer = longa && !(aberta === 'nos' && criterios.formato === 'discursivas') ? `${aberta}:${criterios.formato}` : null;
    if (quer === pesquisaDe) return;
    pesquisaDe = quer;
    areaDePesquisa.replaceChildren();
    if (!quer) return;
    const entrada = h('input', { type: 'search', value: pesquisa, autocomplete: 'off', placeholder: `Ao menos ${MINIMO_NA_PESQUISA} letras` });
    let relogio;
    entrada.addEventListener('input', () => {
      clearTimeout(relogio);
      relogio = setTimeout(() => { pesquisa = entrada.value; desenharValoresDaDimensao(false); }, 200);
    });
    areaDePesquisa.append(campo(`Pesquisar em ${rotulo.toLowerCase()}`, entrada));
  }

  let vezDosValores = 0;
  async function desenharValoresDaDimensao(focar) {
    const minha = ++vezDosValores;
    const atrasada = () => minha !== vezDosValores; // já escolheu outra dimensão ou digitou mais
    const rotulo = DIMENSOES.find(([c]) => c === aberta)[1];
    tituloDosValores.textContent = rotulo;
    if (focar) pesquisaDe = undefined; // outra dimensão: o campo de pesquisa é refeito (ou some)
    desenharPesquisa(rotulo);
    const rolagem = valores.scrollTop;
    // Redesenhar não pode tirar o foco de quem usa o teclado: guarda a posição do controle em foco.
    const controles = () => [...valores.querySelectorAll('input, button')];
    const emFoco = controles().indexOf(document.activeElement);
    try {
      if (aberta === 'nos') desenharArvore();
      else if (aberta === 'orgaos') await desenharOrgaos(atrasada);
      else if (aberta === 'termos') desenharTermos();
      else if (aberta === 'avancadas') desenharAvancadas();
      else await desenharLista(atrasada);
    } catch (erro) { if (!atrasada()) mostrarErro(erro); }
    if (atrasada()) return;
    desenharPesquisa(rotulo);
    if (!focar) {
      valores.scrollTop = rolagem;
      if (emFoco >= 0) {
        const lista = controles();
        const alvo = lista[Math.min(emFoco, lista.length - 1)];
        if (alvo && !alvo.disabled) alvo.focus({ preventScroll: true });
        else (lista.find((c) => !c.disabled) ?? tituloDosValores).focus({ preventScroll: true });
      }
    } else (areaDePesquisa.querySelector('input') ?? valores.querySelector('input:not(:disabled), button') ?? tituloDosValores).focus();
  }

  const pesquisando = () => normalizar(pesquisa.trim()).length >= MINIMO_NA_PESQUISA;

  let ids = 0;
  function marcar(rotulo, { chave, valor, marcado, desabilitado, apoio, aoMudar }) {
    // O nome da caixa é só o rótulo; o apoio (quantas questões) é a descrição.
    const id = `valor-${++ids}`;
    const descricao = apoio ? h('span.apoio.nivel', { id: `${id}-apoio` }, apoio) : null;
    return h('div.opcao', h('input', {
      type: 'checkbox', id, checked: marcado ?? ter(chave, valor), disabled: desabilitado, 'aria-describedby': descricao ? descricao.id : null,
      onchange: (e) => (aoMudar ? aoMudar(e.target.checked) : alternar(chave, valor, e.target.checked)),
    }), h('span', h('label', { for: id }, rotulo), descricao));
  }

  function desenharArvore() {
    const coberto = (id) => mapa.acima(id).some((a) => ter('nos', a.id));
    const quantas = (n) => (n.total ? questoes(n.total) : 'sem questões');
    if (criterios.formato === 'discursivas') {
      trocar(valores, h('div.pilha.junta', mapa.dentroDe(null).map((n) => marcar(n.nome, { chave: 'nos', valor: n.id }))));
      return;
    }
    if (pesquisando()) {
      const achados = mapa.buscar(pesquisa.trim()).slice(0, 100);
      trocar(valores, achados.length
        ? h('div.pilha.junta', achados.map((n) => marcar(mapa.caminho(n.id), {
          chave: 'nos', valor: n.id, marcado: ter('nos', n.id) || coberto(n.id), desabilitado: coberto(n.id),
          apoio: mapa.dentroDe(n.id).length ? `${quantas(n)}, com os assuntos de dentro` : quantas(n),
        })))
        : h('p.apoio', 'Nenhuma matéria ou assunto com esse trecho.'));
      return;
    }
    const ramo = (pai, nivel) => h('ul.arvore-do-filtro', { classe: nivel > 1 ? 'dentro' : '' }, [
      pai !== null && h('li', marcar(`Tudo de ${mapa.por.get(pai).nome}`, {
        chave: 'nos', valor: pai, marcado: ter('nos', pai) || coberto(pai), desabilitado: coberto(pai), apoio: quantas(mapa.por.get(pai)),
      })),
      ...mapa.dentroDe(pai).map((n) => {
        if (!mapa.dentroDe(n.id).length) {
          return h('li', marcar(n.nome, { chave: 'nos', valor: n.id, marcado: ter('nos', n.id) || coberto(n.id), desabilitado: coberto(n.id), apoio: quantas(n) }));
        }
        const aberto = abertosNaArvore.has(n.id);
        const escolhido = ter('nos', n.id) || coberto(n.id);
        return h('li',
          h('button.botao.discreto.ramo', {
            type: 'button', 'aria-expanded': String(aberto),
            onclick: () => { if (aberto) abertosNaArvore.delete(n.id); else abertosNaArvore.add(n.id); desenharValoresDaDimensao(false); },
          }, h('span.seta', { 'aria-hidden': 'true' }, aberto ? '▾' : '▸'), h('span', n.nome), escolhido && h('span.apoio', ' (escolhido)')),
          aberto && ramo(n.id, nivel + 1));
      }),
    ]);
    trocar(valores, mapa.dentroDe(null).length ? ramo(null, 1) : h('p.apoio', 'A árvore de matérias ainda está vazia.'));
  }

  async function valoresDe(dimensao) {
    if (!valoresCache.has(dimensao)) valoresCache.set(dimensao, (await api('GET', `/api/filtro/valores?dimensao=${dimensao}`, undefined, { quieto: true })).valores);
    return valoresCache.get(dimensao);
  }

  async function desenharLista(atrasada) {
    let todos = await valoresDe(aberta);
    if (atrasada()) return;
    if (pesquisando()) todos = todos.filter((v) => normalizar(v.nome).includes(normalizar(pesquisa.trim())));
    trocar(valores, todos.length
      ? h('div.pilha.junta', todos.map((v) => marcar(v.nome, { chave: aberta, valor: v.valor })))
      : h('p.apoio', pesquisando() ? 'Nenhum valor com esse trecho.' : 'Ainda não há valores nesta dimensão.'));
  }

  async function desenharOrgaos(atrasada) {
    if (pesquisando()) {
      const achados = (await api('GET', `/api/filtro/valores?dimensao=orgaos&trecho=${encodeURIComponent(pesquisa.trim())}`, undefined, { quieto: true })).valores;
      if (atrasada()) return;
      trocar(valores, achados.length
        ? h('div.pilha.junta', achados.map((v) => (v.acima
          ? marcar(v.nome, { chave: 'cargos', valor: v.valor, apoio: v.acima, marcado: ter('cargos', v.valor) || ter('orgaos', v.acima), desabilitado: ter('orgaos', v.acima) })
          : marcar(`Tudo de ${v.nome}`, { chave: 'orgaos', valor: v.valor }))))
        : h('p.apoio', 'Nenhum órgão ou cargo com esse trecho.'));
      return;
    }
    const orgaos = await valoresDe('orgaos');
    const itens = [];
    for (const o of orgaos) {
      const aberto = abertosOrgaos.has(o.valor);
      const escolhido = ter('orgaos', o.valor) || lista('cargos').some(([org]) => org === o.valor);
      let dentro = null;
      if (aberto) {
        if (!cargosCache.has(o.valor)) {
          cargosCache.set(o.valor, (await api('GET', `/api/filtro/valores?dimensao=orgaos&pai=${encodeURIComponent(o.valor)}`, undefined, { quieto: true })).valores);
        }
        const todoOrgao = ter('orgaos', o.valor);
        dentro = h('ul.arvore-do-filtro.dentro',
          h('li', marcar(`Tudo de ${o.nome}`, { chave: 'orgaos', valor: o.valor })),
          cargosCache.get(o.valor).map((c) => h('li', marcar(c.nome, { chave: 'cargos', valor: c.valor, marcado: todoOrgao || ter('cargos', c.valor), desabilitado: todoOrgao }))));
      }
      itens.push(h('li',
        h('button.botao.discreto.ramo', {
          type: 'button', 'aria-expanded': String(aberto),
          onclick: () => { if (aberto) abertosOrgaos.delete(o.valor); else abertosOrgaos.add(o.valor); desenharValoresDaDimensao(false); },
        }, h('span.seta', { 'aria-hidden': 'true' }, aberto ? '▾' : '▸'), h('span', o.nome), escolhido && h('span.apoio', ' (escolhido)')),
        dentro));
    }
    if (atrasada()) return;
    trocar(valores, itens.length ? h('ul.arvore-do-filtro', itens) : h('p.apoio', 'Ainda não há órgãos.'));
  }

  function desenharTermos() {
    const entrada = h('input', { type: 'search', maxlength: 200, autocomplete: 'off' });
    const recado = h('p', { role: 'status' });
    const formulario = h('form.linha.alinha-embaixo', {
      onsubmit: async (e) => {
        e.preventDefault();
        const texto = entrada.value.trim();
        if (!texto) { entrada.focus(); return; }
        let r;
        try {
          r = await api('POST', '/api/filtro/termo', { formato: criterios.formato, termo: texto });
        } catch (erro) { mostrarErro(erro); return; }
        if (!r.total) {
          // D12: o termo sem resultado não entra, e o filtro diz por quê.
          recado.textContent = `Nenhuma questão tem “${r.termo}”. O termo não entrou na lista.`;
          recado.className = 'texto-erro';
          return;
        }
        const ja = termos.find((t) => t.termo === r.termo);
        if (ja) ja.total = r.total; else termos.push({ termo: r.termo, total: r.total });
        recado.textContent = `“${r.termo}” está em ${questoes(r.total)} e entrou nos filtros.`;
        recado.className = '';
        entrada.value = '';
        if (!ter('termos', r.termo)) alternar('termos', r.termo, true);
        else desenharValoresDaDimensao(false);
      },
    }, campo('Palavra ou trecho do enunciado', entrada, { apoio: 'Procura também nas alternativas, sem contar acentos, e acha o plural.' }), botao('Buscar termo', null, { type: 'submit' }));
    trocar(valores, formulario, recado,
      termos.length ? h('div.pilha.junta', h('h3', 'Termos buscados'), termos.map((t) => marcar(t.termo, {
        chave: 'termos', valor: t.termo, apoio: t.total === null ? '' : questoes(t.total),
      }))) : h('p.apoio', 'Os termos buscados ficam aqui para usar de novo. Vários termos somam.'));
  }

  let faixas = null; // quantas questões em cada faixa de dificuldade, com os outros filtros
  let vezDasFaixas = 0;

  function desenharAvancadas() {
    const grupo = (g) => {
      if (g.chave !== 'dificuldades') {
        return h('div.pilha.junta', g.valores.map(([v, rotulo]) => marcar(rotulo, { chave: g.chave, valor: v })));
      }
      // As provas oficiais não trazem faixa: uma faixa sem questões fica desligada, com o número à vista.
      const semNenhuma = faixas && [1, 2, 3, 4, 5].every((f) => !faixas[f]);
      return h('div.pilha.junta', { 'data-faixas': faixas ? '' : null },
        semNenhuma && h('p.apoio', { 'data-sem-faixa': '' }, 'Nenhuma questão deste filtro tem faixa de dificuldade. As provas oficiais não trazem essa informação: a faixa é escolhida ao editar a questão.'),
        g.valores.map(([v, rotulo]) => marcar(rotulo, {
          chave: g.chave, valor: v,
          apoio: faixas ? questoes(faixas[v]) : '',
          desabilitado: faixas ? !faixas[v] && !ter(g.chave, v) : false,
        })));
    };
    trocar(valores, h('div.pilha', AVANCADAS[criterios.formato].map((g) => h('fieldset.grupo-avancado', h('legend', g.titulo), grupo(g)))));
    if (AVANCADAS[criterios.formato].some((g) => g.chave === 'dificuldades')) contarFaixas();
  }

  async function contarFaixas() {
    const minha = ++vezDasFaixas;
    const chaveAtual = JSON.stringify({ ...criterios, dificuldades: [] });
    if (faixas?.chave === chaveAtual) return;
    try {
      const r = await api('POST', '/api/filtro/faixas', { criterios, sem: usadas }, { quieto: true });
      if (minha !== vezDasFaixas) return;
      faixas = { ...r, chave: chaveAtual };
      if (aberta === 'avancadas') desenharAvancadas();
    } catch (erro) { mostrarErro(erro); }
  }

  // Filtros ativos

  function nomeDoValor(chave, v) {
    if (chave === 'nos') return mapa.caminho(v) || '(apagado)';
    if (chave === 'cargos') return `${v[1]} (${v[0]})`;
    if (chave === 'grupos') return gruposDeFavoritas.find((g) => g.valor === v)?.nome ?? 'Grupo apagado';
    if (chave === 'termos') return `“${v}”`;
    for (const g of AVANCADAS[criterios.formato]) {
      if (g.chave === chave) {
        const achado = g.valores.find(([x]) => x === v);
        if (achado) return achado[1];
      }
    }
    return String(v);
  }

  function desenharAtivos() {
    const itens = [];
    for (const chave of ORDEM_DOS_ATIVOS) {
      for (const v of lista(chave)) {
        const texto = ROTULOS[chave] ? `${ROTULOS[chave]}: ${nomeDoValor(chave, v)}` : nomeDoValor(chave, v);
        itens.push(h('li.linha.entre', h('span', texto), botao('Tirar', () => {
          alternar(chave, v, false);
          (listaDeAtivos.querySelector('button') ?? semAtivos).focus?.();
        }, { tipo: 'pequeno discreto', 'aria-label': `Tirar ${texto}` })));
      }
    }
    trocar(listaDeAtivos, itens);
    semAtivos.hidden = itens.length > 0;
    const atalho = (valor, rotulo) => {
      const disponivel = AVANCADAS[criterios.formato].some((g) => g.chave === 'excluir' && g.valores.some(([x]) => x === valor));
      return disponivel && botao(rotulo, () => alternar('excluir', valor, !ter('excluir', valor)), { tipo: 'pequeno', 'aria-pressed': String(ter('excluir', valor)) });
    };
    trocar(botoesDosAtivos,
      atalho('anuladas', 'Sem anuladas'), atalho('desatualizadas', 'Sem desatualizadas'),
      itens.length >= 2 && botao('Limpar tudo', () => { criterios = { formato: criterios.formato }; mudou(); tituloDosValores.focus(); }, { tipo: 'pequeno' }),
      itens.length >= 1 && botao('Salvar filtro', () => salvarFiltro(), { tipo: 'pequeno' }),
      botao('Filtros salvos', () => abrirSalvos(), { tipo: 'pequeno' }));
  }

  function trocarFormato(valor) {
    criterios.formato = valor;
    // As opções avançadas que não existem no novo formato saem.
    for (const chave of ['tipos', 'respostas', 'dificuldades', 'solucoes', 'excluir', 'somente']) {
      por(chave, lista(chave).filter((v) => AVANCADAS[valor].some((g) => g.chave === chave && g.valores.some(([x]) => igual(x, v)))));
    }
    if (valor === 'discursivas') por('nos', lista('nos').filter((id) => mapa.por.get(id)?.pai === null));
    termos.forEach((t) => { t.total = null; });
    mudou();
  }

  // Filtros salvos

  async function salvarFiltro() {
    const entrada = h('input', { type: 'text', maxlength: 120, autocomplete: 'off' });
    const salvo = await caixa({
      titulo: 'Salvar filtro',
      corpo: [h('p.apoio', 'Guarda os critérios. O total é refeito cada vez que o filtro é carregado. As quantidades por matéria não são guardadas.'), campo('Nome do filtro', entrada)],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Salvar', tipo: 'principal',
        antes: async () => {
          if (!entrada.value.trim()) { entrada.setAttribute('aria-invalid', 'true'); entrada.focus(); return false; }
          try { return await api('POST', '/api/filtros', { nome: entrada.value, criterios }); } catch (erro) { await mostrarErro(erro); return false; }
        },
      }],
      aoAbrir: () => entrada.focus(),
    });
    if (salvo) avisar(`Filtro “${salvo.nome}” salvo.`);
    else avisar('Nada foi salvo.');
  }

  async function abrirSalvos() {
    const corpo = h('div.pilha');
    let fecharCaixa;
    async function desenhar() {
      const { filtros } = await api('GET', '/api/filtros');
      trocar(corpo, filtros.length ? h('ul.lista', filtros.map((f) => h('li.linha.entre',
        h('span', f.nome),
        h('div.linha',
          botao('Carregar', () => {
            criterios = f.criterios;
            for (const t of lista('termos')) if (!termos.some((x) => x.termo === t)) termos.push({ termo: t, total: null });
            const radio = formatos.querySelector(`input[value="${criterios.formato}"]`);
            if (radio) radio.checked = true;
            fecharCaixa(null);
            mudou();
            avisar(`Filtro “${f.nome}” carregado.`);
          }, { tipo: 'pequeno principal', 'aria-label': `Carregar o filtro ${f.nome}` }),
          botao('Renomear', async () => {
            const entrada = h('input', { type: 'text', maxlength: 120, value: f.nome });
            const feito = await caixa({
              titulo: 'Renomear filtro', corpo: campo('Novo nome', entrada),
              acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Renomear', tipo: 'principal', antes: async () => { try { return await api('POST', `/api/filtros/${f.id}/renomear`, { nome: entrada.value }); } catch (erro) { await mostrarErro(erro); return false; } } }],
              aoAbrir: () => { entrada.focus(); entrada.select(); },
            });
            if (feito) await desenhar();
          }, { tipo: 'pequeno', 'aria-label': `Renomear o filtro ${f.nome}` }),
          botao('Excluir', async () => {
            if (!(await confirmar('Excluir filtro?', h('p', `O filtro “${f.nome}” será excluído. Os cadernos feitos com ele continuam.`), 'Excluir', { perigo: true }))) return;
            if (await tentar(() => api('DELETE', `/api/filtros/${f.id}`))) await desenhar();
          }, { tipo: 'pequeno perigo', 'aria-label': `Excluir o filtro ${f.nome}` }))))) : h('p', 'Nenhum filtro salvo ainda.'));
    }
    await desenhar();
    await caixa({ titulo: 'Filtros salvos', corpo: (fechar) => { fecharCaixa = fechar; return corpo; }, acoes: [{ texto: 'Fechar', valor: null }] });
  }

  // Quantidades e dificuldade

  function escreverQuantidades() {
    quantidadesAplicadas.hidden = !quantidades;
    if (quantidades) {
      trocar(quantidadesAplicadas, `O caderno vai ter ${questoes(quantidades.total)}, nas quantidades escolhidas por matéria. `,
        botao('Voltar ao total', () => { quantidades = null; escreverQuantidades(); }, { tipo: 'pequeno discreto' }));
    }
  }

  async function abrirQuantidades() {
    editando = true;
    previa.limpar();
    const lugar = h('div');
    trocar(areaDeBaixo, lugar);
    await editarQuantidades({
      raiz: lugar, criterios, sem: usadas, atual: quantidades,
      aoFechar: (r) => {
        editando = false;
        if (r) quantidades = r;
        escreverQuantidades();
        recontar();
        editarBotao.focus();
      },
    });
  }

  async function calcularDificuldade() {
    const r = await tentar(() => api('POST', '/api/filtro/dificuldade', { criterios, sem: usadas }));
    if (!r) return;
    if (!r.com_faixa) {
      trocar(dificuldade, h('p', `Nenhuma destas questões tem faixa de dificuldade. Você pode escolher a faixa ao editar a questão.`));
      return;
    }
    const faixas = ['Muito fácil', 'Fácil', 'Média', 'Difícil', 'Muito difícil'];
    const media = r.media.toLocaleString('pt-BR', { maximumFractionDigits: 1 });
    const escala = h('ol.escala-de-dificuldade', { 'aria-hidden': 'true' }, faixas.map((f, i) => h('li', { classe: Math.round(r.media) === i + 1 ? 'nesta' : '' }, f)));
    trocar(dificuldade, escala, h('p', h('strong', r.faixa), ` (média ${media} de 1 a 5), com ${questoes(r.com_faixa)} que têm faixa.`,
      r.sem_faixa ? ` ${r.sem_faixa === 1 ? 'Uma questão sem faixa ficou' : `${numero(r.sem_faixa)} questões sem faixa ficaram`} de fora da média.` : ''));
  }

  // Geração

  async function trocarSerie() {
    if (!serie.checked && usadas.length) {
      const encerrar = await confirmar('Encerrar a série?', h('p', 'As questões dos cadernos já gerados voltam a contar no total.'), 'Encerrar a série');
      if (!encerrar) { serie.checked = true; return; }
      usadas = [];
      numeroDaSerie = 0;
    }
    campoPorCaderno.hidden = !serie.checked;
    if (serie.checked && quantidades) { quantidades = null; escreverQuantidades(); }
    recontar();
  }

  async function gerar() {
    if (!nome.value.trim()) { nome.setAttribute('aria-invalid', 'true'); nome.focus(); return; }
    nome.removeAttribute('aria-invalid');
    if (serie.checked) {
      const tamanho = Number(porCaderno.value);
      if (!(tamanho >= 1) || !Number.isInteger(tamanho)) { porCaderno.setAttribute('aria-invalid', 'true'); porCaderno.focus(); return; }
      porCaderno.removeAttribute('aria-invalid');
      numeroDaSerie += 1;
      const r = await tentar(() => api('POST', '/api/filtro/gerar', {
        criterios, nome: `${nome.value.trim()} ${numeroDaSerie}`, pasta: pasta.ler(), quantidade: tamanho, sem: usadas,
      }));
      if (!r) { numeroDaSerie -= 1; return; }
      usadas = [...usadas, ...r.codigos];
      await recontar();
      const resta = ultimo?.total ?? 0;
      avisar(`Caderno “${r.nome}” criado na pasta ${r.pasta}, com ${questoes(r.codigos.length)}. ${resta === 1 ? 'Resta 1 questão' : `Restam ${numero(resta)} questões`}.`,
        { rotulo: 'Abrir', acao: () => { location.hash = `#/caderno/${r.caderno}`; }, tempo: 10000 });
      const { atualizarContas } = await import('../principal.js');
      atualizarContas();
      return;
    }
    const r = await tentar(() => api('POST', '/api/filtro/gerar', {
      criterios, nome: nome.value, pasta: pasta.ler(),
      quantidades: quantidades?.linhas, organizacao: quantidades?.organizacao, escolha: quantidades?.escolha,
    }));
    if (r) location.hash = `#/caderno/${r.caderno}`;
  }

  let vezDoCaderno = 0;
  async function contarMudancaNoCaderno() {
    const minha = ++vezDoCaderno;
    try {
      const r = await api('POST', `/api/cadernos/${editandoCaderno.caderno}/filtros/${editandoCaderno.grupo}/previa`, { criterios }, { quieto: true });
      if (minha !== vezDoCaderno) return;
      mudancaNoCaderno.textContent = !r.entram && !r.saem ? 'Com estes filtros, o caderno não muda.'
        : `Com estes filtros, ${r.entram === 1 ? 'entra 1 questão' : `entram ${numero(r.entram)} questões`} e ${r.saem === 1 ? 'sai 1' : `saem ${numero(r.saem)}`}. O caderno fica com ${questoes(r.total)}.`;
    } catch (erro) { mostrarErro(erro); }
  }

  async function salvarNoCaderno() {
    const r = await tentar(() => api('POST', `/api/cadernos/${editandoCaderno.caderno}/filtros/${editandoCaderno.grupo}`, { criterios }));
    if (!r) return;
    location.hash = `#/caderno/${editandoCaderno.caderno}/configuracoes`;
    avisar(`Filtros salvos. ${r.entraram === 1 ? 'Entrou 1 questão' : `Entraram ${numero(r.entraram)} questões`} e ${r.sairam === 1 ? 'saiu 1' : `saíram ${numero(r.sairam)}`}. As que continuam mantêm as respostas.`);
  }

  const atalhos = () => [...previa.atalhos()];

  trocar(raiz,
    h('div.cabeca', h('div',
      editandoCaderno && h('p.migalha', h('a', { href: `#/caderno/${editandoCaderno.caderno}/configuracoes` }, editandoCaderno.nome)),
      h('h1', editandoCaderno ? 'Editar os filtros do caderno' : 'Filtro de questões'),
      h('p', doCaderno && !editandoCaderno ? `Filtros copiados do caderno “${doCaderno.nome}”. O caderno gerado aqui é novo.` : 'Combine os critérios. Valores da mesma dimensão somam; dimensões diferentes restringem.')),
      h('div.linha', recolher, h('a.botao', { href: '#/busca' }, 'Buscar por trecho ou código'))),
    blocoDosFiltros,
    h('div.duas-colunas.resumo-do-filtro',
      h('section.folha.pilha', { 'aria-label': 'Resultado' }, h('div.linha', total, recalculando), quantidadesAplicadas,
        h('div.linha', editarBotao, dificuldadeBotao), dificuldade),
      editandoCaderno
        ? h('section.folha.pilha', { 'aria-label': 'Salvar no caderno' }, h('h2', 'Filtros do caderno'),
          h('p', 'As questões que continuam mantêm as respostas. As que saem levam a resposta do caderno; o histórico fica.'),
          mudancaNoCaderno, h('div.linha', salvarBotao, h('a.botao', { href: `#/caderno/${editandoCaderno.caderno}/configuracoes` }, 'Cancelar')))
        : h('section.folha.pilha', { 'aria-label': 'Gerar caderno' }, h('h2', 'Gerar caderno'), campo('Nome do caderno', nome), pasta.campo,
          h('label.opcao', serie, h('span', 'Em série', h('span.apoio.nivel', 'Fica nesta página e gera vários cadernos, sem repetir questões.'))),
          campoPorCaderno, h('div.linha', gerarBotao, simuladoBotao), motivoDeNaoGerar)),
    areaDeBaixo, barraDasEtapas);
  irParaEtapa(consulta.get('etapa') && ETAPAS.some(([n]) => n === consulta.get('etapa')) ? consulta.get('etapa') : 'dimensao', false);
  desenharDimensoes();
  desenharAtivos();
  desenharValoresDaDimensao(false);
  await recontar();
  usarAtalhos(atalhos());

  const emSerie = () => serie.checked && usadas.length > 0;
  return {
    naoSalvo: emSerie,
    // D13: sair encerra a série, com aviso antes.
    podeSair: async () => !emSerie() || confirmar('Sair e encerrar a série?', h('p', `Os cadernos já gerados continuam na pasta. Ao voltar, a série começa de novo, com todas as questões do filtro.`), 'Sair'),
    sair: () => previa.sair(),
  };
}
