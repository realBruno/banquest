import { acompanhar, andamento, api, avisar, botao, caixa, campo, confirmar, contar, dataHora, h, mostrarErro, numero, questoes, tamanho, tentar, trocar } from '../base.js';
import { formularioDaProva } from '../pecas/dados-da-prova.js';
import { atualizarContas, recarregar } from '../principal.js';

const CAMINHOS = { pdf: 'PDF', planilha: 'Planilha', digitacao: 'Digitação', propria: 'Questão própria' };

export async function abrir(raiz, endereco) {
  const [id, parte] = endereco.partes;
  if (id === 'lote') return (await import('./lote.js')).abrirLote(raiz, endereco);
  if (!id) {
    const caminho = endereco.consulta.get('caminho');
    if (caminho in CAMINHOS && caminho !== 'propria') return abrirDados(raiz, caminho, Number(endereco.consulta.get('prova')) || null);
    return abrirInicio(raiz);
  }
  if (parte === 'resumo') return (await import('./resumo.js')).abrirResumo(raiz, endereco);
  const imp = await api('GET', `/api/importacoes/${id}`);
  if (!imp.lida) return imp.caminho === 'pdf' ? abrirPdf(raiz, imp) : abrirArquivo(raiz, imp);
  return (await import('./conferencia.js')).abrirConferencia(raiz, endereco, imp);
}

export async function comecarPropria() {
  const criada = await tentar(() => api('POST', '/api/importacoes', { caminho: 'propria' }));
  if (criada) location.hash = `#/importar/${criada.id}`;
}

async function abrirInicio(raiz) {
  const rascunhos = h('div.secao');
  const caminho = (titulo, texto, ...acoes) => h('li.linha.entre', h('div.pilha.junta', h('h3', titulo), h('p.apoio', texto)), h('div.linha', acoes));

  async function carregar() {
    const { importacoes } = await api('GET', '/api/importacoes');
    trocar(rascunhos, importacoes.length > 0 && h('section.folha.largura-leitura', h('h2', 'Continuar de onde parou'),
      h('ul.lista', importacoes.map((i) => {
        const nome = i.caminho === 'propria' ? 'Questões próprias' : i.dados.nome;
        return h('li.linha.entre',
          h('div.pilha.junta', h('h3', nome),
            h('p.apoio', [CAMINHOS[i.caminho], i.dados.orgao, i.dados.ano].filter(Boolean).join(' · '), i.destino ? ' · completando uma prova gravada' : ''),
            h('p.apoio', i.lida ? `${numero(i.confirmadas)} de ${questoes(i.questoes)} ${i.confirmadas === 1 ? 'confirmada' : 'confirmadas'}. ` : i.caminho === 'pdf' ? 'O PDF ainda não foi lido. ' : 'A planilha ainda não foi escolhida. ', `Mudou ${dataHora(i.alterada_em)}.`)),
          h('div.linha', h('a.botao.principal', { href: `#/importar/${i.id}`, 'aria-label': `Continuar ${nome}` }, 'Continuar'),
            botao('Descartar', () => descartar(i, nome), { 'aria-label': `Descartar ${nome}` })));
      }))));
  }

  async function descartar(i, nome) {
    if (!await confirmar(`Descartar “${nome}”?`, `O rascunho com ${questoes(i.questoes)} será apagado. O que já foi gravado no programa não muda.`, 'Descartar', { perigo: true })) return;
    if (!await tentar(() => api('DELETE', `/api/importacoes/${i.id}`))) return;
    await carregar();
    raiz.querySelector('h1').focus();
    atualizarContas();
    avisar('Rascunho descartado.');
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Importar'), h('p', 'Todos os caminhos passam pela conferência. Nada é gravado antes de você revisar.'))),
    h('div.faixa.atencao.so-estreita', h('p', 'Esta tela é pequena para importar. Funciona, mas no computador fica mais fácil.')),
    rascunhos,
    h('section.folha.largura-leitura', h('h2', 'Começar'), h('ul.lista',
      caminho('PDF da prova', 'O programa separa as questões do arquivo, e você confere cada uma com a página original ao lado. O gabarito pode vir em PDF também.',
        h('a.botao.principal', { href: '#/importar?caminho=pdf' }, 'Ler PDF da prova')),
      caminho('Várias provas de uma vez', 'Escolha muitos PDFs, ou uma pasta, com provas e gabaritos misturados. O programa forma os pares, sugere os dados e lê uma por vez; cada prova passa pela conferência.',
        h('a.botao', { href: '#/importar/lote' }, 'Várias provas')),
      caminho('Planilha', 'Para quem já tem as questões organizadas. Preencha o modelo e traga o arquivo .xlsx ou .csv.',
        h('a.botao', { href: '/api/planilha-modelo', download: 'planilha-modelo.xlsx' }, 'Baixar planilha-modelo'), h('a.botao', { href: '#/importar?caminho=planilha' }, 'Usar planilha')),
      caminho('Digitação', 'Uma questão por vez, com os dados da prova. O gabarito pode ser colado de uma vez.',
        h('a.botao', { href: '#/importar?caminho=digitacao' }, 'Digitar prova')),
      caminho('Questão própria', 'Uma questão sua, que não veio de nenhuma prova.', botao('Nova questão própria', comecarPropria)))));
  await carregar();
}

