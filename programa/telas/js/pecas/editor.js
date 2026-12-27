// Editor da questão. É o mesmo na conferência e na questão já gravada.

import { api, botao, campo, h, novoId, opcao, selecao, tentar, trocar } from '../base.js';
import { LETRAS, TIPOS } from './questao.js';

const IMAGENS = 'image/png,image/jpeg,image/gif,image/webp';

async function escolherImagem() {
  return new Promise((resolver) => {
    const entrada = h('input', { type: 'file', accept: IMAGENS, 'aria-label': 'Arquivo de imagem', classe: 'so-leitor' });
    entrada.addEventListener('change', () => { entrada.remove(); resolver(entrada.files[0] ?? null); });
    entrada.addEventListener('cancel', () => { entrada.remove(); resolver(null); });
    document.body.append(entrada);
    entrada.click();
  });
}

/**
 * Campo de texto com negrito, itálico, sublinhado e imagens.
 * `dono` é o objeto que guarda `[propriedade]` e `imagens`.
 */
export function campoDeTexto({ rotulo, dono, propriedade, linhas = 3, aoMudar, comMarca = true, mostrarRotulo = true, id = novoId('texto') }) {
  dono.imagens ??= [];
  const area = h('textarea', { id, rows: linhas, value: dono[propriedade] ?? '', spellcheck: 'true' });
  const lista = h('ul.imagens');
  const mudou = () => { dono[propriedade] = area.value; aoMudar(); };

  function envolver(marca) {
    const { selectionStart: de, selectionEnd: ate, value } = area;
    const dentro = value.slice(de, ate);
    area.setRangeText(`${marca}${dentro}${marca}`, de, ate, 'end');
    if (!dentro) area.setSelectionRange(de + marca.length, de + marca.length);
    area.focus();
    mudou();
  }

  async function inserir(arquivo) {
    if (!arquivo) { area.focus(); return; }
    const imagem = await tentar(() => api('POST', '/api/imagens', arquivo));
    if (imagem) colocar(imagem);
  }

  /** Põe uma imagem já guardada (do arquivo ou do recorte da página) onde está o cursor. */
  function colocar(imagem) {
    dono.imagens.push(imagem);
    if (comMarca) {
      const onde = area.selectionEnd;
      const antes = area.value.slice(0, onde);
      const marca = `${antes && !antes.endsWith('\n') ? '\n' : ''}[figura ${dono.imagens.length}]\n`;
      area.setRangeText(marca, onde, onde, 'end');
    }
    desenharImagens();
    mudou();
    lista.querySelector('li:last-child input')?.focus();
  }

  function tirar(i) {
    dono.imagens.splice(i, 1);
    // As figuras seguintes mudam de número.
    area.value = area.value.replace(/\n?\[figura (\d+)\]/gi, (marca, n) => {
      if (Number(n) === i + 1) return '';
      return Number(n) > i + 1 ? marca.replace(n, String(n - 1)) : marca;
    });
    desenharImagens();
    mudou();
    area.focus();
  }

  function desenharImagens() {
    trocar(lista, dono.imagens.map((imagem, i) => h('li',
      h('img', { src: `/arquivos/${imagem.arquivo}`, alt: '' }),
      campo(`Descrição da figura ${i + 1} (opcional)`, h('input', {
        type: 'text', value: imagem.descricao ?? '', oninput: (e) => { imagem.descricao = e.target.value; aoMudar(); },
      })),
      botao('Tirar', () => tirar(i), { tipo: 'pequeno discreto', 'aria-label': `Tirar a figura ${i + 1}` }))));
    lista.hidden = !dono.imagens.length;
  }

  area.addEventListener('input', mudou);
  area.addEventListener('keydown', (e) => {
    const marca = { b: '**', i: '*', u: '__' }[e.key.toLowerCase()];
    if (e.ctrlKey && !e.altKey && marca) { e.preventDefault(); envolver(marca); }
  });
  area.addEventListener('paste', (e) => {
    const arquivo = [...e.clipboardData.files].find((f) => f.type.startsWith('image/'));
    if (arquivo) { e.preventDefault(); inserir(arquivo); }
  });
  area.addEventListener('drop', (e) => {
    const arquivo = [...e.dataTransfer.files].find((f) => f.type.startsWith('image/'));
    if (arquivo) { e.preventDefault(); inserir(arquivo); }
  });
  desenharImagens();

  const ferramenta = (texto, nome, acao, atalho) => botao(texto, acao, { tipo: 'pequeno discreto', 'aria-label': `${nome} em ${rotulo}`, title: atalho ? `${nome} (${atalho})` : nome });
  return {
    area,
    colocar,
    caixa: h('div.campo', { 'data-campo': rotulo },
      h('div.linha.entre', h('label', { for: id, classe: mostrarRotulo ? 'rotulo' : 'so-leitor' }, rotulo),
        h('div.linha.ferramentas',
          ferramenta(h('strong', 'N'), 'Negrito', () => envolver('**'), 'Ctrl B'),
          ferramenta(h('em', 'I'), 'Itálico', () => envolver('*'), 'Ctrl I'),
          ferramenta(h('u', 'S'), 'Sublinhado', () => envolver('__'), 'Ctrl U'),
          ferramenta('Imagem', 'Inserir imagem', async () => inserir(await escolherImagem())))),
      area, lista),
  };
}

