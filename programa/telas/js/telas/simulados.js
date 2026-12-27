// Simulado com tempo (paginas/simulado-com-tempo.md): histórico, preparação, execução e resultado.
//   #/simulados                      histórico e como começar
//   #/simulados/novo?prova=N         preparação (também ?caderno=N e ?origem=filtro)
//   #/simulados/tentativa/N          execução, com tempo, mapa e entrega
//   #/simulados/resultado/N          resultado da tentativa entregue

import { api, avisar, botao, caixa, campo, confirmar, contar, dataHora, formatar, h, mostrarErro, numero, opcao, questoes, tentar, trocar, usarAtalhos, listaNoCelular } from '../base.js';
import { comemorar } from '../pecas/comemoracao.js';
import { campoDePasta } from '../pecas/destino.js';
import { porcento } from '../pecas/graficos.js';
import { LETRAS, preenchidas, respostaPorExtenso } from '../pecas/questao.js';
import { tempoEscrito } from '../pecas/resolver.js';
import { atualizarContas } from '../principal.js';

const SINAL = 5000; // a tela avisa o programa a cada 5 segundos que continua aberta
const CHAVE_DO_FILTRO = 'simulado.criterios';
const CHAVE_DO_TEMPO = 'simulado.tempo_escondido';

/** O filtro guarda os critérios aqui antes de abrir a preparação (são grandes para ir no endereço). */
export function simuladoDoFiltro(criterios) {
  sessionStorage.setItem(CHAVE_DO_FILTRO, JSON.stringify(criterios));
  location.hash = '#/simulados/novo?origem=filtro';
}

export async function abrir(raiz, endereco) {
  const [parte, numeroDaParte] = endereco.partes;
  if (parte === 'novo') return abrirPreparacao(raiz, endereco);
  if (parte === 'tentativa') return abrirExecucao(raiz, Number(numeroDaParte), endereco);
  if (parte === 'resultado') return abrirResultado(raiz, Number(numeroDaParte), endereco);
  return abrirHistorico(raiz);
}

const minutos = (segundos) => Math.round(segundos / 60);
const duracao = (segundos) => {
  const m = minutos(segundos);
  if (m < 60) return contar(m, 'minuto', 'minutos');
  const horas = Math.floor(m / 60);
  return m % 60 ? `${contar(horas, 'hora', 'horas')} e ${contar(m % 60, 'minuto', 'minutos')}` : contar(horas, 'hora', 'horas');
};
// Colunas de números: o título fica à direita, como os números.
const NUMERICAS = new Set(['Questões', 'Valor', 'Valor por questão', 'Mínimo', 'Mínimo (%)', 'Certas', 'Erradas', 'Em branco', 'Anuladas', 'Nota', 'Tempo', 'Tempo usado']);
const cabecalho = (titulos) => h('thead', h('tr', titulos.map((t) => h('th', { scope: 'col', classe: NUMERICAS.has(t) ? 'numeros' : '' }, t))));
const SITUACOES = { entregue: 'Entregue', em_andamento: 'Em andamento', pausada: 'Pausada', interrompida: 'Interrompida' };

async function comecar(simulado) {
  const r = await tentar(() => api('POST', `/api/simulados/${simulado}/comecar`));
  if (r) location.hash = `#/simulados/tentativa/${r.tentativa}`;
}

// Histórico

async function abrirHistorico(raiz) {
  usarAtalhos([]);
  const dados = await api('GET', '/api/simulados');
  const aberto = dados.simulados.flatMap((s) => s.tentativas.map((t) => ({ ...t, nome: s.nome }))).find((t) => t.situacao !== 'entregue');

  const linhaDaTentativa = (s, t) => h('tr', { 'data-tentativa': t.tentativa },
    h('th', { scope: 'row' }, `${t.numero}ª`),
    h('td', dataHora(t.entregue_em || t.comecada_em)),
    h('td', SITUACOES[t.situacao], t.interrompida && t.situacao === 'entregue' && h('span.apoio', ' · com interrupção')),
    h('td.numeros', t.nota === null ? '—' : porcento(t.nota)),
    h('td.numeros', t.situacao === 'entregue' ? tempoEscrito(t.tempo_usado) : `restam ${tempoEscrito(t.restante)}`),
    h('td', t.situacao === 'entregue'
      ? h('a', { href: `#/simulados/resultado/${t.tentativa}`, 'aria-label': `Ver o resultado da ${t.numero}ª tentativa de ${s.nome}` }, 'Ver resultado')
      : h('a', { href: `#/simulados/tentativa/${t.tentativa}` }, 'Retomar')));

  const simulado = (s) => {
    const feita = s.tentativas.some((t) => t.situacao === 'entregue');
    return h('article.simulado-do-historico.pilha', { 'data-simulado': s.simulado },
      h('div.linha.entre',
        h('div', h('h3', s.nome), h('p.apoio', [questoes(s.questoes), duracao(s.tempo), s.pontuacao === 'liquida' ? 'nota líquida' : 'nota normal', `criado ${dataHora(s.criado_em)}`].join(' · '))),
        feita && !aberto && botao('Refazer', () => comecar(s.simulado), { 'aria-label': `Refazer ${s.nome}` })),
      s.tentativas.length > 0 && listaNoCelular(h('table.tabela',
        cabecalho(['Tentativa', 'Data', 'Situação', 'Nota', 'Tempo', '']),
        h('tbody', s.tentativas.map((t) => linhaDaTentativa(s, t))))));
  };

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Simulados'),
      h('p', 'Treine nas condições da prova: com tempo, sem ver se acertou até o fim, e com nota.'))),
    aberto && h('div.faixa.atencao.linha.entre', { 'data-em-andamento': '' },
      h('p', h('strong', `${SITUACOES[aberto.situacao]}: ${aberto.nome}. `), `Restam ${tempoEscrito(aberto.restante)}.`),
      h('a.botao.principal', { href: `#/simulados/tentativa/${aberto.tentativa}` }, 'Retomar o simulado')),
    h('section.folha.pilha', { 'aria-labelledby': 'titulo-comecar' },
      h('h2', { id: 'titulo-comecar' }, 'Começar um simulado'),
      h('p', 'Um simulado nasce de uma prova importada, de um caderno ou do filtro de questões. Lá, escolha ', h('strong', 'Fazer simulado'), '.'),
      h('div.linha', h('a.botao', { href: '#/provas' }, 'Escolher uma prova'), h('a.botao', { href: '#/cadernos' }, 'Escolher um caderno'),
        h('a.botao', { href: '#/filtro' }, 'Abrir o filtro'))),
    h('section.folha.pilha', { 'aria-labelledby': 'titulo-feitos' },
      h('h2', { id: 'titulo-feitos' }, 'Feitos e em andamento'),
      dados.simulados.length
        ? h('div.pilha.lista-de-simulados', dados.simulados.map(simulado))
        : h('p.apoio', { 'data-nenhum': '' }, 'Nenhum simulado ainda.')));
}

