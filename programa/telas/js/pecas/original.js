// Página original do PDF ao lado da conferência: o trecho de origem destacado e o recorte.

import { api, botao, h, tentar, trocar } from '../base.js';

const LARGURA = 1400; // pixels da imagem da página; a tela a reduz para caber
const ZOOM = [100, 150, 200, 300]; // largura da página, em % da coluna

/**
 * - `base`: endereço da importação.
 * - `arquivo`: { paginas, tamanhos, nome } do PDF da prova.
 * - `aoRecortar(imagem)`: recebe a imagem recortada e devolve o nome do campo em que ela entrou.
 * - `campoEscolhido()`: o nome do campo que vai receber o próximo recorte.
 */
export function painelOriginal({ base, arquivo, aoRecortar, campoEscolhido }) {
  let pagina = 0;
  let destaques = [];
  let recortando = false;
  let inicio = null;
  let zoom = 0; // posição em ZOOM

  const imagem = h('img.pagina-original', { alt: '', draggable: 'false' });
  const camada = h('div.destaques', { 'aria-hidden': 'true' });
  const selecao = h('div.selecao-do-recorte', { hidden: true });
  const folha = h('div.folha-original', imagem, camada, selecao);
  const rolagem = h('div.rolagem-original', { tabindex: 0, 'aria-label': 'Página original' }, folha);
  const qual = h('span.apoio', { role: 'status', 'aria-live': 'polite' });
  const destino = h('p.apoio.destino-do-recorte');
  const anterior = botao('‹', () => ir(pagina - 1), { tipo: 'pequeno', 'aria-label': 'Página anterior' });
  const seguinte = botao('›', () => ir(pagina + 1), { tipo: 'pequeno', 'aria-label': 'Próxima página' });
  const recortar = botao('Recortar', () => modoDeRecorte(!recortando), { tipo: 'pequeno', 'aria-pressed': 'false', title: 'Arraste sobre a página para recortar uma figura' });
  const abrirPdf = h('a.botao.pequeno.discreto', { href: `${base}/arquivos/prova`, target: '_blank', rel: 'noopener' }, 'Abrir o PDF');
  const menos = botao('−', () => aproximar(-1), { tipo: 'pequeno', 'aria-label': 'Diminuir a página' });
  const mais = botao('+', () => aproximar(1), { tipo: 'pequeno', 'aria-label': 'Aumentar a página' });
  const tamanhoAtual = h('span.apoio', { 'aria-live': 'polite' }, '100%');

  function aproximar(passo) {
    const antes = rolagem.scrollTop / Math.max(1, rolagem.scrollHeight);
    zoom = Math.min(Math.max(0, zoom + passo), ZOOM.length - 1);
    folha.style.width = `${ZOOM[zoom]}%`;
    tamanhoAtual.textContent = `${ZOOM[zoom]}%`;
    menos.disabled = zoom === 0;
    mais.disabled = zoom === ZOOM.length - 1;
    rolagem.scrollTop = antes * rolagem.scrollHeight;
  }
  menos.disabled = true;

  const tamanho = (n) => arquivo.tamanhos?.[n - 1] ?? arquivo.tamanhos?.[0] ?? [595, 842];
  const porCento = (valor, total) => `${(100 * valor) / total}%`;

  function posicionar(elemento, x0, y0, x1, y1) {
    const [largura, altura] = tamanho(pagina);
    elemento.style.left = porCento(Math.max(0, x0 - 3), largura);
    elemento.style.top = porCento(Math.max(0, y0 - 3), altura);
    elemento.style.width = porCento(x1 - x0 + 6, largura);
    elemento.style.height = porCento(y1 - y0 + 6, altura);
  }

  function desenharDestaques() {
    trocar(camada, destaques.filter((d) => d.pagina === pagina).map((d) => {
      const marca = h('div.destaque', { classe: d.texto ? 'do-texto' : '' });
      posicionar(marca, d.x0, d.y0, d.x1, d.y1);
      return marca;
    }));
  }

  function rolarAoTrecho() {
    const primeiro = camada.querySelector('.destaque:not(.do-texto)') ?? camada.querySelector('.destaque');
    if (!primeiro) return;
    rolagem.scrollTo({ top: Math.max(0, primeiro.offsetTop - 24), left: Math.max(0, primeiro.offsetLeft - 24), behavior: 'auto' });
  }

  function ir(n, { rolar = false } = {}) {
    const nova = Math.min(Math.max(1, n), arquivo.paginas);
    if (nova !== pagina) {
      pagina = nova;
      const [largura, altura] = tamanho(pagina);
      folha.style.aspectRatio = `${largura} / ${altura}`;
      imagem.src = `${base}/paginas/prova/${pagina}?largura=${LARGURA}`;
    }
    qual.textContent = `Página ${pagina} de ${arquivo.paginas}`;
    anterior.disabled = pagina <= 1;
    seguinte.disabled = pagina >= arquivo.paginas;
    desenharDestaques();
    if (rolar) requestAnimationFrame(rolarAoTrecho);
  }

  function mostrarDestino() {
    destino.textContent = recortando
      ? `Arraste sobre a página. O recorte entra em: ${campoEscolhido()}. Para mudar, clique no campo do editor.`
      : '';
  }

  function modoDeRecorte(ligar) {
    recortando = ligar;
    recortar.setAttribute('aria-pressed', String(ligar));
    folha.classList.toggle('recortando', ligar);
    selecao.hidden = true;
    mostrarDestino();
  }

  // O recorte, com o mouse ou o dedo. Quem não usa o mouse insere um arquivo de imagem pelo campo.
  const ponto = (e) => {
    const caixa = folha.getBoundingClientRect();
    const [largura, altura] = tamanho(pagina);
    return [
      Math.min(Math.max(0, ((e.clientX - caixa.left) / caixa.width) * largura), largura),
      Math.min(Math.max(0, ((e.clientY - caixa.top) / caixa.height) * altura), altura),
    ];
  };
  folha.addEventListener('pointerdown', (e) => {
    if (!recortando || e.button !== 0) return;
    e.preventDefault();
    folha.setPointerCapture(e.pointerId);
    inicio = ponto(e);
    selecao.hidden = false;
    posicionar(selecao, ...inicio, ...inicio);
  });
  folha.addEventListener('pointermove', (e) => {
    if (!inicio) return;
    const [x, y] = ponto(e);
    posicionar(selecao, Math.min(inicio[0], x) + 3, Math.min(inicio[1], y) + 3, Math.max(inicio[0], x) - 3, Math.max(inicio[1], y) - 3);
  });
  folha.addEventListener('pointerup', async (e) => {
    if (!inicio) return;
    const [x, y] = ponto(e);
    const retangulo = [inicio[0], inicio[1], x, y];
    inicio = null;
    if (Math.abs(retangulo[2] - retangulo[0]) < 4 || Math.abs(retangulo[3] - retangulo[1]) < 4) { selecao.hidden = true; return; }
    const feita = await tentar(() => api('POST', `${base}/recorte`, { papel: 'prova', pagina, retangulo }));
    selecao.hidden = true;
    if (!feita) return;
    const onde = aoRecortar(feita);
    modoDeRecorte(false);
    destino.textContent = `A figura entrou em: ${onde}.`;
  });
  folha.addEventListener('pointercancel', () => { inicio = null; selecao.hidden = true; });
  rolagem.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && recortando) { e.stopPropagation(); modoDeRecorte(false); }
    if (e.key === 'PageDown' && e.altKey) { e.preventDefault(); ir(pagina + 1); }
    if (e.key === 'PageUp' && e.altKey) { e.preventDefault(); ir(pagina - 1); }
  });

  const caixa = h('div.pilha.junta.painel-original',
    h('div.linha.entre.barra-do-original', h('div.linha', anterior, qual, seguinte), h('div.linha', menos, tamanhoAtual, mais, recortar, abrirPdf)),
    destino, rolagem);
  ir(1);

  return {
    caixa,
    /** Leva a página ao trecho de origem e o destaca. */
    mostrar(origem = [], doTexto = []) {
      destaques = [...origem, ...doTexto.map((d) => ({ ...d, texto: true }))];
      const primeiro = origem[0] ?? doTexto[0];
      if (primeiro) ir(primeiro.pagina, { rolar: true }); else desenharDestaques();
    },
    atualizarDestino: mostrarDestino,
    get pagina() { return pagina; },
  };
}
