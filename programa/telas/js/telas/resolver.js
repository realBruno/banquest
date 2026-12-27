// Uma questão aberta sozinha, fora de cadernos (D40): mesmos painéis, sem anterior e próxima.

import { api, confirmar, h, trocar, usarAtalhos } from '../base.js';
import { montarResolucao } from '../pecas/resolver.js';

export async function abrir(raiz, endereco) {
  const codigo = Number(endereco.partes[0]);
  const { preferencias } = await api('GET', '/api/estado');
  endereco.titulo(`Questão ${codigo}`);
  const lugar = h('div');
  trocar(raiz,
    h('div.cabeca', h('div', h('h1', { tabindex: -1 }, `Questão de código ${codigo}`),
      h('p', 'Aberta sozinha, fora de cadernos. A resposta dada aqui entra no histórico como “fora de cadernos”.'))),
    lugar);
  const ocultar = { placar: preferencias['ocultar.placar'], assunto: preferencias['ocultar.assunto'], origem: preferencias['ocultar.origem'] };
  const resolucao = montarResolucao({ raiz: lugar, codigo, ocultar, relogio: { pausado: false, porQuestao: new Map() } });
  await resolucao.pronto();
  usarAtalhos(resolucao.atalhos);
  return {
    naoSalvo: resolucao.naoSalvo,
    podeSair: async () => !resolucao.naoSalvo() || confirmar('Sair sem salvar o texto?', 'O texto que você escreveu no painel da questão ainda não foi salvo.', 'Sair sem salvar', { perigo: true }),
    sair: () => resolucao.sair(),
  };
}
