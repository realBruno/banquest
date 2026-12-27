// Escolher a pasta (ou subpasta) de um caderno, e um caderno dentro dela.

import { api, campo, h } from '../base.js';

/**
 * Lista de pastas e subpastas. `semSugerir`: começa sem escolha (restaurar não sugere a pasta original).
 * Devolve { campo, lista, ler }.
 */
export async function campoDePasta({ rotulo = 'Pasta', valor, semSugerir = false, aoMudar } = {}) {
  const { pastas, inicial } = await api('GET', '/api/cadernos/destinos');
  const escolhida = semSugerir ? '' : String(valor ?? inicial);
  const lista = h('select', { onchange: () => aoMudar?.(lista.value) },
    semSugerir && h('option', { value: '' }, 'Escolha uma pasta'),
    pastas.map((p) => [
      h('option', { value: p.id, selected: String(p.id) === escolhida }, p.nome),
      p.dentro.map((s) => h('option', { value: s.id, selected: String(s.id) === escolhida }, `${p.nome} › ${s.nome}`)),
    ]));
  return { campo: campo(rotulo, lista), lista, ler: () => (lista.value ? Number(lista.value) : null) };
}

/** Pasta e caderno, para adicionar uma questão a um caderno. Devolve { caixa, ler, pronto }. */
export async function campoDeCaderno({ fora, aoMudar } = {}) {
  const pasta = await campoDePasta({ semSugerir: true, aoMudar: () => carregar() });
  const lista = h('select', { disabled: true, onchange: () => aoMudar?.() }, h('option', { value: '' }, 'Escolha primeiro a pasta'));
  async function carregar() {
    lista.replaceChildren(h('option', { value: '' }, 'Carregando…'));
    lista.disabled = true;
    aoMudar?.();
    const id = pasta.ler();
    if (!id) { lista.replaceChildren(h('option', { value: '' }, 'Escolha primeiro a pasta')); return; }
    const r = await api('GET', `/api/cadernos/pastas/${id}`);
    const cadernos = r.cadernos.filter((c) => c.id !== fora);
    lista.replaceChildren(
      h('option', { value: '' }, cadernos.length ? 'Escolha um caderno' : 'Esta pasta não tem cadernos'),
      cadernos.map((c) => h('option', { value: c.id }, c.nome)));
    lista.disabled = !cadernos.length;
    aoMudar?.();
  }
  return {
    caixa: h('div.pilha', pasta.campo, campo('Caderno', lista)),
    ler: () => (lista.value ? Number(lista.value) : null),
  };
}
