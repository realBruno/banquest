// A árvore na tela: serve para organizar, para escolher um destino e para classificar.

import { h, normalizar, questoes, trocar } from '../base.js';

const SETA = '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2.5 0.8 7.8 5 2.5 9.2z" fill="currentColor"/></svg>';
const MAXIMO_NA_BUSCA = 100;

/** Os nós como vieram do programa, com os atalhos para percorrer. */
export class Mapa {
  constructor(nos, ordem = 'usuario') {
    this.ordem = ordem;
    this.por = new Map(nos.map((n) => [n.id, n]));
    this.filhos = new Map();
    for (const n of nos) {
      if (!this.filhos.has(n.pai)) this.filhos.set(n.pai, []);
      this.filhos.get(n.pai).push(n);
      n.busca = normalizar(n.nome);
    }
    const compara = ordem === 'alfabetica'
      ? (a, b) => a.nome.localeCompare(b.nome, 'pt-BR', { numeric: true })
      : (a, b) => a.ordem - b.ordem || a.id - b.id;
    for (const lista of this.filhos.values()) lista.sort(compara);
  }

  dentroDe(id) { return this.filhos.get(id) ?? []; }

  acima(id) {
    const lista = [];
    for (let n = this.por.get(this.por.get(id)?.pai); n; n = this.por.get(n.pai)) lista.unshift(n);
    return lista;
  }

  /** Muda o total do nó e de todos os de cima. */
  contar(id, quantas) {
    for (let n = this.por.get(id); n; n = this.por.get(n.pai)) n.total += quantas;
  }

  /** Nomes da matéria até o nó, como "Direito › Atos". */
  caminho(id) {
    const n = this.por.get(id);
    return n ? [...this.acima(id), n].map((x) => x.nome).join(' › ') : '';
  }

  ramo(id) { return [id, ...this.dentroDe(id).flatMap((f) => this.ramo(f.id))]; }

  /** Acha trechos, sem contar acentos e maiúsculas, na ordem da árvore. */
  buscar(texto) {
    const procurado = normalizar(texto);
    const achados = [];
    const olhar = (pai) => {
      for (const n of this.dentroDe(pai)) {
        if (n.busca.includes(procurado)) achados.push(n);
        olhar(n.id);
      }
    };
    olhar(null);
    // Quem começa com o texto digitado vem antes.
    return achados.sort((a, b) => b.busca.startsWith(procurado) - a.busca.startsWith(procurado));
  }
}

/**
 * Lista em forma de árvore.
 * - `controle`: campo de busca que comanda a lista com as setas, sem perder o foco.
 *   Sem ele, cada nó recebe o foco.
 * - `aoEscolher(nó)`: Enter ou clique. `aoMarcar(nó)`: o destaque mudou.
 * - `impedidos`: nós que aparecem, mas não podem ser escolhidos.
 * - `topo`: texto de uma opção antes de todas, que vale como "nenhum nó".
 */
export class Lista {
  constructor({ mapa, rotulo, controle, aoEscolher, aoMarcar, impedidos = new Set(), topo, aoCriar, aoSoltar }) {
    Object.assign(this, { mapa, controle, aoEscolher, aoMarcar, impedidos, topo, aoCriar, aoSoltar });
    this.abertos = new Set();
    this.marcado = undefined;
    this.consulta = '';
    this.base = `arvore-${Math.random().toString(36).slice(2, 8)}`;
    this.lista = h('div.arvore', { role: 'tree', 'aria-label': rotulo, id: this.base });
    this.recado = h('div.pilha.junta', { hidden: true });
    this.conta = h('p.so-leitor', { role: 'status' });
    this.raiz = h('div', this.lista, this.recado, this.conta);
    this.lista.addEventListener('click', (e) => this.clicar(e));
    (controle ?? this.lista).addEventListener('keydown', (e) => this.tecla(e));
    if (controle) {
      controle.setAttribute('role', 'combobox');
      controle.setAttribute('aria-expanded', 'true');
      controle.setAttribute('aria-controls', this.base);
      controle.setAttribute('aria-autocomplete', 'list');
      controle.setAttribute('autocomplete', 'off');
      controle.addEventListener('input', () => this.buscar(controle.value));
    }
    if (aoSoltar) this.permitirArrastar();
    this.desenhar();
  }

  trocarMapa(mapa) {
    this.mapa = mapa;
    this.desenhar();
  }

  buscar(texto) {
    this.consulta = texto.trim();
    this.marcado = undefined;
    this.desenhar();
    // O foco fica onde a pessoa digita: o primeiro resultado ganha só o destaque.
    if (this.consulta) this.marcar(this.visiveis.find((v) => !this.impedidos.has(v.id))?.id, false);
  }

  /** Abre os níveis acima e marca o nó. */
  mostrar(id, focar = false) {
    for (const n of this.mapa.acima(id)) this.abertos.add(n.id);
    this.marcado = id;
    this.desenhar();
    this.marcar(id, focar);
  }

