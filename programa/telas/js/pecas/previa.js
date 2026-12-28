// Prévia de um resultado (filtro, busca ou revisão): uma questão por vez, igual à do caderno, com
// Anterior e Próxima. A resposta dada aqui vale de verdade e entra como "fora de cadernos".

import { api, confirmar, h, tentar, trocar } from '../base.js';
import { guardarLugar, lugarGuardado } from '../lugares.js';
import { porNoAlto } from '../rolagem.js';
import { montarResolucao } from './resolver.js';

/**
 * `pedir(pedido)`: devolve { total, posicao, codigo } para { posicao } ou { vizinha_de, sentido }.
 * `aoContar(r)`: chamado a cada resposta do programa, para a página atualizar o total.
 * `aoTrocar()`: outra questão foi aberta (as teclas de resolver mudam com ela).
 * `lembrarEm()`: o nome desta lista. A questão aberta fica guardada com ele, e `retomar` volta a ela.
 * `responderEm` e `aoResponder` vão para a resolução (a sessão de revisão responde no próprio endereço).
 */
export function montarPrevia({ pedir, aoContar, aoTrocar, rotulo = 'Prévia do resultado', responderEm = null, aoResponder = null, lembrarEm = null }) {
  const raiz = h('section.previa-do-filtro', { 'aria-label': rotulo });
  let atual = null; // { total, posicao, codigo }
  let resolucao = null;
  let vez = 0;
  let preferencias = null;

  async function mostrar(r, minha) {
    aoContar?.(r);
    if (!r.codigo) { resolucao?.sair(); resolucao = null; atual = r; raiz.replaceChildren(); return false; }
    preferencias ??= (await api('GET', '/api/estado', undefined, { quieto: true })).preferencias;
    if (minha !== vez) return false; // a página já pediu outra coisa (ou limpou a prévia)
    const ocultar = { placar: preferencias['ocultar.placar'], assunto: preferencias['ocultar.assunto'], origem: preferencias['ocultar.origem'] };
    const area = h('div');
    const nova = montarResolucao({
      raiz: area, codigo: r.codigo, ocultar, relogio: { pausado: false, porQuestao: new Map() }, responderEm, aoResponder,
      vizinhas: { posicao: r.posicao, total: r.total, andar: (s) => tentar(() => andar(s)), irPara: (n) => tentar(() => ir(n)) },
    });
    // A questão que está na tela só sai quando a nova está pronta: a página não encolhe nem pula.
    await nova.pronto();
    if (minha !== vez) { nova.sair(); return false; }
    resolucao?.sair();
    resolucao = nova;
    atual = r;
    trocar(raiz, area);
    if (lembrarEm) guardarLugar(lembrarEm(), r.codigo);
    aoTrocar?.();
    return true;
  }

  async function pedirEMostrar(pedido) {
    const minha = ++vez;
    const r = await pedir(pedido);
    return minha === vez && mostrar(r, minha);
  }

  const abrir = (n = 0) => pedirEMostrar({ posicao: n });

  /** Abre a questão em que a pessoa parou nesta lista ou, se não houver, a primeira. */
  function retomar() {
    const codigo = lembrarEm && lugarGuardado(lembrarEm());
    return codigo ? pedirEMostrar({ vizinha_de: codigo, sentido: 0 }) : abrir(0);
  }

  const podeTrocar = async () => !resolucao?.naoSalvo()
    || Boolean(await confirmar('Sair sem salvar o texto?', 'O texto que você escreveu na questão ainda não foi salvo.', 'Sair sem salvar', { perigo: true }));

  // A questão nova aparece do começo, no alto da janela, pronta para ler.
  function mostrarDoComeco() {
    porNoAlto(raiz);
    raiz.querySelector('article')?.focus({ preventScroll: true });
  }

  async function andar(sentido) {
    if (!atual?.codigo || !await podeTrocar()) return;
    const alvo = atual.posicao + sentido;
    if (alvo < 0 || alvo >= atual.total) return;
    if (await pedirEMostrar({ vizinha_de: atual.codigo, sentido })) mostrarDoComeco();
  }

  async function ir(n) {
    if (await podeTrocar() && await abrir(n)) mostrarDoComeco();
  }

  // As teclas de resolver só valem com o foco dentro da prévia: digitar em outro lugar da página não
  // marca alternativa sem querer.
  const dentro = () => raiz.contains(document.activeElement);
  const atalhos = () => (resolucao?.atalhos ?? []).map((a) => ({ ...a, quando: (e) => dentro() && (!a.quando || a.quando(e)) }));

  return {
    raiz,
    abrir,
    retomar,
    atalhos,
    limpar: () => { ++vez; resolucao?.sair(); resolucao = null; atual = null; raiz.replaceChildren(); },
    sair: () => { ++vez; resolucao?.sair(); },
  };
}
