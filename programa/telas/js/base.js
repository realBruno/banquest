// Peças comuns a todas as telas.

// Montar elementos

export function h(modelo, atributos, ...filhos) {
  const [etiqueta, ...classes] = modelo.split('.');
  const elemento = document.createElement(etiqueta || 'div');
  if (classes.length) elemento.className = classes.join(' ');
  if (atributos instanceof Node || Array.isArray(atributos) || typeof atributos !== 'object' || atributos === null) {
    filhos.unshift(atributos);
    atributos = {};
  }
  for (const [nome, valor] of Object.entries(atributos)) {
    if (valor === undefined || valor === null || valor === false) continue;
    if (nome.startsWith('on')) elemento.addEventListener(nome.slice(2), valor);
    else if (nome === 'value' || nome === 'checked' || nome === 'disabled' || nome === 'selected') elemento[nome] = valor;
    else if (nome === 'classe') elemento.classList.add(...valor.split(' ').filter(Boolean));
    else elemento.setAttribute(nome, valor === true ? '' : valor);
  }
  anexar(elemento, filhos);
  return elemento;
}

export function anexar(elemento, filhos) {
  for (const filho of filhos.flat(Infinity)) {
    if (filho === undefined || filho === null || filho === false) continue;
    elemento.append(filho instanceof Node ? filho : document.createTextNode(String(filho)));
  }
  return elemento;
}

export function trocar(elemento, ...filhos) {
  elemento.replaceChildren();
  return anexar(elemento, filhos);
}

let contador = 0;
export const novoId = (inicio = 'c') => `${inicio}-${++contador}`;

/** Um clique por vez: enquanto a ação anterior não termina, outro clique não faz nada (não cria duas vezes). */
function umaPorVez(acao) {
  let ocupada = false;
  return async (evento) => {
    if (ocupada) return;
    ocupada = true;
    try { await acao(evento); } catch (erro) { mostrarErro(erro); } finally { ocupada = false; }
  };
}

/** `repete`: aceita cliques seguidos enquanto o primeiro ainda anda (as setas de navegação). */
export function botao(texto, acao, { tipo = '', tecla, atalho, repete = false, ...resto } = {}) {
  return h('button', { type: 'button', classe: `botao ${tipo}`, onclick: acao && !repete ? umaPorVez(acao) : acao, 'aria-keyshortcuts': atalho, ...resto },
    texto, tecla && h('kbd', { 'aria-hidden': 'true' }, tecla));
}

export function campo(rotulo, controle, { apoio, larga } = {}) {
  controle.id ||= novoId();
  const ajuda = apoio && h('p.apoio', { id: novoId() }, apoio);
  if (ajuda) controle.setAttribute('aria-describedby', ajuda.id);
  return h('div.campo', { classe: larga ? 'larga' : '' }, h('label', { for: controle.id }, rotulo), controle, ajuda);
}

export function opcao(tipo, rotulo, atributos = {}, apoio) {
  return h('label.opcao', h('input', { type: tipo, ...atributos }),
    h('span', rotulo, apoio && h('span.apoio', { classe: 'nivel' }, apoio)));
}

export function selecao(opcoes, valor, acao) {
  const lista = h('select', { onchange: () => acao?.(lista.value) },
    opcoes.map(([v, t]) => h('option', { value: v, selected: String(v) === String(valor) }, t)));
  return lista;
}

export function bolha(situacao) {
  const forma = { pronta: 'cheia', duvida: 'meia' }[situacao] ?? '';
  return h('span.bolha', { classe: forma, 'aria-hidden': 'true' });
}

// Textos e números

const milhar = new Intl.NumberFormat('pt-BR');
export const numero = (n) => milhar.format(n);
export const contar = (n, um, varios) => `${numero(n)} ${n === 1 ? um : varios}`;
export const questoes = (n) => contar(n, 'questão', 'questões');

export function normalizar(texto) {
  return texto.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ').trim();
}

