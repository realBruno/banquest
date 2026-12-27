// Caixa para criar um caderno: nome, pasta, quantas questões e como organizar.

import { api, caixa, campo, contar, emOrdem, h, mostrarErro, questoes, selecao } from '../base.js';
import { campoDePasta } from './destino.js';

export const ORGANIZACOES = {
  materia: 'Matéria e assunto',
  relevancia: 'Relevância (assuntos com mais questões primeiro)',
  prova: 'Concurso e prova',
  banca_ano: 'Banca e ano',
  ano: 'Ano',
  carreira: 'Carreira',
  formacao: 'Formação',
};

/**
 * `origem`: grupos de onde vêm as questões. `previa(semResolvidas)`: quantas questões há.
 * `gerar(dados)`: cria e devolve a lista de cadernos. Devolve essa lista, ou null.
 */
export async function caixaDeCriar({
  titulo = 'Criar caderno', nome = '', organizacao = 'materia', previa, gerar, comSemResolvidas = true, comOrganizacao = true,
  comQuantidade = true, apoio, extra,
}) {
  const pasta = await campoDePasta();
  const entradaNome = h('input', { type: 'text', value: nome, maxlength: 120, autocomplete: 'off' });
  const semResolvidas = h('input', { type: 'checkbox' });
  const quantidade = h('input', { type: 'number', min: 1, step: 1, inputmode: 'numeric', placeholder: 'Todas' });
  const sorteio = h('input', { type: 'checkbox' });
  const serie = h('input', { type: 'checkbox' });
  const organizar = selecao(Object.entries(ORGANIZACOES), organizacao);
  const resumo = h('p', { role: 'status', 'data-resumo': '' }, 'Contando as questões…');
  let total = null;
  const contarEmOrdem = emOrdem();

  function escrever() {
    if (total === null) return;
    const corte = Number(quantidade.value) || 0;
    if (!total) resumo.textContent = 'Nenhuma questão. Não dá para criar o caderno assim.';
    else if (corte && serie.checked && corte < total) {
      const partes = Math.ceil(total / corte);
      resumo.textContent = `Vão ser ${contar(partes, 'caderno', 'cadernos')} de até ${questoes(corte)}, com ${questoes(total)} ao todo.`;
    } else resumo.textContent = `O caderno vai ter ${questoes(corte ? Math.min(corte, total) : total)}${corte && corte < total ? `, de ${numeroDe(total)} possíveis` : ''}.`;
    const criar = resumo.closest('dialog')?.querySelector('[data-acao="criar"]');
    if (criar) criar.disabled = !total;
  }
  const numeroDe = (n) => n.toLocaleString('pt-BR');
  async function recontar() {
    resumo.textContent = 'Contando as questões…';
    total = null;
    try {
      total = await contarEmOrdem(() => previa(semResolvidas.checked));
      escrever();
    } catch (erro) { mostrarErro(erro); }
  }
  semResolvidas.addEventListener('change', recontar);
  quantidade.addEventListener('input', escrever);
  serie.addEventListener('change', escrever);

  let feitos = null;
  await caixa({
    titulo,
    corpo: [
      apoio && h('p.apoio', apoio),
      campo('Nome do caderno', entradaNome),
      pasta.campo,
      comSemResolvidas && h('label.opcao', semResolvidas, h('span', 'Deixar de fora as que já resolvi', h('span.apoio.nivel', 'Em qualquer caderno ou fora deles.'))),
      (comQuantidade || comOrganizacao) && h('div.grade',
        comQuantidade && campo('Quantas questões', quantidade, { apoio: 'Em branco: todas.' }),
        comOrganizacao && campo('Organizar por', organizar)),
      comQuantidade && h('label.opcao', sorteio, h('span', 'Sortear as questões', h('span.apoio.nivel', 'Sem isso, entram as primeiras na ordem do índice.'))),
      comQuantidade && h('label.opcao', serie, h('span', 'Em série', h('span.apoio.nivel', 'Divide todas em vários cadernos desse tamanho.'))),
      extra,
      resumo,
    ],
    acoes: [{ texto: 'Cancelar', valor: null }, {
      texto: 'Criar e abrir', tipo: 'principal', valor: 'criar',
      antes: async () => {
        if (!entradaNome.value.trim()) { entradaNome.setAttribute('aria-invalid', 'true'); entradaNome.focus(); return false; }
        const corte = Number(quantidade.value) || null;
        try {
          feitos = await gerar({
            nome: entradaNome.value, pasta: pasta.ler(), quantidade: corte, sorteio: sorteio.checked,
            serie: Boolean(corte && serie.checked), organizacao: organizar.value, semResolvidas: semResolvidas.checked,
          });
          return true;
        } catch (erro) { await mostrarErro(erro); return false; }
      },
    }],
    aoAbrir: () => { entradaNome.focus(); entradaNome.select(); recontar(); },
  });
  return feitos;
}

/** Caderno a partir de uma origem (prova, assunto, códigos). Abre o primeiro criado. */
export async function criarCaderno({ origem, nome, organizacao, titulo, apoio }) {
  const comSem = (sem) => origem.map((g) => ({ ...g, sem_resolvidas: sem || undefined }));
  const feitos = await caixaDeCriar({
    titulo, nome, organizacao, apoio,
    previa: async (sem) => (await api('POST', '/api/cadernos/previa', { origem: comSem(sem) }, { quieto: true })).questoes,
    gerar: async (d) => (await api('POST', '/api/cadernos', {
      nome: d.nome, origem: comSem(d.semResolvidas), pasta: d.pasta, quantidade: d.quantidade,
      sorteio: d.sorteio, serie: d.serie, organizacao: d.organizacao,
    })).cadernos,
  });
  if (feitos?.length) location.hash = `#/caderno/${feitos[0]}`;
  return feitos;
}
