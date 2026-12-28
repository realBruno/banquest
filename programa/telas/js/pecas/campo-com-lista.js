// Campo para digitar ou escolher: a lista mostra o que existe e encolhe enquanto se digita. Escolher na
// lista vale o nome inteiro; digitar e teclar Enter vale o trecho.

import { h, novoId, numero, trocar } from '../base.js';
import { icone } from '../icones.js';

/** `pedir(trecho)`: devolve { total, nomes: [{ nome, provas }] }. `aoMudar(valor, exato)`: a escolha mudou. */
export function campoComLista({ rotulo, valor = '', exato = false, dica, pedir, aoMudar }) {
  const id = novoId();
  let atual = { valor, exato };
  let opcoes = [];
  let marcada = -1;
  let vez = 0;
  let relogio = null;
  const entrada = h('input', {
    type: 'text', id, value: valor, placeholder: dica, autocomplete: 'off', role: 'combobox', 'aria-expanded': 'false', 'aria-controls': `${id}-lista`, 'aria-autocomplete': 'list',
  });
  const lista = h('ul', { id: `${id}-lista`, role: 'listbox', 'aria-label': 'Opções' });
  const resto = h('p.apoio');
  const caixa = h('div.lista-de-opcoes', { hidden: true }, lista, resto);
  const abrirBotao = h('button.abrir-lista', { type: 'button', tabindex: -1, 'aria-label': 'Abrir a lista', onclick: () => { if (caixa.hidden) { entrada.focus(); abrir(true); } else fechar(); } }, icone('proxima'));
  // Clicar na lista não tira o foco do campo.
  for (const el of [caixa, abrirBotao]) el.addEventListener('mousedown', (e) => e.preventDefault());

  async function abrir(tudo = false) {
    const minha = ++vez;
    let r;
    try { r = await pedir(tudo ? '' : entrada.value.trim()); } catch { return; }
    if (minha !== vez || document.activeElement !== entrada) return;
    opcoes = r.nomes;
    marcada = tudo ? opcoes.findIndex((o) => atual.exato && o.nome === atual.valor) : -1;
    trocar(lista, opcoes.map((o, i) => h('li', { role: 'option', id: `${id}-${i}`, 'aria-selected': 'false', onclick: () => escolher(i) },
      h('span', o.nome), h('span.apoio', `${numero(o.provas)} ${o.provas === 1 ? 'prova' : 'provas'}`))));
    resto.textContent = !r.total ? 'Nada com este nome.' : r.total > opcoes.length ? `Mostrando ${opcoes.length} de ${numero(r.total)}. Digite para reduzir.` : '';
    resto.hidden = !resto.textContent;
    caixa.hidden = false;
    entrada.setAttribute('aria-expanded', 'true');
    destacar(marcada);
  }

  function fechar() {
    vez += 1;
    clearTimeout(relogio);
    caixa.hidden = true;
    marcada = -1;
    entrada.setAttribute('aria-expanded', 'false');
    entrada.removeAttribute('aria-activedescendant');
  }

  function destacar(i) {
    marcada = i;
    [...lista.children].forEach((li, n) => li.setAttribute('aria-selected', String(n === i)));
    if (i < 0) { entrada.removeAttribute('aria-activedescendant'); return; }
    entrada.setAttribute('aria-activedescendant', `${id}-${i}`);
    lista.children[i]?.scrollIntoView({ block: 'nearest' });
  }

  function mudar(novo, inteiro) {
    fechar();
    entrada.value = novo;
    if (novo === atual.valor && inteiro === atual.exato) return;
    atual = { valor: novo, exato: inteiro };
    aoMudar(novo, inteiro);
  }
  const escolher = (i) => mudar(opcoes[i].nome, true);
  /** O texto digitado vale; se ninguém mexeu no que foi escolhido na lista, a escolha continua. */
  const usarOTexto = () => { const texto = entrada.value.trim(); mudar(texto, atual.exato && texto === atual.valor); };

  entrada.addEventListener('input', () => { clearTimeout(relogio); relogio = setTimeout(() => abrir(), 120); });
  entrada.addEventListener('click', () => { if (caixa.hidden) abrir(true); });
  entrada.addEventListener('blur', usarOTexto);
  entrada.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (caixa.hidden) { abrir(!entrada.value.trim() || atual.valor === entrada.value); return; }
      if (opcoes.length) destacar((marcada + (e.key === 'ArrowDown' ? 1 : -1) + opcoes.length + (marcada < 0 && e.key === 'ArrowUp' ? 1 : 0)) % opcoes.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (!caixa.hidden && marcada >= 0) escolher(marcada); else usarOTexto();
    } else if (e.key === 'Escape' && !caixa.hidden) { e.preventDefault(); e.stopPropagation(); fechar(); }
  });
  return h('div.campo', h('label', { for: id }, rotulo), h('div.campo-com-lista', entrada, abrirBotao, caixa));
}
