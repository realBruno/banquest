import { api, avisar, botao, caixa, campo, confirmar, contar, h, mostrarErro, opcao, questoes, selecao, tentar, trocar, usarAtalhos } from '../base.js';
import { Mapa } from '../pecas/arvore.js';
import { editor } from '../pecas/editor.js';
import { escolherNo } from '../pecas/escolher-no.js';
import { mostrarQuestao } from '../pecas/questao.js';
import { atualizarContas } from '../principal.js';
import { avisoSemConferencia } from './provas.js';

// Edição de uma questão já gravada, com o mesmo editor da conferência.

export async function abrir(raiz, endereco) {
  const codigo = endereco.partes[0];
  let q = await api('GET', `/api/questoes/${codigo}`);
  const { nos } = await api('GET', '/api/arvore');
  let mapa = new Mapa(nos);
  // Número e parte são do lugar da questão em uma prova.
  const pedida = Number(endereco.consulta.get('prova'));
  const lugar = q.provas.find((p) => p.prova === pedida) ?? (q.provas.length === 1 ? q.provas[0] : null);
  let mudou = false;
  let pecas;
  const previa = h('section.folha.previa-da-questao', { 'aria-label': 'Como vai ficar' });
  const centro = h('section.folha.pilha', { 'aria-label': 'Editor da questão' });
  const salvar = botao('Salvar', gravar, { tipo: 'principal', tecla: 'Ctrl Enter', atalho: 'Control+Enter', disabled: true });

  const classificacao = h('span', { id: 'classificacao' });
  const acoes = h('div.linha');

  const marcar = () => { mudou = true; salvar.disabled = false; desenharPrevia(); };
  const desenharPrevia = () => trocar(previa, h('h2', 'Como vai ficar'), mostrarQuestao(q, { texto: q.texto, comResposta: true }));

  function montar() {
    if (lugar) Object.assign(q, { numero: q.provas.find((p) => p.prova === lugar.prova).numero, parte: q.provas.find((p) => p.prova === lugar.prova).parte });
    pecas = editor({
      q,
      comNumero: !!lugar,
      aoMudar: marcar,
      texto: {
        ver: () => q.texto,
        intervalo: () => (q.texto.questoes > 1 ? `Vale para ${questoes(q.texto.questoes)}. Corrigir aqui corrige em todas.` : 'Só esta questão usa este texto.'),
        mudou: marcar,
        ligar: () => { q.texto = { id: null, conteudo: '', imagens: [], questoes: 1 }; pecas.redesenharTexto(); pecas.caixa.querySelector('textarea').focus(); },
        tirar: () => { q.texto = null; pecas.redesenharTexto(); marcar(); },
      },
    });
    const dificuldade = selecao([['', 'Sem dificuldade'], ['1', 'Muito fácil'], ['2', 'Fácil'], ['3', 'Média'], ['4', 'Difícil'], ['5', 'Muito difícil']],
      q.dificuldade ? String(q.dificuldade) : '', (v) => { q.dificuldade = v ? Number(v) : null; marcar(); });
    trocar(centro, pecas.caixa,
      campo('Dificuldade (opcional)', dificuldade, { apoio: 'Você escolhe a faixa, se quiser. O filtro pode separar por ela.' }),
      opcao('checkbox', 'Desatualizada', { checked: q.desatualizada, onchange: (e) => { q.desatualizada = e.target.checked; marcar(); } }, 'A lei ou o entendimento mudou. Ela continua valendo e pode ser deixada de fora no filtro.'),
      q.respostas > 0 && h('p.apoio', `Esta questão tem ${contar(q.respostas, 'resposta', 'respostas')} no histórico. Se a resposta certa mudar, ${q.respostas === 1 ? 'ela será corrigida' : 'elas serão corrigidas'} de novo.`),
      h('div.linha.rodape-do-editor', salvar, q.origem === 'propria' && !q.provas.length && botao('Apagar questão', apagar, { tipo: 'perigo' })));
    desenharPrevia();
  }

  async function gravar() {
    if (!mudou) return;
    let r;
    try {
      r = await api('PUT', `/api/questoes/${codigo}`, { ...q, prova: lugar?.prova });
    } catch (erro) { await mostrarErro(erro); return; }
    mudou = false;
    salvar.disabled = true;
    q = r.questao;
    montar();
    raiz.querySelector('h1').focus();
    avisar(r.respostas_alteradas
      ? `Questão salva. ${contar(r.respostas_alteradas, 'resposta antiga mudou', 'respostas antigas mudaram')} de resultado.`
      : 'Questão salva.');
  }

  async function mudarClassificacao() {
    const r = await escolherNo({ titulo: 'Matéria e assunto', mapa, topo: 'Sem matéria: volta para a fila', abrirEm: q.no });
    if (!r) return;
    const no = r.no?.id ?? null;
    if (!await tentar(() => api('POST', '/api/classificacao', { questoes: [q.codigo], no }))) return;
    mapa = r.mapa;
    q.no = no;
    desenharClassificacao();
    acoes.querySelector('button').focus();
    atualizarContas();
    avisar(no ? `Agora em ${mapa.caminho(no)}.` : 'A questão voltou para a fila de classificação.');
  }

  function desenharClassificacao() {
    classificacao.textContent = q.no ? mapa.caminho(q.no) : 'Sem matéria';
    trocar(acoes, botao(q.no ? 'Mudar matéria e assunto' : 'Classificar', mudarClassificacao));
  }

  async function apagar() {
    if (!await confirmar('Apagar esta questão?', 'Ela não está em nenhuma prova nem tem respostas. Não dá para desfazer.', 'Apagar', { perigo: true })) return;
    if (!await tentar(() => api('DELETE', `/api/questoes/${codigo}`))) return;
    mudou = false;
    atualizarContas();
    location.hash = '#/provas/proprias';
    avisar('Questão apagada.');
  }

  usarAtalhos([{ tecla: 'ctrl+enter', nome: 'Salvar', acao: gravar }]);
  endereco.titulo(`Questão ${codigo}`);
  const voltar = endereco.consulta.get('voltar');
  const deOnde = voltar && /^(caderno|resolver)\/\d+$/.test(voltar) ? h('a', { href: `#/${voltar}` }, voltar.startsWith('caderno') ? 'Voltar ao caderno' : 'Voltar à questão') : null;
  const volta = deOnde ?? (lugar ? h('a', { href: `#/provas/${lugar.prova}` }, lugar.nome) : q.origem === 'propria' ? h('a', { href: '#/provas/proprias' }, 'Questões próprias') : h('a', { href: '#/provas' }, 'Provas'));
  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', volta), h('h1', { tabindex: -1 }, lugar ? `Questão ${lugar.numero}` : `Questão de código ${codigo}`),
      h('p', `Código ${codigo} · `, classificacao),
      q.provas.length > 1 && h('p', `Está em ${contar(q.provas.length, 'prova', 'provas')}: ${q.provas.map((p) => p.nome).join('; ')}.`),
      q.provas.some((p) => !p.conferida) && h('p.sem-conferencia', avisoSemConferencia(q.provas.find((p) => !p.conferida).externa))), acoes),
    h('div.conferencia.sem-lista', centro, previa));
  desenharClassificacao();
  montar();
  return {
    naoSalvo: () => mudou,
    sair: async () => {
      if (!mudou) return;
      const escolha = await caixa({
        titulo: 'Salvar as mudanças?', corpo: h('p', 'Esta questão tem mudanças que ainda não foram salvas.'),
        acoes: [{ texto: 'Sair sem salvar', valor: 'sair' }, { texto: 'Salvar', tipo: 'principal', valor: 'salvar' }],
      });
      if (escolha === 'salvar') await gravar();
    },
  };
}
