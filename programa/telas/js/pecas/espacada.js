// Revisão espaçada: o bloco "Para hoje" da página de revisão, as opções e o estudo, uma questão por vez.
// Os prazos vêm prontos do programa (memoria.py, o algoritmo do Anki); aqui só se mostram e se escolhem.

import { api, avisar, botao, caixa, campo, confirmar, contar, h, mostrarErro, numero, opcao, questoes, selecao, tentar, trocar, usarAtalhos } from '../base.js';
import { icone } from '../icones.js';
import { colunas, diaLongo, esconderDica, porcento, tabelaEquivalente } from './graficos.js';
import { montarResolucao } from './resolver.js';

const FILAS = [['novas', 'Novas', 'Entraram na revisão e ainda não foram revistas'],
  ['aprendendo', 'Aprendendo', 'Voltam em minutos, até fixar'],
  ['revisar', 'A rever', 'O prazo delas venceu']];

const totalDe = (c) => c.novas + c.aprendendo + c.revisar;

function quandoVolta(dia) {
  const [a, m, d] = dia.split('-').map(Number);
  const falta = Math.round((new Date(a, m - 1, d) - new Date(new Date().setHours(0, 0, 0, 0))) / 86400000);
  return falta <= 1 ? 'amanhã' : falta < 7 ? `em ${falta} dias` : `em ${diaLongo(dia)}`;
}

function contadores(c, vez = null) {
  return h('ul.filas-de-hoje', { 'aria-label': 'O que falta hoje' }, FILAS.map(([nome, rotulo, titulo]) => h('li', { title: titulo, 'data-fila': nome, classe: vez === nome ? 'da-vez' : '' },
    h('strong.numeros', numero(c[nome])), h('span', rotulo))));
}

// Bloco da página de revisão

/** `r`: o resumo que o programa manda; `aoMudar()`: a página busca tudo de novo. */
export function blocoDeHoje(r, aoMudar) {
  const hoje = totalDe(r.hoje);
  const frase = hoje
    ? [r.feitas_hoje ? `Hoje você já reviu ${questoes(r.feitas_hoje)}. ` : '', r.seguradas ? `Mais ${numero(r.seguradas)} ficam para depois, pelo limite do dia.` : '']
    : [!r.total ? 'Quando você errar uma questão, em qualquer lugar, ela entra aqui sozinha e volta na hora certa, antes de você esquecer.'
      : r.proximo_dia ? `Nada para rever agora. ${r.no_proximo_dia === 1 ? 'A próxima volta' : `As próximas ${numero(r.no_proximo_dia)} voltam`} ${quandoVolta(r.proximo_dia)}.` : 'Nada para rever agora.'];
  const trazer = r.erradas_de_fora > 0 && h('div.faixa.linha.entre', { 'data-erradas-de-fora': '' },
    h('p', `${contar(r.erradas_de_fora, 'questão que você errou ainda não está', 'questões que você errou ainda não estão')} na revisão espaçada.`),
    botao(r.erradas_de_fora === 1 ? 'Pôr na revisão' : 'Pôr todas', async () => {
      const x = await tentar(() => api('POST', '/api/espacada/erradas'));
      if (x) { avisar(`${contar(x.entraram, 'questão entrou', 'questões entraram')} na revisão espaçada.`); aoMudar(); }
    }, { tipo: 'pequeno' }));
  const obtida = r.retencao.obtida;
  return h('section.folha.pilha.revisao-de-hoje', { 'aria-labelledby': 'titulo-de-hoje', 'data-espacada': '' },
    h('div.linha.entre',
      h('h2', { id: 'titulo-de-hoje' }, 'Revisão espaçada'),
      botao([icone('preferencias'), 'Opções'], async () => { if (await opcoes()) aoMudar(); }, { tipo: 'discreto pequeno' })),
    h('div.linha.entre.para-hoje',
      contadores(r.hoje),
      hoje > 0 && h('a.botao.principal', { href: '#/revisao/estudar', 'data-estudar': '' }, r.feitas_hoje ? 'Continuar' : 'Estudar agora', icone('proxima'))),
    h('p.apoio', { 'data-frase-de-hoje': '' }, frase),
    trazer,
    r.total > 0 && h('details.mais-da-espacada', h('summary', 'Próximos dias e memória'),
      h('dl.totais', [['Na revisão', numero(r.total)], ['Lembrou', obtida === null ? '—' : porcento(obtida, 0)], ['Meta de lembrança', `${numero(r.retencao.desejada)}%`],
        ['Suspensas', numero(r.suspensas)], ['Não fixam', numero(r.nao_fixam)]].map(([t, v]) => h('div', h('dt.apoio', t), h('dd.numeros', { 'data-numero': t }, v)))),
      h('p.apoio', obtida === null ? '“Lembrou” aparece quando as primeiras questões voltarem depois de um dia ou mais.'
        : `“Lembrou”: de ${contar(r.retencao.respostas, 'revisão', 'revisões')} nos últimos 30 dias.${r.retencao.respostas >= 50 && obtida < r.retencao.desejada - 5 ? ' Está abaixo da meta: aumentar a retenção nas opções faz as questões voltarem mais cedo.' : ''}`),
      h('h3', 'Quantas voltam em cada dia'),
      colunas(r.previsao.map((d) => ({ dia: d.dia, resolvidas: d.quantas })), { nome: 'para rever', rotulo: 'Questões para rever por dia. Os números estão na tabela.' }),
      tabelaEquivalente('Questões para rever por dia', ['Dia', 'Questões'], r.previsao.map((d) => [diaLongo(d.dia), numero(d.quantas)])),
      r.novas > 0 && h('p.apoio', `As ${numero(r.novas)} novas não entram nesta conta: elas aparecem aos poucos, até ${numero(r.por_dia)} por dia.`)));
}