export function dataHora(texto) {
  if (!texto) return '';
  const data = new Date(texto);
  const hora = data.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  const dia = new Date(data).setHours(0, 0, 0, 0);
  const diferenca = Math.round((new Date().setHours(0, 0, 0, 0) - dia) / 86400000);
  if (diferenca === 0) return `hoje, às ${hora}`;
  if (diferenca === 1) return `ontem, às ${hora}`;
  return `${data.toLocaleDateString('pt-BR')}, às ${hora}`;
}

export function tamanho(bytes) {
  if (bytes < 1024) return contar(bytes, 'byte', 'bytes');
  const unidades = ['KB', 'MB', 'GB'];
  let valor = bytes / 1024;
  let i = 0;
  while (valor >= 1024 && i < 2) { valor /= 1024; i += 1; }
  return `${valor.toLocaleString('pt-BR', { maximumFractionDigits: valor < 10 ? 1 : 0 })} ${unidades[i]}`;
}

// Texto com marcas simples. PROVISORIO: ver DUVIDAS #5.

const MARCAS = [
  [/\*\*(?=\S)(.+?)(?<=\S)\*\*/u, 'strong'],
  [/(?<!_)__(?=[^\s_])(.+?)(?<=[^\s_])__(?!_)/u, 'u'],
  [/(?<![\p{L}\p{N}_*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\p{L}\p{N}_*])/u, 'em'],
];

function trecho(texto) {
  let primeiro = null;
  for (const [expressao, etiqueta] of MARCAS) {
    const achado = expressao.exec(texto);
    if (achado && (!primeiro || achado.index < primeiro.achado.index)) primeiro = { achado, etiqueta };
  }
  if (!primeiro) return [texto];
  const { achado, etiqueta } = primeiro;
  return [
    texto.slice(0, achado.index),
    h(etiqueta, trecho(achado[1])),
    ...trecho(texto.slice(achado.index + achado[0].length)),
  ];
}

const figura = (imagem) => h('figure', h('img', {
  src: `/arquivos/${imagem.arquivo}`, alt: imagem.descricao || 'Imagem sem descrição', loading: 'lazy',
}));

/** Texto com marcas e imagens. `[figura 1]` põe a primeira imagem naquele ponto. */
export function formatar(texto, imagens = []) {
  const partes = [];
  const usadas = new Set();
  let lista = null;
  for (const linha of (texto || '').split('\n')) {
    const sozinha = /^\s*\[figura (\d+)\]\s*$/i.exec(linha);
    if (sozinha && imagens[sozinha[1] - 1]) {
      usadas.add(sozinha[1] - 1);
      partes.push(figura(imagens[sozinha[1] - 1]));
      lista = null;
    } else if (/^\s*[-•]\s+/.test(linha)) {
      if (!lista) partes.push(lista = h('ul'));
      lista.append(h('li', trecho(linha.replace(/^\s*[-•]\s+/, ''))));
    } else {
      lista = null;
      if (linha.trim()) partes.push(h('p', trecho(linha)));
    }
  }
  imagens.forEach((imagem, i) => { if (!usadas.has(i)) partes.push(figura(imagem)); });
  return partes;
}

// Falar com o programa

export class ErroDoPrograma extends Error {
  constructor(erro) {
    super(erro.houve);
    this.erro = erro;
  }
}

let pendentes = 0;
function esperar() {
  const aviso = document.getElementById('espera');
  let mostrou = false;
  // Passou de meio segundo, mostra que está em andamento.
  const relogio = setTimeout(() => { mostrou = true; pendentes += 1; aviso.hidden = false; }, 500);
  return () => {
    clearTimeout(relogio);
    if (mostrou) pendentes -= 1;
    if (!pendentes) aviso.hidden = true;
  };
}

/**
 * No celular, a tabela vira lista (regras-gerais.md, "Telas"): cada célula leva o nome da coluna, que
 * aparece antes do valor. Linhas acrescentadas depois (abrir um ramo, carregar mais) ganham o nome também.
 */