// Preparação

async function abrirPreparacao(raiz, endereco) {
  usarAtalhos([]);
  endereco.titulo?.('Novo simulado');
  const c = endereco.consulta;
  let origem;
  if (c.get('prova')) origem = { tipo: 'prova', prova: Number(c.get('prova')) };
  else if (c.get('caderno')) origem = { tipo: 'caderno', caderno: Number(c.get('caderno')) };
  else {
    const criterios = JSON.parse(sessionStorage.getItem(CHAVE_DO_FILTRO) || 'null');
    if (!criterios) {
      trocar(raiz, h('div.cabeca', h('div', h('h1', 'Novo simulado'), h('p', 'Abra o filtro, escolha as questões e use Fazer simulado.'))),
        h('a.botao', { href: '#/filtro' }, 'Abrir o filtro'));
      return null;
    }
    origem = { tipo: 'filtro', criterios };
  }
  const p = await api('POST', '/api/simulados/preparacao', { origem });
  const doFiltro = origem.tipo === 'filtro';
  const voltar = origem.tipo === 'prova' ? `#/provas/${origem.prova}` : origem.tipo === 'caderno' ? `#/caderno/${origem.caderno}` : '#/filtro';

  const nome = h('input', { type: 'text', maxlength: 120, value: p.nome, autocomplete: 'off', required: true });
  const quantidade = doFiltro && h('input', { type: 'number', min: 1, max: p.maximo_do_filtro, step: 1, value: p.questoes, inputmode: 'numeric' });
  const tempo = h('input', { type: 'number', min: 1, max: 600, step: 1, value: minutos(p.tempo_sugerido), inputmode: 'numeric' });
  const pausa = h('input', { type: 'checkbox' });
  const resumo = h('p', { role: 'status', 'data-questoes': '' });
  const sugestao = h('span');
  const motivo = h('p.apoio', { 'data-motivo': '' });
  const regrasDasPartes = p.partes.map((parte) => ({
    valor: h('input', { type: 'number', min: 0.1, max: 100, step: 0.1, value: 1, 'aria-label': `Valor por questão em ${parte.nome}` }),
    minimo: h('input', { type: 'number', min: 0, max: 100, step: 1, placeholder: 'nenhum', 'aria-label': `Mínimo em percentual em ${parte.nome}` }),
  }));
  const comecarBotao = botao('Começar', () => criar(), { tipo: 'principal' });

  const quantas = () => {
    if (!doFiltro) return p.questoes;
    const n = Number(quantidade.value);
    return Number.isInteger(n) && n >= 1 && n <= p.maximo_do_filtro ? Math.min(n, p.disponiveis) : 0;
  };
  const minutosValidos = () => { const m = Number(tempo.value); return Number.isInteger(m) && m >= 1 && m <= 600 ? m : null; };

  function atualizar() {
    const n = quantas();
    resumo.textContent = n ? `${questoes(n)} ${n === 1 ? 'entra' : 'entram'} no simulado.` : 'Nenhuma questão entra no simulado.';
    sugestao.textContent = n ? ` Sugestão: 3 minutos por questão, ${duracao(Math.min(36000, Math.max(60, n * 180)))}.` : '';
    const problemas = [];
    if (p.em_andamento) problemas.push(`O simulado “${p.em_andamento.nome}” ainda está em andamento. Entregue ou abandone esse antes de começar outro.`);
    if (!p.disponiveis) problemas.push('Não há questão que possa entrar: questões sem gabarito e discursivas ficam de fora.');
    else if (!n) problemas.push(`Escolha de 1 a ${p.maximo_do_filtro} questões.`);
    if (!minutosValidos()) problemas.push('O tempo vai de 1 a 600 minutos (10 horas), em minutos inteiros.');
    if (!nome.value.trim()) problemas.push('Dê um nome ao simulado.');
    comecarBotao.disabled = problemas.length > 0;
    motivo.textContent = problemas.join(' ');
    motivo.hidden = !problemas.length;
  }
  for (const entrada of [nome, quantidade, tempo].filter(Boolean)) entrada.addEventListener('input', atualizar);

  async function criar() {
    atualizar();
    if (comecarBotao.disabled) return;
    const partes = regrasDasPartes.map((r) => ({ valor: Number(r.valor.value) || 1, minimo: r.minimo.value === '' ? null : Number(r.minimo.value) }));
    const corpo = {
      origem: doFiltro ? { ...origem, quantidade: quantas() } : origem, nome: nome.value, tempo: minutosValidos() * 60,
      pontuacao: raiz.querySelector('input[name="pontuacao"]:checked').value,
      anuladas_pontuam: raiz.querySelector('input[name="anuladas"]:checked').value === 'pontuam',
      pausa: pausa.checked, partes,
    };
    comecarBotao.disabled = true;
    try {
      const { simulado } = await api('POST', '/api/simulados', corpo);
      const { tentativa } = await api('POST', `/api/simulados/${simulado}/comecar`);
      atualizarContas();
      location.hash = `#/simulados/tentativa/${tentativa}`;
    } catch (erro) { mostrarErro(erro); comecarBotao.disabled = false; }
  }

  const fora = [p.fora.sem_gabarito && contar(p.fora.sem_gabarito, 'questão sem gabarito', 'questões sem gabarito'),
    p.fora.discursivas && contar(p.fora.discursivas, 'discursiva', 'discursivas')].filter(Boolean);
  const radios = (nomeDoGrupo, lista) => lista.map(([valor, texto, apoio], i) => opcao('radio', texto, { name: nomeDoGrupo, value: valor, checked: i === 0 }, apoio));

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Novo simulado'),
      h('p', 'Com tempo e sem correção até a entrega. As respostas só entram no histórico quando você entrega.'))),
    p.em_andamento && h('div.faixa.atencao.linha.entre', { 'data-em-andamento': '' },
      h('p', h('strong', 'Já há um simulado em andamento. '), `“${p.em_andamento.nome}” precisa ser entregue ou abandonado antes de começar outro.`),
      h('a.botao', { href: `#/simulados/tentativa/${p.em_andamento.tentativa}` }, 'Ir para o simulado')),
    h('form.folha.pilha.formulario-do-simulado', { novalidate: true, onsubmit: (e) => { e.preventDefault(); criar(); } },
      h('h2', 'Questões'),
      campo('Nome do simulado', nome),
      doFiltro && campo('Quantas questões', quantidade, { apoio: `O filtro tem ${questoes(p.disponiveis)} que podem entrar. As questões são sorteadas entre elas, até ${numero(p.maximo_do_filtro)}.` }),
      resumo,
      fora.length > 0 && h('p.apoio', { 'data-fora': '' }, `Ficam de fora: ${fora.join(' e ')}.`,
        p.fora.discursivas ? ' Se a prova real tem discursivas, você pode descontar o tempo delas do total.' : ''),
      h('h2', 'Tempo e nota'),
      h('div.campo', h('label', { for: 'tempo-do-simulado' }, 'Tempo, em minutos'), Object.assign(tempo, { id: 'tempo-do-simulado' }),
        h('p.apoio', { id: 'apoio-do-tempo' }, 'De 1 minuto a 10 horas (600 minutos).', sugestao)),
      h('fieldset.pilha.junta', h('legend.rotulo', 'Forma de pontuar'), radios('pontuacao', [
        ['normal', 'Normal', 'Nota = pontos das certas ÷ pontos possíveis.'],
        ['liquida', 'Líquida', 'Cada errada tira os pontos da questão. Em branco vale zero. A nota pode ficar negativa.']])),
      h('fieldset.pilha.junta', h('legend.rotulo', 'Questões anuladas'), radios('anuladas', [
        ['pontuam', 'Dão os pontos', 'Como é comum em prova: contam a favor de quem fez.'],
        ['saem', 'Saem da conta', 'A nota é calculada só com as outras.']])),
      h('label.opcao', pausa, h('span', 'Permitir pausa', h('span.apoio.nivel', 'A pausa para o tempo e esconde a questão.'))),
      h('h2', 'Regras por parte'),
      h('table.tabela.partes-do-simulado.vira-lista',
        cabecalho(['Parte', 'Questões', 'Valor por questão', 'Mínimo (%)']),
        h('tbody', p.partes.map((parte, i) => h('tr', { 'data-parte': parte.nome },
          h('th', { scope: 'row' }, parte.nome),
          h('td.numeros', { 'data-rotulo': 'Questões' }, numero(doFiltro ? quantas() : parte.questoes)),
          h('td', { 'data-rotulo': 'Valor por questão' }, regrasDasPartes[i].valor),
          h('td', { 'data-rotulo': 'Mínimo (%)' }, regrasDasPartes[i].minimo))))),
      h('p.apoio', 'O mínimo é opcional. Uma parte abaixo do mínimo aparece em destaque no resultado.'),
      h('div.linha', comecarBotao, h('a.botao', { href: voltar }, 'Voltar')),
      motivo));
  tempo.setAttribute('aria-describedby', 'apoio-do-tempo');
  atualizar();
  return null;
}