// Opções, com os mesmos nomes e valores de fábrica do Anki

async function opcoes() {
  const atuais = await tentar(() => api('GET', '/api/espacada/opcoes'));
  if (!atuais) return false;
  const numeroDe = (chave, min, max) => h('input', { type: 'number', min, max, step: 1, inputmode: 'numeric', value: atuais[chave], 'data-opcao': chave });
  const textoDe = (chave) => h('input', { type: 'text', value: atuais[chave], autocomplete: 'off', spellcheck: 'false', 'data-opcao': chave });
  const controles = {
    entrada: selecao([['erradas', 'As que eu errar'], ['todas', 'Todas as que eu responder'], ['nenhuma', 'Nenhuma: eu escolho']], atuais.entrada),
    novas: numeroDe('novas', 0, 9999), revisoes: numeroDe('revisoes', 0, 9999), retencao: numeroDe('retencao', 70, 97),
    passos: textoDe('passos'), passos_de_novo: textoDe('passos_de_novo'), maximo: numeroDe('maximo', 1, 36500), limite_de_erros: numeroDe('limite_de_erros', 1, 99),
    ao_passar_do_limite: selecao([['marcar', 'Só marcar'], ['suspender', 'Marcar e suspender']], atuais.ao_passar_do_limite),
  };
  const NUMEROS = ['novas', 'revisoes', 'retencao', 'maximo', 'limite_de_erros'];
  let mudou = false;
  await caixa({
    titulo: 'Opções da revisão espaçada',
    corpo: [
      campo('Entram sozinhas', controles.entrada, { apoio: 'Em qualquer lugar: caderno, filtro, simulado ou revisão.' }),
      h('div.linha.campos-lado-a-lado', campo('Novas por dia', controles.novas), campo('Revisões por dia', controles.revisoes)),
      campo('Retenção desejada (%)', controles.retencao, { apoio: '90 quer dizer lembrar 9 de cada 10. Quanto maior, mais revisões por dia. De 70 a 97.' }),
      h('details.mais-da-espacada', h('summary', 'Avançadas'), h('div.pilha',
        campo('Passos ao aprender', controles.passos, { apoio: 'Tempos separados por espaço: 1m, 10m, 1h, 1d. Só depois do último a questão volta em dias.' }),
        campo('Passos ao esquecer', controles.passos_de_novo),
        campo('Prazo máximo (dias)', controles.maximo),
        campo('Esquecimentos até “não fixa”', controles.limite_de_erros, { apoio: 'Uma questão que sempre volta costuma pedir outro estudo: a teoria, um comentário.' }),
        campo('Quando não fixa', controles.ao_passar_do_limite))),
      h('div.linha', botao('Voltar aos valores do Anki', () => { for (const [chave, c] of Object.entries(controles)) c.value = atuais.padrao[chave]; }, { tipo: 'discreto pequeno' })),
    ],
    acoes: [{ texto: 'Cancelar', valor: null }, {
      texto: 'Salvar', tipo: 'principal', valor: 'salvar',
      antes: async () => {
        const novas = {};
        for (const [chave, c] of Object.entries(controles)) {
          const valor = NUMEROS.includes(chave) ? Number(c.value) : c.value;
          if (NUMEROS.includes(chave) && (c.value === '' || !Number.isInteger(valor))) { c.setAttribute('aria-invalid', 'true'); c.focus(); return false; }
          novas[chave] = valor;
        }
        await api('PUT', '/api/espacada/opcoes', novas);
        mudou = true;
        return true;
      },
    }],
  });
  return mudou;
}

