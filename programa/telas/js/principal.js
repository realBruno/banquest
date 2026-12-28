// Menu, navegação entre telas e aviso de aparelho que pede acesso.

import './fila.js'; // envia as respostas guardadas no aparelho quando a conexão volta
import { api, avisar, caixa, h, mostrarErro, numero, trocar, usarAtalhos, atalhosDaTela, ErroDoPrograma } from './base.js';
import { icone } from './icones.js';
import { acompanharRolagem, voltarPara } from './rolagem.js';

// `menu` diz em que grupo do menu a tela aparece. O ícone tem o mesmo nome da tela.
const TELAS = {
  inicio: { titulo: 'Início', arquivo: 'inicio', menu: 'estudar' },
  cadernos: { titulo: 'Cadernos', arquivo: 'cadernos', menu: 'estudar', conta: 'cadernos' },
  filtro: { titulo: 'Filtro de questões', arquivo: 'filtro', menu: 'estudar' },
  busca: { titulo: 'Busca', arquivo: 'busca', menu: 'estudar' },
  revisao: { titulo: 'Revisão', arquivo: 'revisao', menu: 'estudar', conta: 'revisar_hoje' },
  simulados: { titulo: 'Simulados', arquivo: 'simulados', menu: 'estudar', conta: 'simulado_aberto' },
  estatisticas: { titulo: 'Estatísticas', arquivo: 'estatisticas', menu: 'estudar' },
  'raio-x': { titulo: 'Raio-X da banca', arquivo: 'raio-x', menu: 'estudar' },
  importar: { titulo: 'Importar', arquivo: 'importar', menu: 'banco', conta: 'rascunhos' },
  provas: { titulo: 'Provas', arquivo: 'provas', menu: 'banco' },
  arvore: { titulo: 'Matérias e assuntos', arquivo: 'arvore', menu: 'banco' },
  classificar: { titulo: 'Classificar', arquivo: 'classificar', menu: 'banco', conta: 'sem_materia' },
  reportadas: { titulo: 'Questões reportadas', arquivo: 'reportadas', menu: 'banco', conta: 'reportadas', icone: 'reporte' },
  lixeira: { titulo: 'Lixeira', arquivo: 'lixeira', menu: 'geral', conta: 'lixeira' },
  preferencias: { titulo: 'Preferências', arquivo: 'preferencias', menu: 'geral' },
  questao: { titulo: 'Questão', arquivo: 'questao', dentroDe: 'provas' },
  caderno: { titulo: 'Caderno', arquivo: 'caderno', dentroDe: 'cadernos' },
  resolver: { titulo: 'Questão', arquivo: 'resolver', dentroDe: 'provas' },
};

const NOME = document.title;
const raiz = document.getElementById('conteudo');
const menu = document.getElementById('menu');
const abrirMenu = document.getElementById('abrir-menu');

let atual = null;
let vez = 0;
let enderecoAtual = location.hash;