export function listaNoCelular(tabela) {
  tabela.classList.add('vira-lista');
  const nomear = () => {
    const nomes = [...tabela.querySelectorAll('thead th')].map((th) => th.textContent.trim());
    for (const linha of tabela.querySelectorAll('tbody tr, tfoot tr')) {
      [...linha.children].forEach((celula, i) => {
        if (celula.tagName === 'TD' && nomes[i] && !celula.dataset.rotulo) celula.dataset.rotulo = nomes[i];
      });
    }
  };
  nomear();
  new MutationObserver(nomear).observe(tabela, { childList: true, subtree: true });
  return tabela;
}

/** Aberto por um aparelho na rede de casa (o servidor marca a página). */
export const noCelular = () => document.documentElement.dataset.onde === 'rede';

/** `limite`: milissegundos sem resposta até desistir (a rede do celular pode cair sem avisar). */
export async function api(metodo, caminho, corpo, { quieto = false, limite = null } = {}) {
  const pronto = quieto ? () => {} : esperar();
  const opcoes = { method: metodo, headers: { 'X-Programa': '1' } };
  const parar = limite ? new AbortController() : null;
  const relogio = parar && setTimeout(() => parar.abort(), limite);
  if (parar) opcoes.signal = parar.signal;
  if (corpo instanceof Blob) {
    opcoes.body = corpo;
    opcoes.headers['X-Nome'] = encodeURIComponent(corpo.name || 'arquivo');
  } else if (corpo !== undefined) {
    opcoes.body = JSON.stringify(corpo);
    opcoes.headers['Content-Type'] = 'application/json';
    // Deixa o pedido terminar mesmo que a aba esteja fechando.
    opcoes.keepalive = opcoes.body.length < 20000;
  }
  try {
    let resposta;
    try {
      resposta = await fetch(caminho, opcoes);
    } catch {
      throw new ErroDoPrograma(noCelular() ? {
        houve: 'Sem conexão com o computador.',
        preservado: 'O que já estava gravado continua gravado.',
        fazer: 'Confira se este aparelho está na rede de casa e se o programa está aberto no computador. Depois, tente de novo.',
        codigo: 'sem_resposta',
      } : {
        houve: 'O programa não está respondendo. Ele pode ter sido encerrado.',
        preservado: 'O que já estava gravado continua gravado.',
        fazer: 'Abra o programa de novo pelo ícone e recarregue esta página.',
        codigo: 'sem_resposta',
      });
    }
    let dados;
    try {
      dados = await resposta.json();
    } catch {
      throw new ErroDoPrograma({ houve: 'A resposta do programa chegou incompleta.', preservado: 'O que já estava gravado continua gravado.', fazer: 'Tente de novo.', codigo: 'sem_resposta' });
    }
    if (resposta.status === 401 && dados.erro?.codigo === 'sem_acesso') {
      // O aparelho foi removido da lista no computador: volta para a página do pedido.
      window.location.replace('/');
    }
    if (!resposta.ok) throw new ErroDoPrograma(dados.erro);
    return dados;
  } finally {
    clearTimeout(relogio);
    pronto();
  }
}

/** Acompanha um trabalho demorado até o fim. Devolve null se ele foi cancelado. */
export async function acompanhar(id, aoAndar) {
  for (;;) {
    const tarefa = await api('GET', `/api/tarefas/${id}`, undefined, { quieto: true });
    aoAndar?.(tarefa);
    if (tarefa.situacao === 'pronta') return tarefa.resultado;
    if (tarefa.situacao === 'cancelada') return null;
    if (tarefa.situacao === 'falhou') throw new ErroDoPrograma(tarefa.erro);
    await new Promise((r) => setTimeout(r, 250));
  }
}

/** Andamento na tela, anunciado pelo leitor de tela. */
export function andamento(rotulo) {
  const barra = h('progress', { max: 1, value: 0, 'aria-label': rotulo });
  const texto = h('p.apoio', { role: 'status' }, rotulo);
  const caixa = h('div.pilha.junta', barra, texto);
  return {
    caixa,
    atualizar(tarefa) {
      barra.value = tarefa.parte;
      if (texto.textContent !== tarefa.mensagem) texto.textContent = tarefa.mensagem;
    },
  };
}

