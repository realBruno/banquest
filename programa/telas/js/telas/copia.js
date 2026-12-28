import { acompanhar, andamento, api, avisar, botao, caixa, campo, confirmar, confirmarDigitando, contar, dataHora, h, mostrarErro, noCelular, numero, opcao, tamanho, tentar, trocar } from '../base.js';
import { textoDaSituacao } from '../pecas/aviso-copia.js';
import { escolherNoComputador } from '../pecas/pastas.js';
import { atualizarContas } from '../principal.js';

const ESTADOS = {
  sem_pasta: ['incompleta', 'Sem cópia'], nunca: ['incompleta', 'Nenhuma cópia ainda'], em_dia: ['pronta', 'Em dia'],
  atrasada: ['duvida', 'Atrasada'], falhou: ['incompleta', 'Falhou'], indisponivel: ['incompleta', 'Pasta indisponível'],
};
const NOMES = {
  provas: 'Provas', na_lixeira: 'Provas na lixeira', questoes: 'Questões', respostas: 'Respostas', nos: 'Matérias e assuntos',
  anotacoes: 'Anotações', comentarios: 'Comentários', imagens: 'Imagens', rascunhos: 'Importações pela metade',
  reportes: 'Reportes',
};

export async function abrirCopia(raiz, endereco) {
  endereco.titulo('Cópia de segurança');
  let s;
  let viva = true;
  let ocupado = false;
  // Pela rede de casa, só a situação: configurar, restaurar e exportar ficam no computador (copia-de-seguranca.md).
  const pelaRede = noCelular();

  const situacao = h('section.folha.pilha', { 'aria-label': 'Situação' });
  const automatica = h('section.folha.pilha', { 'aria-label': 'Cópia automática' });
  const restauracao = h('section.folha.pilha', { 'aria-label': 'Restaurar' });

  /** Acompanha um trabalho no lugar indicado. Devolve o resultado, ou undefined se falhou. */
  async function seguir(tarefa, rotulo, lugar) {
    const barra = andamento(rotulo);
    lugar.append(barra.caixa);
    ocupado = true;
    for (const b of raiz.querySelectorAll('[data-ocupa]')) b.disabled = true;
    try {
      return await acompanhar(tarefa, barra.atualizar);
    } catch (erro) {
      if (viva) await mostrarErro(erro);
      return undefined;
    } finally {
      ocupado = false;
      barra.caixa.remove();
      for (const b of raiz.querySelectorAll('[data-ocupa]')) b.disabled = false;
    }
  }

  async function carregar() {
    s = await api('GET', '/api/copia');
    if (!viva) return;
    desenharSituacao();
    if (pelaRede) return;
    desenharAutomatica();
    desenharLista(await api('GET', '/api/copia/lista'));
  }

  // Situação e copiar agora

  function desenharSituacao() {
    const [forma, nome] = ESTADOS[s.estado];
    const boa = s.ultima_boa;
    trocar(situacao,
      h('div.linha.entre', h('h2', 'Situação'), h('span.situacao', { classe: forma, 'data-estado': s.estado },
        h('span.bolha', { classe: { pronta: 'cheia', duvida: 'meia' }[forma] ?? '', 'aria-hidden': 'true' }), nome)),
      h('p', textoDaSituacao(s)),
      s.estado === 'falhou' && s.ultima_falha.fazer && h('p', h('strong', 'O que fazer: '), s.ultima_falha.fazer),
      boa && h('dl.totais', [['Última cópia boa', dataHora(boa.data)], ['Tamanho', tamanho(boa.tamanho)]]
        .map(([r, v]) => h('div', h('dt.apoio', r), h('dd', v)))),
      boa && h('p.apoio.quebravel', 'Arquivo: ', boa.arquivo),
      h('div.linha.so-computador', s.pasta
        ? botao('Copiar agora', () => copiar(), { tipo: 'principal', 'data-ocupa': '1' })
        : botao('Escolher a pasta', escolherPasta, { tipo: 'principal', 'data-ocupa': '1' })));
    if (s.tarefa && !ocupado) seguir(s.tarefa, 'Trabalhando', situacao).then(() => viva && carregar());
  }

  async function copiar() {
    const pedido = await tentar(() => api('POST', '/api/copia'));
    if (!pedido) return;
    const feita = await seguir(pedido.tarefa, 'Copiando', situacao);
    if (!viva) return;
    await carregar();
    atualizarContas();
    if (feita) {
      avisar(`Cópia feita e conferida: ${tamanho(feita.tamanho)}.${feita.apagadas.length ? ` ${contar(feita.apagadas.length, 'cópia antiga foi apagada', 'cópias antigas foram apagadas')}.` : ''}`);
      if (feita.ausentes) avisar(`${contar(feita.ausentes, 'imagem ou arquivo já não estava', 'imagens ou arquivos já não estavam')} no computador e ficou de fora da cópia.`);
    }
    situacao.querySelector('button')?.focus();
  }

  // Cópia automática

  const guardar = (mudancas) => tentar(async () => {
    const tarefa = s.tarefa;
    s = { ...await api('PUT', '/api/copia', mudancas), tarefa };
    return s;
  });

  function desenharAutomatica() {
    const quantas = h('input', { type: 'number', min: 1, max: 365, value: s.guardar });
    quantas.addEventListener('change', async () => {
      if (!await guardar({ guardar: Number(quantas.value) })) quantas.value = s.guardar;
    });
    trocar(automatica, h('h2', 'Cópia automática'),
      h('div.pilha.junta', h('p.rotulo', 'Pasta das cópias'),
        s.pasta ? h('p.quebravel', { id: 'pasta-das-copias' }, s.pasta) : h('p.apoio', 'Nenhuma pasta escolhida. Sem ela, nada é copiado.'),
        h('div.linha', botao(s.pasta ? 'Trocar a pasta' : 'Escolher a pasta', escolherPasta, { 'data-ocupa': '1' }))),
      s.pasta && !s.disponivel && h('div.faixa.falha', h('p', 'Esta pasta não está disponível agora. Se ela fica em um disco externo, ligue o disco.')),
      s.sincronizada && h('div.faixa.atencao', { 'data-sincronizada': '1' }, h('p', `Esta pasta parece ser sincronizada com ${s.sincronizada}. Nesse caso, seus dados saem deste computador.`)),
      s.mesmo_disco && h('div.faixa.atencao', { 'data-mesmo-disco': '1' }, h('p', 'Esta pasta fica no mesmo disco dos seus dados. Se o disco estragar, as cópias se perdem junto. Um disco externo protege mais.')),
      h('fieldset.pilha.junta', h('legend.rotulo', 'Frequência'), h('div.linha',
        [['diaria', 'Todo dia'], ['semanal', 'Toda semana'], ['desligada', 'Desligada']].map(([valor, texto]) => opcao('radio', texto, {
          name: 'frequencia', value: valor, checked: s.frequencia === valor, onchange: () => guardar({ frequencia: valor }),
        }))),
      h('p.apoio', 'A cópia é feita ao abrir o programa, se estiver na hora.')),
      campo('Quantas guardar', quantas, { apoio: 'A mais antiga só é apagada depois que uma nova é feita e conferida.' }),
      opcao('checkbox', 'Incluir os arquivos originais das provas', { checked: s.originais, onchange: (e) => guardar({ originais: e.target.checked }) }, 'As planilhas, e mais tarde os PDFs, que você importou. As imagens das questões entram sempre.'),
      h('p.apoio', 'A cópia não tem senha: quem tiver o arquivo consegue ler suas questões, respostas e anotações. Se a pasta for sincronizada com um serviço da internet, os dados saem deste computador.'));
  }

  async function escolherPasta() {
    const pasta = await escolherNoComputador({
      titulo: 'Onde guardar as cópias?',
      apoio: 'Um disco externo é o lugar mais seguro. Se ele não aparecer abaixo, ligue-o e abra esta janela de novo.',
      inicio: s.disponivel ? s.pasta : '',
    });
    if (!pasta || !await guardar({ pasta })) return;
    desenharSituacao();
    desenharAutomatica();
    desenharLista(await api('GET', '/api/copia/lista'));
    if (s.vazio) { avisar('Pasta escolhida. A primeira cópia é feita quando houver questões.'); atualizarContas(); } else await copiar();
  }

  // Restaurar

  function desenharLista({ copias, anteriores }) {
    const linha = (c, acoes) => {
      const t = c.totais;
      return h('li.linha.entre', { 'data-copia': c.nome, 'data-situacao': c.situacao },
        h('div.pilha.junta',
          h('h3', dataHora(c.data)),
          t ? h('p.apoio', `${contar(t.provas, 'prova', 'provas')}, ${contar(t.questoes, 'questão', 'questões')}, ${contar(t.respostas, 'resposta', 'respostas')} · ${tamanho(c.tamanho)}${c.originais ? '' : ' · sem os arquivos originais'}`) : h('p.apoio.quebravel', `${c.nome} · ${tamanho(c.tamanho)}`),
          c.situacao !== 'boa' && h('p.texto-erro', h('strong', c.situacao === 'danificada' ? 'Danificada. ' : 'De versão mais nova. '), c.motivo)),
        h('div.linha', c.situacao === 'boa' && botao('Restaurar', () => restaurar(c.arquivo), { 'data-ocupa': '1', 'aria-label': `Restaurar a cópia de ${dataHora(c.data)}` }), acoes));
    };
    trocar(restauracao, h('h2', 'Restaurar'),
      h('p.apoio', 'Restaurar troca tudo o que está no programa pelo que está na cópia. Antes, o programa guarda uma cópia do estado atual.'),
      !s.pasta ? null
        : copias.length ? h('ul.lista', { 'aria-label': 'Cópias na pasta' }, copias.map((c) => linha(c)))
          : h('p', s.disponivel ? 'Nenhuma cópia na pasta escolhida.' : 'A pasta não está disponível agora.'),
      h('div.linha', botao('Escolher outro arquivo', escolherArquivo, { 'data-ocupa': '1' })),
      anteriores.length > 0 && h('div.pilha.junta', h('h3', 'Guardadas antes de uma restauração'),
        h('p.apoio', 'Servem para voltar atrás. Ficam neste computador até você apagar, e não contam no limite.'),
        h('ul.lista', { 'aria-label': 'Guardadas antes de uma restauração' }, anteriores.map((c) => linha(c, botao('Apagar', () => apagarAnterior(c), { tipo: 'perigo', 'aria-label': `Apagar a cópia guardada ${dataHora(c.data)}` }))))));
    if (ocupado) for (const b of restauracao.querySelectorAll('[data-ocupa]')) b.disabled = true;
  }

  async function apagarAnterior(c) {
    if (!await confirmar('Apagar esta cópia?', 'Ela serve para desfazer uma restauração. Não dá para recuperar depois.', 'Apagar', { perigo: true })) return;
    if (!await tentar(() => api('DELETE', `/api/copia/anteriores/${encodeURIComponent(c.nome)}`))) return;
    desenharLista(await api('GET', '/api/copia/lista'));
    restauracao.querySelector('button')?.focus();
    avisar('Cópia apagada.');
  }

  async function escolherArquivo() {
    const arquivo = await escolherNoComputador({ titulo: 'Escolher uma cópia', apoio: 'As cópias são arquivos .zip com nome “copia-de-estudo” e a data.', inicio: s.disponivel ? s.pasta : '', arquivos: true });
    if (arquivo) await restaurar(arquivo);
  }

  function comparacao(r) {
    const linhas = Object.keys(NOMES).filter((c) => r.atuais[c] || r.da_copia[c]);
    const semPerda = !r.frase;
    return [
      h('p', `Cópia de ${dataHora(r.data)}.`),
      h('table', h('thead', h('tr', h('th', { scope: 'col' }, ''), h('th.numeros', { scope: 'col' }, 'Agora'), h('th.numeros', { scope: 'col' }, 'Na cópia'))),
        h('tbody', linhas.map((c) => h('tr', h('th', { scope: 'row' }, NOMES[c]), h('td.numeros', numero(r.atuais[c])), h('td.numeros', numero(r.da_copia[c])))))),
      semPerda
        ? h('p', 'Nenhum item será perdido. Mudanças feitas depois da cópia, como edições e classificações, voltam ao que eram.')
        : h('p', h('strong.texto-erro', { 'data-perdas': '1' }, `${r.frase} ${Object.values(r.perdas).reduce((a, b) => a + b) === 1 ? 'será perdida' : 'serão perdidas'}`), ', porque não estão na cópia. Edições e classificações feitas depois dela também voltam ao que eram.'),
      !r.originais && h('p.apoio', 'Esta cópia foi feita sem os arquivos originais das provas.'),
      r.ausentes > 0 && h('p.apoio', `Quando a cópia foi feita, ${contar(r.ausentes, 'arquivo já faltava', 'arquivos já faltavam')}.`),
      h('p.apoio', 'O estado atual fica guardado em uma cópia, para você poder voltar atrás.'),
    ];
  }

  async function restaurar(arquivo) {
    const pedido = await tentar(() => api('POST', '/api/copia/preparar', { arquivo }));
    if (!pedido) return;
    const r = await seguir(pedido.tarefa, 'Conferindo a cópia', restauracao);
    if (!viva) return;
    if (!r) { desenharLista(await api('GET', '/api/copia/lista')); return; }
    const confirmacao = await confirmarDigitando({ titulo: 'Restaurar esta cópia?', corpo: comparacao(r), palavra: r.palavra, texto: 'Restaurar' });
    if (!confirmacao) return;
    const troca = await tentar(() => api('POST', '/api/copia/restaurar', { id: r.id, confirmacao, informado: r.perdas }));
    if (!troca) return;
    await trocarTudo(troca.tarefa);
  }

  /** Durante a troca, ninguém usa o programa: a caixa não fecha até acabar. */
  async function trocarTudo(tarefa) {
    const barra = andamento('Restaurando');
    let pronto = false;
    let resultado;
    await caixa({
      titulo: 'Restaurando a cópia',
      corpo: [h('p', 'Espere terminar. O programa volta a funcionar em seguida.'), barra.caixa],
      acoes: [],
      aoAbrir: (janela, fechar) => {
        janela.addEventListener('cancel', (e) => { if (!pronto) e.preventDefault(); });
        janela.tabIndex = -1;
        janela.focus();
        acompanhar(tarefa, barra.atualizar).then((r) => { resultado = r; }, (erro) => { resultado = erro; }).then(() => { pronto = true; fechar(true); });
      },
    });
    if (resultado instanceof Error) { await mostrarErro(resultado); await carregar(); return; }
    const t = resultado.totais;
    await caixa({
      titulo: 'Cópia restaurada',
      corpo: [h('p', `Agora o programa tem ${contar(t.provas, 'prova', 'provas')}, ${contar(t.questoes, 'questão', 'questões')} e ${contar(t.respostas, 'resposta', 'respostas')}.`),
        h('p', 'Para voltar ao que era antes, restaure a cópia que aparece em “Guardadas antes de uma restauração”.')],
      acoes: [{ texto: 'Continuar', tipo: 'principal', valor: true }],
    });
    // Tema, letra e tudo o mais podem ter mudado.
    location.reload();
  }

  // Exportar

  const oQue = { questoes: true, respostas: true };
  const exportando = h('div');
  const exportacao = h('section.folha.pilha', { 'aria-label': 'Exportar para planilha' }, h('h2', 'Exportar para planilha'),
    h('p.apoio', 'Gera um arquivo .xlsx, que abre no LibreOffice, no Excel e em outros programas. Serve para usar os dados fora daqui. Não substitui a cópia, porque não traz as imagens.'),
    h('fieldset.pilha.junta', h('legend.rotulo', 'O que incluir'),
      opcao('checkbox', 'Questões, com a classificação', { checked: true, onchange: (e) => { oQue.questoes = e.target.checked; } }, 'Uma linha por questão.'),
      opcao('checkbox', 'Histórico de respostas', { checked: true, onchange: (e) => { oQue.respostas = e.target.checked; } }, 'Uma linha por resposta.')),
    exportando, h('div.linha', botao('Exportar', exportar, { id: 'exportar' })));

  async function exportar() {
    const pedido = await tentar(() => api('POST', '/api/exportacao', oQue));
    if (!pedido) return;
    const feita = await seguir(pedido.tarefa, 'Exportando', exportando);
    if (!feita || !viva) return;
    const ligacao = h('a', { href: '/api/exportacao', download: '' });
    document.body.append(ligacao);
    ligacao.click();
    ligacao.remove();
    avisar('Planilha pronta, na pasta de downloads.');
    exportacao.querySelector('#exportar').focus();
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/preferencias' }, 'Preferências')), h('h1', 'Cópia de segurança'),
      h('p', 'Nada sai deste computador sozinho. Por isso, a cópia é a única proteção contra um defeito nele.'))),
    h('div.partes', { classe: pelaRede ? 'pelo-celular' : '' }, situacao,
      h(pelaRede ? 'p.apoio' : 'p.apoio.so-estreita', { 'data-so-situacao': '' }, 'No celular aparece só a situação. Para configurar, restaurar ou exportar, use o computador.'),
      !pelaRede && h('div.so-computador.partes', automatica, restauracao, exportacao)));
  await carregar();
  return { sair: () => { viva = false; } };
}
