// O caderno: barra com cronômetro, as seis abas e a resolução das questões.

import { api, botao, confirmar, h, tentar, trocar, usarAtalhos } from '../base.js';
import { icone } from '../icones.js';
import { montarResolucao, tempoEscrito } from '../pecas/resolver.js';

const ABAS = {
  questoes: 'Questões',
  indice: 'Índice',
  estatisticas: 'Estatísticas',
  gabarito: 'Gabarito',
  configuracoes: 'Configurações',
  impressao: 'Impressão',
};

// O cronômetro continua entre as abas do mesmo caderno: fica guardado aqui enquanto ele está aberto.
const relogios = new Map();
let largura = 'normal';

function relogioDo(caderno) {
  let r = relogios.get(caderno.id);
  if (!r) {
    r = { base: caderno.tempo, desde: Date.now(), pausado: false, porQuestao: new Map() };
    relogios.set(caderno.id, r);
  }
  return r;
}
const segundos = (r) => r.base + (r.pausado ? 0 : (Date.now() - r.desde) / 1000);

export async function abrir(raiz, endereco) {
  const id = Number(endereco.partes[0]);
  const aba = ABAS[endereco.partes[1]] ? endereco.partes[1] : 'questoes';
  const caderno = await api('GET', `/api/cadernos/${id}`);
  endereco.titulo(caderno.nome);
  const relogio = relogioDo(caderno);
  let resolucao = null;

  // Barra do caderno: caminho, cronômetro com pausa, modo leitura e largura

  const mostrador = h('span.cronometro.numeros', { 'aria-label': 'Tempo no caderno', 'data-cronometro': '' });
  const pausar = botao('', () => trocarPausa(), { tipo: 'discreto pequeno so-icone', 'data-pausar': '' });
  const leitura = botao(icone('leitura'), () => trocarLeitura(), { tipo: 'discreto pequeno so-icone', 'aria-label': 'Modo leitura', atalho: 'L', title: 'Modo leitura: esconde o menu (tecla L)', 'aria-pressed': String(document.body.classList.contains('modo-leitura')) });
  const larga = botao(icone('largura'), () => trocarLargura(), { tipo: 'discreto pequeno so-icone so-larga', 'aria-label': 'Usar a largura toda', title: 'Usar a largura toda da janela', 'aria-pressed': String(largura === 'larga') });
  function desenharRelogio() {
    mostrador.textContent = tempoEscrito(segundos(relogio));
    if (pausar.getAttribute('aria-pressed') === String(relogio.pausado)) return; // só o tempo andou
    trocar(pausar, icone(relogio.pausado ? 'continuar' : 'pausar'), h('span.so-leitor', relogio.pausado ? 'Continuar' : 'Pausar'));
    pausar.title = `${relogio.pausado ? 'Continuar' : 'Pausar'} o cronômetro (tecla P)`;
    pausar.setAttribute('aria-pressed', String(relogio.pausado));
    mostrador.classList.toggle('pausado', relogio.pausado);
  }
  function trocarPausa() {
    resolucao?.aoPausar(); // fecha a conta do tempo da questão antes de mudar
    if (relogio.pausado) { relogio.desde = Date.now(); relogio.pausado = false; } else { relogio.base = segundos(relogio); relogio.pausado = true; }
    desenharRelogio();
    guardar();
  }
  function trocarLeitura() {
    const ligado = document.body.classList.toggle('modo-leitura');
    leitura.setAttribute('aria-pressed', String(ligado));
  }
  function trocarLargura() {
    largura = largura === 'larga' ? 'normal' : 'larga';
    raiz.classList.toggle('tela-larga', largura === 'larga');
    larga.setAttribute('aria-pressed', String(largura === 'larga'));
  }
  desenharRelogio();
  const relogioNaTela = setInterval(desenharRelogio, 1000);

  // Guardar tempo e posição: de tempos em tempos e ao sair
  let guardando = null;
  function guardar() {
    const questao = resolucao?.atual() ?? null;
    guardando = api('PUT', `/api/cadernos/${id}/lugar`, { questao, tempo: Math.floor(segundos(relogio)) }, { quieto: true }).catch(() => {});
    return guardando;
  }
  const guardarDeTempos = setInterval(guardar, 15000);

  const abas = h('nav.abas', { 'aria-label': 'Abas do caderno' }, h('ul', Object.entries(ABAS).map(([nome, titulo]) => h('li',
    h('a', {
      href: `#/caderno/${id}/${nome}`, 'aria-current': nome === aba ? 'page' : undefined, 'data-aba': nome,
      onclick: (e) => { e.preventDefault(); location.replace(`#/caderno/${id}/${nome}`); }, // o voltar do navegador sai do caderno
    }, titulo)))));
  const conteudo = h('div.conteudo-da-aba');
  trocar(raiz,
    h('div.cabeca.cabeca-do-caderno', h('div',
      h('p.migalha', h('a', { href: '#/cadernos' }, 'Cadernos'), caderno.caminho.map((nome, i) => [' › ', i === caderno.caminho.length - 1
        ? h('a', { href: `#/cadernos/${caderno.pasta}` }, nome) : nome])),
      h('h1', { tabindex: -1 }, caderno.nome)),
    h('div.linha.barra-do-caderno', h('span.linha.tempo-do-caderno', mostrador, pausar), leitura, larga,
      caderno.itens.length > 0 && h('a.botao.pequeno', { href: `#/simulados/novo?caderno=${id}` }, icone('simulados'), 'Fazer simulado'))),
    abas, conteudo);
  raiz.classList.toggle('tela-larga', largura === 'larga');

  const comuns = [
    { tecla: 'p', nome: 'Pausar ou continuar o cronômetro', quando: (e) => !e.shiftKey, acao: trocarPausa },
    { tecla: 'l', nome: 'Modo leitura', acao: trocarLeitura },
  ];

  if (aba === 'questoes' && !caderno.itens.length) {
    // A prova das questões foi apagada de vez: o caderno fica, sem nada para resolver.
    trocar(conteudo, h('section.folha', h('div.vazio', { 'data-caderno-vazio': '' }, h('h2', 'Este caderno está sem questões'),
      h('p', 'As questões dele foram apagadas de vez. Verifique se há questões novas na aba Configurações ou crie outro caderno pelo filtro.'),
      h('div.linha', h('a.botao.principal', { href: '#/filtro' }, 'Abrir o filtro'), h('a.botao', { href: `#/caderno/${id}/configuracoes` }, 'Configurações')))));
    usarAtalhos(comuns);
    return saida();
  }
  if (aba === 'questoes') {
    const pedida = Number(endereco.consulta.get('n'));
    const inicio = Number.isInteger(pedida) && pedida >= 1 && pedida <= caderno.itens.length ? pedida - 1 : caderno.posicao;
    resolucao = montarResolucao({
      raiz: conteudo, caderno, inicio, relogio, ocultar: caderno.ocultar,
      aoPlacar: () => {},
      aoRecarregar: (posicao) => location.replace(`#/caderno/${id}/questoes?n=${posicao + 1}&r=${Date.now()}`),
    });
    // O número pedido no endereço vale uma vez: ao voltar, vale a questão em que a pessoa parou.
    if (endereco.consulta.has('n')) history.replaceState(history.state, '', `#/caderno/${id}/questoes`);
    usarAtalhos([...comuns, ...resolucao.atalhos]);
    // Guarda logo a posição ao trocar de questão, além de tempos em tempos.
    let ultima = null;
    const vigia = setInterval(() => { const agora = resolucao.atual(); if (ultima !== null && agora !== ultima) guardar(); ultima = agora; }, 700);
    const sairDaResolucao = () => clearInterval(vigia);
    return saida(sairDaResolucao);
  }

  const { abrirAba } = await import('../pecas/abas-do-caderno.js');
  const extra = await abrirAba(aba, { raiz: conteudo, caderno, relogio, irParaQuestoes: (n) => location.replace(`#/caderno/${id}/questoes${n ? `?n=${n}` : ''}`) });
  usarAtalhos([...comuns, ...(extra?.atalhos ?? [])]);
  return saida(extra?.sair);

  function saida(antes) {
    return {
      aoMostrar: () => raiz.querySelector('h1')?.focus({ preventScroll: true }),
      naoSalvo: () => Boolean(resolucao?.naoSalvo()),
      podeSair: async () => !resolucao?.naoSalvo() || confirmar('Sair sem salvar o texto?', 'O texto que você escreveu no painel da questão ainda não foi salvo.', 'Sair sem salvar', { perigo: true }),
      async sair() {
        antes?.();
        resolucao?.sair();
        clearInterval(relogioNaTela);
        clearInterval(guardarDeTempos);
        const continua = location.hash.startsWith(`#/caderno/${id}/`) || location.hash === `#/caderno/${id}`;
        await tentar(() => guardar());
        if (!continua) {
          relogios.delete(id);
          document.body.classList.remove('modo-leitura');
        }
      },
    };
  }
}
