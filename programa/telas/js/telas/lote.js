// Várias provas de uma vez: escolher muitos PDFs, formar os pares prova–gabarito, completar os dados numa
// tabela só e ler uma prova por vez. Cada prova lida vira um rascunho com a conferência de sempre.
// Fora da especificação: PLANO.md, "Etapa 8 (proposta)", parte 2, aprovada pelo usuário em 22/12/2026.
import { acompanhar, andamento, api, avisar, botao, caixa, campo, confirmar, contar, h, listaNoCelular, mostrarErro, numero, opcao, questoes, tentar, trocar } from '../base.js';
import { atualizarContas } from '../principal.js';

const CAMPOS = [['nome', 'Nome da prova'], ['orgao', 'Órgão'], ['cargo', 'Cargo'], ['banca', 'Banca'], ['ano', 'Ano']];
const ROTULO = Object.fromEntries(CAMPOS);
const ANTES_DE_LER = new Set(['falta', 'ja_existe', 'pronta_para_ler', 'repetida_no_lote']);

const SITUACOES = {
  falta: 'Faltam dados',
  ja_existe: 'Já existe no programa',
  repetida_no_lote: 'Repetida no lote',
  pronta_para_ler: 'Pronta para ler',
  erro: 'Não foi lida',
  sem_texto: 'Sem texto',
  pronta: 'Lida, sem dúvidas',
  com_duvida: 'Lida, com dúvidas',
  sem_gabarito: 'Lida, sem gabarito',
  gravada: 'Gravada',
  descartada: 'Rascunho descartado',
  parece_existir: 'Parece já existir',
  nada_falta: 'Já estava inteira',
};