function lerEndereco() {
  const [caminho, consulta = ''] = location.hash.replace(/^#\/?/, '').split('?');
  const [nome, ...partes] = caminho.split('/').filter(Boolean);
  return { nome: TELAS[nome] ? nome : 'inicio', partes, consulta: new URLSearchParams(consulta) };
}

async function navegar() {
  const minha = ++vez;
  const rolagem = history.state?.rolagem; // ao voltar pelo navegador, a página fica onde estava
  const destino = lerEndereco();
  const tela = TELAS[destino.nome];
  // A tela pode pedir para ficar (a série do filtro avisa antes de encerrar, D13).
  if (atual?.podeSair && location.hash !== enderecoAtual) {
    let pode = true;
    try { pode = await atual.podeSair(); } catch (erro) { mostrarErro(erro); }
    if (minha !== vez) return;
    if (!pode) { history.replaceState(null, '', enderecoAtual || '#/'); return; }
  }
  if (atual?.sair) {
    try { await atual.sair(); } catch (erro) { mostrarErro(erro); }
  }
  if (minha !== vez) return;
  enderecoAtual = location.hash;
  atual = null;
  usarAtalhos([]);
  document.querySelectorAll('[data-da-tela]').forEach((aviso) => aviso.remove());
  fecharMenu();
  marcarMenu(tela.dentroDe ?? destino.nome);
  const pagina = h('div', { 'data-tela': destino.nome });
  let titulo = tela.titulo;
  raiz.setAttribute('aria-busy', 'true'); // a tela anterior fica até a nova estar pronta; se demorar, uma faixa no alto avisa
  try {
    const modulo = await import(`./telas/${tela.arquivo}.js`);
    const aberta = await modulo.abrir(pagina, { ...destino, titulo: (t) => { titulo = t; } });
    if (minha !== vez) { aberta?.sair?.(); return; }
    atual = aberta ?? null;
  } catch (erro) {
    if (minha !== vez) return;
    // No celular, a tela pode não carregar por falta de conexão ou porque o aparelho foi removido da
    // lista no computador. Nesse caso, a conferência abaixo leva de volta à página do pedido.
    const doCelular = document.documentElement.dataset.onde === 'rede' && !(erro instanceof ErroDoPrograma);
    if (doCelular) api('GET', '/api/estado', undefined, { quieto: true }).catch(() => {});
    trocar(pagina, h('h1', 'Não foi possível abrir esta página'),
      h('p', erro instanceof ErroDoPrograma ? `${erro.erro.houve} ${erro.erro.fazer}`
        : doCelular ? 'Sem conexão com o computador. Confira se este aparelho está na rede de casa e tente de novo.'
          : 'Houve um erro inesperado. Abra a página de novo.'));
    if (!(erro instanceof ErroDoPrograma) && !doCelular) console.error(erro);
  }
  trocar(raiz, pagina);
  raiz.removeAttribute('aria-busy');
  document.title = `${titulo} · ${NOME}`;
  raiz.style.minHeight = '';
  window.scrollTo(0, 0);
  if (atual?.aoMostrar) atual.aoMostrar();
  else if (minha > 1) { // na abertura, o foco fica no começo, antes do atalho para o conteúdo
    const cabeca = raiz.querySelector('h1');
    if (cabeca) { cabeca.tabIndex = -1; cabeca.focus({ preventScroll: true }); }
  }
  if (rolagem?.y) voltarPara(rolagem, () => minha === vez);
  atualizarContas();
  if (minha === 1) setTimeout(adiantarTelas, 400);
}

/** Com a primeira tela já à vista, carrega o código das outras: abrir cada uma não espera mais por ele. */
function adiantarTelas() {
  for (const { arquivo } of Object.values(TELAS)) import(`./telas/${arquivo}.js`).catch(() => {});
}

function desenharMenu() {
  const item = ([nome, t]) => h('li', h('a', { href: `#/${nome}`, 'data-item': nome },
    icone(t.icone ?? nome), h('span.nome-do-item', t.titulo), t.conta && h('span.conta', { 'data-conta': t.conta, hidden: true })));
  const grupos = [['estudar', ''], ['banco', 'Banco de questões'], ['geral', '']];
  trocar(document.getElementById('menu-itens'), grupos.map(([grupo, titulo]) => h('li.grupo-do-menu', { classe: `do-${grupo}` },
    titulo && h('p.titulo-do-grupo', { id: `menu-${grupo}` }, titulo),
    h('ul', { 'aria-labelledby': titulo ? `menu-${grupo}` : undefined }, Object.entries(TELAS).filter(([, t]) => t.menu === grupo).map(item)))));
}

function marcarMenu(nome) {
  for (const item of menu.querySelectorAll('[data-item]')) {
    if (item.dataset.item === nome) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  }
}

/** Atualiza os números do menu. As telas chamam depois de mudar alguma coisa. */
export async function atualizarContas() {
  try {
    const { totais, copia_precisa_de_atencao: alerta, celular_ligado: celularLigado } = await api('GET', '/api/estado', undefined, { quieto: true });
    acompanharPedidos(celularLigado);
    for (const conta of menu.querySelectorAll('[data-conta]')) {
      const valor = totais[conta.dataset.conta];
      conta.textContent = numero(valor);
      conta.hidden = !valor;
    }
    const daCopia = menu.querySelector('[data-item="preferencias"]');
    daCopia.querySelector('.alerta')?.remove();
    if (alerta) daCopia.append(h('span.alerta', h('span', { 'aria-hidden': 'true' }, '!'), h('span.so-leitor', 'a cópia de segurança precisa de atenção')));
  } catch { /* o próximo pedido da tela mostra o erro */ }
}

function fecharMenu() {
  menu.classList.remove('aberto');
  abrirMenu.setAttribute('aria-expanded', 'false');
}

abrirMenu.addEventListener('click', () => {
  const aberto = menu.classList.toggle('aberto');
  abrirMenu.setAttribute('aria-expanded', String(aberto));
  if (aberto) menu.querySelector('#menu-itens a').focus();
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && menu.classList.contains('aberto')) { fecharMenu(); abrirMenu.focus(); }
  const digitando = e.target instanceof HTMLElement && e.target.matches('input, textarea, select');
  if (e.key === '?' && !digitando && !document.querySelector('dialog[open]')) { e.preventDefault(); mostrarAtalhos(); }
});
// Os menus "Mais" fecham com um clique fora deles ou com Esc.
const menusAbertos = () => [...document.querySelectorAll('details.mais-acoes[open]')];
document.addEventListener('pointerdown', (e) => { for (const m of menusAbertos()) if (!m.contains(e.target)) m.open = false; });
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || document.querySelector('dialog[open]')) return;
  const [aberto] = menusAbertos();
  if (!aberto) return;
  aberto.open = false;
  aberto.querySelector('summary').focus();
  e.stopPropagation();
}, true);
document.getElementById('pular').addEventListener('click', (e) => { e.preventDefault(); raiz.focus(); });