  /** Abre o nó e os de cima, sem marcar nenhum. */
  abrirEm(id) {
    for (const n of this.mapa.acima(id)) this.abertos.add(n.id);
    this.abertos.add(id);
    this.desenhar();
    this.elemento(id)?.scrollIntoView({ block: 'nearest' });
  }

  listar() {
    if (this.consulta) {
      const achados = this.mapa.buscar(this.consulta);
      this.achados = achados.length;
      return achados.slice(0, MAXIMO_NA_BUSCA).map((n) => ({ id: n.id, n, nivel: 1 }));
    }
    const lista = this.topo ? [{ id: null, nivel: 1 }] : [];
    const descer = (pai, nivel) => {
      const irmaos = this.mapa.dentroDe(pai);
      irmaos.forEach((n, i) => {
        lista.push({ id: n.id, n, nivel, posicao: i + 1, de: irmaos.length });
        if (this.abertos.has(n.id)) descer(n.id, nivel + 1);
      });
    };
    descer(null, 1);
    return lista;
  }

  desenhar() {
    this.visiveis = this.listar();
    if (!this.visiveis.some((v) => v.id === this.marcado)) {
      this.marcado = this.controle ? undefined : this.visiveis[0]?.id;
    }
    trocar(this.lista, this.visiveis.map((v) => this.item(v)));
    this.lista.hidden = !this.visiveis.length;
    const semAchar = this.consulta && !this.visiveis.length;
    this.recado.hidden = !semAchar && !(this.consulta && this.achados > MAXIMO_NA_BUSCA);
    if (semAchar) {
      trocar(this.recado, h('p', `Nada com “${this.consulta}”.`),
        this.aoCriar && h('div', h('button.botao', { type: 'button', onclick: () => this.aoCriar(this.consulta) }, `Criar “${this.consulta}”`)));
    } else if (!this.recado.hidden) trocar(this.recado, h('p.apoio', `Mostrando ${MAXIMO_NA_BUSCA} de ${this.achados}. Digite mais para reduzir.`));
    const aviso = this.consulta ? (this.achados === 1 ? '1 encontrado' : `${this.achados} encontrados`) : '';
    if (this.conta.textContent !== aviso) this.conta.textContent = aviso;
    this.apontar();
  }

  item(v) {
    if (v.id === null) {
      return h('div', { role: 'treeitem', id: `${this.base}-topo`, 'data-id': '', 'aria-level': 1, 'aria-selected': String(this.marcado === null), tabindex: this.controle ? undefined : -1 },
        h('div.no', h('span.seta'), h('span.nome', this.topo)));
    }
    const { n } = v;
    const temFilhos = !this.consulta && this.mapa.dentroDe(n.id).length > 0;
    const aberto = this.abertos.has(n.id);
    const acima = this.consulta ? this.mapa.acima(n.id).map((x) => x.nome).join(' › ') : '';
    const item = h('div', {
      role: 'treeitem',
      id: `${this.base}-${n.id}`,
      'data-id': n.id,
      'aria-level': v.nivel,
      'aria-posinset': v.posicao,
      'aria-setsize': v.de,
      'aria-expanded': temFilhos ? String(aberto) : undefined,
      'aria-selected': String(this.marcado === n.id),
      'aria-disabled': this.impedidos.has(n.id) ? 'true' : undefined,
      'aria-label': `${n.nome}${acima ? `, em ${acima}` : ''}, ${questoes(n.total)}`,
      tabindex: this.controle ? undefined : (this.marcado === n.id ? 0 : -1),
      draggable: this.aoSoltar && !this.consulta ? 'true' : undefined,
    });
    const linha = h('div.no');
    linha.style.paddingLeft = `${(v.nivel - 1) * 1.35 + 0.25}rem`;
    const seta = h('span.seta', { 'data-seta': temFilhos });
    if (temFilhos) seta.innerHTML = SETA;
    linha.append(seta, h('span.nome', n.nome, acima && h('span.apoio', { classe: 'nivel' }, acima)), h('span.conta', n.total ? n.total.toLocaleString('pt-BR') : ''));
    item.append(linha);
    return item;
  }

  elemento(id) { return document.getElementById(`${this.base}-${id === null ? 'topo' : id}`) ?? [...this.lista.children].find((e) => e.dataset.id === String(id ?? '')); }

  apontar() {
    if (!this.controle) return;
    if (this.marcado === undefined) this.controle.removeAttribute('aria-activedescendant');
    else this.controle.setAttribute('aria-activedescendant', `${this.base}-${this.marcado === null ? 'topo' : this.marcado}`);
  }