async function abrirDados(raiz, caminho, prova) {
  if (prova) return completar(caminho, prova, raiz);
  const ler = botao('Continuar', () => enviar(), { tipo: 'principal', type: 'submit', disabled: true });
  const atualizar = () => { ler.disabled = !formulario.completo(); };
  const formulario = await formularioDaProva({}, atualizar);

  async function enviar(mesma) {
    try {
      const { id } = await api('POST', '/api/importacoes', { caminho, dados: formulario.ler(), mesma });
      location.hash = `#/importar/${id}`;
    } catch (erro) {
      if (erro.erro?.codigo === 'mesma_prova') await perguntar(erro.erro.existentes);
      else { await mostrarErro(erro); formulario.apontar(erro.erro?.campos); }
    }
  }

  async function perguntar(existentes) {
    const e = existentes[0];
    const naLixeira = !!e.excluida_em;
    const escolha = await caixa({
      titulo: 'Você já tem esta prova',
      corpo: [h('p', `“${e.nome}”, ${e.orgao}, ${e.cargo}, ${e.banca}, ${e.ano}, com ${questoes(e.questoes)}${naLixeira ? ', está na lixeira' : ''}.`),
        h('p', naLixeira ? 'Você pode ver a lixeira para restaurar, ou seguir como outra prova.' : 'Você pode abrir a que existe, completar o que falta nela ou seguir como outra prova.')],
      acoes: [
        { texto: 'Cancelar', valor: null },
        { texto: 'Seguir como outra', valor: 'outra' },
        !naLixeira && { texto: 'Completar o que falta', valor: 'completar' },
        { texto: naLixeira ? 'Ver a lixeira' : 'Abrir a que existe', tipo: 'principal', valor: 'abrir' },
      ].filter(Boolean),
    });
    if (escolha === 'abrir') location.hash = naLixeira ? '#/lixeira' : `#/provas/${e.id}`;
    if (escolha === 'completar') await enviar(e.id);
    if (escolha === 'outra') await enviar('outra');
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/importar' }, 'Importar')), h('h1', 'Dados da prova'),
      h('p', { pdf: 'Depois disto, você escolhe o arquivo da prova.', planilha: 'Depois disto, você escolhe a planilha.' }[caminho] ?? 'Depois disto, você digita as questões.'))),
    h('form.folha.pilha.largura-leitura', { onsubmit: (ev) => ev.preventDefault(), novalidate: true }, formulario.caixa, h('div.linha', ler)));
  return { aoMostrar: () => formulario.focar() };
}

async function completar(caminho, prova, raiz) {
  const criada = await api('POST', '/api/importacoes', { caminho, mesma: prova });
  trocar(raiz, h('h1', 'Abrindo'));
  location.replace(`#/importar/${criada.id}`);
}