// Ações sobre questões marcadas na lista

const FEITO = {
  por: (r) => (r.entraram ? `${contar(r.entraram, 'questão entrou', 'questões entraram')} na revisão espaçada.${r.de_fora ? ` ${numero(r.de_fora)} já estavam ou não servem (anuladas, discursivas, sem gabarito).` : ''}` : 'Nenhuma entrou: já estavam ou não servem (anuladas, discursivas, sem gabarito).'),
  tirar: (r) => `${contar(r.sairam, 'questão saiu', 'questões saíram')} da revisão espaçada. As respostas continuam no histórico.`,
  adiar: (r) => `${contar(r.mudaram, 'questão ficou', 'questões ficaram')} para amanhã.`,
  suspender: (r) => `${contar(r.mudaram, 'questão suspensa', 'questões suspensas')}.`,
  voltar: (r) => `${contar(r.mudaram, 'questão voltou', 'questões voltaram')} à revisão.`,
  recomecar: (r) => `${contar(r.mudaram, 'questão recomeça', 'questões recomeçam')} do zero.`,
};
const PERGUNTAR = {
  tirar: ['Tirar da revisão espaçada', (n) => `${questoes(n)}: o programa esquece os prazos. As respostas continuam no histórico.`, 'Tirar'],
  recomecar: ['Recomeçar do zero', (n) => `${questoes(n)}: o programa esquece os prazos, e elas voltam como novas. As respostas continuam no histórico.`, 'Recomeçar'],
};

export async function agir(acao, codigos) {
  if (PERGUNTAR[acao]) {
    const [titulo, texto, sim] = PERGUNTAR[acao];
    if (!await confirmar(titulo, texto(codigos.length), sim)) return false;
  }
  const r = await tentar(() => api('POST', `/api/espacada/acoes/${acao}`, { codigos }));
  if (r) avisar(FEITO[acao](r), { unico: 'espacada' });
  return Boolean(r);
}