  marcar(id, focar = !this.controle) {
    if (id === undefined) return;
    for (const e of this.lista.querySelectorAll('[aria-selected="true"]')) {
      e.setAttribute('aria-selected', 'false');
      if (!this.controle) e.tabIndex = -1;
    }
    this.marcado = id;
    const e = this.elemento(id);
    if (e) {
      e.setAttribute('aria-selected', 'true');
      if (!this.controle) e.tabIndex = 0;
      if (focar && !this.controle) e.focus({ preventScroll: true });
      e.scrollIntoView({ block: 'nearest' });
    }
    this.apontar();
    this.aoMarcar?.(id === null ? null : this.mapa.por.get(id));
  }

  abrirOuFechar(id, abrir) {
    if (abrir) this.abertos.add(id); else this.abertos.delete(id);
    const tinhaFoco = this.lista.contains(document.activeElement);
    this.desenhar();
    this.marcar(id, tinhaFoco);
  }

  clicar(e) {
    const item = e.target.closest('[role="treeitem"]');
    if (!item) return;
    const id = item.dataset.id === '' ? null : Number(item.dataset.id);
    if (e.target.closest('[data-seta]') && item.hasAttribute('aria-expanded')) {
      this.abrirOuFechar(id, !this.abertos.has(id));
      return;
    }
    if (item.getAttribute('aria-disabled') === 'true') return;
    this.marcar(id);
    if (this.controle) this.escolher();
  }

  escolher() {
    if (this.marcado === undefined || this.impedidos.has(this.marcado)) return;
    this.aoEscolher?.(this.marcado === null ? null : this.mapa.por.get(this.marcado));
  }

  tecla(e) {
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    const onde = this.visiveis.findIndex((v) => v.id === this.marcado);
    const atual = this.visiveis[onde];
    const ir = (i) => { const v = this.visiveis[i]; if (v) this.marcar(v.id); };
    // Com texto digitado no campo, as setas laterais são do campo.
    const lateral = !this.controle || !this.controle.value;
    switch (e.key) {
      case 'ArrowDown': ir(Math.min(onde + 1, this.visiveis.length - 1)); break;
      case 'ArrowUp': ir(Math.max(onde - 1, 0)); break;
      case 'Home': if (this.controle) return; ir(0); break;
      case 'End': if (this.controle) return; ir(this.visiveis.length - 1); break;
      case 'ArrowRight':
        if (!lateral || !atual?.n || this.consulta) return;
        if (!this.mapa.dentroDe(atual.id).length) break;
        if (!this.abertos.has(atual.id)) this.abrirOuFechar(atual.id, true); else ir(onde + 1);
        break;
      case 'ArrowLeft':
        if (!lateral || !atual?.n || this.consulta) return;
        if (this.abertos.has(atual.id)) this.abrirOuFechar(atual.id, false);
        else if (atual.n.pai !== null) this.marcar(atual.n.pai);
        break;
      case 'Enter':
        if (this.marcado !== undefined) this.escolher();
        else if (this.consulta && !this.visiveis.length && this.aoCriar) this.aoCriar(this.consulta);
        else if (!this.controle) return;
        break;
      default: return;
    }
    e.preventDefault();
    e.stopPropagation();
  }

  permitirArrastar() {
    let levando = null;
    const alvo = (e) => e.target.closest?.('[role="treeitem"]');
    const limpar = () => this.lista.querySelectorAll('.alvo').forEach((x) => x.classList.remove('alvo'));
    const pode = (id) => levando !== null && !this.mapa.ramo(levando).includes(id) && this.mapa.por.get(levando)?.pai !== id;
    this.lista.addEventListener('dragstart', (e) => {
      levando = Number(alvo(e).dataset.id);
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', this.mapa.por.get(levando).nome);
    });
    this.lista.addEventListener('dragover', (e) => {
      const item = alvo(e);
      limpar();
      if (item && pode(Number(item.dataset.id))) { e.preventDefault(); item.firstChild.classList.add('alvo'); }
    });
    this.lista.addEventListener('dragend', () => { limpar(); levando = null; });
    this.lista.addEventListener('drop', (e) => {
      const item = alvo(e);
      limpar();
      if (!item || !pode(Number(item.dataset.id))) return;
      e.preventDefault();
      const id = levando;
      levando = null;
      this.aoSoltar(id, Number(item.dataset.id));
    });
  }
}

/** Campo de busca com a árvore embaixo. Digitar busca, as setas andam e Enter escolhe. */
export function seletor({ rotulo = 'Buscar na árvore', altura = '22rem', ...opcoes }) {
  const entrada = h('input', { type: 'text', placeholder: 'Digite parte do nome' });
  const lista = new Lista({ ...opcoes, rotulo: 'Matérias e assuntos', controle: entrada });
  entrada.id = `${lista.base}-busca`;
  const rolagem = h('div.rolagem', lista.raiz);
  rolagem.style.maxHeight = altura;
  return { caixa: h('div.pilha.junta', h('label.rotulo', { for: entrada.id }, rotulo), entrada, rolagem), entrada, lista };
}
