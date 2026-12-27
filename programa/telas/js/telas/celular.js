// Preferências, Celular: ligar o acesso pela rede de casa, autorizar aparelhos com o código curto
// e remover os que não devem mais entrar (regras-gerais.md, "Uso pelo celular").

import { api, avisar, botao, campo, confirmar, dataHora, ErroDoPrograma, h, mostrarErro, opcao, tentar, trocar } from '../base.js';
import { atualizarContas } from '../principal.js';

const hora = (segundosAtras) => new Date(Date.now() - segundosAtras * 1000).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });

/** No celular: só o aviso de que aparelhos se autorizam e se removem no computador. */
export function secaoNoCelular() {
  return h('section.folha.pilha.junta.largura-leitura', { 'data-celular': '' }, h('h2', 'Celular'),
    h('p', 'Você está usando o programa por um aparelho autorizado.'),
    h('p.apoio', 'Para autorizar ou remover aparelhos, use o computador: Preferências, Celular.'));
}

/** No computador. Devolve a seção e o que fazer ao sair da tela. */
export async function secaoNoComputador() {
  let situacao = await api('GET', '/api/celular');
  let relogio = null;
  const pedidosDesenhados = new Map();
  let assinaturaDosAparelhos = '';
  let assinaturaDoCorpo = '';

  const corpo = h('div.pilha');
  const listaDePedidos = h('ul.pilha.junta.pedidos-de-acesso', { 'data-pedidos': '' });
  const semPedidos = h('p.apoio', { 'data-sem-pedidos': '' }, 'Nenhum pedido esperando. No aparelho, abra o endereço acima e toque em “Pedir acesso”.');
  const listaDeAparelhos = h('ul.pilha.junta.aparelhos', { 'data-aparelhos': '' });
  const semAparelhos = h('p.apoio', { 'data-sem-aparelhos': '' }, 'Nenhum aparelho autorizado.');
  const enderecos = h('ul.enderecos-na-rede', { 'data-enderecos': '' });

  const ligar = (ligado) => tentar(async () => {
    situacao = await api('PUT', '/api/celular', { ligado });
    desenhar();
    atualizarContas(); // começa ou para de perguntar por pedidos de acesso
    avisar(ligado ? 'Acesso pelo celular ligado.' : 'Acesso pelo celular desligado. Nenhum aparelho entra até você ligar de novo.');
  });

  const escolha = h('fieldset.pilha.junta', { 'data-preferencia': 'celular.ligado' },
    h('legend.rotulo', 'Permitir o acesso pela rede de casa'),
    h('p.apoio', 'Começa desligado. Ligado, um aparelho só vê seus dados depois de autorizado aqui.'),
    h('div.linha', [[true, 'Sim'], [false, 'Não']].map(([valor, texto]) => opcao('radio', texto, {
      name: 'celular.ligado', value: String(valor), checked: situacao.ligado === valor,
      onchange: async () => {
        if (await ligar(valor) === undefined) {
          // Não deu certo (porta ocupada, por exemplo): a escolha volta como estava.
          for (const r of escolha.querySelectorAll('input')) r.checked = r.value === String(situacao.ligado);
        }
      },
    }))));

  const porta = h('input', { type: 'number', min: 1024, max: 65535, step: 1, inputmode: 'numeric', value: situacao.porta, id: 'porta-do-celular' });
  const trocarPorta = h('details.trocar-porta',
    h('summary', 'Se o endereço não abrir no aparelho'),
    h('div.pilha.junta',
      h('p.apoio', 'Confira se o aparelho está na mesma rede sem fio que o computador.'),
      h('p.apoio', 'Se o computador tem firewall ou VPN ligados, eles podem barrar o aparelho: a porta precisa estar liberada para a rede de casa, e a VPN precisa permitir a rede local.'),
      h('p.apoio', 'Se outro programa usa a mesma porta, troque o número abaixo.'),
      h('form.linha', {
        novalidate: true,
        onsubmit: async (e) => {
          e.preventDefault();
          porta.removeAttribute('aria-invalid');
          const valor = Number(porta.value);
          const r = await tentar(() => api('PUT', '/api/celular', { ligado: situacao.ligado, porta: Number.isInteger(valor) ? valor : porta.value }));
          if (!r) { porta.setAttribute('aria-invalid', 'true'); return; }
          situacao = r;
          desenhar();
          avisar(`Porta ${r.porta} guardada.`);
        },
      }, campo('Porta', porta, { apoio: 'De 1024 a 65535. O endereço do aparelho muda junto.' }), botao('Salvar a porta', null, { type: 'submit' }))));

  function desenharPedido(pedido) {
    const codigo = h('input', {
      type: 'text', inputmode: 'numeric', autocomplete: 'off', spellcheck: 'false', maxlength: 7,
      'aria-label': `Código mostrado em ${pedido.nome}`, placeholder: '000 000',
    });
    const erro = h('p.erro-do-campo', { role: 'alert', hidden: true });
    const item = h('li.folha.pedido-de-acesso', { 'data-pedido': pedido.id },
      h('p', h('strong', pedido.nome), h('span.apoio', ` · pediu às ${hora(pedido.ha)}`)),
      h('form.linha', {
        novalidate: true,
        onsubmit: async (e) => {
          e.preventDefault();
          erro.hidden = true;
          codigo.removeAttribute('aria-invalid');
          try {
            const r = await api('POST', `/api/celular/pedidos/${pedido.id}/autorizar`, { codigo: codigo.value });
            situacao = r;
            desenhar();
            avisar(`${r.autorizado} autorizado. No aparelho, o programa abre sozinho.`);
          } catch (falha) {
            if (falha instanceof ErroDoPrograma && ['codigo_errado', 'codigo_recusado'].includes(falha.erro.codigo)) {
              erro.textContent = `${falha.erro.houve} ${falha.erro.fazer}`;
              erro.hidden = false;
              codigo.setAttribute('aria-invalid', 'true');
              codigo.focus();
              if (falha.erro.codigo === 'codigo_recusado') atualizar();
            } else {
              mostrarErro(falha);
              atualizar();
            }
          }
        },
      }, codigo, botao('Autorizar', null, { type: 'submit', tipo: 'principal' }),
      botao('Recusar', () => tentar(async () => { situacao = await api('POST', `/api/celular/pedidos/${pedido.id}/recusar`, {}); desenhar(); }), { tipo: 'discreto' })),
      erro);
    return item;
  }

  function desenharPedidos() {
    const ids = situacao.pedidos.map((p) => p.id);
    for (const id of [...pedidosDesenhados.keys()]) {
      if (!ids.includes(id)) { pedidosDesenhados.get(id).remove(); pedidosDesenhados.delete(id); }
    }
    for (const pedido of situacao.pedidos) {
      if (pedidosDesenhados.has(pedido.id)) continue;
      const item = desenharPedido(pedido);
      pedidosDesenhados.set(pedido.id, item);
      listaDePedidos.append(item);
    }
    semPedidos.hidden = situacao.pedidos.length > 0;
  }

  function desenharAparelhos() {
    const assinatura = JSON.stringify(situacao.aparelhos);
    if (assinatura === assinaturaDosAparelhos) return;
    assinaturaDosAparelhos = assinatura;
    trocar(listaDeAparelhos, situacao.aparelhos.map((a) => h('li.linha.aparelho', { 'data-aparelho': a.id },
      h('div.pilha.junta.crescer', h('strong', a.nome),
        h('span.apoio', `Autorizado em ${dataHora(a.autorizado_em)}${a.visto_em ? ` · usado pela última vez em ${dataHora(a.visto_em)}` : ''}`)),
      botao('Remover', async () => {
        const certo = await confirmar('Remover este aparelho?', [`${a.nome} deixa de ver seus dados na hora.`, 'Para voltar a usar, ele precisa pedir acesso de novo.'], 'Remover', { perigo: true });
        if (!certo) return;
        await tentar(async () => {
          situacao = await api('DELETE', `/api/celular/aparelhos/${a.id}`);
          desenhar();
          avisar(`${a.nome} removido.`);
        });
      }, { tipo: 'perigo pequeno', 'aria-label': `Remover ${a.nome}` }))));
    semAparelhos.hidden = situacao.aparelhos.length > 0;
  }

  function desenhar() {
    for (const r of escolha.querySelectorAll('input')) r.checked = r.value === String(situacao.ligado);
    // O corpo só é refeito quando muda: refazer a cada volta tiraria o foco de quem digita o código.
    const assinatura = JSON.stringify([situacao.ligado, situacao.enderecos, situacao.porta]);
    if (assinatura !== assinaturaDoCorpo) desenharCorpo();
    assinaturaDoCorpo = assinatura;
    desenharPedidos();
    desenharAparelhos();
    clearTimeout(relogio);
    if (situacao.ligado) relogio = setTimeout(atualizar, 3000);
  }

  function desenharCorpo() {
    porta.value = situacao.porta;
    trocar(enderecos, situacao.enderecos.length
      ? situacao.enderecos.map((e) => h('li', h('code.endereco-na-rede', e)))
      : h('li.apoio', situacao.rede_do_docker
        ? ['http://', h('em', 'número deste computador na rede'), `:${situacao.porta}/. No Linux, o comando `, h('code', 'hostname -I'), ' mostra esse número.']
        : 'Este computador não parece estar numa rede. Conecte-o à rede de casa e abra esta tela de novo.'));
    trocar(corpo, situacao.ligado
      ? [h('div.pilha.junta', h('p', 'No aparelho, conectado à mesma rede de casa, abra no navegador:'), enderecos,
          h('p.apoio', 'O programa precisa estar ligado neste computador enquanto você usa o aparelho.')),
        h('div.pilha.junta', h('h3', 'Pedidos de acesso'), semPedidos, listaDePedidos),
        !situacao.rede_do_docker && trocarPorta] // nela, a porta é a do compose.portas.yaml
      : [h('p.apoio', 'Desligado: nenhum outro aparelho recebe resposta do programa.')]);
  }

  async function atualizar() {
    clearTimeout(relogio);
    try {
      situacao = await api('GET', '/api/celular', undefined, { quieto: true });
    } catch { /* tenta de novo na próxima volta */ }
    if (!secao.isConnected) return;
    desenhar();
  }

  const secao = h('section.folha.pilha.largura-leitura', { 'data-celular': '', 'aria-labelledby': 'titulo-celular' },
    h('h2', { id: 'titulo-celular' }, 'Celular'),
    h('p.apoio', 'Use o programa pelo celular ou pelo tablet, na rede de casa.'),
    escolha, corpo,
    h('div.pilha.junta', h('h3', 'Aparelhos autorizados'), semAparelhos, listaDeAparelhos));
  desenhar();
  return { secao, sair: () => clearTimeout(relogio) };
}