/**
 * - `q`: a questão, alterada no lugar.
 * - `texto`: { ver(), ligar(), tirar(), mudou(), intervalo() }, de quem cuida do texto associado.
 * - `comClassificacao`: mostra matéria e assunto (só no rascunho).
 */
export function editor({ q, comNumero = true, partes = [], materias = [], texto, comClassificacao = false, aoMudar, aoEscolherCampo }) {
  const caixa = h('div.pilha.editor');
  // Campos de texto com imagem, pelo rótulo: o recorte da página entra no último que teve o cursor.
  const campos = new Map();
  let escolhido = 'Enunciado';
  const registrar = (bloco, rotulo) => { campos.set(rotulo, bloco); return bloco; };
  caixa.addEventListener('focusin', (e) => {
    const rotulo = e.target.closest('[data-campo]')?.dataset.campo;
    if (rotulo && rotulo !== escolhido) { escolhido = rotulo; aoEscolherCampo?.(rotulo); }
  });
  let enunciado;
  const alternativas = h('div');
  const associado = h('section.pilha.junta', { 'aria-label': 'Texto associado' });

  function desenharAssociado() {
    const t = texto.ver();
    if (!t) {
      trocar(associado, h('div.linha', botao('Ligar um texto associado', () => texto.ligar(), { tipo: 'pequeno' }),
        h('span.apoio', 'Para um texto que vale para esta e outras questões.')));
      return;
    }
    const bloco = registrar(campoDeTexto({ rotulo: 'Texto associado', dono: t, propriedade: 'conteudo', linhas: 4, aoMudar: () => texto.mudou() }), 'Texto associado');
    trocar(associado, bloco.caixa, h('div.linha.entre', h('p.apoio', texto.intervalo()),
      h('div.linha', texto.mudarIntervalo && botao('Mudar o intervalo', () => texto.mudarIntervalo(), { tipo: 'pequeno' }),
        botao('Tirar desta questão', () => texto.tirar(), { tipo: 'pequeno' }))));
  }

  const escolha = (valor, rotulo) => {
    const marcado = (q.resposta ?? '') === valor;
    return h('input', {
      type: 'radio', name: nomeDaResposta, value: valor, checked: marcado, 'aria-label': rotulo,
      onchange: () => { q.resposta = valor || null; aoMudar(); },
    });
  };
  const nomeDaResposta = novoId('resposta');

  function desenharAlternativas() {
    if (q.tipo === 'discursiva') {
      trocar(alternativas, h('p.apoio', 'A discursiva não tem alternativas nem gabarito.'));
      return;
    }
    if (q.tipo === 'certo_errado') {
      trocar(alternativas, h('fieldset.pilha.junta', h('legend.rotulo', 'Resposta'), h('div.linha',
        h('label.opcao', escolha('C', 'Certo'), 'Certo'), h('label.opcao', escolha('E', 'Errado'), 'Errado'),
        h('label.opcao', escolha('', 'Sem gabarito'), 'Sem gabarito'))));
      return;
    }
    q.alternativas ??= [];
    while (q.alternativas.length < 2) q.alternativas.push({ texto: '', imagens: [] });
    trocar(alternativas, h('fieldset.pilha.junta', h('legend.rotulo', 'Alternativas'),
      h('p.apoio', 'Marque a bolha da resposta certa.'),
      q.alternativas.map((a, i) => {
        const bloco = registrar(campoDeTexto({ rotulo: `Alternativa ${LETRAS[i]}`, dono: a, propriedade: 'texto', linhas: 1, aoMudar, comMarca: false, mostrarRotulo: false }), `Alternativa ${LETRAS[i]}`);
        return h('div.alternativa', h('label.marca', escolha(LETRAS[i], `${LETRAS[i]} é a resposta certa`), h('span.letra', { 'aria-hidden': 'true' }, LETRAS[i])),
          bloco.caixa,
          botao('×', () => {
            q.alternativas.splice(i, 1);
            if (q.resposta === LETRAS[i]) q.resposta = null;
            else if (q.resposta && LETRAS.indexOf(q.resposta) > i) q.resposta = LETRAS[LETRAS.indexOf(q.resposta) - 1];
            desenharAlternativas();
            aoMudar();
            alternativas.querySelectorAll('textarea')[Math.min(i, q.alternativas.length - 1)]?.focus();
          }, { tipo: 'pequeno discreto', 'aria-label': `Apagar a alternativa ${LETRAS[i]}`, title: 'Apagar', disabled: q.alternativas.length <= 2 }));
      }),
      h('div.linha',
        q.alternativas.length < LETRAS.length && botao('Acrescentar alternativa', () => {
          q.alternativas.push({ texto: '', imagens: [] });
          desenharAlternativas();
          aoMudar();
          [...alternativas.querySelectorAll('textarea')].at(-1).focus();
        }, { tipo: 'pequeno' }),
        h('label.opcao', escolha('', 'Sem gabarito'), 'Sem gabarito'))));
  }

  const listaDePartes = novoId('partes');
  const listaDeMaterias = novoId('materias');
  const anulada = opcao('checkbox', 'Anulada', { checked: q.situacao === 'anulada', onchange: (e) => { q.situacao = e.target.checked ? 'anulada' : 'valida'; aoMudar(); } });
  const entradaDoNumero = h('input', { type: 'text', inputmode: 'numeric', value: q.numero ?? '', oninput: (e) => { q.numero = e.target.value; aoMudar(); } });

  function desenhar() {
    enunciado = registrar(campoDeTexto({ rotulo: 'Enunciado', dono: q, propriedade: 'enunciado', linhas: 5, aoMudar }), 'Enunciado');
    trocar(caixa,
      h('div.grade.dados-da-questao',
        comNumero && campo('Número', entradaDoNumero),
        comNumero && campo('Parte da prova', h('input', { type: 'text', value: q.parte ?? '', list: listaDePartes, oninput: (e) => { q.parte = e.target.value; aoMudar(); } })),
        campo('Tipo', selecao(Object.entries(TIPOS), q.tipo, (v) => {
          q.tipo = v;
          if (v !== 'multipla' || !LETRAS.includes(q.resposta ?? '-')) q.resposta = null;
          if (v === 'multipla' && !q.alternativas?.length) q.alternativas = Array.from({ length: 5 }, () => ({ texto: '', imagens: [] }));
          desenharAlternativas();
          aoMudar();
        })),
        h('div.campo', h('span.rotulo', 'Situação'), anulada)),
      associado, enunciado.caixa, alternativas,
      comClassificacao && h('div.grade',
        campo('Matéria (opcional)', h('input', { type: 'text', value: q.materia ?? '', list: listaDeMaterias, oninput: (e) => { q.materia = e.target.value; aoMudar(); } })),
        campo('Assunto (opcional)', h('input', { type: 'text', value: q.assunto ?? '', oninput: (e) => { q.assunto = e.target.value; aoMudar(); } }), { apoio: 'Para assunto dentro de assunto, separe com >.' })),
      h('datalist', { id: listaDePartes }, partes.map((p) => h('option', { value: p }))),
      h('datalist', { id: listaDeMaterias }, materias.map((m) => h('option', { value: m }))));
    desenharAssociado();
    desenharAlternativas();
  }
  desenhar();

  return {
    caixa,
    redesenharTexto: desenharAssociado,
    focar() { enunciado.area.focus({ preventScroll: false }); },
    /** Marca a resposta pelo teclado. Devolve se a letra vale para esta questão. */
    responder(letra) {
      const opcaoDaLetra = alternativas.querySelector(`input[type=radio][value="${letra}"]`);
      if (!opcaoDaLetra) return false;
      opcaoDaLetra.checked = true;
      q.resposta = letra;
      aoMudar();
      return true;
    },
    alternarAnulada() { anulada.querySelector('input').click(); },
    /** O campo que recebe o recorte: o último que teve o cursor, se ainda está na tela. */
    campoEscolhido() {
      const bloco = campos.get(escolhido);
      return bloco?.caixa.isConnected ? escolhido : 'Enunciado';
    },
    colocarImagem(imagem) {
      const nome = this.campoEscolhido();
      campos.get(nome).colocar(imagem);
      return nome;
    },
  };
}