export function mostrarAtalhos() {
  const nomes = { arrowup: '↑', arrowdown: '↓', enter: 'Enter', delete: 'Delete' };
  const escrever = (t) => t.split('+').map((p) => nomes[p.toLowerCase()] ?? (p.length > 1 ? p[0].toUpperCase() + p.slice(1) : p.toUpperCase())).join(' + ');
  const desta = atalhosDaTela().filter((a) => a.nome);
  caixa({
    titulo: 'Atalhos de teclado',
    corpo: h('table', h('tbody',
      [...desta.map((a) => [a.mostrar ?? escrever(a.tecla), a.nome]), ['?', 'Mostrar esta lista'], ['Esc', 'Fechar a caixa aberta']]
        .map(([tecla, nome]) => h('tr', h('td', h('kbd', tecla)), h('td', nome))))),
    acoes: [{ texto: 'Fechar', tipo: 'principal', valor: 'ok' }],
  });
}

/** Abre de novo a mesma tela, com os dados atuais. */
export const recarregar = () => navegar();

window.addEventListener('hashchange', navegar);
acompanharRolagem(() => raiz.firstElementChild?.dataset.tela === lerEndereco().nome && !raiz.hasAttribute('aria-busy'));
window.addEventListener('beforeunload', (e) => {
  if (atual?.naoSalvo?.()) e.preventDefault();
  else atual?.sair?.();
});

// Com o acesso pelo celular ligado, o computador pergunta de tempos em tempos se um aparelho pediu para
// entrar, e o aparelho confere se continua autorizado. Com "Não" marcado, nada é perguntado.
let perguntando = null;
let pedidosDeAcesso = 0;
const contato = async () => {
  try {
    const r = await api('POST', '/api/contato', {}, { quieto: true });
    const agora = r.pedidos_de_acesso ?? 0;
    if (agora > pedidosDeAcesso && !document.querySelector('[data-celular] [data-pedidos]')?.isConnected) {
      avisar('Um aparelho pediu acesso ao programa. Para autorizar, abra Preferências, Celular.', {
        acao: () => { location.hash = '#/preferencias'; }, rotulo: 'Abrir', unico: 'pedido-de-acesso', tempo: 30000,
      });
    }
    pedidosDeAcesso = agora;
  } catch { /* sem conexão: a próxima volta tenta de novo */ }
};

function acompanharPedidos(ligado) {
  if (ligado === (perguntando !== null)) return;
  clearInterval(perguntando);
  perguntando = ligado ? setInterval(contato, document.documentElement.dataset.onde === 'rede' ? 10000 : 5000) : null;
  pedidosDeAcesso = 0;
  if (ligado) contato();
}

document.getElementById('abrir-menu').prepend(icone('menu'));
desenharMenu();
navegar();
