// Colar ou digitar o gabarito, com a comparação antes de aplicar.

import { api, caixa, campo, contar, h, opcao, questoes, selecao, trocar } from '../base.js';
import { respostaPorExtenso } from './questao.js';

const lista = (numeros) => {
  const n = numeros.map(String);
  return n.length > 1 ? `${n.slice(0, -1).join(', ')} e ${n.at(-1)}` : n[0];
};
const daQuestao = (n) => (n.length === 1 ? `da questão ${n[0]}` : `das questões ${lista(n)}`);

/** O que bate, o que falta e o que sobra. */
export function comparacao(c, { comRespostasAntigas = false } = {}) {
  const avisos = [];
  if (c.faltam.length) avisos.push(`Falta a resposta ${daQuestao(c.faltam)}. Nada será gravado para ${c.faltam.length === 1 ? 'ela' : 'elas'}.`);
  if (c.em_ordem && c.faltam.length) avisos.push('O texto só tem letras, sem números. Se a que falta estiver no meio, todas as seguintes ficam deslocadas: confira antes de aplicar.');
  if (c.em_ordem && c.sobram) avisos.push(`${c.sobram === 1 ? 'Sobra 1 resposta' : `Sobram ${c.sobram} respostas`} no fim do texto. Confira se não há uma a mais no meio.`);
  if (!c.em_ordem && c.sobram.length) avisos.push(`Não há na prova ${c.sobram.length === 1 ? 'a questão' : 'as questões'} ${lista(c.sobram)}.`);
  if (c.conflitos.length) avisos.push(`O texto traz duas respostas diferentes para ${c.conflitos.length === 1 ? 'a questão' : 'as questões'} ${lista(c.conflitos)}. Se ele tem mais de uma versão da prova, cole só a sua.`);
  if (c.repetidos.length) avisos.push(`${c.repetidos.length === 1 ? 'O número' : 'Os números'} ${lista(c.repetidos)} ${c.repetidos.length === 1 ? 'aparece' : 'aparecem'} mais de uma vez na prova, e não dá para saber a qual questão ligar.`);
  if (c.nao_servem.length) avisos.push(`Sem alternativa correspondente: ${c.nao_servem.map((n) => `questão ${n.numero}, ${n.resposta}`).join('; ')}.`);
  if (c.estranhos.length) avisos.push(`Trechos não entendidos: ${c.estranhos.join(', ')}.`);
  return h('div.pilha.junta',
    h('p', h('strong', `${contar(c.lidas, 'resposta lida', 'respostas lidas')} para ${questoes(c.questoes)}.`)),
    avisos.length > 0 && h('ul.avisos-do-gabarito', avisos.map((a) => h('li.texto-duvida', a))),
    c.mudancas.length ? [
      h('p', `${contar(c.mudancas.length, 'questão muda', 'questões mudam')}${comRespostasAntigas ? `, e ${contar(c.respostas_alteradas, 'resposta antiga muda', 'respostas antigas mudam')} de resultado` : ''}:`),
      h('ul.mudancas', c.mudancas.map((m) => h('li',
        h('strong', `Questão ${m.numero}: `), `${respostaPorExtenso(m.tipo, m.antes)} → ${respostaPorExtenso(m.tipo, m.depois)}`,
        m.respostas_alteradas ? `, ${contar(m.respostas_alteradas, 'resposta antiga', 'respostas antigas')}` : '',
        m.outras_provas > 0 ? ' (também está em outra prova)' : ''))),
    ] : h('p.apoio', c.aplicadas ? 'Nada muda: as respostas já são estas.' : 'Nenhuma resposta corresponde a uma questão.'));
}

/**
 * Devolve o que o programa respondeu ao aplicar, ou null.
 * `pdf`, no rascunho: { enviar(arquivo), carregar? } devolvem as versões do gabarito em PDF.
 */
