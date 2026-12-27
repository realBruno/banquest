// A questão para resolver: no caderno, com placar e navegação, ou sozinha, fora de cadernos (D40).

import {
  api, avisar, botao, caixa, campo, confirmar, contar, dataHora, emOrdem, ErroDoPrograma, formatar, h, mostrarErro, noCelular, numero, tentar, trocar,
} from '../base.js';
import { descartarGuardada, guardadaEm, guardar, novaChave } from '../fila.js';
import { icone } from '../icones.js';
import { comemorar } from './comemoracao.js';
import { campoDeCaderno } from './destino.js';
import { agir } from './espacada.js';
import { LETRAS, preenchidas, respostaPorExtenso } from './questao.js';

// Posições do item compacto que o caderno manda.
const Q = 0; const E = 1; const M = 2; const F = 3; const A = 4; const T = 5; const TIPO = 6;
const INCENTIVOS = ['Muito bem! Você acertou.', 'Isso mesmo! Você acertou.', 'Certo! Você acertou.', 'Acertou! Continue assim.'];
const PAINEIS = {
  comentario: { nome: 'Comentário', tecla: 'S', titulo: 'Comentário da solução' },
  teoria: { nome: 'Nota do assunto', tecla: 'T', titulo: 'Nota do assunto' },
  favorita: { nome: 'Favorita', tecla: 'W', titulo: 'Favorita' },
  anotacao: { nome: 'Anotação', tecla: 'O', titulo: 'Anotação' },
  desempenho: { nome: 'Desempenho', tecla: 'H', titulo: 'Seu desempenho nesta questão' },
  informacoes: { nome: 'Informações', tecla: 'I', titulo: 'Informações da questão' },
};