function abrirArquivo(raiz, imp) {
  let arquivo = null;
  const entrada = h('input', { type: 'file', accept: '.xlsx,.csv', id: 'arquivo' });
  const nome = h('p', { role: 'status' });
  const ler = botao('Ler a planilha', async () => {
    if (await tentar(() => api('POST', `/api/importacoes/${imp.id}/planilha`, arquivo))) recarregar();
  }, { tipo: 'principal', disabled: true });
  const escolher = (escolhido) => {
    arquivo = escolhido ?? null;
    ler.disabled = !arquivo;
    nome.textContent = arquivo ? `${arquivo.name}, ${tamanho(arquivo.size)}` : '';
  };
  entrada.addEventListener('change', () => escolher(entrada.files[0]));
  const area = h('div.soltar', {
    ondragover: (e) => { e.preventDefault(); area.classList.add('sobre'); },
    ondragleave: () => area.classList.remove('sobre'),
    ondrop: (e) => { e.preventDefault(); area.classList.remove('sobre'); escolher(e.dataTransfer.files[0]); },
  }, h('label.rotulo', { for: 'arquivo' }, 'Escolha a planilha, ou arraste para cá'), entrada, nome);
  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/importar' }, 'Importar')), h('h1', imp.dados.nome), h('p', 'Arquivo .xlsx ou .csv no formato da planilha-modelo.'))),
    h('section.folha.pilha.largura-leitura', area, h('div.linha', ler, h('a.botao', { href: '/api/planilha-modelo', download: 'planilha-modelo.xlsx' }, 'Baixar planilha-modelo'))));
  return { aoMostrar: () => entrada.focus() };
}

// PDF da prova (etapa 3)

const descrever = (a) => `${a.nome}, ${contar(a.paginas, 'página', 'páginas')}, ${tamanho(a.tamanho)}. ${a.legivel ? 'O texto é legível.' : 'Não há texto legível: o PDF é só imagem.'}`;

