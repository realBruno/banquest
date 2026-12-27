import { api, avisar, bolha, botao, caixa, campo, confirmar, contar, emOrdem, gravarSozinho, h, mostrarErro, numero, opcao, questoes, tentar, trocar, usarAtalhos } from '../base.js';
import { formularioDaProva } from '../pecas/dados-da-prova.js';
import { campoDeTexto, editor } from '../pecas/editor.js';
import { pedirGabarito } from '../pecas/gabarito.js';
import { painelOriginal } from '../pecas/original.js';
import { mostrarQuestao } from '../pecas/questao.js';

const SITUACOES = { pronta: 'Pronta', duvida: 'Com dúvida', incompleta: 'Incompleta', descartada: 'Descartada' };

export async function abrirConferencia(raiz, endereco, imp) {
  const base = `/api/importacoes/${imp.id}`;
  const propria = imp.caminho === 'propria';
  const digitando = imp.caminho !== 'planilha';
  const naVez = emOrdem();
  const { nos } = await api('GET', '/api/arvore');
  const materias = nos.filter((n) => n.pai === null).map((n) => n.nome);

  let itens = imp.questoes;
  let textos = new Map(imp.textos.map((t) => [t.id, t]));
  let estado = imp;
  let aberta = null; // a questão que está no editor
  let pecas = null;
  let soPendentes = false;

  const lista = h('div.questoes-lidas', { role: 'listbox', tabindex: 0, 'aria-label': 'Questões' });
  const filtro = opcao('checkbox', 'Só com dúvida ou incompletas', { onchange: (e) => { soPendentes = e.target.checked; desenharLista(); } });
  const resumoDaLista = h('p.apoio', { role: 'status' });
  const faltando = h('div');
  const centro = h('section.folha.pilha.coluna-da-questao', { 'aria-label': 'Questão em conferência', id: 'coluna-da-questao' });
  // Com o PDF da prova, a página original fica ao lado da questão (importar.md, Responsividade).
  const original = imp.arquivos?.find((a) => a.papel === 'prova');
  const previa = original
    ? h('div.previa-lateral', { 'aria-label': 'Como vai ficar', role: 'tabpanel', id: 'previa-lateral', hidden: true })
    : h('section.folha.previa-da-questao', { 'aria-label': 'Como vai ficar' });
  const painel = original && painelOriginal({
    base,
    arquivo: original,
    aoRecortar: (imagem) => {
      if (!pecas) return 'nenhum campo: abra uma questão antes de recortar';
      const onde = pecas.colocarImagem(imagem);
      avisar(`A figura entrou em: ${onde}.`);
      return onde;
    },
    campoEscolhido: () => pecas?.campoEscolhido() ?? 'Enunciado',
  });
  const desfazerBotao = botao('Desfazer', desfazer, { tipo: 'pequeno' });

  // Guardar

  const alterados = new Set();
  const textosAlterados = new Set();
  const gravador = gravarSozinho(() => naVez(async () => {
    for (const id of [...textosAlterados]) {
      const t = textos.get(id);
      textosAlterados.delete(id);
      // Se não gravar, continua na lista do que falta: a próxima tentativa manda de novo.
      try {
        if (t) await api('PUT', `${base}/textos/${id}`, { conteudo: t.conteudo, imagens: t.imagens }, { quieto: true });
      } catch (erro) { textosAlterados.add(id); throw erro; }
    }
    for (const q of [...alterados]) {
      alterados.delete(q);
      try {
        if (itens.includes(q)) aplicarSituacao(await api('PUT', `${base}/questoes/${q.id}`, { dados: q }, { quieto: true }));
      } catch (erro) { alterados.add(q); throw erro; }
    }
  }));

  function aplicarSituacao(s) {
    estado = { ...estado, ...s };
    for (const i of itens) {
      const j = s.situacoes[i.id];
      if (j) { i.situacaoDaConferencia = j.situacao; i.motivos = j.motivos; if (j.situacao === 'incompleta') i.confirmada = false; }
    }
    desenharLista();
    desenharCabeca();
  }

  function receber(resposta, abrir) {
    itens = resposta.questoes;
    textos = new Map(resposta.textos.map((t) => [t.id, t]));
    imp.gabarito = resposta.gabarito;
    aplicarSituacao(resposta);
    abrirQuestao(itens.find((i) => i.id === (abrir ?? resposta.nova ?? aberta?.id)) ?? itens[0] ?? null);
  }

  // Comandos que mudam mais de uma questão esperam o que está sendo digitado ser guardado.
  const comando = async (acao) => {
    await gravador.agora();
    return tentar(() => naVez(acao));
  };

  // Lista

  const pendente = (i) => i.situacaoDaConferencia === 'duvida' || i.situacaoDaConferencia === 'incompleta';
  const visiveis = () => itens.filter((i) => !soPendentes || pendente(i) || i === aberta);

  function desenharLista() {
    const ordem = new Map(itens.map((i, n) => [i, n + 1]));
    trocar(lista, visiveis().map((i) => h('div.questao-lida', {
      role: 'option', id: `q-${i.id}`, 'data-id': i.id, 'aria-selected': String(i === aberta), classe: i.situacaoDaConferencia,
    },
    h('span.situacao', { classe: i.situacaoDaConferencia }, bolha(i.situacaoDaConferencia), h('span.so-leitor', propria ? 'Questão' : 'Número')),
    h('span.numeros', propria ? ordem.get(i) : (i.numero || '?')),
    h('span.so-leitor', `, ${SITUACOES[i.situacaoDaConferencia]}${i.confirmada ? ', confirmada' : ''}`),
    h('span.resposta-lida', { 'aria-hidden': 'true' }, i.situacao === 'anulada' ? 'anul.' : i.resposta ?? ''),
    i.confirmada && h('span.conferida', { 'aria-hidden': 'true', title: 'Confirmada' }, '✓'))));
    if (aberta) lista.setAttribute('aria-activedescendant', `q-${aberta.id}`);
    const c = estado.contas;
    resumoDaLista.textContent = [contar(c.pronta, 'pronta', 'prontas'), c.duvida && `${c.duvida} com dúvida`, c.incompleta && contar(c.incompleta, 'incompleta', 'incompletas'), c.descartada && contar(c.descartada, 'descartada', 'descartadas')].filter(Boolean).join(', ');
    const poucos = estado.faltando.slice(0, 6);
    trocar(faltando, estado.faltando.length > 0 && h('div.pilha.junta', h('p.apoio.texto-duvida', `${estado.faltando.length === 1 ? 'Falta o número' : 'Faltam os números'} ${estado.faltando.slice(0, 12).join(', ')}${estado.faltando.length > 12 ? ` e mais ${estado.faltando.length - 12}` : ''}.`),
      h('div.linha', poucos.map((n) => botao(`Incluir a ${n}`, () => incluir(n), { tipo: 'pequeno' })))));
    desfazerBotao.hidden = !estado.pode_desfazer;
  }

  lista.addEventListener('click', (e) => {
    const alvo = e.target.closest('[data-id]');
    if (alvo) irPara(itens.find((i) => i.id === Number(alvo.dataset.id)));
  });
  lista.addEventListener('keydown', (e) => {
    const v = visiveis();
    const onde = v.indexOf(aberta);
    const destino = { ArrowDown: onde + 1, ArrowUp: onde - 1, Home: 0, End: v.length - 1 }[e.key];
    if (destino === undefined || e.ctrlKey || e.altKey) {
      if (e.key === 'Enter' && !e.ctrlKey) { e.preventDefault(); pecas?.focar(); }
      return;
    }
    e.preventDefault();
    if (v[destino]) irPara(v[destino]);
  });

  function irPara(q, { focarEditor = false } = {}) {
    gravador.agora();
    abrirQuestao(q);
    if (focarEditor) pecas?.focar();
  }

  // Editor

  const intervaloDe = (id) => {
    const usam = itens.filter((i) => i.texto === id && !i.descartada);
    if (propria || usam.length < 2) return { usam, frase: 'Só esta questão usa este texto.' };
    return { usam, frase: `Vale para as questões ${usam.map((i) => i.numero).join(', ')}. Corrigir aqui corrige em todas.` };
  };

  function mudou() {
    alterados.add(aberta);
    gravador.marcar();
    desenharPrevia();
  }

  const cabecaDaQuestao = h('div.pilha.junta');
  function desenharCabeca() {
    trocar(titulo, propria ? 'Questões próprias' : imp.dados.nome);
    trocar(progresso, `${numero(estado.confirmadas)} de ${questoes(estado.total)} ${estado.confirmadas === 1 ? 'confirmada' : 'confirmadas'}`);
    revisar.disabled = !estado.total;
    if (!aberta) return;
    trocar(cabecaDaQuestao,
      h('div.linha.entre',
        h('h2', propria ? `Questão ${itens.indexOf(aberta) + 1}` : `Questão ${aberta.numero || 'sem número'}`),
        h('span.situacao', { classe: aberta.situacaoDaConferencia, id: 'situacao-da-questao' }, bolha(aberta.situacaoDaConferencia), SITUACOES[aberta.situacaoDaConferencia], aberta.confirmada && ', confirmada')),
      aberta.motivos?.length > 0 && h('ul.motivos', aberta.motivos.map((m) => h('li', m))));
  }

  function desenharPrevia() {
    trocar(previa, h('h2', 'Como vai ficar'), aberta && mostrarQuestao(aberta, { texto: textos.get(aberta.texto), comResposta: true }));
  }

  function abrirQuestao(q) {
    aberta = q;
    painel?.mostrar(q?.origem ?? [], textos.get(q?.texto)?.origem ?? []);
    desenharLista();
    document.getElementById(`q-${q?.id}`)?.scrollIntoView({ block: 'nearest' });
    if (!q) {
      pecas = null;
      trocar(centro, h('div.vazio', h('h2', 'Nenhuma questão'), h('p', 'Inclua a primeira para começar a digitar.'), botao('Incluir questão', () => incluir(), { tipo: 'principal' })));
      desenharPrevia();
      return;
    }
    if (q.descartada) {
      pecas = null;
      trocar(centro, cabecaDaQuestao, h('p.apoio', 'Esta questão não será gravada.'), h('div', botao('Trazer de volta', () => descartar(false), { tipo: 'principal' })));
      desenharCabeca();
      desenharPrevia();
      return;
    }
    pecas = editor({
      q,
      comNumero: !propria,
      partes: [...new Set(itens.map((i) => i.parte).filter(Boolean))],
      materias,
      comClassificacao: true,
      aoMudar: mudou,
      aoEscolherCampo: () => painel?.atualizarDestino(),
      texto: {
        ver: () => textos.get(q.texto),
        intervalo: () => intervaloDe(q.texto).frase,
        mudou: () => { textosAlterados.add(q.texto); gravador.marcar(); desenharPrevia(); },
        ligar: () => ligarTexto(null),
        mudarIntervalo: propria ? null : () => ligarTexto(q.texto),
        tirar: () => { q.texto = null; pecas.redesenharTexto(); mudou(); },
      },
    });
    const primeira = itens.filter((i) => !i.descartada)[0] === q;
    trocar(centro, cabecaDaQuestao, pecas.caixa,
      h('div.linha.rodape-do-editor',
        botao(digitando ? 'Confirmar e seguir' : 'Confirmar', confirmarQuestao, { tipo: 'principal', tecla: 'Ctrl Enter', atalho: 'Control+Enter' }),
        botao('Próxima com dúvida', proximaPendente, { tecla: 'N' }),
        botao('Juntar com a anterior', juntar, { tecla: 'J', disabled: primeira }),
        botao('Dividir em duas', dividir, { tecla: 'V' }),
        botao('Descartar', () => descartar(true))));
    desenharCabeca();
    desenharPrevia();
  }

  // Comandos

  async function confirmarQuestao() {
    if (!aberta || aberta.descartada) return;
    const q = aberta;
    const noEditor = centro.contains(document.activeElement);
    await gravador.agora();
    let s;
    try {
      s = await naVez(() => api('PUT', `${base}/questoes/${q.id}`, { dados: q, confirmada: true }));
    } catch (erro) {
      aplicarSituacao(await api('GET', base));
      await mostrarErro(erro);
      return;
    }
    q.confirmada = true;
    aplicarSituacao(s);
    const onde = itens.indexOf(q);
    const adiante = [...itens.slice(onde + 1), ...itens.slice(0, onde)];
    const destino = adiante.find(pendente) ?? adiante.find((i) => !i.confirmada && !i.descartada);
    if (destino) irPara(destino, { focarEditor: noEditor });
    else if (digitando) await incluir();
    else { avisar('Todas estão confirmadas.'); revisar.focus(); }
  }

  function proximaPendente() {
    const onde = itens.indexOf(aberta);
    const destino = [...itens.slice(onde + 1), ...itens.slice(0, onde + 1)].find(pendente);
    if (destino) irPara(destino); else avisar('Nenhuma questão com dúvida ou incompleta.');
  }

  async function incluir(n) {
    const r = await comando(() => api('POST', `${base}/questoes`, { numero: n }));
    if (!r) return;
    receber(r);
    pecas?.focar();
  }

  async function descartar(valor) {
    const q = aberta;
    const r = await comando(() => api('PUT', `${base}/questoes/${q.id}`, { descartada: valor }));
    if (!r) return;
    q.descartada = valor;
    aplicarSituacao(r);
    abrirQuestao(q);
    lista.focus();
  }

  async function juntar() {
    if (!aberta || aberta.descartada) return;
    const r = await comando(() => api('POST', `${base}/questoes/${aberta.id}/juntar`));
    if (!r) return;
    receber(r);
    lista.focus();
    avisar('As duas foram juntadas.', { acao: desfazer, rotulo: 'Desfazer', daTela: true });
  }

  async function dividir() {
    if (!aberta || aberta.descartada) return;
    await gravador.agora();
    const q = aberta;
    const r = await tentar(() => api('GET', `${base}/questoes/${q.id}/linhas`));
    if (!r) return;
    if (r.linhas.length < 2) { avisar('Esta questão tem uma linha só. Não há onde dividir.'); return; }
    const nome = 'corte';
    const corte = await caixa({
      titulo: 'Onde começa a segunda questão?',
      largo: true,
      corpo: h('div.pilha.junta', r.linhas.slice(1).map((l, i) => opcao('radio', [h('span.apoio', `${l.lugar === 'enunciado' ? 'Enunciado' : `Alternativa ${l.lugar}`}: `), l.texto || '(linha vazia)'], { name: nome, value: i + 1, checked: i === 0 }))),
      acoes: [{ texto: 'Cancelar', valor: null }, { texto: 'Dividir', tipo: 'principal', antes: () => Number(document.querySelector(`dialog input[name=${nome}]:checked`).value) }],
    });
    if (!corte) return;
    const feita = await comando(() => api('POST', `${base}/questoes/${q.id}/dividir`, { corte }));
    if (!feita) return;
    receber(feita);
    lista.focus();
    avisar('A questão foi dividida. Confira as duas.', { acao: desfazer, rotulo: 'Desfazer', daTela: true });
  }

  async function desfazer() {
    const r = await comando(() => api('POST', `${base}/desfazer`));
    if (r) { receber(r); avisar('Desfeito.'); }
  }

  async function ligarTexto(id) {
    const existente = textos.get(id);
    const t = { conteudo: existente?.conteudo ?? '', imagens: [...(existente?.imagens ?? [])] };
    const usam = existente ? intervaloDe(id).usam.map((i) => Number(i.numero)) : [Number(aberta.numero) || 1];
    const de = h('input', { type: 'text', inputmode: 'numeric', value: Math.min(...usam) });
    const ate = h('input', { type: 'text', inputmode: 'numeric', value: Math.max(...usam) });
    const bloco = campoDeTexto({ rotulo: 'Texto', dono: t, propriedade: 'conteudo', linhas: 8, aoMudar: () => {} });
    const q = aberta;
    let resposta;
    const outros = !existente && !propria ? [...textos.values()] : [];
    await gravador.agora();
    const feito = await caixa({
      titulo: existente ? 'Texto associado e intervalo' : 'Ligar um texto associado',
      largo: true,
      corpo: [
        outros.length > 0 && h('p.apoio', 'Para usar um texto que já está na prova, abra uma questão que o usa e mude o intervalo.'),
        bloco.caixa,
        !propria && h('fieldset.pilha.junta', h('legend.rotulo', 'Vale para as questões'), h('div.linha.intervalo', campo('De', de), campo('Até', ate))),
      ],
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Ligar', tipo: 'principal',
        antes: async () => {
          resposta = await naVez(() => api('POST', `${base}/textos`, propria
            ? { item: q.id, conteudo: t.conteudo, imagens: t.imagens }
            : { texto: id ?? null, conteudo: t.conteudo, imagens: t.imagens, de: Number(de.value), ate: Number(ate.value) }));
          return true;
        },
      }],
      aoAbrir: () => bloco.area.focus(),
    });
    if (feito && resposta) { receber(resposta, q.id); pecas?.focar(); }
  }

  async function abrirGabarito() {
    await gravador.agora();
    const temPdf = imp.arquivos?.some((a) => a.papel === 'gabarito');
    const r = await pedirGabarito({
      endereco: base,
      atual: imp.gabarito,
      pdf: !propria && {
        enviar: async (arquivo) => {
          const escolhido = await api('POST', `${base}/arquivos/gabarito`, arquivo);
          imp.arquivos = [...(imp.arquivos ?? []).filter((x) => x.papel !== 'gabarito'), escolhido];
          return api('GET', `${base}/gabarito/versoes`);
        },
        carregar: temPdf ? () => api('GET', `${base}/gabarito/versoes`, undefined, { quieto: true }) : null,
      },
    });
    if (!r) return;
    receber(r);
    avisar(`Gabarito aplicado a ${questoes(r.comparacao.aplicadas)}.`, { acao: desfazer, rotulo: 'Desfazer', daTela: true });
  }

  async function editarDados() {
    const formulario = await formularioDaProva(imp.dados);
    const feito = await caixa({
      titulo: 'Dados da prova',
      largo: true,
      corpo: formulario.caixa,
      acoes: [{ texto: 'Cancelar', valor: null }, {
        texto: 'Guardar', tipo: 'principal',
        antes: async () => {
          try { imp.dados = await api('PUT', `${base}/dados`, formulario.ler()); return true; } catch (erro) { await mostrarErro(erro); formulario.apontar(erro.erro?.campos); return false; }
        },
      }],
    });
    if (feito) desenharCabeca();
  }

  const comLetra = (letra) => ({ tecla: letra.toLowerCase(), acao: () => pecas?.responder(letra), quando: () => !!pecas });
  usarAtalhos([
    { tecla: 'ctrl+enter', nome: 'Confirmar e ir à próxima', acao: confirmarQuestao },
    { tecla: 'n', nome: 'Próxima com dúvida ou incompleta', acao: proximaPendente },
    { tecla: 'j', nome: 'Juntar com a anterior', acao: juntar },
    { tecla: 'v', nome: 'Dividir em duas', acao: dividir },
    { tecla: 'a', mostrar: 'A a F', nome: 'Marcar a resposta (C e E no certo ou errado)', acao: () => pecas?.responder('A') },
    ...['B', 'C', 'D', 'E', 'F'].map(comLetra),
    { tecla: 'x', nome: 'Marcar ou desmarcar como anulada', acao: () => pecas?.alternarAnulada() },
  ]);

  const titulo = h('h1');
  const progresso = h('p', { id: 'progresso', role: 'status' });
  const revisar = botao('Revisar e gravar', async () => { await gravador.agora(); location.hash = `#/importar/${imp.id}/resumo`; }, { tipo: 'principal' });
  const avisosDaLeitura = imp.erros.length > 0 && h('details.faixa.atencao.erros-da-planilha', { open: true },
    h('summary', `${contar(imp.erros.length, 'linha da planilha não entrou', 'linhas da planilha não entraram')}`),
    h('ul', imp.erros.map((e) => h('li', h('strong', `Linha ${e.linha}: `), e.motivo))),
    h('p.apoio', 'Inclua a questão por aqui, ou corrija a planilha e comece outra importação.'));

  // Abas: ao lado, "Página original" e "Como vai ficar"; em tela estreita, "Questão" e "Original".
  const aba = (texto, controla, escolhida, aoEscolher) => h('button.aba', {
    type: 'button', role: 'tab', 'aria-selected': String(escolhida), 'aria-controls': controla, onclick: (e) => aoEscolher(e.currentTarget),
  }, texto);
  const marcar = (botoes, escolhido) => botoes.forEach((b) => b.setAttribute('aria-selected', String(b === escolhido)));
  let lateral = previa;
  let abasEstreitas = null;
  const conferencia = h('div.conferencia', { classe: original ? 'com-original' : '', 'data-aba': 'questao' },
    h('section.folha.pilha.junta.coluna-da-lista', { 'aria-label': 'Lista de questões' }, resumoDaLista, filtro, lista, desfazerBotao, faltando),
    centro);
  if (original) {
    painel.caixa.id = 'painel-original';
    painel.caixa.setAttribute('role', 'tabpanel');
    const verOriginal = aba('Página original', 'painel-original', true, (b) => { marcar(lados, b); painel.caixa.hidden = false; previa.hidden = true; });
    const verPrevia = aba('Como vai ficar', 'previa-lateral', false, (b) => { marcar(lados, b); painel.caixa.hidden = true; previa.hidden = false; });
    const lados = [verOriginal, verPrevia];
    lateral = h('section.folha.pilha.junta.coluna-do-original', { 'aria-label': 'Original e prévia', id: 'coluna-do-original' },
      h('div.abas-laterais', { role: 'tablist', 'aria-label': 'Ao lado da questão' }, lados), painel.caixa, previa);
    const verQuestao = aba('Questão', 'coluna-da-questao', true, (b) => { marcar(estreitas, b); conferencia.dataset.aba = 'questao'; });
    const verPagina = aba('Original', 'coluna-do-original', false, (b) => { marcar(estreitas, b); conferencia.dataset.aba = 'original'; });
    const estreitas = [verQuestao, verPagina];
    abasEstreitas = h('div.abas-da-conferencia.so-estreita', { role: 'tablist', 'aria-label': 'Questão ou original' }, estreitas);
  }
  conferencia.append(lateral);

  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/importar' }, 'Importar')), titulo, progresso),
      h('div.linha',
        !propria && !imp.destino && botao('Dados da prova', editarDados),
        !propria && botao('Gabarito', abrirGabarito),
        botao('Incluir questão', () => incluir()),
        h('a.botao', { href: '#/importar' }, 'Sair'), revisar)),
    h('div.faixa.atencao.so-estreita', h('p', 'Esta tela é pequena para conferir. Funciona, mas no computador fica mais fácil.')),
    avisosDaLeitura,
    abasEstreitas,
    conferencia);

  aplicarSituacao(estado);
  const pedida = Number(endereco.consulta.get('questao'));
  abrirQuestao(itens.find((i) => i.id === pedida) ?? itens.find(pendente) ?? itens.find((i) => !i.confirmada && !i.descartada) ?? itens[0] ?? null);
  if (!itens.length && digitando) {
    const r = await tentar(() => api('POST', `${base}/questoes`, {}));
    if (r) receber(r);
  }
  return {
    sair: () => gravador.agora(),
    aoMostrar: () => {
      document.getElementById(`q-${aberta?.id}`)?.scrollIntoView({ block: 'nearest' });
      if (digitando || pedida) pecas?.focar(); else lista.focus({ preventScroll: true });
    },
  };
}
