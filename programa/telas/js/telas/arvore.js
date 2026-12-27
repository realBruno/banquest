import { api, avisar, botao, caixa, campo, confirmar, contar, emOrdem, h, questoes, tentar, trocar, usarAtalhos } from '../base.js';
import { Lista, Mapa, seletor } from '../pecas/arvore.js';

export async function abrir(raiz, endereco) {
  if (endereco.partes[0]) {
    const { abrirAssunto } = await import('./assunto.js');
    return abrirAssunto(raiz, endereco);
  }

  // As mudanças podem ser desfeitas enquanto esta página estiver aberta.
  const sessao = crypto.randomUUID();
  let { nos, ordem } = await api('GET', '/api/arvore');
  let mapa = new Mapa(nos, ordem);
  let marcado = null;
  const feitas = [];
  const naVez = emOrdem();

  const busca = h('input', { type: 'search', placeholder: 'Digite parte do nome' });
  const lista = new Lista({
    mapa,
    rotulo: 'Matérias e assuntos',
    aoMarcar: (n) => { marcado = n; desenharPainel(); },
    aoEscolher: (n) => { location.hash = `#/arvore/${n.id}`; },
    aoCriar: (nome) => novo(null, nome),
    aoSoltar: (id, destino) => mudar(`${id}/mover`, { destino }),
  });
  const painel = h('section.folha.pilha', { 'aria-label': 'Nó escolhido' });
  const vazia = h('div.vazio',
    h('h2', 'A árvore está vazia'),
    h('p', 'Matérias e assuntos organizam as questões. Os nomes e a divisão são seus: use os dos editais que você estuda.'),
    h('div.linha', botao('Criar a primeira matéria', () => novo(null), { tipo: 'principal' }), botao('Colar uma árvore', () => colar(null))));
  const cheia = h('div.duas-colunas', h('section.folha.pilha', campo('Buscar matéria ou assunto', busca), lista.raiz), painel);
  const desfazerBotao = botao('Desfazer', () => desfazer(), { tecla: 'Ctrl Z', atalho: 'Control+Z' });
  const ordemBotao = botao('Ordem alfabética', trocarOrdem, { 'aria-pressed': String(ordem === 'alfabetica') });

  function aplicar(resposta, focar) {
    nos = resposta.nos;
    mapa = new Mapa(nos, ordem);
    if (marcado && !mapa.por.has(marcado.id)) marcado = null;
    lista.mapa = mapa;
    if (focar && mapa.por.has(focar)) {
      if (busca.value) { busca.value = ''; lista.consulta = ''; }
      lista.mostrar(focar, true);
    } else {
      lista.desenhar();
      marcado = mapa.por.get(lista.marcado) ?? null;
    }
    desenhar();
  }

  function desenhar() {
    vazia.hidden = nos.length > 0;
    cheia.hidden = nos.length === 0;
    desfazerBotao.disabled = !feitas.length;
    desfazerBotao.title = feitas.length ? feitas.at(-1) : 'Nada para desfazer';
    desenharPainel();
  }

  const mudar = (caminho, corpo, focar) => naVez(async () => {
    const resposta = await api('POST', `/api/arvore/${caminho}`.replace(/\/$/, ''), { ...corpo, sessao }).catch((erro) => { lista.desenhar(); throw erro; });
    if (resposta.descricao) feitas.push(resposta.descricao);
    aplicar(resposta, focar ?? resposta.no);
    return resposta;
  });

  const desfazer = () => tentar(() => naVez(async () => {
    if (!feitas.length) return;
    const resposta = await api('POST', '/api/arvore/desfazer', { sessao });
    feitas.pop();
    aplicar(resposta);
    avisar(`Desfeito: ${resposta.descricao}.`);
  }));

  async function trocarOrdem() {
    const nova = ordem === 'alfabetica' ? 'usuario' : 'alfabetica';
    if (!await tentar(() => api('PUT', '/api/preferencias', { ordem_arvore: nova }))) return;
    ordem = nova;
    ordemBotao.setAttribute('aria-pressed', String(ordem === 'alfabetica'));
    aplicar({ nos });
  }

  function desenharPainel() {
    if (!marcado) { trocar(painel, h('p.apoio', 'Escolha uma matéria ou um assunto para ver os comandos.')); return; }
    const n = marcado;
    const dentro = mapa.ramo(n.id).length - 1;
    const irmaos = mapa.dentroDe(n.pai);
    const livre = ordem === 'usuario' && !lista.consulta;
    trocar(painel,
      h('div', h('p.apoio', mapa.acima(n.id).map((x) => x.nome).join(' › ') || 'Matéria'), h('h2', n.nome)),
      h('p', `${questoes(n.total)}${dentro && n.proprias && n.total !== n.proprias ? `, das quais ${n.proprias.toLocaleString('pt-BR')} direto aqui` : ''}${dentro ? ` · ${contar(dentro, 'assunto dentro', 'assuntos dentro')}` : ''}`),
      h('a.botao', { href: `#/arvore/${n.id}` }, 'Abrir a página, com a nota'),
      h('div.comandos',
        botao('Novo assunto aqui', () => novo(n), { tecla: 'N' }),
        botao('Colar dentro', () => colar(n)),
        botao('Renomear', () => renomear(n), { tecla: 'F2', atalho: 'F2' }),
        botao('Mover', () => mover(n), { tecla: 'M' }),
        botao('Unir a outro', () => unir(n), { tecla: 'U' }),
        botao('Excluir', () => excluir(n), { tipo: 'perigo', tecla: 'Del', atalho: 'Delete' }),
        botao('Subir', () => ordenar(n, -1), { tecla: 'Alt ↑', atalho: 'Alt+ArrowUp', disabled: !livre || irmaos[0] === n }),
        botao('Descer', () => ordenar(n, 1), { tecla: 'Alt ↓', atalho: 'Alt+ArrowDown', disabled: !livre || irmaos.at(-1) === n })),
      !livre && h('p.apoio', 'Para mudar a ordem, saia da busca e da ordem alfabética.'));
  }

  const ordenar = (n, passo) => { if (ordem === 'usuario' && !lista.consulta) tentar(() => mudar(`${n.id}/ordem`, { passo }, n.id)); };

  function pedirNome(titulo, valor, texto, gravar) {
    const entrada = h('input', { type: 'text', value: valor, maxlength: 300 });
    return caixa({
      titulo,
      corpo: campo('Nome', entrada),
      acoes: [{ texto: 'Cancelar', valor: null }, { texto, tipo: 'principal', antes: async () => { await gravar(entrada.value); return true; } }],
      aoAbrir: () => { entrada.focus(); entrada.select(); },
    });
  }

  async function novo(pai, nome = '') {
    let criado;
    const feito = await pedirNome(pai ? `Novo assunto em “${pai.nome}”` : 'Nova matéria', nome, 'Criar', async (valor) => {
      criado = (await mudar('', { nome: valor, pai: pai?.id ?? null })).no;
    });
    if (feito) lista.mostrar(criado, true);
  }

  const renomear = async (n) => {
    if (await pedirNome(`Renomear “${n.nome}”`, n.nome, 'Renomear', (nome) => mudar(`${n.id}/renomear`, { nome }))) lista.mostrar(n.id, true);
  };

  function escolherDestino({ titulo, apoio, impedidos, topo, aoEscolher }) {
    return caixa({
      titulo,
      corpo: (fechar) => {
        const s = seletor({ mapa, impedidos, topo, aoEscolher: async (d) => { if (await tentar(async () => { await aoEscolher(d); return true; })) fechar('feito'); } });
        return [h('p', apoio), s.caixa];
      },
      acoes: [{ texto: 'Cancelar', valor: null }],
      aoAbrir: (janela) => janela.querySelector('input').focus(),
    });
  }

  async function mover(n) {
    const feito = await escolherDestino({
      titulo: `Mover “${n.nome}”`,
      apoio: 'Escolha onde ele vai ficar. Os assuntos de dentro e as questões vão junto.',
      impedidos: new Set(mapa.ramo(n.id)),
      topo: 'Nenhum: vira matéria',
      aoEscolher: (d) => mudar(`${n.id}/mover`, { destino: d?.id ?? null }),
    });
    if (feito) lista.mostrar(n.id, true);
  }

  async function unir(n) {
    let destino = null;
    const escolheu = await escolherDestino({
      titulo: `Unir “${n.nome}” a outro`,
      apoio: `“${n.nome}” deixa de existir. Questões, assuntos de dentro e nota passam para o destino.`,
      impedidos: new Set(mapa.ramo(n.id)),
      aoEscolher: async (d) => { destino = d; },
    });
    if (!escolheu) return;
    const [de, para] = await Promise.all([n, destino].map((x) => api('GET', `/api/arvore/${x.id}/impacto`)));
    const feito = await confirmar('Unir os dois?', [
      `“${de.nome}”: ${questoes(de.questoes)}${de.assuntos ? `, ${contar(de.assuntos, 'assunto dentro', 'assuntos dentro')}` : ''}${de.notas ? ', com nota' : ''}.`,
      `“${para.nome}”: ${questoes(para.questoes)}.`,
      `Fica só “${para.nome}”, com ${questoes(somar(n, destino))}.`,
    ], 'Unir');
    if (feito && await tentar(() => mudar(`${n.id}/unir`, { destino: destino.id }))) lista.mostrar(destino.id, true);
  }

  // Se o destino já contém o nó, as questões dele já estão no total.
  const somar = (n, destino) => (mapa.ramo(destino.id).includes(n.id) ? destino.total : destino.total + n.total);

  async function excluir(n) {
    const i = await tentar(() => api('GET', `/api/arvore/${n.id}/impacto`));
    if (!i) return;
    const feito = await confirmar(`Excluir “${n.nome}”?`, [
      i.questoes ? `${questoes(i.questoes)} ${i.questoes === 1 ? 'volta' : 'voltam'} à fila de classificação. As respostas continuam guardadas.` : 'Nenhuma questão é afetada.',
      i.assuntos ? `${contar(i.assuntos, 'assunto que está dentro também será excluído', 'assuntos que estão dentro também serão excluídos')}.` : null,
      i.na_lixeira ? `${questoes(i.na_lixeira)} de provas que estão na lixeira também ${i.na_lixeira === 1 ? 'perde' : 'perdem'} a classificação.` : null,
      i.notas ? `${contar(i.notas, 'nota será apagada', 'notas serão apagadas')}.` : null,
      'Dá para desfazer enquanto esta página estiver aberta.',
    ].filter(Boolean), 'Excluir', { perigo: true });
    if (feito) await tentar(() => mudar(`${n.id}/excluir`, {}, n.pai));
  }

  async function colar(pai) {
    const texto = h('textarea', { rows: 12, spellcheck: 'false', placeholder: 'Direito Administrativo\n    Atos administrativos\n        Anulação e revogação\n    Licitações' });
    const previa = h('div', { role: 'status' });
    let pedido = 0;
    let relogio;
    async function mostrar() {
      const minha = ++pedido;
      if (!texto.value.trim()) { trocar(previa, h('p.apoio', 'A prévia aparece aqui.')); return; }
      const p = await api('POST', '/api/arvore/colar/previa', { texto: texto.value, pai: pai?.id ?? null }).catch((erro) => erro);
      if (minha !== pedido) return;
      if (p instanceof Error) { trocar(previa, h('p.texto-erro', p.message)); return; }
      trocar(previa, h('p', h('strong', contar(p.novos, 'matéria ou assunto novo', 'matérias e assuntos novos')), p.aproveitados ? `, ${contar(p.aproveitados, 'já existe e será aproveitado', 'já existem e serão aproveitados')}` : ''),
        h('ul.previa', p.linhas.map((l) => {
          const item = h('li', { 'data-nivel': l.nivel }, l.nome, l.situacao !== 'novo' && h('span.apoio', ' (já existe)'));
          item.style.paddingLeft = `${l.nivel * 1.35}rem`;
          return item;
        })));
    }
    texto.addEventListener('input', () => { clearTimeout(relogio); relogio = setTimeout(mostrar, 250); });
    let resposta = null;
    await caixa({
      titulo: pai ? `Colar dentro de “${pai.nome}”` : 'Colar uma árvore',
      largo: true,
      corpo: [h('div.grade',
        campo('Texto', texto, { apoio: 'Uma linha para cada matéria ou assunto. O nível vem do recuo (espaços ou tabulação) ou da numeração, como 1, 1.1 e 1.1.1.' }),
        h('div.pilha.junta', h('p.rotulo', 'Prévia'), h('div.rolagem.previa-caixa', previa)))],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Criar', tipo: 'principal',
        antes: async () => { resposta = await mudar('colar', { texto: texto.value, pai: pai?.id ?? null }); return true; },
      }],
      aoAbrir: () => { mostrar(); texto.focus(); },
    });
    if (!resposta) return;
    avisar(`${contar(resposta.criados, 'matéria ou assunto criado', 'matérias e assuntos criados')}${resposta.aproveitados ? `, ${contar(resposta.aproveitados, 'aproveitado', 'aproveitados')}` : ''}.`);
    if (pai) lista.mostrar(pai.id, true);
  }

  busca.addEventListener('input', () => {
    lista.buscar(busca.value);
    marcado = mapa.por.get(lista.marcado) ?? null;
    desenharPainel();
  });
  busca.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); lista.lista.querySelector('[tabindex="0"]')?.focus(); }
  });

  const comNo = (acao) => () => { if (marcado) acao(marcado); };
  usarAtalhos([
    { tecla: 'ctrl+z', nome: 'Desfazer a última mudança', acao: () => desfazer(), quando: (e) => !e.target.matches('input, textarea') },
    { tecla: 'n', nome: 'Novo assunto dentro do escolhido', acao: comNo(novo) },
    { tecla: 'f2', nome: 'Renomear', acao: comNo(renomear) },
    { tecla: 'm', nome: 'Mover', acao: comNo(mover) },
    { tecla: 'u', nome: 'Unir a outro', acao: comNo(unir) },
    { tecla: 'delete', nome: 'Excluir', acao: comNo(excluir) },
    { tecla: 'alt+arrowup', nome: 'Subir na ordem', acao: comNo((n) => ordenar(n, -1)) },
    { tecla: 'alt+arrowdown', nome: 'Descer na ordem', acao: comNo((n) => ordenar(n, 1)) },
  ]);

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Matérias e assuntos'), h('p', 'As setas andam pela árvore, e Enter abre a página do assunto.')),
      h('div.linha', botao('Nova matéria', () => novo(null), { tipo: 'principal' }), botao('Colar árvore', () => colar(null)), ordemBotao, desfazerBotao)),
    h('div.faixa.atencao.so-estreita', h('p', 'Esta tela é pequena para reorganizar a árvore. Funciona, mas no computador fica mais fácil.')),
    vazia, cheia);
  marcado = mapa.por.get(lista.marcado) ?? null;
  desenhar();
  return undefined;
}