function abrirPdf(raiz, imp) {
  const base = `/api/importacoes/${imp.id}`;
  const escolhidos = Object.fromEntries((imp.arquivos ?? []).map((a) => [a.papel, a]));
  const lugar = h('div.pilha');
  let focar = null;

  function areaDeArquivo(papel, rotulo, apoio) {
    const id = `arquivo-${papel}`;
    const entrada = h('input', { type: 'file', accept: '.pdf,application/pdf', id });
    const situacao = h('p', { role: 'status', 'data-arquivo': papel }, escolhidos[papel] ? descrever(escolhidos[papel]) : '');
    async function escolher(arquivo) {
      if (!arquivo) return;
      situacao.textContent = `Abrindo ${arquivo.name}…`;
      try {
        escolhidos[papel] = await api('POST', `${base}/arquivos/${papel}`, arquivo);
      } catch (erro) {
        // Arquivo protegido ou danificado: o motivo aparece, e os dados da prova continuam.
        situacao.textContent = escolhidos[papel] ? descrever(escolhidos[papel]) : '';
        entrada.value = '';
        await mostrarErro(erro);
        entrada.focus();
        return;
      }
      focar = papel === 'prova' ? (escolhidos.prova.legivel ? 'ler' : 'digitar') : 'ler';
      desenhar();
    }
    entrada.addEventListener('change', () => escolher(entrada.files[0]));
    const area = h('div.soltar', {
      ondragover: (e) => { e.preventDefault(); area.classList.add('sobre'); },
      ondragleave: () => area.classList.remove('sobre'),
      ondrop: (e) => { e.preventDefault(); area.classList.remove('sobre'); escolher(e.dataTransfer.files[0]); },
    }, h('label.rotulo', { for: id }, rotulo), entrada, h('p.apoio', apoio), situacao);
    return area;
  }

  async function digitar() {
    if (await tentar(() => api('POST', `${base}/digitar`))) recarregar();
  }

  async function ler() {
    const r = await tentar(() => api('POST', `${base}/ler`));
    if (!r) return;
    const barra = andamento('Lendo a prova');
    const cancelar = botao('Cancelar leitura', async () => {
      cancelar.disabled = true;
      await tentar(() => api('POST', `/api/tarefas/${r.tarefa}/cancelar`));
    });
    trocar(lugar, h('section.folha.pilha.largura-leitura', { 'aria-label': 'Leitura' }, h('h2', 'Lendo a prova'), barra.caixa, h('div.linha', cancelar)));
    cancelar.focus();
    let feita;
    try {
      feita = await acompanhar(r.tarefa, barra.atualizar);
    } catch (erro) {
      focar = 'ler';
      desenhar();
      await mostrarErro(erro);
      return;
    }
    if (!feita) {
      focar = 'ler';
      desenhar();
      avisar('Leitura cancelada. Nada foi gravado; os arquivos continuam escolhidos.');
      return;
    }
    mostrarResumo(feita);
  }

  function mostrarResumo(r) {
    const conferir = botao('Conferir as questões', () => recarregar(), { tipo: 'principal' });
    const faltam = r.faltando.length
      ? `${r.faltando.length === 1 ? 'Falta o número' : 'Faltam os números'} ${r.faltando.slice(0, 20).join(', ')}${r.faltando.length > 20 ? ` e mais ${r.faltando.length - 20}` : ''}.`
      : 'Nenhum número está faltando.';
    trocar(lugar, h('section.folha.pilha.largura-leitura.fim-da-leitura', { 'aria-label': 'Fim da leitura' },
      h('h2', `${questoes(r.total)} ${r.total === 1 ? 'lida' : 'lidas'} em ${contar(r.paginas, 'página', 'páginas')}`),
      h('ul.totais-da-leitura',
        h('li', h('strong', numero(r.prontas)), r.prontas === 1 ? ' pronta' : ' prontas'),
        h('li', h('strong', numero(r.com_duvida)), ' com dúvida'),
        h('li', h('strong', numero(r.incompletas)), r.incompletas === 1 ? ' incompleta' : ' incompletas')),
      h('p', faltam),
      h('p.apoio', 'Na conferência, cada questão aparece com a página original ao lado. Nada é gravado antes de você revisar.'),
      h('div.linha', conferir)));
    conferir.focus();
  }

  function desenhar() {
    const prova = escolhidos.prova;
    const versao = h('input', { type: 'text', value: prova?.versao ?? '', placeholder: 'Ex.: Tipo 1, Caderno A', maxlength: 60 });
    versao.addEventListener('change', () => tentar(() => api('PUT', `${base}/arquivos/prova`, { versao: versao.value })));
    const botaoLer = botao('Ler a prova', ler, { tipo: 'principal', disabled: !prova?.legivel });
    const botaoDigitar = prova && botao('Digitar com a página ao lado', digitar, { tipo: prova.legivel ? '' : 'principal' });
    trocar(lugar,
      h('section.folha.pilha.largura-leitura', { 'aria-label': 'Arquivos' },
        areaDeArquivo('prova', 'Arquivo da prova (PDF), ou arraste para cá', 'Uma ou duas colunas. Capa, cabeçalho, rodapé e folha de rascunho ficam de fora.'),
        prova && campo('Versão do arquivo (opcional)', versao, { apoio: 'Quando a prova tem mais de uma versão, diga qual é esta. Ajuda a escolher a versão certa do gabarito.' }),
        prova && !prova.legivel && h('div.faixa.atencao', { role: 'alert' },
          h('p', h('strong', 'Este PDF é só imagem, sem texto para ler. '), 'Parece uma prova escaneada. Você pode digitar as questões com a página ao lado e recortar dela as figuras.')),
        areaDeArquivo('gabarito', 'Gabarito em PDF (opcional), ou arraste para cá', 'O gabarito também pode vir depois, em PDF, colado ou digitado.'),
        h('div.linha', botaoLer, botaoDigitar)));
    if (focar === 'ler' && !botaoLer.disabled) botaoLer.focus();
    else if (focar === 'digitar') botaoDigitar?.focus();
    focar = null;
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/importar' }, 'Importar')), h('h1', imp.dados.nome),
      h('p', 'Escolha o PDF da prova. O programa separa as questões, e você confere cada uma.'))),
    lugar);
  desenhar();
  return { aoMostrar: () => raiz.querySelector('#arquivo-prova')?.focus() };
}