// Avisos curtos e caixas

export function avisar(texto, { acao, rotulo, tempo, unico, daTela } = {}) {
  const lugar = document.getElementById('avisos');
  // `unico`: o aviso novo toma o lugar do anterior do mesmo assunto.
  // `daTela`: a ação só vale nesta tela, e o aviso some quando o usuário sai dela.
  if (unico) lugar.querySelector(`[data-unico="${unico}"]`)?.remove();
  while (lugar.children.length >= 3) lugar.firstChild.remove();
  const aviso = h('div.aviso', { 'data-unico': unico, 'data-da-tela': daTela ? '' : undefined }, h('span', texto),
    acao && h('button', { type: 'button', onclick: () => { aviso.remove(); tentar(async () => acao()); } }, rotulo),
    h('button', { type: 'button', 'aria-label': 'Fechar aviso', onclick: () => aviso.remove() }, 'Fechar'));
  lugar.append(aviso);
  setTimeout(() => aviso.remove(), tempo ?? (acao ? 12000 : 6000));
}

/**
 * Caixa por cima da tela. Esc fecha e o foco volta para onde estava.
 * `cheia`: no celular, ocupa a tela toda.
 * `acoes`: lista de { texto, tipo, valor, antes }. `antes` pode impedir o fechamento devolvendo false.
 */
export function caixa({ titulo, corpo, acoes, largo = false, cheia = false, aoAbrir }) {
  return new Promise((resolver) => {
    const anterior = document.activeElement;
    const id = novoId('titulo');
    let resultado = null;
    let ocupada = false; // a ação da caixa está andando: Enter ou clique de novo não a repete
    const encerrar = () => {
      if (!janela.isConnected) return;
      janela.remove();
      if (anterior?.isConnected) anterior.focus();
      resolver(resultado);
    };
    const fechar = (valor) => { resultado = valor; janela.close(); encerrar(); };
    const janela = h('dialog', { classe: `${largo ? 'largo' : ''} ${cheia ? 'cheia' : ''}`, 'aria-labelledby': id },
      h('form.caixa', { method: 'dialog', onsubmit: (e) => e.preventDefault() },
        h('header', h('h2', { id }, titulo)),
        h('div.corpo', typeof corpo === 'function' ? corpo(fechar) : corpo),
        h('footer', acoes.map((a) => h('button', {
          type: a.tipo?.includes('principal') || a.enviar ? 'submit' : 'button',
          classe: `botao ${a.tipo ?? ''}`,
          disabled: a.disabled,
          'data-acao': a.valor ?? '',
          onclick: async () => {
            if (a.antes) {
              if (ocupada) return;
              ocupada = true;
              try {
                const permitido = await a.antes();
                if (permitido === false) return;
                fechar(permitido === undefined || permitido === true ? a.valor ?? true : permitido);
              } catch (erro) { mostrarErro(erro); } finally { ocupada = false; }
              return;
            }
            fechar(a.valor ?? null);
          },
        }, a.texto)))));
    janela.addEventListener('close', encerrar); // Esc
    document.body.append(janela);
    janela.showModal();
    aoAbrir?.(janela, fechar);
  });
}

export function mostrarErro(erro) {
  if (!(erro instanceof ErroDoPrograma)) console.error(erro);
  const e = erro.erro ?? {
    houve: 'A tela encontrou um erro inesperado.',
    preservado: 'O que já estava gravado continua gravado.',
    fazer: 'Abra a página de novo.',
  };
  if (document.querySelector('dialog[data-erro][open]')) return undefined;
  const aberta = caixa({
    titulo: 'Não deu certo',
    corpo: [h('p', e.houve), e.preservado && h('p', e.preservado), e.fazer && h('p', h('strong', 'O que fazer: '), e.fazer)],
    acoes: [{ texto: 'Entendi', tipo: 'principal', valor: 'ok' }],
  });
  document.querySelector('dialog:last-of-type').dataset.erro = '1';
  return aberta;
}