// Execução

async function abrirExecucao(raiz, id, endereco) {
  endereco.titulo?.('Simulado');
  let e = await api('GET', `/api/tentativas/${id}`);
  if (e.entregue) { location.replace(`#/simulados/resultado/${id}`); return null; }
  endereco.titulo?.(e.nome);
  let pos = e.posicao;
  let q = null;
  let base = performance.now(); // quando `e.restante` foi medido
  let saindo = false;
  if (!e.total) { // a prova dele foi apagada de vez no meio da tentativa
    trocar(raiz, h('div.cabeca', h('div', h('h1', e.nome))),
      h('div.vazio.folha', h('h2', 'Este simulado ficou sem questões'),
        h('p', 'As questões dele foram apagadas. Abandone a tentativa para poder começar outro simulado.'),
        botao('Abandonar o simulado', () => confirmarAbandono(), { tipo: 'perigo' })));
    return null;
  }
  let tempoEscondido = localStorage.getItem(CHAVE_DO_TEMPO) === '1';
  const riscadas = new Map(); // posição → letras riscadas, enquanto a tentativa está aberta nesta tela
  const pedirEmOrdem = (() => { let ultimo = Promise.resolve(); return (acao) => { const r = ultimo.then(acao); ultimo = r.catch(() => {}); return r; }; })();

  const posicaoTexto = h('p.posicao-do-simulado', { tabindex: -1, 'data-posicao': '' });
  const relogio = h('strong.relogio', { 'data-relogio': '' });
  const rotuloDoRelogio = h('span.apoio', 'Tempo restante');
  const esconder = botao('', () => alternarTempo(), { tipo: 'pequeno discreto' });
  const avisoDeTempo = h('p.aviso-de-tempo', { role: 'status', 'aria-live': 'polite', 'data-aviso-de-tempo': '' });
  const pausar = e.pausa_permitida && botao('Pausar', () => pausarOuRetomar(), { tipo: 'pequeno' });
  const mapaBotao = botao('Mapa', () => abrirMapa(), { tipo: 'pequeno mapa-botao', tecla: 'M', 'aria-controls': 'mapa-do-simulado' });
  const entregar = botao('Entregar', () => confirmarEntrega(), { tipo: 'principal pequeno' });
  const abandonar = botao('Abandonar', () => confirmarAbandono(), { tipo: 'pequeno discreto perigo' });
  const corpo = h('div.corpo-do-simulado');
  const rever = botao('Para rever', () => alternarRever(), { tipo: 'pequeno', tecla: 'R', 'aria-pressed': 'false', 'data-rever': '' });
  const limpar = botao('Limpar a marcação', () => escolher(null), { tipo: 'pequeno discreto' });
  const numeroPedido = h('input', { type: 'number', id: 'ir-para-simulado', min: 1, max: e.total, step: 1, inputmode: 'numeric' });
  const mapa = h('ol.mapa-do-simulado', { role: 'list' });
  const contasDoMapa = h('p.apoio', { 'data-contas-do-mapa': '' });
  const painelDoMapa = h('aside.folha.painel-do-mapa', { id: 'mapa-do-simulado', 'aria-labelledby': 'titulo-do-mapa' },
    h('div.linha.entre', h('h2', { id: 'titulo-do-mapa' }, 'Mapa'), botao('Fechar o mapa', () => fecharMapa(), { tipo: 'pequeno discreto fechar-mapa' })),
    h('ul.legenda-do-mapa', { 'aria-label': 'Legenda' },
      h('li', h('span.marca-do-mapa.em-branco', { 'aria-hidden': 'true' }), 'Em branco'),
      h('li', h('span.marca-do-mapa.marcada', { 'aria-hidden': 'true' }), 'Marcada'),
      h('li', h('span.marca-do-mapa.rever', { 'aria-hidden': 'true' }, '⚑'), 'Para rever')),
    mapa, contasDoMapa);
  const parado = h('section.folha.pilha.simulado-parado', { 'data-parado': '', hidden: true });
  const area = h('div.area-do-simulado',
    h('section.folha.pilha.questao-do-simulado', { 'aria-labelledby': 'posicao-do-simulado' },
      Object.assign(posicaoTexto, { id: 'posicao-do-simulado' }), corpo,
      h('div.linha.entre.navegacao-do-simulado',
        h('div.linha', botao('Anterior', () => ir(daqui() - 1), { tipo: 'pequeno', tecla: '←', 'aria-keyshortcuts': 'ArrowLeft', repete: true }),
          botao('Próxima', () => ir(daqui() + 1), { tipo: 'pequeno', tecla: '→', 'aria-keyshortcuts': 'ArrowRight', repete: true })),
        h('div.linha', rever, limpar),
        h('form.linha.ir-para', { onsubmit: (ev) => { ev.preventDefault(); const n = Number(numeroPedido.value); if (n >= 1 && n <= e.total) ir(n - 1); } },
          h('label', { for: 'ir-para-simulado' }, 'Ir para'), numeroPedido, h('button.botao.pequeno', { type: 'submit' }, 'Ir')))),
    painelDoMapa);

  trocar(raiz,
    h('div.cabeca.cabeca-do-simulado', h('div', h('h1', e.nome), h('p', { 'data-tentativa': '' }, `${e.numero}ª tentativa · ${questoes(e.total)} · ${duracao(e.tempo)}`))),
    h('div.barra-do-simulado.folha', { role: 'group', 'aria-label': 'Tempo e entrega' },
      h('div.tempo-do-simulado', rotuloDoRelogio, relogio, esconder),
      avisoDeTempo,
      h('div.linha', pausar, mapaBotao, entregar, abandonar)),
    parado, area,
    h('p.apoio.rodape-da-questao.so-larga', 'Teclas: ', h('kbd', '?'), ' mostra a lista. Entregar não tem tecla, para evitar acidente.'));

  // Tempo

  function restanteAgora() {
    return e.correndo ? Math.max(0, e.restante - (performance.now() - base) / 1000) : e.restante;
  }

  function desenharRelogio() {
    const r = restanteAgora();
    relogio.textContent = tempoEscondido ? 'escondido' : tempoEscrito(Math.ceil(r));
    relogio.classList.toggle('acabando', !tempoEscondido && r <= 60);
    esconder.textContent = tempoEscondido ? 'Mostrar o tempo' : 'Esconder o tempo';
    if (r <= 0 && e.correndo) sinal();
  }

  function alternarTempo() {
    tempoEscondido = !tempoEscondido;
    localStorage.setItem(CHAVE_DO_TEMPO, tempoEscondido ? '1' : '0');
    desenharRelogio();
  }

  let pedindoSinal = false;
  async function sinal() {
    if (pedindoSinal || saindo) return;
    pedindoSinal = true;
    try { aplicar(await api('POST', `/api/tentativas/${id}/sinal`, { posicao: pos }, { quieto: true })); } catch (erro) { if (!saindo) mostrarErro(erro); } finally { pedindoSinal = false; }
  }

  function aplicar(novo) {
    if (guardando) novo.mapa = e.mapa; // uma marca ainda está sendo gravada: o mapa daqui é o mais novo
    e = novo;
    base = performance.now();
    if (e.entregue) {
      saindo = true;
      location.hash = `#/simulados/resultado/${id}`;
      return;
    }
    for (const limite of e.avisos ?? []) {
      avisoDeTempo.textContent = limite >= 600 ? 'Faltam 10 minutos.' : 'Falta 1 minuto.';
      setTimeout(() => { if (avisoDeTempo.textContent) avisoDeTempo.textContent = ''; }, 20000);
    }
    desenharParado();
    desenharMapa();
    desenharRelogio();
  }

  function desenharParado() {
    const correndo = e.correndo;
    area.hidden = !correndo;
    parado.hidden = correndo;
    if (pausar) pausar.textContent = e.pausada ? 'Retomar' : 'Pausar';
    mapaBotao.disabled = !correndo;
    if (correndo) return;
    const titulo = e.pausada ? 'Simulado pausado' : 'Simulado interrompido';
    const texto = e.pausada
      ? 'O tempo parou e a questão fica escondida até você retomar.'
      : 'O simulado foi interrompido: o programa foi fechado ou você saiu desta tela. O tempo parou, e o resultado vai registrar a interrupção.';
    trocar(parado, h('h2', titulo), h('p', texto), h('p', `Restam ${tempoEscrito(e.restante)}.`),
      h('div.linha', botao('Retomar', () => retomar(), { tipo: 'principal' })));
  }

  async function retomar() {
    const r = await tentar(() => api('POST', `/api/tentativas/${id}/retomar`));
    if (!r) return;
    aplicar(r);
    await carregar();
    posicaoTexto.focus();
  }

  async function pausarOuRetomar() {
    if (e.pausada) return retomar();
    const r = await tentar(() => pedirEmOrdem(() => api('POST', `/api/tentativas/${id}/pausar`)));
    if (r) { aplicar(r); parado.querySelector('button')?.focus(); }
  }

  // Questão

  // A questão vem pela mesma fila das marcas: a marca recém-feita já está gravada quando ela volta.
  const pedirQuestao = (n) => pedirEmOrdem(() => api('GET', `/api/tentativas/${id}/questoes/${n}`));

  async function carregar() {
    q = await pedirQuestao(pos);
    desenharQuestao();
  }

  // `pos` e `q` mudam juntos, quando a questão nova chega: uma tecla apertada antes disso vale para a
  // questão que ainda está na tela. `alvo` deixa duas setas seguidas andarem duas questões.
  let alvo = null;
  let vezDeIr = 0;
  const daqui = () => alvo ?? pos;

  async function ir(nova, { foco = true } = {}) {
    if (nova < 0 || nova >= e.total || !e.correndo) return;
    const minha = ++vezDeIr;
    alvo = nova;
    let nova_q;
    try { nova_q = await pedirQuestao(nova); } catch (erro) { if (minha === vezDeIr) alvo = null; mostrarErro(erro); return; }
    if (minha !== vezDeIr) return;
    alvo = null;
    pos = nova;
    q = nova_q;
    desenharQuestao();
    desenharMapa();
    sinal();
    if (foco) posicaoTexto.focus();
  }

  function letras() {
    if (q.tipo === 'certo_errado') return [['C', [h('p', 'Certo')]], ['E', [h('p', 'Errado')]]];
    return preenchidas(q).map((alt, i) => [LETRAS[i], formatar(alt.texto, alt.imagens)]);
  }

  function desenharQuestao() {
    const daQui = e.mapa[pos];
    posicaoTexto.textContent = `Questão ${pos + 1} de ${e.total}${daQui.parte && daQui.parte !== 'Questões' ? ` · ${daQui.parte}` : ''}`;
    const riscos = riscadas.get(pos) ?? new Set();
    const escolhida = q.marca.alternativa;
    const nomeDoGrupo = `alternativa-simulado-${pos}`;
    const alternativas = h('fieldset.alternativas-resolver', { 'aria-label': 'Alternativas' },
      letras().map(([letra, conteudo]) => h('div.alternativa-resolver', { classe: riscos.has(letra) ? 'riscada' : '', 'data-letra': letra },
        h('label.escolha',
          h('input', { type: 'radio', name: nomeDoGrupo, value: letra, checked: escolhida === letra, onchange: () => escolher(letra) }),
          h('span.letra', { 'aria-hidden': 'true' }, letra),
          h('span.texto-da-alternativa', q.tipo !== 'certo_errado' && h('span.so-leitor', `Alternativa ${letra}: `), conteudo,
            riscos.has(letra) && h('span.so-leitor', ' (riscada)'))),
        botao(riscos.has(letra) ? 'Desriscar' : 'Riscar', () => riscar(letra), {
          tipo: 'discreto pequeno riscar', 'aria-pressed': String(riscos.has(letra)), 'aria-label': `Riscar a alternativa ${letra}`,
        }))));
    const texto = q.texto && (q.texto.conteudo || q.texto.imagens?.length)
      ? h('details.texto-associado', { 'data-texto-associado': '' }, h('summary', 'Texto associado', h('kbd', { 'aria-hidden': 'true' }, 'X')),
        h('div.leitura', formatar(q.texto.conteudo, q.texto.imagens)))
      : null;
    trocar(corpo, texto, h('div.leitura', formatar(q.enunciado, q.imagens)), alternativas,
      h('p.apoio.situacao-da-marca', { role: 'status', 'data-marca': '' },
        escolhida ? `Marcada: ${respostaPorExtenso(q.tipo, escolhida)}. Nada é corrigido até a entrega.` : 'Em branco.'));
    rever.setAttribute('aria-pressed', String(q.marca.rever));
    rever.classList.toggle('ligado', q.marca.rever);
    limpar.hidden = !escolhida;
    numeroPedido.value = pos + 1;
  }

  let guardando = 0;
  function guardar(caminho, corpoDoPedido) {
    guardando += 1;
    const naPosicao = pos;
    return pedirEmOrdem(() => api('PUT', `/api/tentativas/${id}/questoes/${naPosicao}/${caminho}`, corpoDoPedido, { quieto: true }))
      .catch((erro) => { mostrarErro(erro); })
      .finally(() => { guardando -= 1; if (!guardando) sinal(); });
  }

  function redesenharMantendoFoco(seletor) {
    const focado = document.activeElement && corpo.contains(document.activeElement);
    desenharQuestao();
    if (focado && seletor) corpo.querySelector(seletor)?.focus();
  }

  function escolher(letra) {
    if (!q) return;
    q.marca.alternativa = letra;
    if (letra) riscadas.get(pos)?.delete(letra);
    e.mapa[pos].marcada = Boolean(letra);
    guardar('marca', { alternativa: letra });
    redesenharMantendoFoco(letra ? `input[value="${letra}"]` : null);
    if (!letra) posicaoTexto.focus();
    desenharMapa();
  }

  function riscar(letra) {
    const riscos = riscadas.get(pos) ?? new Set();
    riscadas.set(pos, riscos);
    if (riscos.has(letra)) riscos.delete(letra);
    else {
      riscos.add(letra);
      if (q.marca.alternativa === letra) { escolher(null); }
    }
    redesenharMantendoFoco(`[data-letra="${letra}"] .riscar`);
  }

  /** Tecla da letra: marca; de novo, na marcada, risca; na riscada, volta a marcar (como no caderno). */
  function teclaDaLetra(letra) {
    if (!q || !e.correndo || !letras().some(([l]) => l === letra)) return;
    if (q.marca.alternativa === letra) riscar(letra);
    else escolher(letra);
  }

  function alternarRever() {
    if (!q || !e.correndo) return;
    q.marca.rever = !q.marca.rever;
    e.mapa[pos].rever = q.marca.rever;
    guardar('rever', { ligado: q.marca.rever });
    rever.setAttribute('aria-pressed', String(q.marca.rever));
    rever.classList.toggle('ligado', q.marca.rever);
    desenharMapa();
  }

  // Mapa

  function situacaoNoMapa(m) {
    return [m.marcada ? 'marcada' : 'em branco', m.rever && 'para rever', m.posicao === pos && 'atual'].filter(Boolean).join(', ');
  }

  function desenharMapa() {
    // O mapa é redesenhado a cada sinal: o foco do teclado, se estava num número, continua nele.
    const focado = mapa.contains(document.activeElement) ? document.activeElement.dataset.numero : null;
    trocar(mapa, e.mapa.map((m) => h('li', h('button', {
      type: 'button', classe: ['numero-do-mapa', m.marcada ? 'marcada' : 'em-branco', m.rever ? 'rever' : ''].join(' '),
      'aria-label': `Questão ${m.posicao + 1}: ${situacaoNoMapa(m)}`, 'aria-current': m.posicao === pos ? 'step' : null,
      'data-numero': m.posicao + 1, onclick: () => { ir(m.posicao); fecharMapa(); },
    }, String(m.posicao + 1), m.rever && h('span.bandeira', { 'aria-hidden': 'true' }, '⚑')))));
    const emBranco = e.mapa.filter((m) => !m.marcada).length;
    const paraRever = e.mapa.filter((m) => m.rever).length;
    contasDoMapa.textContent = `${contar(emBranco, 'em branco', 'em branco')} · ${numero(paraRever)} para rever`;
    if (focado) mapa.querySelector(`[data-numero="${focado}"]`)?.focus();
  }

  function abrirMapa() {
    painelDoMapa.classList.add('aberto');
    mapa.querySelector('[aria-current="step"]')?.focus();
  }

  function fecharMapa() { painelDoMapa.classList.remove('aberto'); }

  // Entrega e abandono

  async function confirmarEntrega() {
    await pedirEmOrdem(() => null);
    await sinal();
    if (saindo) return;
    const emBranco = e.mapa.filter((m) => !m.marcada).length;
    const paraRever = e.mapa.filter((m) => m.rever).length;
    const sim = await caixa({
      titulo: 'Entregar o simulado?',
      corpo: [h('p', { 'data-confirmacao': '' }, textoDaEntrega(emBranco, paraRever)),
        h('p', 'Depois da entrega, as respostas não mudam mais. As em branco não contam como erro nas estatísticas, só na nota do simulado.')],
      acoes: [{ texto: 'Voltar ao simulado', valor: null }, { texto: 'Entregar', tipo: 'principal', valor: true, enviar: true }],
    });
    if (!sim) return;
    const r = await tentar(() => pedirEmOrdem(() => api('POST', `/api/tentativas/${id}/entregar`)));
    if (!r) return;
    saindo = true;
    comemorar(r);
    atualizarContas();
    location.hash = `#/simulados/resultado/${id}`;
  }

  async function confirmarAbandono() {
    const sim = await confirmar('Abandonar o simulado?',
      ['Tudo o que foi marcado nesta tentativa será descartado.', 'Nenhuma resposta fica no histórico. Não dá para desfazer.'], 'Abandonar', { perigo: true });
    if (!sim) return;
    const r = await tentar(() => api('DELETE', `/api/tentativas/${id}`));
    if (!r) return;
    saindo = true;
    atualizarContas();
    location.hash = '#/simulados';
    avisar('Simulado abandonado. Nada ficou no histórico.');
  }

  // Teclas

  const naoEmCaixa = () => !document.querySelector('dialog[open]');
  usarAtalhos([
    { tecla: 'a', mostrar: 'A a F ou 1 a 6', nome: 'Marcar a alternativa; a mesma tecla de novo risca', acao: () => teclaDaLetra(q?.tipo === 'certo_errado' ? '' : 'A') },
    ...'bcdef'.split('').map((l) => ({ tecla: l, acao: () => teclaDaLetra(q?.tipo === 'certo_errado' ? (l === 'c' ? 'C' : l === 'e' ? 'E' : '') : l.toUpperCase()) })),
    ...'123456'.split('').map((n, i) => ({ tecla: n, acao: () => teclaDaLetra(q?.tipo === 'certo_errado' ? ['C', 'E'][i] ?? '' : LETRAS[i]) })),
    { tecla: 'arrowleft', nome: 'Questão anterior', mostrar: '←', acao: () => ir(daqui() - 1) },
    { tecla: 'arrowright', nome: 'Próxima questão', mostrar: '→', acao: () => ir(daqui() + 1) },
    { tecla: 'r', nome: 'Marcar ou desmarcar para rever', acao: alternarRever },
    { tecla: 'm', nome: 'Abrir o mapa e ir ao número da questão atual', acao: abrirMapa, quando: () => e.correndo },
    { tecla: 'x', nome: 'Abrir ou fechar o texto associado', acao: () => { const t = corpo.querySelector('[data-texto-associado]'); if (t) t.open = !t.open; } },
    { tecla: 'escape', acao: fecharMapa, quando: () => painelDoMapa.classList.contains('aberto') && naoEmCaixa() },
  ]);

  // Começo

  aplicar(e);
  if (e.correndo) await carregar();
  const relogioDaTela = setInterval(desenharRelogio, 250);
  const sinais = setInterval(() => { if (e.correndo) sinal(); }, SINAL);

  return {
    aoMostrar: () => (e.correndo ? posicaoTexto : parado.querySelector('button'))?.focus(),
    podeSair: async () => {
      if (saindo || !e.correndo) return true;
      const sim = await confirmar('Sair do simulado?',
        ['O tempo para agora e o simulado fica interrompido. Você pode retomar depois, em Simulados.', 'O resultado vai registrar a interrupção.'],
        'Sair do simulado');
      if (!sim) return false;
      saindo = true;
      await tentar(() => pedirEmOrdem(() => api('POST', `/api/tentativas/${id}/interromper`)));
      return true;
    },
    sair: () => { saindo = true; clearInterval(relogioDaTela); clearInterval(sinais); },
  };
}