export async function abrirLote(raiz, endereco) {
  endereco.titulo?.('Várias provas de uma vez');
  let vista = await api('GET', '/api/lote');
  const area = h('div.pilha');
  const envio = h('p.apoio', { role: 'status', 'data-envio': '' });
  let focar = null; // [id da linha, campo] para voltar o foco depois de redesenhar

  async function recarregar() {
    vista = await api('GET', '/api/lote');
    desenhar();
  }

  async function enviar(arquivos) {
    const pdfs = [...arquivos].filter((a) => /\.pdf$/i.test(a.name) || a.type === 'application/pdf');
    if (!pdfs.length) {
      envio.textContent = 'Nenhum PDF entre os arquivos escolhidos.';
      return;
    }
    let repetidos = 0;
    const falhas = [];
    for (const [k, arquivo] of pdfs.entries()) {
      envio.textContent = `Abrindo ${k + 1} de ${pdfs.length}: ${arquivo.name}`;
      const pasta = (arquivo.webkitRelativePath || '').split('/').slice(0, -1).join('/');
      try {
        const r = await api('POST', `/api/lote/arquivos?origem=${encodeURIComponent(pasta)}`, arquivo, { quieto: true });
        if (r.repetido) repetidos += 1;
      } catch (erro) {
        falhas.push(`${arquivo.name}: ${erro.houve ?? erro.message}`);
        if (erro.codigo === 'lote_cheio') break;
      }
    }
    await recarregar();
    envio.textContent = [
      `${contar(pdfs.length - repetidos - falhas.length, 'arquivo entrou', 'arquivos entraram')} no lote.`,
      repetidos ? `${contar(repetidos, 'repetido ficou', 'repetidos ficaram')} de fora.` : '',
      falhas.length ? `Não entraram: ${falhas.join('; ')}.` : '',
    ].filter(Boolean).join(' ');
  }

  function escolha() {
    const arquivos = h('input', { id: 'lote-arquivos', type: 'file', accept: '.pdf,application/pdf', multiple: true });
    const pasta = h('input', { id: 'lote-pasta', type: 'file', webkitdirectory: true, multiple: true });
    arquivos.addEventListener('change', () => { enviar(arquivos.files); arquivos.value = ''; });
    pasta.addEventListener('change', () => { enviar(pasta.files); pasta.value = ''; });
    const zona = h('div.soltar', {
      ondragover: (e) => { e.preventDefault(); zona.classList.add('sobre'); },
      ondragleave: () => zona.classList.remove('sobre'),
      ondrop: (e) => { e.preventDefault(); zona.classList.remove('sobre'); enviar(e.dataTransfer.files); },
    },
    h('div.linha',
      h('div.campo', h('label.rotulo', { for: 'lote-arquivos' }, 'Escolher PDFs'), arquivos),
      h('div.campo', h('label.rotulo', { for: 'lote-pasta' }, 'Ou uma pasta inteira'), pasta)),
    h('p.apoio', 'Pode arrastar os arquivos para cá. Provas e gabaritos juntos: o programa separa pelo conteúdo e forma os pares pelo nome do arquivo.'),
    envio);
    return h('section.folha.pilha.largura-leitura', { 'aria-labelledby': 'titulo-escolher' }, h('h2', { id: 'titulo-escolher' }, 'Escolher os arquivos'), zona);
  }

  // As mudanças vão uma de cada vez, na ordem; ler, preencher e tirar esperam as que estão a caminho.
  let fila = Promise.resolve();
  const naFila = (acao) => (fila = fila.then(acao, acao));

  function mudar(id, mudancas, onde) {
    return naFila(async () => {
      focar = onde;
      const r = await tentar(() => api('PUT', `/api/lote/arquivos/${id}`, mudancas));
      if (r) { vista = r; desenhar(); }
    });
  }

  // Gravar direto da lista: só a prova lida sem nenhuma dúvida, e só depois de ver o resumo dela.
  // Decisão do usuário em 22/12/2026. O programa confere de novo na hora de gravar.
  async function gravarDaLista(l) {
    await fila;
    const pedido = await tentar(() => api('POST', `/api/lote/arquivos/${l.id}/resumo`));
    if (!pedido) { await tentar(recarregar); return; }
    const r = pedido.resumo;
    const d = pedido.dados;
    const nome = d.nome || l.nome;
    const duvidas = r.incompletas.length + r.com_duvida.length + r.faltando.length;
    const total = (rotulo, valor) => h('div', h('dt.apoio', rotulo), h('dd.numeros', numero(valor)));
    const reaproveitar = r.repetidas.filter((x) => x.decisao !== 'separada').length;
    const separadas = r.repetidas.length - reaproveitar;
    const avisos = [
      duvidas && 'Esta prova tem dúvidas agora. Abra a conferência para resolver e gravar.',
      r.sem_resposta && `${contar(r.sem_resposta, 'questão sem gabarito', 'questões sem gabarito')}. ${r.sem_resposta === 1 ? 'Ela só poderá ser resolvida' : 'Elas só poderão ser resolvidas'} quando ele chegar.`,
      reaproveitar && `${contar(reaproveitar, 'questão você já tem: ela será reaproveitada', 'questões você já tem: elas serão reaproveitadas')}, com o histórico, a anotação e a classificação, e ${reaproveitar === 1 ? 'fica ligada' : 'ficam ligadas'} também a esta prova.`,
      separadas && `${contar(separadas, 'questão parecida com uma que você já tem será gravada', 'questões parecidas com outras que você já tem serão gravadas')} à parte, porque algo é diferente. Para decidir uma por uma, abra a revisão completa.`,
      r.nos_novos.length && `${contar(r.nos_novos.length, 'matéria ou assunto novo entra', 'matérias e assuntos novos entram')} na sua árvore: ${r.nos_novos.slice(0, 5).join('; ')}${r.nos_novos.length > 5 ? '…' : ''}.`,
      r.textos_soltos > 0 && `${contar(r.textos_soltos, 'texto associado não está ligado a nenhuma questão e não será gravado', 'textos associados não estão ligados a nenhuma questão e não serão gravados')}.`,
      r.descartadas && `${contar(r.descartadas, 'questão descartada fica', 'questões descartadas ficam')} de fora.`,
    ].filter(Boolean);
    const gabarito = r.com_resposta > 0 && h('fieldset.pilha.junta', h('legend.rotulo', 'O gabarito usado é'), h('div.linha',
      opcao('radio', 'Preliminar', { name: 'gabarito-do-lote', value: 'preliminar', checked: r.gabarito !== 'definitivo' }),
      opcao('radio', 'Definitivo', { name: 'gabarito-do-lote', value: 'definitivo', checked: r.gabarito === 'definitivo' })));
    const parecida = r.parecida;
    if (parecida) avisos.unshift(`Esta prova parece já existir: “${parecida.nome}” já tem ${numero(parecida.iguais)} das ${questoes(parecida.total)} desta. Completar põe nela só as que faltam.`);
    const podeGravar = !duvidas && r.total > 0 && !parecida;
    const feito = await caixa({
      titulo: `Gravar ${nome}?`,
      largo: true,
      corpo: [
        h('p.apoio', [d.orgao, d.cargo, d.banca, d.ano].filter(Boolean).join(' · ')),
        h('dl.totais.seis', total('Questões', r.total), total('Novas', r.novas), total('Reaproveitadas', r.reaproveitadas),
          total('Anuladas', r.anuladas), total('Sem gabarito', r.sem_resposta)),
        avisos.length > 0 && h('ul.lista', avisos.map((texto) => h('li', h('p', texto)))),
        gabarito,
        h('p.apoio', 'A gravação é de uma vez: ou entra tudo, ou nada muda.'),
      ].filter(Boolean),
      acoes: [
        { texto: 'Cancelar', valor: null },
        { texto: 'Abrir a revisão completa', valor: 'revisao' },
        parecida && { texto: 'Completar a que existe', tipo: 'principal', valor: 'completar' },
        podeGravar && {
          texto: `Gravar ${questoes(r.total)}`, tipo: 'principal',
          antes: () => api('POST', `/api/lote/arquivos/${l.id}/gravar`, { gabarito: gabarito ? gabarito.querySelector('input:checked')?.value : undefined }),
        },
      ].filter(Boolean),
    });
    if (feito === 'revisao') { location.hash = `#/importar/${pedido.importacao}/resumo`; return; }
    if (feito === 'completar') { await recarregar(); const nova = vista.provas.find((x) => x.id === l.id); if (nova?.situacao === 'parece_existir') await completarDaLista(nova); return; }
    if (!feito?.feito) return;
    atualizarContas();
    vista = feito.vista;
    focar = null;
    desenhar();
    const f = feito.feito;
    const gravadas = f.criadas + f.reaproveitadas;
    avisar(`${nome}: ${questoes(gravadas)} ${gravadas === 1 ? 'gravada' : 'gravadas'} (${contar(f.criadas, 'nova', 'novas')} e ${contar(f.reaproveitadas, 'reaproveitada', 'reaproveitadas')}).${f.sem_materia ? ` ${questoes(f.sem_materia)} ainda sem matéria.` : ''}`, { unico: 'gravada-do-lote' });
    area.querySelector(`[data-linha="${l.id}"] a[href="#/provas/${f.prova}"]`)?.focus();
  }

  // A prova que parece já existir: completar a que existe (entram só as questões que faltam nela).
  async function completarDaLista(l) {
    await fila;
    const r = await tentar(() => api('POST', `/api/lote/arquivos/${l.id}/completar`));
    if (!r) { await tentar(recarregar); return; }
    vista = r.vista;
    focar = null;
    desenhar();
    const f = r.feito;
    avisar(f.restam === 0
      ? `“${f.nome}” já tinha todas as questões de ${l.nome}. Nada foi gravado.`
      : `${contar(f.descartadas, 'questão que a prova já tem ficou', 'questões que a prova já tem ficaram')} de fora. ${contar(f.restam, 'questão entra', 'questões entram')} em “${f.nome}” quando você gravar.`,
    { unico: 'completar-do-lote' });
    area.querySelector(`[data-linha="${l.id}"] .selo`)?.closest('td')?.querySelector('button, a')?.focus();
  }

  async function descartar(l) {
    if (!await confirmar(`Descartar ${l.nome}?`, 'O rascunho desta prova será apagado e o arquivo sai do lote. A prova que já existe não muda.', 'Descartar')) return;
    await fila;
    const r = await tentar(() => api('DELETE', `/api/lote/arquivos/${l.id}?descartar=1`));
    if (r) { vista = r; desenhar(); atualizarContas(); avisar(`${l.nome} foi descartado.`); }
  }

  async function tirar(id, nome) {
    await fila;
    const r = await tentar(() => api('DELETE', `/api/lote/arquivos/${id}`));
    if (r) { vista = r; desenhar(); avisar(`“${nome}” saiu do lote.`); }
  }

  function seletorDeGabarito(l) {
    const lista = h('select', { name: 'gabarito', 'aria-label': `Gabarito de ${l.nome}`, disabled: vista.lendo || !ANTES_DE_LER.has(l.situacao) },
      h('option', { value: '' }, 'Sem gabarito'),
      vista.gabaritos.map((g) => h('option', { value: g.id, selected: l.gabarito?.id === g.id }, g.nome + (g.usado && l.gabarito?.id !== g.id ? ' (já usado)' : ''))));
    lista.addEventListener('change', () => mudar(l.id, { gabarito: lista.value ? Number(lista.value) : null }, [l.id, 'gabarito']));
    return lista;
  }

  function seletorDeVersao(l) {
    if (!l.gabarito || l.gabarito.versoes.length < 2) return null;
    const lista = h('select', { name: 'versao', 'aria-label': `Versão do gabarito de ${l.nome}`, disabled: vista.lendo || !ANTES_DE_LER.has(l.situacao) },
      h('option', { value: '' }, 'Escolher na conferência'),
      l.gabarito.versoes.map((v, k) => h('option', { value: k, selected: l.versao === k }, v)));
    lista.addEventListener('change', () => mudar(l.id, { versao: lista.value === '' ? null : Number(lista.value) }, [l.id, 'versao']));
    return lista;
  }

  function celulaDaProva(l) {
    const gabarito = seletorDeGabarito(l);
    const versao = seletorDeVersao(l);
    return h('td', h('div.pilha.junta',
      h('strong.quebravel', l.nome),
      h('span.apoio', [l.origem, l.legivel ? contar(l.paginas, 'página', 'páginas') : 'só imagem, sem texto'].filter(Boolean).join(' · ')),
      h('label.apoio', 'Gabarito', gabarito),
      versao && h('label.apoio', 'Versão', versao),
      l.gabarito && ANTES_DE_LER.has(l.situacao) && h('label.apoio', 'O gabarito é',
        (() => {
          const s = h('select', { name: 'situacao_do_gabarito', 'aria-label': `O gabarito de ${l.nome} é` },
            h('option', { value: 'definitivo', selected: l.situacao_do_gabarito === 'definitivo' }, 'definitivo'),
            h('option', { value: 'preliminar', selected: l.situacao_do_gabarito === 'preliminar' }, 'preliminar'));
          s.addEventListener('change', () => mudar(l.id, { situacao_do_gabarito: s.value }, [l.id, 'situacao_do_gabarito']));
          return s;
        })())));
  }

  function celulaDosDados(l) {
    const editavel = ANTES_DE_LER.has(l.situacao) && !vista.lendo;
    return h('td', h('div.dados-do-lote', CAMPOS.map(([c, rotulo]) => {
      const entrada = h('input', {
        type: 'text', name: c, value: l.dados[c] ?? '', autocomplete: 'off', disabled: !editavel,
        inputmode: c === 'ano' ? 'numeric' : undefined, classe: (l.faltam ?? []).includes(c) ? 'falta' : '',
        'aria-label': `${rotulo} de ${l.nome}`, 'aria-invalid': (l.faltam ?? []).includes(c) ? 'true' : undefined,
        list: c === 'banca' ? 'lote-bancas' : undefined, 'data-original': l.dados[c] ?? '',
      });
      // Envia ao sair do campo. A comparação evita mandar duas vezes (change e blur) e cobre o campo que
      // foi redesenhado no meio da digitação (o redesenho devolve o que estava escrito).
      let enviado = null;
      const enviar = () => {
        if (entrada.value === (l.dados[c] ?? '') || entrada.value === enviado) return;
        enviado = entrada.value;
        mudar(l.id, { dados: { [c]: entrada.value } }, [l.id, c]);
      };
      entrada.addEventListener('change', enviar);
      entrada.addEventListener('blur', enviar);
      return h('label.campo-do-lote', h('span.apoio', rotulo), entrada);
    })));
  }

  function celulaDaSituacao(l) {
    const leitura = l.leitura;
    const detalhe = {
      falta: () => `Falta: ${(l.faltam ?? []).map((c) => ROTULO[c]?.toLowerCase() ?? c).join(', ')}.`,
      ja_existe: () => h('span', 'Igual a ', ...l.existentes.slice(0, 1).map((e) => h('a', { href: `#/provas/${e.id}` }, e.nome)), '.'),
      repetida_no_lote: () => l.motivo,
      erro: () => l.motivo,
      sem_texto: () => 'Parece uma prova escaneada. Abra para digitar com a página ao lado.',
      pronta: () => `${questoes(leitura.total)}, todas prontas.`,
      com_duvida: () => `${questoes(leitura.total)}: ${numero(leitura.com_duvida + leitura.incompletas)} com dúvida${leitura.faltando.length ? `, faltam ${leitura.faltando.length}` : ''}.`,
      sem_gabarito: () => `${questoes(leitura.total)}. ${l.motivo || ''}`,
      parece_existir: () => h('span', h('a', { href: `#/provas/${l.parecida.prova}` }, l.parecida.nome),
        ` já tem ${numero(l.parecida.iguais)} das ${questoes(l.parecida.total)} desta.`),
      nada_falta: () => h('span', h('a', { href: `#/provas/${l.prova}` }, l.motivo || 'A prova'), ' já tinha todas as questões. Nada foi gravado.'),
    }[l.situacao];
    const completa = l.completa && h('span.apoio', 'Completa ', h('a', { href: `#/provas/${l.completa.prova}` }, l.completa.nome), ': entram só as questões que faltam nela.');
    const acoes = [];
    if (l.situacao === 'parece_existir') {
      acoes.push(botao('Completar a que existe', () => completarDaLista(l), { tipo: 'principal', 'aria-label': `Completar ${l.parecida.nome} com ${l.nome}` }));
    }
    if (l.importacao && ['erro', 'sem_texto', 'pronta', 'com_duvida', 'sem_gabarito', 'parece_existir'].includes(l.situacao)) {
      if (l.situacao === 'pronta') acoes.push(botao('Gravar', () => gravarDaLista(l), { tipo: 'principal', 'aria-label': `Gravar ${l.dados.nome || l.nome}` }));
      const principal = !['pronta', 'parece_existir'].includes(l.situacao);
      acoes.push(h(principal ? 'a.botao.principal' : 'a.botao', { href: `#/importar/${l.importacao}`, 'aria-label': `Conferir ${l.dados.nome || l.nome}` }, l.situacao === 'sem_texto' ? 'Abrir' : 'Conferir'));
    }
    if (l.situacao === 'parece_existir') acoes.push(botao('Descartar', () => descartar(l), { 'aria-label': `Descartar ${l.nome}`, disabled: vista.lendo }));
    if (['gravada', 'nada_falta'].includes(l.situacao)) acoes.push(h('a.botao', { href: `#/provas/${l.prova}` }, 'Ver a prova'));
    if (l.situacao === 'ja_existe') acoes.push(botao('Ler como outra prova', () => mudar(l.id, { outra: true }, [l.id, 'outra']), { 'aria-label': `Ler ${l.nome} como outra prova` }));
    if (ANTES_DE_LER.has(l.situacao) || ['gravada', 'descartada', 'erro', 'nada_falta'].includes(l.situacao)) {
      acoes.push(botao('Tirar', () => tirar(l.id, l.nome), { 'aria-label': `Tirar ${l.nome} do lote`, disabled: vista.lendo }));
    }
    if (ANTES_DE_LER.has(l.situacao)) {
      acoes.push(botao('É gabarito', () => mudar(l.id, { papel: 'gabarito' }), { 'aria-label': `${l.nome} é gabarito, não prova`, disabled: vista.lendo }));
    }
    return h('td', h('div.pilha.junta', h('span.selo', { 'data-situacao': l.situacao }, SITUACOES[l.situacao] ?? l.situacao),
      detalhe && h('span.apoio', detalhe()), completa, acoes.length > 0 && h('div.linha', acoes)));
  }

  function tabela() {
    const t = h('table.tabela.tabela-do-lote',
      h('thead', h('tr', h('th', { scope: 'col' }, 'Arquivo'), h('th', { scope: 'col' }, 'Dados da prova'), h('th', { scope: 'col' }, 'Situação'))),
      h('tbody', vista.provas.map((l) => h('tr', { 'data-linha': l.id, 'data-situacao': l.situacao }, celulaDaProva(l), celulaDosDados(l), celulaDaSituacao(l)))));
    listaNoCelular(t);
    return h('div.rolagem-da-tabela', t);
  }

  function preencher() {
    const qual = h('select', { 'aria-label': 'Campo para preencher' }, CAMPOS.filter(([c]) => c !== 'nome').map(([c, r]) => h('option', { value: c }, r)));
    const valor = h('input', { type: 'text', autocomplete: 'off', 'aria-label': 'Valor para as provas com o campo vazio', list: 'lote-bancas' });
    const fazer = botao('Preencher as vazias', async () => {
      await fila;
      const r = await tentar(() => api('POST', '/api/lote/preencher', { campo: qual.value, valor: valor.value }));
      if (!r) return;
      vista = r;
      desenhar();
      avisar(r.preenchidas ? `${contar(r.preenchidas, 'prova ganhou', 'provas ganharam')} ${ROTULO[qual.value].toLowerCase()} “${valor.value}”.` : 'Nenhuma prova estava com esse campo vazio.');
    }, { disabled: vista.lendo });
    return h('div.linha.preencher-do-lote', { role: 'group', 'aria-label': 'Preencher de uma vez' },
      h('span', 'Preencher de uma vez:'), qual, valor, fazer);
  }

  async function ler() {
    await fila;
    const r = await tentar(() => api('POST', '/api/lote/ler'));
    if (!r) return;
    const barra = andamento(`Lendo ${contar(r.provas, 'prova', 'provas')}`);
    const cancelar = botao('Cancelar leitura', async () => {
      cancelar.disabled = true;
      await tentar(() => api('POST', `/api/tarefas/${r.tarefa}/cancelar`));
    });
    trocar(area, h('section.folha.pilha.largura-leitura', { 'aria-label': 'Leitura do lote' },
      h('h2', `Lendo ${contar(r.provas, 'prova', 'provas')}, uma por vez`), barra.caixa,
      h('p.apoio', 'Pode sair desta tela: a leitura continua, e cada prova lida aparece em Importar.'),
      h('div.linha', cancelar)));
    cancelar.focus();
    let feita;
    try {
      feita = await acompanhar(r.tarefa, barra.atualizar);
    } catch (erro) {
      await recarregar();
      await mostrarErro(erro);
      return;
    }
    await recarregar();
    atualizarContas();
    if (!feita) avisar('Leitura cancelada. As provas já lidas continuam; as outras esperam no lote.');
    else avisar(`Leitura terminada: ${contar(feita.lidas, 'prova lida', 'provas lidas')}. As sem dúvidas podem ser gravadas direto da lista; as outras, na conferência.`);
    area.querySelector('h2')?.focus();
  }

  async function esvaziar() {
    const lidas = vista.provas.filter((l) => l.importacao).length;
    if (!await confirmar('Esvaziar o lote?', lidas
      ? `Os arquivos saem do lote. As ${contar(lidas, 'prova já lida continua', 'provas já lidas continuam')} em Importar, com a conferência.`
      : 'Os arquivos saem do lote. Nada foi gravado no programa.', 'Esvaziar')) return;
    const r = await tentar(() => api('DELETE', '/api/lote'));
    if (r) { vista = r; desenhar(); avisar('O lote ficou vazio.'); }
  }

  function totais() {
    const c = vista.contas;
    const partes = Object.entries(SITUACOES).filter(([s]) => c[s]).map(([s, rotulo]) => h('li', h('strong', numero(c[s])), ` ${rotulo.toLowerCase()}`));
    return h('ul.totais-do-lote', partes);
  }

  function soltos() {
    const livres = vista.gabaritos.filter((g) => !g.usado);
    const blocos = [];
    if (livres.length) {
      blocos.push(h('section.folha.pilha', { 'aria-labelledby': 'titulo-soltos', 'data-gabaritos-soltos': '' },
        h('h2', { id: 'titulo-soltos' }, `Gabaritos sem prova · ${numero(livres.length)}`),
        h('p.apoio', 'Escolha o gabarito na linha da prova, ou diga que o arquivo é uma prova.'),
        h('ul.lista', livres.map((g) => h('li.linha.entre', h('span.quebravel', g.nome, h('span.apoio', ` · ${contar(g.versoes.length, 'versão', 'versões')}`)),
          h('div.linha',
            botao('É prova', () => mudar(g.id, { papel: 'prova' }), { 'aria-label': `${g.nome} é prova, não gabarito`, disabled: vista.lendo }),
            botao('Tirar', () => tirar(g.id, g.nome), { 'aria-label': `Tirar ${g.nome} do lote`, disabled: vista.lendo })))))));
    }
    if (vista.defeituosos.length) {
      blocos.push(h('section.folha.pilha', { 'aria-labelledby': 'titulo-defeito', 'data-defeituosos': '' },
        h('h2', { id: 'titulo-defeito' }, `Arquivos que não abrem · ${numero(vista.defeituosos.length)}`),
        h('ul.lista', vista.defeituosos.map((d) => h('li.linha.entre', h('span.quebravel', h('strong', d.nome), h('span.apoio', ` · ${d.motivo}`)),
          botao('Tirar', () => tirar(d.id, d.nome), { 'aria-label': `Tirar ${d.nome} do lote`, disabled: vista.lendo }))))));
    }
    return blocos;
  }

  function desenhar() {
    // O campo em que o usuário está agora (talvez no meio da digitação) volta igual depois do redesenho.
    const ativo = document.activeElement;
    const linhaAtiva = ativo && area.contains(ativo) && ativo.name ? ativo.closest('[data-linha]') : null;
    // Só volta o texto que ele digitou e ainda não foi enviado; o resto vem do programa (o nome sugerido muda).
    const emUso = linhaAtiva && { id: linhaAtiva.dataset.linha, nome: ativo.name, valor: ativo.value, ini: ativo.selectionStart, fim: ativo.selectionEnd,
      texto: ativo.tagName === 'INPUT' && ativo.value !== ativo.dataset.original };
    const prontas = vista.contas.pronta_para_ler ?? 0;
    const botaoLer = botao(prontas ? `Ler ${contar(prontas, 'prova pronta', 'provas prontas')}` : 'Ler as provas prontas', ler,
      { tipo: 'principal', disabled: !prontas || vista.lendo, 'data-ler-lote': '' });
    const temAlgo = vista.arquivos > 0;
    trocar(area,
      escolha(),
      h('datalist', { id: 'lote-bancas' }, vista.bancas.map((b) => h('option', { value: b }))),
      temAlgo && h('section.folha.pilha', { 'aria-labelledby': 'titulo-provas', 'data-provas-do-lote': '' },
        h('div.linha.entre', h('h2', { id: 'titulo-provas' }, `Provas do lote · ${numero(vista.provas.length)}`), h('div.linha', botaoLer, botao('Esvaziar o lote', esvaziar, { disabled: vista.lendo }))),
        vista.lendo && h('div.faixa.atencao', { role: 'status' }, h('p', 'O lote está sendo lido. Atualize a tela para ver o andamento.')),
        totais(),
        h('p.apoio', 'Confira os dados sugeridos pela capa e pelo gabarito. Uma prova só é lida com nome, órgão, cargo, banca e ano. Depois de lida, ela passa pela conferência de sempre: nada é gravado antes de você revisar.'),
        preencher(),
        vista.provas.length ? tabela() : h('p', 'Nenhuma prova no lote, só gabaritos.')),
      ...(temAlgo ? soltos() : []));
    const voltar = emUso && area.querySelector(`[data-linha="${emUso.id}"] [name="${emUso.nome}"]`);
    if (voltar && !voltar.disabled) {
      if (emUso.texto) voltar.value = emUso.valor;
      voltar.focus();
      if (emUso.texto) { try { voltar.setSelectionRange(emUso.ini, emUso.fim); } catch { /* campo sem seleção */ } }
      focar = null;
    } else if (focar) {
      const [id, c] = focar;
      const alvo = area.querySelector(`[data-linha="${id}"] [name="${c}"]`) ?? area.querySelector(`[data-linha="${id}"] button`);
      alvo?.focus();
      focar = null;
    }
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/importar' }, 'Importar')), h('h1', 'Várias provas de uma vez'),
      h('p', 'Escolha os PDFs das provas e dos gabaritos, ou uma pasta inteira. O programa forma os pares, sugere os dados pela capa e lê uma prova por vez.'))),
    h('div.faixa.atencao.so-estreita', h('p', 'Esta tela é pequena para importar. Funciona, mas no computador fica mais fácil.')),
    area);
  desenhar();
  return { aoMostrar: () => raiz.querySelector('h1')?.focus() };
}