export async function pedirGabarito({ endereco, partes = [], comRespostasAntigas, atual, pdf }) {
  const texto = h('textarea', { rows: 9, spellcheck: 'false', placeholder: '1 A\n2 C\n3 Anulada' });
  const resultado = h('div', { role: 'status' }, h('p.apoio', 'A comparação com a prova aparece aqui.'));
  let parte = null;
  let resposta = null;
  let vez = 0;
  let relogio;
  const nome = 'situacao-do-gabarito';
  const radio = (valor, rotulo, marcado) => opcao('radio', rotulo, { name: nome, value: valor, checked: marcado });
  const escolhas = h('div.linha', radio('preliminar', 'Preliminar', atual !== 'preliminar' && atual !== 'definitivo'), radio('definitivo', 'Definitivo', atual === 'preliminar' || atual === 'definitivo'));

  async function comparar() {
    const minha = ++vez;
    if (!texto.value.trim()) { trocar(resultado, h('p.apoio', 'A comparação com a prova aparece aqui.')); return; }
    try {
      const c = await api('POST', `${endereco}/gabarito/comparar`, { texto: texto.value, parte });
      if (minha === vez) trocar(resultado, comparacao(c, { comRespostasAntigas }));
    } catch (erro) {
      if (minha === vez) trocar(resultado, h('p.texto-erro', erro.message));
    }
  }
  texto.addEventListener('input', () => { clearTimeout(relogio); relogio = setTimeout(comparar, 250); });

  // Gabarito em PDF: com várias versões no arquivo, só a escolhida vai para o campo (importar.md, Gabarito).
  const versoes = h('div.pilha.junta', { role: 'status' });
  function mostrarVersoes(r) {
    const usar = (k) => { texto.value = r.versoes[k].texto; comparar(); };
    const nomes = r.versoes.map((v, k) => [String(k), `${v.nome} (${contar(v.respostas, 'resposta', 'respostas')})`]);
    trocar(versoes,
      h('p.apoio', `${r.arquivo.nome}: ${r.versoes.length === 1 ? 'uma versão' : `${r.versoes.length} versões`}.`),
      r.versoes.length > 1 && campo('Versão da sua prova', selecao([['', 'Escolha a versão'], ...nomes], r.sugerida ?? '', (v) => { if (v !== '') usar(Number(v)); }),
        { apoio: 'Só a versão escolhida vai para o campo abaixo.' }));
    if (r.sugerida !== null && r.sugerida !== undefined) usar(r.sugerida);
  }
  const falhou = (erro) => trocar(versoes, h('p.texto-erro', erro.erro?.houve ?? erro.message), erro.erro?.fazer && h('p.apoio', erro.erro.fazer));
  const entradaPdf = pdf && h('input', {
    type: 'file', accept: '.pdf,application/pdf',
    onchange: async (e) => {
      const arquivo = e.target.files[0];
      if (!arquivo) return;
      trocar(versoes, h('p.apoio', `Lendo ${arquivo.name}…`));
      try { mostrarVersoes(await pdf.enviar(arquivo)); } catch (erro) { falhou(erro); }
    },
  });
  if (pdf?.carregar) pdf.carregar().then(mostrarVersoes, falhou);

  await caixa({
    titulo: 'Gabarito',
    largo: true,
    corpo: [h('div.grade',
      h('div.pilha',
        pdf && h('div.pilha.junta', campo('PDF do gabarito (opcional)', entradaPdf), versoes),
        campo('Cole ou digite o gabarito', texto, { apoio: 'Aceita 1 A, 1-A, 1) A ou só as letras em ordem. Para anulada, escreva Anulada, X ou *.' }),
        partes.length > 1 && campo('Aplicar a', selecao([['', 'Toda a prova'], ...partes.map((p) => [p.id, p.nome])], '', (v) => { parte = Number(v) || null; comparar(); })),
        h('fieldset', h('legend.rotulo', 'Este gabarito é'), escolhas)),
      h('div.pilha.junta', h('p.rotulo', 'Comparação'), h('div.rolagem.previa-caixa', resultado)))],
    acoes: [{ texto: 'Cancelar', valor: null }, {
      texto: 'Aplicar gabarito', tipo: 'principal',
      antes: async () => {
        resposta = await api('POST', `${endereco}/gabarito`, { texto: texto.value, parte, situacao: escolhas.querySelector('input:checked').value });
        return true;
      },
    }],
    aoAbrir: () => texto.focus(),
  });
  return resposta;
}