/** O que a confirmação da entrega diz (critério 9). */
export function textoDaEntrega(emBranco, paraRever) {
  if (!emBranco && !paraRever) return 'Nenhuma questão em branco e nenhuma para rever.';
  if (!emBranco) return `Nenhuma questão em branco, mas ${paraRever === 1 ? 'fica 1' : `ficam ${numero(paraRever)}`} para rever.`;
  const brancas = contar(emBranco, 'questão em branco', 'questões em branco');
  return `${emBranco === 1 ? 'Fica' : 'Ficam'} ${brancas} e ${paraRever ? `${numero(paraRever)} para rever` : 'nenhuma para rever'}.`;
}

// Resultado

async function abrirResultado(raiz, id, endereco) {
  usarAtalhos([]);
  const r = await api('GET', `/api/tentativas/${id}/resultado`);
  endereco.titulo?.(`Resultado: ${r.nome}`);
  const SITUACAO = { certa: 'Certa', errada: 'Errada', branco: 'Em branco', anulada: 'Anulada', sem_gabarito: 'Sem gabarito' };
  const ICONE = { certa: '✓', errada: '✗', branco: '○', anulada: '—', sem_gabarito: '—' };
  const outras = r.tentativas.filter((t) => !t.esta);
  const variasPartes = r.partes.length > 1 || r.partes.some((p) => p.minimo !== null);

  const total = (rotulo, valor, apoio) => h('div', h('dt.apoio', rotulo), h('dd.numeros', { 'data-total': rotulo }, valor), apoio && h('p.apoio', apoio));
  const tabela = (classe, cabecalhos, linhas) => listaNoCelular(h(`table.tabela${classe}`,
    cabecalho(cabecalhos), h('tbody', linhas)));

  const refazer = botao('Refazer', () => comecar(r.simulado), { tipo: 'principal' });
  const criar = botao(`Criar caderno com as erradas (${numero(r.erradas)})`, () => criarCaderno(), { disabled: !r.erradas });

  async function criarCaderno() {
    const pasta = await campoDePasta();
    const nome = h('input', { type: 'text', maxlength: 120, value: `Erradas de ${r.nome}`.slice(0, 120), autocomplete: 'off' });
    const caderno = await caixa({
      titulo: 'Criar caderno com as erradas',
      corpo: [h('p', `${questoes(r.erradas)} ${r.erradas === 1 ? 'errada' : 'erradas'} deste simulado.`), campo('Nome do caderno', nome), pasta.campo],
      acoes: [{ texto: 'Cancelar', valor: null },
        { texto: 'Criar e abrir', tipo: 'principal', antes: async () => (await api('POST', `/api/tentativas/${id}/caderno`, { nome: nome.value, pasta: pasta.ler() })).caderno }],
    });
    if (caderno) location.hash = `#/caderno/${caderno}`;
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', `Resultado: ${r.nome}`),
      h('p', `${r.numero}ª tentativa · entregue ${dataHora(r.entregue_em)}`))),
    r.automatica && h('div.faixa.atencao', { 'data-automatica': '' },
      h('p', h('strong', 'O tempo acabou. '), 'O simulado foi entregue sozinho, com o que estava marcado.')),
    r.interrompida && h('div.faixa', { 'data-interrompida': '' },
      h('p', h('strong', 'Houve interrupção. '), 'O simulado ficou parado em algum momento (programa fechado ou saída da tela). O tempo não correu enquanto estava parado.')),
    r.nota_anterior !== null && h('div.faixa.atencao', { 'data-nota-anterior': '' },
      h('p', h('strong', 'O gabarito mudou depois da entrega. '), `A nota foi recalculada. Na entrega, era ${porcento(r.nota_anterior)}.`)),
    h('section.folha.pilha', { 'aria-labelledby': 'titulo-nota', 'data-resumo': '' },
      h('h2', { id: 'titulo-nota' }, 'Nota'),
      h('dl.totais.seis',
        total('Nota', porcento(r.nota), r.pontuacao === 'liquida' ? 'líquida' : null),
        total('Certas', numero(r.certas)), total('Erradas', numero(r.erradas)), total('Em branco', numero(r.em_branco)),
        total('Anuladas', numero(r.anuladas)), total('Tempo usado', tempoEscrito(r.tempo_usado), `de ${tempoEscrito(r.tempo)}`)),
      h('p.apoio', `${r.pontos.toLocaleString('pt-BR')} de ${r.possiveis.toLocaleString('pt-BR')} pontos. `,
        r.pontuacao === 'liquida' ? 'Cada errada tirou os pontos da questão. ' : '',
        r.anuladas ? (r.anuladas_pontuam ? 'As anuladas deram os pontos.' : 'As anuladas saíram da conta.') : ''),
      h('div.linha', refazer, criar, h('a.botao', { href: '#/simulados' }, 'Voltar aos simulados')),
      !r.erradas && h('p.apoio', 'Sem questão errada, não há caderno de erradas para criar.')),
    variasPartes && h('section.folha.pilha', { 'aria-labelledby': 'titulo-partes' },
      h('h2', { id: 'titulo-partes' }, 'Nota por parte'),
      tabela('.partes-do-resultado', ['Parte', 'Valor', 'Mínimo', 'Certas', 'Erradas', 'Em branco', 'Nota', 'Situação'], r.partes.map((p) => h('tr', { 'data-parte': p.nome, 'data-abaixo': p.abaixo ? '' : null },
        h('th', { scope: 'row' }, p.nome), h('td.numeros', p.valor.toLocaleString('pt-BR')), h('td.numeros', p.minimo === null ? 'nenhum' : porcento(p.minimo)),
        h('td.numeros', numero(p.certas)), h('td.numeros', numero(p.erradas)), h('td.numeros', numero(p.em_branco)),
        h('td.numeros', porcento(p.nota)),
        h('td', p.abaixo ? h('span.abaixo-do-minimo', h('span', { 'aria-hidden': 'true' }, '⚠ '), 'Abaixo do mínimo') : p.minimo === null ? '—' : 'Atingiu o mínimo'))))),
    h('section.folha.pilha', { 'aria-labelledby': 'titulo-materias' },
      h('h2', { id: 'titulo-materias' }, 'Desempenho por matéria'),
      tabela('', ['Matéria', 'Certas', 'Erradas', 'Em branco', 'Anuladas', 'Tempo'], r.materias.map((m) => h('tr',
        h('th', { scope: 'row' }, m.materia), h('td.numeros', numero(m.certas)), h('td.numeros', numero(m.erradas)),
        h('td.numeros', numero(m.em_branco)), h('td.numeros', numero(m.anuladas)), h('td.numeros', tempoEscrito(m.tempo)))))),
    h('section.folha.pilha', { 'aria-labelledby': 'titulo-questoes' },
      h('h2', { id: 'titulo-questoes' }, 'Questões'),
      h('p.apoio', 'Cada questão abre com todos os painéis: comentário, desempenho e anotações.'),
      tabela('.questoes-do-resultado', ['Nº', 'Matéria', 'Marcada', 'Correta', 'Situação', 'Tempo', ''], r.questoes.map((q) => h('tr', { 'data-situacao': q.situacao },
        h('th', { scope: 'row' }, String(q.posicao + 1)), h('td', q.materia),
        h('td', q.marcada ?? '—'), h('td', q.correta ?? '—'),
        h('td', h('span', { classe: `situacao-${q.situacao}` }, h('span', { 'aria-hidden': 'true' }, `${ICONE[q.situacao]} `), SITUACAO[q.situacao]), q.rever && h('span.apoio', ' · para rever')),
        h('td.numeros', tempoEscrito(q.tempo)),
        h('td', h('a', { href: `#/resolver/${q.codigo}`, 'aria-label': `Abrir a questão ${q.posicao + 1}` }, 'Abrir')))))),
    outras.length > 0 && h('section.folha.pilha', { 'aria-labelledby': 'titulo-tentativas', 'data-tentativas': '' },
      h('h2', { id: 'titulo-tentativas' }, 'Tentativas deste simulado'),
      tabela('', ['Tentativa', 'Entregue', 'Nota', 'Tempo usado', ''], r.tentativas.map((t) => h('tr', { 'data-esta': t.esta ? '' : null },
        h('th', { scope: 'row' }, `${t.numero}ª`, t.esta && h('span.apoio', ' (esta)')), h('td', dataHora(t.entregue_em)),
        h('td.numeros', porcento(t.nota)), h('td.numeros', tempoEscrito(t.tempo_usado)),
        h('td', t.esta ? (t.interrompida ? 'com interrupção' : '') : h('a', { href: `#/simulados/resultado/${t.tentativa}` }, 'Ver')))))));
  return null;
}