const porcento = (valor) => (valor === null || valor === undefined ? '—' : `${valor.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}%`);
export const tempoEscrito = (segundos) => {
  const s = Math.max(0, Math.floor(segundos));
  const horas = Math.floor(s / 3600);
  const resto = `${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  return horas ? `${horas}:${resto}` : resto;
};

/**
 * Monta a resolução em `raiz`.
 * No caderno: `caderno` (o que /api/cadernos/{id} devolve), `relogio` (tempo por questão e pausa),
 * `aoPlacar(placar)` e `aoRecarregar()`. Sozinha: `codigo`.
 * Devolve { atalhos, sair, atual }.
 */
// `responderEm`: para onde vai a resposta fora de cadernos (a sessão de revisão usa o próprio endereço).
export function montarResolucao({ raiz, caderno = null, codigo = null, inicio = 0, relogio, ocultar, aoPlacar, aoRecarregar, responderEm = null, aoResponder = null }) {
  const itens = caderno?.itens ?? [];
  const topicos = caderno?.topicos ?? [];
  const base = caderno ? `/api/cadernos/${caderno.id}/questoes` : '/api/resolver';
  const enderecoDaResposta = (cod) => (caderno ? `${base}/${cod}/responder` : (responderEm ? responderEm(cod) : `${base}/${cod}`));
  const marcarEmOrdem = emOrdem();
  let pos = Math.min(Math.max(inicio, 0), Math.max(itens.length - 1, 0));
  let q = null; // a questão aberta
  let escolhida = null;
  let riscadas = new Set(); // PROVISORIO: ver DUVIDAS #25 (riscar vale enquanto a questão está aberta)
  let resposta = null; // a resposta deste caderno (ou a dada agora, sozinha)
  let revelada = false;
  let carregando = false;
  const enviando = new Set(); // códigos com a resposta a caminho
  let painel = null;
  let vezDoPainel = 0;
  let falhou = false; // a primeira questão não abriu
  let vistaDesde = Date.now();
  const historico = [];
  const placar = caderno ? { ...caderno.placar } : null;

  // Cabeçalho: onde se está, placar com a barra de andamento, assunto e origem.
  const posicao = h('h2.posicao');
  const lugarDoPlacar = h('div.lugar-do-placar');
  const andamento = h('div.andamento-do-caderno', { 'aria-hidden': 'true', hidden: true });
  const assuntoDaQuestao = h('p.assunto');
  const origem = h('p.origem-da-questao');
  const numeroPedido = h('input', { type: 'number', id: 'ir-para', min: 1, step: 1, inputmode: 'numeric', placeholder: 'nº', 'aria-label': 'Número da questão' });
  const seta = (nome, desenho, acao, tecla, atalho) => botao(icone(desenho), acao, {
    tipo: 'discreto pequeno so-icone passo-da-questao', atalho, 'aria-label': nome, title: `${nome} (tecla ${tecla})`,
  });
  const identificacao = h('header.identificacao', { hidden: true },
    h('div.linha.entre',
      h('div.linha.junta', caderno && seta('Anterior', 'anterior', () => anterior(), '←', 'ArrowLeft'), posicao, caderno && seta('Próxima', 'proxima', () => proxima(), '→', 'ArrowRight'),
        caderno && h('form.linha.ir-para', { onsubmit: (e) => { e.preventDefault(); irPara(numeroPedido.value); } },
          h('label', { for: 'ir-para' }, 'Ir para'), numeroPedido, h('button.botao.pequeno.discreto', { type: 'submit' }, 'Ir'))),
      placar && lugarDoPlacar),
    andamento, assuntoDaQuestao, origem);
  const botoesDePaineis = h('div.linha.paineis', { role: 'toolbar', 'aria-label': 'Painéis de apoio' });
  const areaDoPainel = h('section.painel', { hidden: true, id: 'painel-da-questao', 'aria-live': 'polite' });
  const corpo = h('div.corpo-da-questao');
  const pendentes = h('div.pendentes', { hidden: true });
  const guardada = h('div.faixa.atencao.resposta-guardada', { hidden: true, role: 'status', 'data-guardada': '' });
  const navegacao = caderno ? h('nav.navegacao-da-questao', { 'aria-label': 'Navegar no caderno' }) : null;
  // Os painéis abrem abaixo da questão (regras-gerais.md, "Telas"); ao abrir, o foco vai para dentro deles.
  trocar(raiz, h('article.folha.resolucao', { 'aria-label': 'Questão' }, identificacao, corpo, guardada, pendentes, botoesDePaineis, areaDoPainel, navegacao,
    h('p.apoio.rodape-da-questao.so-larga', 'Teclas: ', h('kbd', '?'), ' mostra a lista de atalhos.')));

  // Tempo de cada questão: soma as vezes em que ela ficou aberta, sem as pausas (DUVIDAS #26)

  const porQuestao = relogio?.porQuestao ?? new Map(); // PROVISORIO: ver DUVIDAS #26 (soma as vezes em que ficou aberta)
  function guardarTempoVisto() {
    if (!q) return;
    const agora = Date.now();
    if (!relogio?.pausado) porQuestao.set(q.codigo, (porQuestao.get(q.codigo) ?? 0) + (agora - vistaDesde));
    vistaDesde = agora;
  }
  const tempoDaQuestao = () => { guardarTempoVisto(); return Math.round((porQuestao.get(q.codigo) ?? 0) / 1000); };

  // Abrir uma questão

  async function abrirQuestao(novaPos, { guardar = true } = {}) {
    if (carregando) return; // toques rápidos enquanto carrega são ignorados
    if (!await podeTrocar() || carregando) return;
    carregando = true;
    try {
      const cod = caderno ? itens[novaPos][Q] : codigo;
      const nova = await api('GET', `${base}/${cod}`, undefined, { quieto: true });
      guardarTempoVisto();
      if (caderno && guardar && novaPos !== pos) historico.push(pos);
      pos = novaPos;
      q = nova;
      escolhida = q.item?.marcada ?? null;
      resposta = q.item?.resposta ?? null;
      riscadas = new Set();
      revelada = Boolean(resposta);
      vistaDesde = Date.now();
      desenhar();
      if (painel) abrirPainel(painel, { manter: true });
    } catch (erro) {
      mostrarErro(erro);
      if (!q) { falhou = true; naoAbriu(); }
    } finally { carregando = false; }
  }

  // A primeira questão não veio (apagada de vez, sem conexão): a tela diz e oferece tentar de novo.
  function naoAbriu() {
    trocar(corpo, h('div.vazio', { 'data-nao-abriu': '' }, h('h2', 'A questão não abriu'),
      h('p', 'Ela pode ter sido apagada, ou o programa não respondeu.'),
      botao('Tentar de novo', () => abrirQuestao(pos, { guardar: false }), { tipo: 'principal' })));
  }

  // Trocar de questão com texto escrito e não salvo no painel (anotação ou comentário) perderia o texto.
  const naoSalvo = () => [...areaDoPainel.querySelectorAll('textarea')].some((t) => t.value !== t.defaultValue && t.value.trim());
  let perguntando = false;
  async function podeTrocar() {
    if (!naoSalvo()) return true;
    if (perguntando) return false;
    perguntando = true;
    try {
      return Boolean(await confirmar('Sair sem salvar o texto?', `O texto que você escreveu em “${PAINEIS[painel]?.titulo ?? 'Painel'}” ainda não foi salvo.`, 'Sair sem salvar', { perigo: true }));
    } finally { perguntando = false; }
  }

  function desenhar() {
    desenharIdentificacao();
    desenharBotoes();
    desenharOrigem();
    desenharCorpo();
    desenharPendentes();
    desenharGuardada();
    desenharNavegacao();
  }

  // Sem conexão (celular na rede de casa): a resposta fica guardada no aparelho e vai quando a rede voltar.

  function desenharGuardada() {
    const g = q && !resposta ? guardadaEm(enderecoDaResposta(q.codigo)) : null;
    guardada.hidden = !g;
    if (!g) { guardada.replaceChildren(); return; }
    trocar(guardada, h('p', h('strong', 'Sem conexão com o computador. '),
      g.corpo.alternativa ? `Sua resposta (${g.corpo.alternativa}) ficou guardada neste aparelho` : 'Sua resposta ficou guardada neste aparelho',
      ' e será enviada quando a conexão voltar. O resultado aparece em seguida.'));
  }

  function respostaChegou(e) {
    if (!raiz.isConnected) { window.removeEventListener('resposta-enviada', respostaChegou); return; }
    const { caminho, codigo: cod, r } = e.detail;
    if (caminho !== enderecoDaResposta(cod)) return;
    if (q && q.codigo === cod && resposta) return;
    receber(r, cod);
  }
  window.addEventListener('resposta-enviada', respostaChegou);

  function ocultavel(nome, rotulo, conteudo) {
    const oculto = ocultar[nome];
    return h('span.ocultavel', { 'data-ocultavel': nome },
      oculto ? h('span.apoio', `${rotulo} oculto`) : conteudo,
      botao(icone(oculto ? 'olho-fechado' : 'olho'), () => trocarOculto(nome), {
        tipo: 'discreto pequeno so-icone', 'aria-pressed': String(oculto),
        'aria-label': `${oculto ? 'Mostrar' : 'Ocultar'} ${rotulo.toLowerCase()}`, title: `${oculto ? 'Mostrar' : 'Ocultar'} ${rotulo.toLowerCase()}`,
      }));
  }
  async function trocarOculto(nome) {
    ocultar[nome] = !ocultar[nome];
    desenharIdentificacao();
    desenharOrigem();
    raiz.querySelector(`[data-ocultavel="${nome}"] button`)?.focus();
    await tentar(() => api('PUT', '/api/preferencias', { [`ocultar.${nome}`]: ocultar[nome] }, { quieto: true }));
  }

  function textoDoPlacar(p) {
    const pct = p.resolvidas ? Math.round((10000 * p.certas) / p.resolvidas) / 100 : null;
    return `${contar(p.resolvidas, 'resolvida', 'resolvidas')} · ${contar(p.certas, 'acerto', 'acertos')} · ${contar(p.erradas, 'erro', 'erros')}${pct === null ? '' : ` · ${porcento(pct)} de acerto`}`;
  }

  function desenharIdentificacao() {
    identificacao.hidden = false;
    posicao.textContent = caderno ? `Questão ${numero(pos + 1)} de ${numero(itens.length)}` : `Questão de código ${q.codigo}`;
    if (placar) {
      trocar(lugarDoPlacar, ocultavel('placar', 'Placar', h('span.placar', { 'data-placar': '', role: 'status' }, textoDoPlacar(placar))));
      andamento.hidden = Boolean(ocultar.placar);
      const partes = [['certas', placar.certas], ['erradas', placar.erradas], ['outras', placar.resolvidas - placar.certas - placar.erradas]];
      trocar(andamento, partes.filter(([, n]) => n > 0).map(([nome, n]) => {
        const parte = h('span', { classe: nome });
        parte.style.width = `${(100 * n) / itens.length}%`;
        return parte;
      }));
    }
    trocar(assuntoDaQuestao, ocultavel('assunto', 'Assunto', q.caminho.length
      ? h('a', { href: `#/arvore/${q.no}` }, q.caminho.join(' › '))
      : h('span.apoio', 'Sem matéria')));
  }

  function desenharBotoes() {
    const marcas = {
      comentario: !q.tem_comentario,
      teoria: !q.tem_teoria,
      favorita: Boolean(q.favorita),
      anotacao: Boolean(q.anotacao),
    };
    const botoes = Object.entries(PAINEIS).map(([nome, p]) => {
      const sem = (nome === 'comentario' && marcas.comentario) || (nome === 'teoria' && marcas.teoria);
      const cheio = (nome === 'favorita' && marcas.favorita) || (nome === 'anotacao' && marcas.anotacao);
      const explicacao = nome === 'teoria' && marcas.teoria
        ? (q.no ? 'O assunto desta questão ainda não tem nota. Escreva na página do assunto.' : 'A questão está sem matéria.')
        : nome === 'comentario' && marcas.comentario ? 'Ainda sem comentário. Você pode escrever um.' : undefined;
      return botao([icone(nome, { cheio: cheio && nome === 'favorita' }), p.nome], () => abrirPainel(nome), {
        tipo: `discreto pequeno ${cheio ? 'cheio' : ''} ${sem ? 'sem-conteudo' : ''}`, tecla: p.tecla, atalho: p.tecla,
        'aria-expanded': String(painel === nome), 'aria-controls': 'painel-da-questao', 'data-painel': nome,
        disabled: nome === 'teoria' && marcas.teoria, title: explicacao ? `${explicacao} (tecla ${p.tecla})` : `${p.nome} (tecla ${p.tecla})`,
        'aria-describedby': undefined,
        'aria-label': `${p.nome}${cheio ? (nome === 'favorita' ? ', guardada' : ', preenchida') : ''}${explicacao ? `. ${explicacao}` : ''}`,
      });
    });
    const mais = h('details.mais-acoes', h('summary.botao.discreto.pequeno', icone('mais'), 'Mais'),
      h('ul.menu-suspenso',
        h('li', botao('Adicionar a um caderno', () => { mais.open = false; adicionarACaderno(); }, { tipo: 'discreto', tecla: 'M' })),
        caderno && h('li', botao('Remover deste caderno', () => { mais.open = false; removerDoCaderno(); }, { tipo: 'discreto', tecla: 'Shift M' })),
        q.tipo !== 'discursiva' && h('li', botao(q.espacada ? 'Tirar da revisão espaçada' : 'Pôr na revisão espaçada', async () => {
          mais.open = false;
          const cod = q.codigo;
          if (!await agir(q.espacada ? 'tirar' : 'por', [cod])) return;
          const nova = await api('GET', `/api/resolver/${cod}`, undefined, { quieto: true });
          if (q?.codigo === cod) { q.espacada = nova.espacada; desenharBotoes(); }
        }, { tipo: 'discreto', 'data-por-na-espacada': '' })),
        h('li', h('a.botao.discreto', { href: `#/questao/${q.codigo}?voltar=${encodeURIComponent(caderno ? `caderno/${caderno.id}` : `resolver/${q.codigo}`)}` }, 'Editar a questão'))));
    const antes = botoesDePaineis.querySelector('details.mais-acoes');
    mais.dataset.questao = q.codigo;
    mais.open = Boolean(antes?.open) && antes.dataset.questao === String(q.codigo); // redesenhar não fecha o menu que a pessoa acabou de abrir
    trocar(botoesDePaineis, botoes, mais);
  }

  function desenharOrigem() {
    const p = q.provas[0];
    const dados = p ? [p.banca, p.ano, p.cargo, p.orgao].filter(Boolean).join(' · ') : 'Questão própria';
    trocar(origem, ocultavel('origem', 'Origem', h('span', h('a', { href: `#/resolver/${q.codigo}` }, `Código ${q.codigo}`), ` · ${dados}`)));
  }

  // Corpo: texto associado, enunciado, alternativas e resposta

  function letras() {
    if (q.tipo === 'certo_errado') return [['C', [h('p', 'Certo')]], ['E', [h('p', 'Errado')]]];
    if (q.tipo === 'multipla') return preenchidas(q).map((alt, i) => [LETRAS[i], formatar(alt.texto, alt.imagens)]);
    return [];
  }

  function desenharCorpo() {
    const lista = letras();
    const respondida = Boolean(resposta);
    const certa = respondida ? q.resposta : null;
    const nomeDoGrupo = `alternativa-${q.codigo}`;
    const alternativas = lista.length > 0 && h('fieldset.alternativas-resolver', { 'aria-label': 'Alternativas' },
      lista.map(([letra, conteudo]) => {
        const marcada = respondida && resposta.alternativa === letra;
        const classe = [marcada ? `marcada ${resposta.resultado}` : '', certa === letra ? 'correta' : '', riscadas.has(letra) && !respondida ? 'riscada' : '']
          .filter(Boolean).join(' ');
        const extra = [marcada ? 'sua resposta' : '', certa === letra ? 'resposta certa' : '', riscadas.has(letra) && !respondida ? 'riscada' : ''].filter(Boolean).join(', ');
        return h('div.alternativa-resolver', { classe, 'data-letra': letra },
          h('label.escolha',
            h('input', {
              type: 'radio', name: nomeDoGrupo, value: letra, checked: respondida ? marcada : escolhida === letra,
              disabled: respondida || q.situacao === 'anulada' || q.sem_gabarito,
              onchange: () => escolher(letra),
            }),
            h('span.letra', { 'aria-hidden': 'true' }, letra),
            h('span.texto-da-alternativa', q.tipo !== 'certo_errado' && h('span.so-leitor', `Alternativa ${letra}: `), conteudo,
              extra && h('span.so-leitor', ` (${extra})`)),
            // À vista: qual foi a certa e qual foi a marcada, em texto (a cor não é o único sinal).
            respondida && (marcada || certa === letra) && h('span.marca-da-alternativa', { 'aria-hidden': 'true' },
              icone(certa === letra ? 'certo' : 'fechar'), certa === letra ? (marcada ? 'Sua resposta' : 'Resposta certa') : 'Sua resposta')),
          !respondida && q.situacao !== 'anulada' && botao(riscadas.has(letra) ? 'Desriscar' : 'Riscar', () => riscar(letra), {
            tipo: 'discreto pequeno riscar', 'aria-pressed': String(riscadas.has(letra)), 'aria-label': `Riscar a alternativa ${letra}`,
          }));
      }));
    const texto = q.texto && (q.texto.conteudo || q.texto.imagens?.length)
      ? h('details.texto-associado', { 'data-texto-associado': '' }, h('summary', 'Texto associado', h('kbd', { 'aria-hidden': 'true' }, 'X')),
        h('div.leitura', formatar(q.texto.conteudo, q.texto.imagens)))
      : null;
    trocar(corpo,
      q.situacao === 'anulada' && h('p.faixa.atencao', { 'data-anulada': '' }, h('span', h('strong', 'Questão anulada. '), 'Ela não aceita resposta e fica fora das contas.')),
      q.sem_gabarito && h('p.faixa.atencao', h('span', h('strong', 'Sem gabarito. '), 'Esta questão ainda não aceita resposta. Corrija o gabarito para resolvê-la.')),
      texto,
      h('div.leitura', formatar(q.enunciado, q.imagens)),
      alternativas,
      h('div.resposta-da-questao', parteDaResposta()));
  }

  function parteDaResposta() {
    if (q.tipo === 'discursiva') {
      if (resposta) {
        return h('div.resultado-da-resposta.feita', { role: 'status', tabindex: -1, 'data-resultado': 'feita' },
          h('p', icone('certo'), 'Você marcou esta questão como feita', resposta.nota !== null && resposta.nota !== undefined ? `, com nota ${resposta.nota}` : '', '.'),
          caderno && botao('Desmarcar', desmarcarFeita, { tipo: 'pequeno' }));
      }
      return h('div.linha', botao('Marcar como feita', marcarFeita, { tipo: 'principal', 'data-responder': '' }),
        h('p.apoio', 'A discursiva não tem gabarito objetivo: não conta como acerto nem entra no percentual.'));
    }
    if (q.situacao === 'anulada' || q.sem_gabarito) return null;
    if (resposta) {
      const acertou = resposta.resultado === 'certa';
      return h('div.resultado-da-resposta', { classe: acertou ? 'certa' : 'errada', role: 'status', tabindex: -1, 'data-resultado': resposta.resultado },
        h('p', icone(acertou ? 'certo' : 'fechar'),
          acertou ? INCENTIVOS[q.codigo % INCENTIVOS.length] : `Você errou. A resposta certa é ${respostaPorExtenso(q.tipo, q.resposta, q.situacao)}.`),
        resposta.data && h('p.apoio', `Respondida ${dataHora(resposta.data)}${resposta.tempo ? `, em ${tempoEscrito(resposta.tempo)}` : ''}.`));
    }
    return h('div.linha',
      botao('Responder', () => responder(), { tipo: 'principal', disabled: !escolhida, tecla: 'Enter', 'data-responder': '' }),
      !escolhida && h('p.apoio', 'Escolha uma alternativa.'));
  }

  function atualizarBotaoResponder() {
    const lugar = corpo.querySelector('.resposta-da-questao');
    if (lugar && !resposta) trocar(lugar, parteDaResposta());
  }

  function escolher(letra) {
    if (resposta || q.situacao === 'anulada' || q.sem_gabarito) return;
    escolhida = letra;
    riscadas.delete(letra);
    corpo.querySelector(`[data-letra="${letra}"]`)?.classList.remove('riscada');
    const entrada = corpo.querySelector(`input[value="${letra}"]`);
    if (entrada) entrada.checked = true;
    guardarMarca(letra);
    desenharCorpoMantendoFoco(letra);
  }

  function riscar(letra) {
    if (resposta) return;
    if (riscadas.has(letra)) riscadas.delete(letra);
    else {
      riscadas.add(letra);
      if (escolhida === letra) { escolhida = null; guardarMarca(null); }
    }
    desenharCorpoMantendoFoco(letra, true);
  }

  function desenharCorpoMantendoFoco(letra, noRisco = false) {
    const focado = document.activeElement && corpo.contains(document.activeElement);
    desenharCorpo();
    if (focado) corpo.querySelector(noRisco ? `[data-letra="${letra}"] .riscar` : `input[value="${letra}"]`)?.focus();
  }

  /** Tecla da letra: escolhe; de novo, na escolhida, risca; na riscada, volta a escolher. */
  function teclaDaLetra(letra) {
    if (!q || resposta) return;
    if (!letras().some(([l]) => l === letra)) return;
    if (escolhida === letra) riscar(letra);
    else escolher(letra);
  }

  function guardarMarca(letra) {
    if (!caderno) return;
    itens[pos][M] = letra;
    desenharPendentes();
    const cod = q.codigo;
    marcarEmOrdem(() => api('PUT', `${base}/${cod}/marca`, { alternativa: letra }, { quieto: true })).catch(mostrarErro);
  }

  async function responder() {
    if (!q || resposta || enviando.has(q.codigo) || !escolhida) return; // Enter sem escolha não registra nada
    const cod = q.codigo;
    enviando.add(cod);
    const caminho = enderecoDaResposta(q.codigo);
    // A mesma questão guardada sem conexão mantém a chave: reenviar nunca grava duas vezes.
    const chave = guardadaEm(caminho)?.corpo.chave ?? novaChave();
    const corpoDaResposta = { alternativa: escolhida, tempo: tempoDaQuestao(), chave };
    try {
      await marcarEmOrdem(() => Promise.resolve());
      const r = await api('POST', caminho, corpoDaResposta, { limite: 10000 });
      descartarGuardada(caminho);
      receber(r, cod);
    } catch (erro) {
      if (noCelular() && erro instanceof ErroDoPrograma && erro.erro.codigo === 'sem_resposta') {
        guardar({ caminho, corpo: corpoDaResposta, codigo: cod });
        if (q?.codigo === cod) desenharGuardada();
        avisar('Sem conexão com o computador. A resposta ficou guardada neste aparelho e será enviada quando a conexão voltar.', { unico: 'fila', tempo: 10000 });
      } else mostrarErro(erro);
    } finally { enviando.delete(cod); }
  }

  /** O resultado de `cod` chegou. Se outra questão já está na tela, só a lista e o placar mudam. */
  function receber(r, cod) {
    const item = itens.find((i) => i[Q] === cod);
    if (item) { item[E] = r.resultado; item[M] = null; }
    if (caderno && r.placar) { Object.assign(placar, r.placar); aoPlacar?.(r.placar); }
    aoResponder?.(r, cod);
    comemorar(r);
    if (q?.codigo !== cod) {
      if (!q) return;
      desenharIdentificacao();
      desenharPendentes();
      desenharNavegacao();
      return;
    }
    resposta = { alternativa: r.alternativa, resultado: r.resultado, data: r.data, tempo: r.tempo, nota: r.nota };
    q.resposta = r.correta;
    revelada = true;
    escolhida = null;
    desenhar();
    corpo.querySelector('[data-resultado]')?.focus?.();
    if (painel) abrirPainel(painel, { manter: true });
  }

  async function marcarFeita() {
    const cod = q.codigo;
    const entrada = h('input', { type: 'number', min: 0, max: 10, step: 1, inputmode: 'numeric', placeholder: 'Sem nota' });
    const nota = await caixa({
      titulo: 'Marcar como feita',
      // PROVISORIO: ver DUVIDAS #21 (nota opcional, pedida ao marcar como feita)
      corpo: [h('p', 'Se quiser, dê uma nota de 0 a 10 para a sua resposta.'), campo('Nota (opcional)', entrada)],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Marcar como feita', tipo: 'principal',
        antes: () => {
          if (entrada.value === '') return 'sem';
          const n = Number(entrada.value);
          if (Number.isInteger(n) && n >= 0 && n <= 10) return String(n);
          entrada.setAttribute('aria-invalid', 'true');
          entrada.focus();
          return false;
        },
      }],
      aoAbrir: () => entrada.focus(),
    });
    if (!nota) return;
    const r = await tentar(() => api('POST', enderecoDaResposta(cod),
      { alternativa: null, tempo: tempoDaQuestao(), nota: nota === 'sem' ? null : Number(nota) }));
    if (r) receber(r, cod);
  }

  async function desmarcarFeita() {
    const cod = q.codigo;
    const item = itens[pos];
    const r = await tentar(() => api('POST', `${base}/${cod}/desfazer-feita`, {}));
    if (!r) return;
    item[E] = 'nao';
    if (q.codigo === cod) resposta = null;
    Object.assign(placar, r.placar);
    aoPlacar?.(r.placar);
    desenhar();
    avisar('A questão não está mais marcada como feita. O registro continua no histórico.');
  }

  // Pendentes: marcadas e não enviadas

  function desenharPendentes() {
    if (!caderno) return;
    const quantas = itens.filter((i) => i[M] && i[E] === 'nao').length;
    pendentes.hidden = !quantas;
    if (!quantas) { pendentes.replaceChildren(); return; }
    trocar(pendentes, h('div.faixa.atencao', { 'data-pendentes': quantas },
      h('p', { role: 'status' }, quantas === 1 ? '1 questão marcada e não enviada.' : `${numero(quantas)} questões marcadas e não enviadas.`),
      h('div.linha', botao('Ir à próxima pendente', proximaPendente, { tipo: 'pequeno' }),
        botao('Enviar todas', enviarTodas, { tipo: 'pequeno principal' }))));
  }

  function proximaPendente() {
    const alvo = procurar((i) => i[M] && i[E] === 'nao', true);
    if (alvo === null) return;
    abrirQuestao(alvo);
  }

  async function enviarTodas() {
    await marcarEmOrdem(() => Promise.resolve());
    const r = await tentar(() => api('POST', `/api/cadernos/${caderno.id}/enviar`, {}));
    if (!r) return;
    for (const i of itens) {
      const feita = r.respostas[i[Q]];
      if (feita) { i[E] = feita.resultado; i[M] = null; } else if (i[E] === 'nao') i[M] = null;
    }
    Object.assign(placar, r.placar);
    aoPlacar?.(r.placar);
    comemorar(r);
    avisar(`${contar(Object.keys(r.respostas).length, 'resposta enviada', 'respostas enviadas')}.`);
    await abrirQuestao(pos, { guardar: false });
  }

  // Navegação

  function procurar(teste, incluirAtual = false) {
    const n = itens.length;
    for (let passo = 1; passo <= n; passo += 1) {
      const i = (pos + passo) % n;
      if (i === pos && !incluirAtual) break;
      if (teste(itens[i])) return i;
    }
    return null;
  }
  const ha = (teste) => itens.some((i, n) => n !== pos && teste(i));

  const anterior = () => abrirQuestao((pos - 1 + itens.length) % itens.length);
  const proxima = () => abrirQuestao((pos + 1) % itens.length);
  function proximaNaoResolvida() {
    const alvo = procurar((i) => i[E] === 'nao');
    if (alvo === null) avisar('Não há outra questão sem resolver neste caderno.', { unico: 'navegar' });
    else abrirQuestao(alvo);
  }
  function aleatoria() {
    const faltam = itens.map((i, n) => (i[E] === 'nao' && n !== pos ? n : -1)).filter((n) => n >= 0);
    if (!faltam.length) { avisar('Não há outra questão sem resolver neste caderno.', { unico: 'navegar' }); return; }
    abrirQuestao(faltam[Math.floor(Math.random() * faltam.length)]);
  }
  function topico(direcao) {
    if (topicos.length < 2) { avisar('Este caderno tem um tópico só.', { unico: 'navegar' }); return; }
    const atualT = itens[pos][T];
    const alvo = (atualT + direcao + topicos.length) % topicos.length;
    abrirQuestao(topicos[alvo].primeira - 1);
  }
  function desfazer() {
    if (!historico.length) { avisar('Não há para onde voltar.', { unico: 'navegar' }); return; }
    const volta = historico.pop();
    abrirQuestao(volta, { guardar: false });
  }
  function proximaCom(posicao, nome) {
    const alvo = procurar((i) => i[posicao]);
    if (alvo === null) avisar(`Não há outra questão ${nome} neste caderno.`, { unico: 'navegar' });
    else abrirQuestao(alvo);
  }
  function irPara(valor) {
    const n = Number(valor);
    if (!Number.isInteger(n) || n < 1 || n > itens.length) {
      avisar(`Digite um número de 1 a ${numero(itens.length)}.`, { unico: 'navegar' });
      numeroPedido.setAttribute('aria-invalid', 'true');
      numeroPedido.focus();
      return;
    }
    numeroPedido.removeAttribute('aria-invalid');
    numeroPedido.value = '';
    abrirQuestao(n - 1);
  }

  function desenharNavegacao() {
    if (!caderno) return;
    const acoes = [
      ['Anterior', anterior, '←', true],
      ['Próxima', proxima, '→', true],
      ['Próxima não resolvida', proximaNaoResolvida, 'N', ha((i) => i[E] === 'nao')],
      ['Aleatória não resolvida', aleatoria, 'R', ha((i) => i[E] === 'nao')],
      ['Tópico anterior', () => topico(-1), '[', topicos.length > 1],
      ['Tópico seguinte', () => topico(1), ']', topicos.length > 1],
      ['Desfazer', desfazer, 'Z', historico.length > 0],
      ['Próxima favorita', () => proximaCom(F, 'favorita'), 'J', ha((i) => i[F])],
      ['Próxima anotada', () => proximaCom(A, 'anotada'), 'K', ha((i) => i[A])],
    ];
    // No celular, a navegação fica presa embaixo, ao alcance do polegar: Anterior e Próxima à vista, e o
    // resto em "Mais" (regras-gerais.md, "Telas").
    const mais = navegacao.classList.contains('com-mais');
    // Depois de responder, seguir adiante é o próximo passo: Próxima vira o botão principal.
    const tipo = (i) => (i > 1 ? 'discreto pequeno' : i === 1 && resposta ? 'principal' : '');
    const conteudo = (texto, i) => (i === 0 ? [icone('anterior'), texto] : i === 1 ? [texto, icone('proxima')] : texto);
    trocar(navegacao, h('ul.comandos-da-navegacao', { id: 'comandos-da-navegacao' }, acoes.map(([texto, acao, tecla, pode], i) => h('li', { classe: i > 1 ? 'extra' : '' },
      botao(conteudo(texto, i), acao, { tipo: tipo(i), tecla, disabled: !pode, title: `${texto} (tecla ${tecla})` })))),
    botao(mais ? 'Menos' : 'Mais', () => {
      navegacao.classList.toggle('com-mais');
      desenharNavegacao();
      navegacao.querySelector('.mais-da-navegacao')?.focus();
    }, { tipo: 'pequeno so-estreita mais-da-navegacao', 'aria-expanded': String(mais), 'aria-controls': 'comandos-da-navegacao', 'aria-label': mais ? 'Menos comandos' : 'Mais comandos' }));
  }

  // Painéis: um aberto por vez; o mesmo botão ou tecla abre e fecha

  async function abrirPainel(nome, { manter = false } = {}) {
    if (!q) return;
    if (!manter && naoSalvo() && !await podeTrocar()) return;
    if (painel === nome && !manter) { fecharPainel(); return; }
    if (nome === 'teoria' && !q.tem_teoria) {
      if (manter) { fecharPainel(); return; }
      avisar(q.no ? 'O assunto desta questão ainda não tem nota.' : 'A questão está sem matéria.', { unico: 'painel' });
      return;
    }
    painel = nome;
    const minha = ++vezDoPainel;
    areaDoPainel.hidden = false;
    for (const b of botoesDePaineis.querySelectorAll('[data-painel]')) b.setAttribute('aria-expanded', String(b.dataset.painel === nome));
    const cabeca = h('div.linha.entre', h('h3', PAINEIS[nome].titulo), botao('Fechar', fecharSePuder, { tipo: 'discreto pequeno', 'aria-label': `Fechar ${PAINEIS[nome].titulo.toLowerCase()}` }));
    trocar(areaDoPainel, cabeca, h('p.apoio', 'Carregando…'));
    const montar = { comentario: painelComentario, teoria: painelTeoria, favorita: painelFavorita, anotacao: painelAnotacao, desempenho: painelDesempenho, informacoes: painelInformacoes }[nome];
    try {
      const conteudo = await montar();
      if (minha !== vezDoPainel) return; // outra questão ou outro painel abriu enquanto este carregava
      trocar(areaDoPainel, cabeca, conteudo);
      if (!manter) (areaDoPainel.querySelector('textarea, select, [data-foco]') ?? cabeca.querySelector('h3'))?.focus?.();
    } catch (erro) { if (minha === vezDoPainel) mostrarErro(erro); }
  }
  const fecharSePuder = async () => { if (await podeTrocar()) fecharPainel(); };
  function fecharPainel() {
    painel = null;
    vezDoPainel += 1;
    areaDoPainel.hidden = true;
    areaDoPainel.replaceChildren();
    for (const b of botoesDePaineis.querySelectorAll('[data-painel]')) b.setAttribute('aria-expanded', 'false');
  }

  async function painelComentario() {
    const minha = q;
    if (!revelada) {
      return h('div.pilha.junta', h('p', 'O comentário mostra a resposta certa. Abra só se quiser ver antes de responder.'),
        h('div', botao('Mostrar a resposta e o comentário', () => { revelada = true; abrirPainel('comentario', { manter: true }); }, { 'data-foco': '' })));
    }
    const s = await api('GET', `/api/resolver/${q.codigo}/solucao`, undefined, { quieto: true });
    const mostrar = h('div.pilha.junta');
    const escrever = () => {
      const texto = h('textarea.leitura', { rows: 8, value: s.comentario?.texto ?? '', 'aria-label': 'Comentário da solução' });
      texto.defaultValue = texto.value; // o que já está salvo, para saber se mudou
      trocar(mostrar, texto, h('p.apoio', 'Use **negrito** e *itálico*. Deixe em branco para apagar.'),
        h('div.linha', botao('Salvar', async () => {
          const r = await tentar(() => api('PUT', `/api/resolver/${minha.codigo}/comentario`, { texto: texto.value }));
          if (r === undefined) return;
          s.comentario = r.comentario;
          minha.tem_comentario = Boolean(r.comentario);
          desenharBotoes();
          ver();
        }, { tipo: 'principal pequeno' }), botao('Cancelar', ver, { tipo: 'pequeno' })));
      texto.focus();
    };
    const ver = () => trocar(mostrar,
      s.comentario ? [h('div.leitura', formatar(s.comentario.texto)), h('p.apoio', `Escrito por você, ${dataHora(s.comentario.alterada_em)}.`)]
        : h('p.apoio', 'Esta questão ainda não tem comentário. O comentário é seu: escreva a explicação da resposta.'),
      h('div', botao(s.comentario ? 'Editar o comentário' : 'Escrever um comentário', escrever, { tipo: 'pequeno' })));
    ver();
    return h('div.pilha.junta',
      h('p', h('strong', 'Resposta certa: '), q.situacao === 'anulada' ? 'questão anulada' : respostaPorExtenso(q.tipo, s.resposta, q.situacao)),
      mostrar);
  }

  async function painelTeoria() {
    const { teoria } = await api('GET', `/api/resolver/${q.codigo}/teoria`, undefined, { quieto: true });
    return h('div.pilha.junta',
      h('p.apoio', teoria.caminho.join(' › ')),
      h('div.leitura', formatar(teoria.nota)),
      h('p', h('a', { href: `#/arvore/${teoria.id}` }, 'Editar a nota na página do assunto')));
  }

  async function painelFavorita() {
    const minha = q;
    const item = itens[pos];
    const g = await api('GET', '/api/favoritas', undefined, { quieto: true });
    const atual = minha.favorita;
    const sugerido = atual ? atual.grupo : g.ultimo;
    const lista = h('select', { id: 'grupo-da-favorita' },
      h('option', { value: '', selected: sugerido === null }, `Sem grupo (${numero(g.sem_grupo)})`),
      g.grupos.map((x) => h('option', { value: x.id, selected: x.id === sugerido }, `${x.nome} (${numero(x.questoes)})`)));
    const novo = h('input', { type: 'text', maxlength: 120, placeholder: 'Nome do grupo novo' });
    const mudou = (fav, texto) => {
      minha.favorita = fav;
      if (item) item[F] = fav ? 1 : 0;
      desenharBotoes();
      desenharNavegacao();
      avisar(texto, { unico: 'favorita' });
      abrirPainel('favorita', { manter: true });
    };
    return h('div.pilha',
      atual ? h('p', { 'data-foco': '', tabindex: -1 }, 'Guardada em ', h('strong', atual.nome), '.') : h('p', 'Escolha o grupo onde guardar esta questão.'),
      h('div.linha.alinha-embaixo', campo('Grupo', lista),
        botao(atual ? 'Trocar de grupo' : 'Guardar', async () => {
          const grupo = lista.value ? Number(lista.value) : null;
          const r = await tentar(() => api('PUT', `/api/favoritas/${minha.codigo}`, { grupo }));
          if (r) mudou(r.favorita, `Guardada em “${r.favorita.nome}”.`);
        }, { tipo: 'principal' })),
      h('form.linha.alinha-embaixo', {
        onsubmit: async (e) => {
          e.preventDefault();
          const r = await tentar(() => api('POST', '/api/favoritas/grupos', { nome: novo.value, guardar: minha.codigo }));
          if (r) mudou({ grupo: r.id, nome: novo.value.trim() }, `Grupo “${novo.value.trim()}” criado, com esta questão.`);
        },
      }, campo('Ou crie um grupo', novo), h('button.botao', { type: 'submit' }, 'Criar e guardar')),
      atual && h('div', botao('Tirar das favoritas', async () => {
        if (!await confirmar('Tirar das favoritas?', 'A questão sai do grupo e deixa de ser favorita.', 'Tirar', { perigo: true })) return;
        if (await tentar(() => api('DELETE', `/api/favoritas/${minha.codigo}`))) mudou(null, 'A questão não é mais favorita.');
      }, { tipo: 'perigo pequeno' })));
  }

  async function favoritarDireto() {
    if (!q) return;
    const cod = q.codigo;
    const item = itens[pos];
    const r = await tentar(() => api('POST', `/api/favoritas/${cod}/direto`, {}));
    if (!r) return;
    const aplicar = (fav) => {
      if (item) item[F] = fav ? 1 : 0;
      if (q?.codigo === cod) { q.favorita = fav; desenharBotoes(); desenharNavegacao(); if (painel === 'favorita') abrirPainel('favorita', { manter: true }); }
    };
    aplicar(r.depois);
    avisar(`Guardada em “${r.depois.nome}”.`, {
      unico: 'favorita', rotulo: 'Desfazer',
      acao: async () => {
        const volta = r.antes
          ? await tentar(() => api('PUT', `/api/favoritas/${cod}`, { grupo: r.antes.grupo }))
          : await tentar(() => api('DELETE', `/api/favoritas/${cod}`));
        if (volta) { aplicar(r.antes); avisar(r.antes ? `Voltou para “${r.antes.nome}”.` : 'A questão não é mais favorita.', { unico: 'favorita' }); }
      },
    });
  }

  async function painelAnotacao() {
    const minha = q;
    const item = itens[pos];
    const atual = minha.anotacao;
    const texto = h('textarea.leitura', { rows: 7, value: atual?.texto ?? '', 'aria-label': 'Texto da anotação' });
    texto.defaultValue = texto.value; // o que já está salvo, para saber se mudou
    const contagem = h('p.apoio', { 'aria-live': 'polite' });
    const salvar = botao('Salvar', async () => {
      const r = await tentar(() => api('PUT', `/api/resolver/${minha.codigo}/anotacao`, { texto: texto.value }));
      if (!r) return;
      minha.anotacao = r;
      if (item) item[A] = 1;
      desenharBotoes();
      desenharNavegacao();
      avisar('Anotação salva.', { unico: 'anotacao' });
      fecharPainel();
    }, { tipo: 'principal pequeno' });
    const contar_ = () => {
      const palavras = texto.value.trim() ? texto.value.trim().split(/\s+/).length : 0;
      contagem.textContent = contar(palavras, 'palavra', 'palavras');
      salvar.disabled = !texto.value.trim(); // só com algum texto
    };
    texto.addEventListener('input', contar_);
    contar_();
    return h('div.pilha.junta',
      h('p.apoio', 'A anotação é da questão: aparece em qualquer caderno. Use **negrito**, *itálico* e - para listas.'),
      texto, contagem,
      h('div.linha', salvar, botao('Cancelar', fecharPainel, { tipo: 'pequeno' }),
        atual && botao('Apagar a anotação', async () => {
          if (!await confirmar('Apagar a anotação?', 'Ela some desta questão em todos os cadernos.', 'Apagar', { perigo: true })) return;
          if (await tentar(() => api('DELETE', `/api/resolver/${minha.codigo}/anotacao`)) === undefined) return;
          minha.anotacao = null;
          if (item) item[A] = 0;
          desenharBotoes();
          desenharNavegacao();
          fecharPainel();
        }, { tipo: 'perigo pequeno' })),
      atual && h('p.apoio', `Salva ${dataHora(atual.alterada_em)}.`));
  }

  async function painelDesempenho() {
    const d = await api('GET', `/api/resolver/${q.codigo}/desempenho`, undefined, { quieto: true });
    if (!d.respostas.length) return h('p', 'Você ainda não respondeu esta questão em lugar nenhum.');
    const esconder = h('input', { type: 'checkbox' });
    const tabela = h('table.vira-lista',
      h('thead', h('tr', ['Data', 'Onde', 'Resposta', 'Resultado', 'Tempo'].map((t) => h('th', { scope: 'col' }, t)))),
      h('tbody', d.respostas.map((r) => h('tr',
        h('td', { 'data-rotulo': 'Data' }, dataHora(r.data)),
        h('td', { 'data-rotulo': 'Onde' }, r.de_onde),
        h('td.alternativa-dada', { 'data-rotulo': 'Resposta' }, r.alternativa ? respostaPorExtenso(q.tipo, r.alternativa, 'valida') : (r.resultado === 'feita' ? `Feita${r.nota !== null ? `, nota ${r.nota}` : ''}` : '—')),
        h('td', { 'data-rotulo': 'Resultado' }, { certa: '✓ Certa', errada: '✗ Errada', anulada: 'Anulada', feita: 'Feita', sem_gabarito: 'Sem gabarito' }[r.resultado] ?? r.resultado),
        h('td.numeros', { 'data-rotulo': 'Tempo' }, r.tempo ? tempoEscrito(r.tempo) : '—')))));
    esconder.addEventListener('change', () => tabela.classList.toggle('sem-alternativas', esconder.checked));
    const distribuicao = Object.entries(d.por_alternativa).sort();
    return h('div.pilha.junta',
      h('p', h('strong', `${contar(d.certas, 'acerto', 'acertos')} e ${contar(d.erradas, 'erro', 'erros')}`), ` em ${contar(d.respostas.length, 'resposta', 'respostas')}, de qualquer caderno e de fora deles.`),
      distribuicao.length > 0 && h('p.apoio.alternativa-dada', 'Suas escolhas: ', distribuicao.map(([l, n]) => `${respostaPorExtenso(q.tipo, l, 'valida')}: ${contar(n, 'vez', 'vezes')}`).join(' · '), '.'),
      h('label.opcao', esconder, h('span', 'Esconder as alternativas marcadas')),
      h('div.rolavel', tabela));
  }

  async function painelInformacoes() {
    if (!q.provas.length) return h('p', `Questão própria, digitada por você. Código ${q.codigo}.`);
    return h('div.pilha', q.provas.map((p) => h('dl.informacoes',
      [['Órgão', p.orgao], ['Cargo', p.cargo], ['Prova', h('a', { href: `#/provas/${p.prova}` }, p.nome)], ['Número na prova', p.numero],
        ['Ano', p.ano], ['Banca', p.banca], p.parte && ['Parte', p.parte]].filter(Boolean)
        .map(([r, v]) => h('div', h('dt.apoio', r), h('dd', v))))));
  }

  // Adicionar a outro caderno e remover deste

  async function adicionarACaderno() {
    if (!q) return;
    let escolha = null;
    const destino = await campoDeCaderno({ fora: caderno?.id, aoMudar: () => { if (salvar) salvar.disabled = !destino.ler(); } });
    let salvar = null;
    const feito = await caixa({
      titulo: 'Adicionar a um caderno',
      corpo: [h('p.apoio', `Questão de código ${q.codigo}.`), destino.caixa],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Adicionar', tipo: 'principal', valor: 'adicionar', disabled: true,
        antes: async () => {
          escolha = destino.ler();
          if (!escolha) return false;
          try { return await api('POST', `/api/cadernos/${escolha}/adicionar`, { codigos: [q.codigo] }); } catch (erro) { await mostrarErro(erro); return false; }
        },
      }],
      aoAbrir: (janela) => { salvar = janela.querySelector('[data-acao="adicionar"]'); janela.querySelector('select').focus(); },
    });
    if (feito && typeof feito === 'object') avisar(feito.entraram.length ? 'Questão adicionada ao caderno.' : 'A questão já estava nesse caderno.');
  }

  async function removerDoCaderno() {
    if (!caderno || !q) return;
    if (itens.length === 1) { avisar('O caderno precisa de pelo menos uma questão.'); return; }
    if (!await confirmar('Remover deste caderno?', `A questão ${numero(pos + 1)} sai deste caderno. Ela continua no programa, com o histórico.`, 'Remover', { perigo: true })) return;
    if (await tentar(() => api('POST', `/api/cadernos/${caderno.id}/remover`, { codigos: [q.codigo] })) === undefined) return;
    avisar('Questão removida do caderno.');
    aoRecarregar?.(Math.min(pos, itens.length - 2));
  }

  // Atalhos de teclado

  const semBotao = (e) => !(e.target instanceof Element && e.target.closest('button, a, summary, select, textarea'));
  const atalhos = [
    { tecla: 'a', mostrar: 'A a F ou 1 a 6', nome: 'Escolher a alternativa; a mesma tecla de novo risca', acao: () => teclaDaLetra('A') },
    ...'bcdef'.split('').map((l) => ({ tecla: l, acao: () => teclaDaLetra(q?.tipo === 'certo_errado' ? (l === 'c' ? 'C' : l === 'e' ? 'E' : '') : l.toUpperCase()) })),
    ...'123456'.split('').map((n, i) => ({ tecla: n, acao: () => teclaDaLetra(q?.tipo === 'certo_errado' ? ['C', 'E'][i] ?? '' : LETRAS[i]) })),
    { tecla: 'enter', nome: 'Responder', quando: semBotao, acao: () => responder() },
    { tecla: 'shift+w', nome: 'Favoritar direto, no último grupo', quando: (e) => e.shiftKey, acao: favoritarDireto },
    ...Object.entries(PAINEIS).map(([nome, p]) => ({ tecla: p.tecla.toLowerCase(), nome: `Abrir ou fechar: ${p.titulo.toLowerCase()}`, quando: (e) => !e.shiftKey, acao: () => abrirPainel(nome) })),
    { tecla: 'shift+m', nome: 'Remover deste caderno', quando: (e) => e.shiftKey && Boolean(caderno), acao: removerDoCaderno },
    { tecla: 'm', nome: 'Adicionar a um caderno', quando: (e) => !e.shiftKey, acao: adicionarACaderno },
    { tecla: 'x', nome: 'Abrir ou fechar o texto associado', acao: () => { const t = corpo.querySelector('[data-texto-associado]'); if (t) t.open = !t.open; } },
    { tecla: 'escape', acao: fecharSePuder, quando: () => Boolean(painel) },
  ];
  if (caderno) {
    atalhos.push(
      { tecla: 'arrowleft', nome: 'Questão anterior', mostrar: '←', acao: anterior },
      { tecla: 'arrowright', nome: 'Próxima questão', mostrar: '→', acao: proxima },
      { tecla: 'n', nome: 'Próxima não resolvida', acao: proximaNaoResolvida },
      { tecla: 'r', nome: 'Aleatória não resolvida', acao: aleatoria },
      { tecla: '[', nome: 'Tópico anterior', acao: () => topico(-1) },
      { tecla: ']', nome: 'Tópico seguinte', acao: () => topico(1) },
      { tecla: 'z', nome: 'Desfazer: voltar à questão de onde saiu', acao: desfazer },
      { tecla: 'j', nome: 'Próxima favorita', acao: () => proximaCom(F, 'favorita') },
      { tecla: 'k', nome: 'Próxima anotada', acao: () => proximaCom(A, 'anotada') },
      { tecla: 'g', nome: 'Ir para um número', acao: () => numeroPedido.focus() },
    );
  }

  abrirQuestao(pos, { guardar: false });
  return {
    atalhos,
    pronto: () => new Promise((r) => { const ver = () => (q || falhou ? r() : setTimeout(ver, 20)); ver(); }),
    atual: () => q?.codigo ?? (caderno ? itens[pos]?.[Q] ?? null : codigo),
    naoSalvo,
    aoPausar: () => guardarTempoVisto(),
    sair: () => { guardarTempoVisto(); window.removeEventListener('resposta-enviada', respostaChegou); },
  };
}

export { porcento, TIPO };
