// Andar pelas pastas do computador, para escolher uma pasta ou um arquivo de cópia.

import { api, botao, caixa, campo, h, tamanho, tentar, trocar } from '../base.js';

/**
 * Devolve o caminho escolhido, ou null.
 * Com `arquivos`, a escolha é um arquivo .zip; sem, é a pasta aberta.
 */
export function escolherNoComputador({ titulo, apoio, inicio = '', arquivos = false }) {
  let aberta = null;
  const atalhos = h('div.linha', { role: 'group', 'aria-label': 'Lugares' });
  const onde = h('p.caminho-da-pasta', { role: 'status' });
  const lista = h('ul.pastas');
  const nova = h('div');

  async function abrir(caminho, focar = true) {
    const r = await tentar(() => api('GET', `/api/pastas?caminho=${encodeURIComponent(caminho)}${arquivos ? '&arquivos=1' : ''}`));
    if (!r) return;
    aberta = r;
    trocar(atalhos, r.atalhos.map((a) => botao(a.nome, () => abrir(a.caminho), { tipo: 'pequeno', 'aria-pressed': String(a.caminho === r.caminho) })));
    trocar(onde, h('span.apoio', 'Pasta aberta: '), h('strong', r.caminho));
    const item = (texto, acao, atributos = {}) => h('li', h('button.item-de-pasta', { type: 'button', onclick: acao, ...atributos }, texto));
    trocar(lista,
      r.acima && item('↑ Subir um nível', () => abrir(r.acima)),
      r.pastas.map((p) => item([h('span', { 'aria-hidden': 'true' }, '▸ '), p.nome], () => abrir(p.caminho), { 'aria-label': `Abrir a pasta ${p.nome}` })),
      r.arquivos.map((a) => item([h('strong', a.nome), h('span.conta', tamanho(a.tamanho))], () => escolher(a.caminho), { 'data-arquivo': a.nome })),
      !r.pastas.length && !r.arquivos.length && h('li.apoio', arquivos ? 'Nenhuma pasta nem arquivo .zip aqui.' : 'Nenhuma pasta dentro desta.'));
    const usar = lista.closest('dialog')?.querySelector('[data-acao="usar"]');
    if (usar) usar.disabled = !r.gravavel;
    trocar(nova, !arquivos && r.gravavel && botao('Nova pasta aqui', pedirNome, { tipo: 'pequeno' }), !arquivos && !r.gravavel && h('p.texto-duvida', 'O programa não consegue gravar nesta pasta.'));
    if (focar) lista.querySelector('button')?.focus();
  }

  let escolher = () => {};

  function pedirNome() {
    const nome = h('input', { type: 'text', maxlength: 100 });
    const criar = async () => {
      const r = await tentar(() => api('POST', '/api/pastas', { dentro: aberta.caminho, nome: nome.value }));
      if (r) await abrir(r.caminho);
    };
    nome.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); criar(); } });
    trocar(nova, campo('Nome da nova pasta', nome), h('div.linha', botao('Criar pasta', criar, { tipo: 'pequeno' })));
    nome.focus();
  }

  return caixa({
    titulo,
    largo: true,
    corpo: (fechar) => {
      escolher = fechar;
      return [apoio && h('p', apoio), atalhos, onde, h('div.rolagem.lista-de-pastas', lista), nova];
    },
    acoes: [{ texto: 'Cancelar', valor: null },
      !arquivos && { texto: 'Usar esta pasta', tipo: 'principal', valor: 'usar', disabled: true, antes: () => aberta.caminho }].filter(Boolean),
    aoAbrir: async () => {
      await abrir(inicio);
      if (!aberta && inicio) await abrir('');
    },
  });
}