/** Baixa um arquivo .apkg com as questões, para abrir no Anki. */
export async function exportarParaOAnki(codigos) {
  const nome = h('input', { type: 'text', maxlength: 100, value: 'Banquest', autocomplete: 'off' });
  await caixa({
    titulo: 'Exportar para o Anki',
    corpo: [h('p', `${questoes(codigos.length)}: a frente leva a questão, e o verso, a resposta e o comentário.`), campo('Nome do baralho', nome),
      h('p.apoio', 'Abra o arquivo baixado com o Anki. No Anki, elas começam como novas; os prazos daqui não vão. Exportar de novo atualiza, sem repetir.')],
    acoes: [{ texto: 'Cancelar', valor: null }, {
      texto: 'Baixar', tipo: 'principal', valor: 'baixar',
      antes: async () => {
        const r = await api('POST', '/api/anki', { codigos, nome: nome.value });
        const ligacao = h('a', { href: '/api/anki', download: '' });
        document.body.append(ligacao);
        ligacao.click();
        ligacao.remove();
        avisar(`Arquivo do Anki pronto, na pasta de downloads, com ${questoes(r.foram)}.${r.de_fora ? ` ${contar(r.de_fora, 'ficou', 'ficaram')} de fora (anulada, discursiva ou sem gabarito).` : ''}`);
        return true;
      },
    }],
  });
}

// Estudo: a próxima questão, a resposta e a nota