/** Roda a ação e mostra o erro, se houver. Devolve undefined em caso de erro. */
export async function tentar(acao) {
  try {
    return await acao();
  } catch (erro) {
    mostrarErro(erro);
    return undefined;
  }
}

export const confirmar = (titulo, corpo, texto, { perigo } = {}) => caixa({
  titulo,
  corpo: [corpo].flat().map((p) => (p instanceof Node ? p : h('p', p))),
  acoes: [{ texto: 'Cancelar', valor: null }, { texto, tipo: perigo ? 'perigo' : 'principal', valor: true, enviar: true }],
});

/** Confirmação digitada, para o que não tem volta. Devolve a palavra digitada ou null. */
export function confirmarDigitando({ titulo, corpo, palavra, texto }) {
  const entrada = h('input', { type: 'text', autocomplete: 'off', spellcheck: 'false' });
  return caixa({
    titulo,
    corpo: [corpo, campo(`Para confirmar, digite ${palavra}`, entrada)],
    acoes: [
      { texto: 'Cancelar', valor: null },
      {
        texto,
        tipo: 'perigo',
        enviar: true,
        antes: () => {
          if (entrada.value.trim().toUpperCase() === palavra) return entrada.value;
          entrada.setAttribute('aria-invalid', 'true');
          entrada.focus();
          return false;
        },
      },
    ],
    aoAbrir: () => entrada.focus(),
  });
}

// Teclado

let atalhos = [];
const emTexto = (alvo) => alvo instanceof HTMLElement
  && (alvo.isContentEditable || alvo.matches('textarea, select, input:not([type=checkbox], [type=radio], [type=button], [type=file])'));

/** Atalhos da tela aberta. Os de letra não funcionam com um campo de texto em foco. */
export function usarAtalhos(lista) {
  atalhos = lista;
}
export const atalhosDaTela = () => atalhos;

document.addEventListener('keydown', (evento) => {
  // O preenchimento automático do navegador manda "keydown" sem tecla.
  if (evento.defaultPrevented || !evento.key || evento.metaKey || document.querySelector('dialog[open]')) return;
  for (const a of atalhos) {
    const [tecla, ...modos] = a.tecla.toLowerCase().split('+').reverse();
    if (evento.key.toLowerCase() !== tecla) continue;
    if (evento.ctrlKey !== modos.includes('ctrl') || evento.altKey !== modos.includes('alt')) continue;
    if (evento.shiftKey && !modos.includes('shift') && tecla.length > 1) continue;
    if (!modos.length && emTexto(evento.target)) continue;
    if (a.quando && !a.quando(evento)) continue;
    evento.preventDefault();
    // Segurar a tecla não repete o comando (escolher e riscar sem parar); só as setas continuam andando.
    if (!evento.repeat || tecla.startsWith('arrow')) a.acao(evento);
    return;
  }
});

/** Faz os pedidos um de cada vez, na ordem, para uma resposta antiga não cobrir a nova. */
export function emOrdem() {
  let ultimo = Promise.resolve();
  return (acao) => {
    const resultado = ultimo.then(acao);
    ultimo = resultado.catch(() => {});
    return resultado;
  };
}

// Gravar sozinho, pouco depois de parar de digitar

export function gravarSozinho(gravar, espera = 500) {
  let relogio = null;
  let andando = Promise.resolve();
  let pendente = false;
  const rodar = () => {
    clearTimeout(relogio);
    relogio = null;
    if (!pendente) return andando;
    pendente = false;
    andando = andando.then(gravar).catch((erro) => { pendente = true; mostrarErro(erro); });
    return andando;
  };
  return {
    marcar() { pendente = true; clearTimeout(relogio); relogio = setTimeout(rodar, espera); },
    agora: rodar,
    get pendente() { return pendente; },
  };
}