export async function abrirEstudo(raiz, endereco) {
  endereco.titulo?.('Revisão espaçada');
  const { preferencias } = await api('GET', '/api/estado', undefined, { quieto: true });
  const ocultar = { placar: preferencias['ocultar.placar'], assunto: preferencias['ocultar.assunto'], origem: preferencias['ocultar.origem'] };
  const filas = h('div', { role: 'status', 'data-filas': '' });
  const lugar = h('div');
  const barra = h('div.barra-das-notas', { hidden: true, role: 'group', 'aria-label': 'Quando rever de novo', 'data-notas': '' });
  let resolucao = null;
  let dada = null; // a resposta da questão aberta, com as notas para escolher
  let andando = false;
  let relogio = null;
  let saiu = false;

  const atalhos = () => usarAtalhos([
    { tecla: 'enter', nome: 'Depois de responder: seguir com a nota “Bom”', mostrar: 'Enter ou espaço', quando: (e) => dada && !(e.target instanceof Element && e.target.closest('button, a, summary')), acao: () => seguir(sugerida()) },
    { tecla: ' ', quando: (e) => dada && !(e.target instanceof Element && e.target.closest('button, a, summary')), acao: () => seguir(sugerida()) },
    ...[1, 2, 3, 4].map((n) => ({ tecla: String(n), nome: n === 1 ? 'Depois de acertar: De novo, Difícil, Bom, Fácil' : undefined, mostrar: '1 a 4', quando: () => Boolean(dada?.notas.some((x) => x.nota === n)), acao: () => seguir(n) })),
    ...(resolucao?.atalhos ?? []),
  ]);
  const sugerida = () => (dada.notas.some((n) => n.nota === 3) ? 3 : dada.notas[0]?.nota ?? null);

  function desenharNotas() {
    barra.hidden = !dada;
    if (!dada) { barra.replaceChildren(); return; }
    const errou = dada.resultado !== 'certa';
    if (!dada.notas.length || errou) {
      const volta = dada.notas[0]?.volta;
      trocar(barra, h('p', volta ? ['Volta em ', h('strong', volta), '.'] : 'Resposta registrada.'),
        dada.nao_fixa && h('p.apoio', 'Esta não está fixando. Vale ler a teoria ou escrever um comentário.'),
        botao(['Continuar', icone('proxima')], () => seguir(sugerida()), { tipo: 'principal', tecla: 'Enter', 'data-nota': 1 }));
      return;
    }
    trocar(barra, h('p.so-larga', 'Foi fácil lembrar?'),
      h('div.notas', dada.notas.map((n) => botao([h('strong', n.nome), h('span.volta', n.volta)], () => seguir(n.nota), {
        tipo: n.nota === 3 ? 'principal' : '', 'data-nota': n.nota, 'aria-label': `${n.nome}: volta em ${n.volta}`,
        title: `${{ 1: 'Acertei no chute ou não lembrava', 2: 'Lembrei com esforço', 3: 'Lembrei bem', 4: 'Lembrei na hora' }[n.nota]} (tecla ${n.nota})`,
      }))));
  }

  async function seguir(nota) {
    if (andando || !dada) return;
    andando = true;
    try {
      const escolhida = dada.notas.find((n) => n.escolhida)?.nota;
      if (nota && nota !== escolhida) {
        const r = await api('PUT', `/api/espacada/respostas/${dada.resposta}`, { nota });
        if (r.suspensa) avisar('Esta questão não está fixando e foi suspensa. Ela continua na lista da revisão.', { tempo: 10000 });
      }
      await proxima();
    } catch (erro) { mostrarErro(erro); } finally { andando = false; }
  }

  async function proxima() {
    clearTimeout(relogio);
    if (resolucao?.naoSalvo() && !await confirmar('Sair sem salvar o texto?', 'O texto que você escreveu ainda não foi salvo.', 'Sair sem salvar', { perigo: true })) return;
    const p = await api('GET', '/api/espacada/proxima', undefined, { quieto: true });
    if (saiu) return;
    resolucao?.sair();
    resolucao = null;
    dada = null;
    desenharNotas();
    trocar(filas, contadores(p.contagem, p.tipo));
    if (p.questao === null) { terminou(p); atalhos(); return; }
    const area = h('div');
    trocar(lugar, area);
    resolucao = montarResolucao({
      raiz: area, codigo: p.questao, ocultar, relogio: { pausado: false, porQuestao: new Map() },
      responderEm: (codigo) => `/api/espacada/questoes/${codigo}`,
      aoResponder: (r) => { dada = r; desenharNotas(); atalhos(); },
    });
    atalhos();
    window.scrollTo(0, 0);
    await resolucao.pronto();
    const artigo = area.querySelector('article');
    if (artigo && !saiu) { artigo.tabIndex = -1; artigo.focus({ preventScroll: true }); }
  }

  function terminou(p) {
    const depois = p.volta_em
      ? `${p.contagem.aprendendo === 1 ? 'Uma questão volta' : `${numero(p.contagem.aprendendo)} questões voltam`} em ${p.volta_em} min. Esta página abre sozinha quando for a hora.`
      : p.proximo_dia ? `${p.no_proximo_dia === 1 ? 'A próxima questão volta' : `As próximas ${numero(p.no_proximo_dia)} voltam`} ${quandoVolta(p.proximo_dia)}.` : 'Nenhuma questão marcada para os próximos dias.';
    const limite = p.seguradas + p.novas_esperando;
    trocar(lugar, h('section.vazio.folha', { 'data-terminou': '' }, h('span.selo-certo', { 'aria-hidden': 'true' }, icone('certo')),
      h('h2', { tabindex: -1 }, p.feitas_hoje ? 'Terminou por hoje' : 'Nada para rever agora'),
      h('p', p.feitas_hoje ? `Você reviu ${questoes(p.feitas_hoje)} hoje. ` : '', depois),
      limite > 0 && h('p.apoio', `${contar(limite, 'questão ficou', 'questões ficaram')} para outro dia, pelo limite das opções.`),
      h('div.linha', h('a.botao.principal', { href: '#/revisao?lista' }, 'Voltar à revisão'), h('a.botao', { href: '#/filtro' }, 'Abrir o filtro'))));
    lugar.querySelector('h2')?.focus();
    if (p.volta_em) relogio = setTimeout(() => tentar(proxima), Math.min(p.volta_em * 60000, 2 ** 31 - 1));
  }

  trocar(raiz,
    h('div.cabeca.cabeca-do-estudo', h('div', h('h1', 'Revisão espaçada')),
      h('div.linha', filas, h('a.botao', { href: '#/revisao?lista' }, 'Voltar à revisão'))),
    lugar, barra);
  await proxima();
  return {
    aoMostrar: () => raiz.querySelector('article, [data-terminou] h2')?.focus({ preventScroll: true }),
    podeSair: async () => !resolucao?.naoSalvo() || Boolean(await confirmar('Sair sem salvar o texto?', 'O texto que você escreveu ainda não foi salvo.', 'Sair sem salvar', { perigo: true })),
    sair: () => { saiu = true; clearTimeout(relogio); resolucao?.sair(); esconderDica(); },
  };
}
