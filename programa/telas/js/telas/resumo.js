import { api, botao, contar, h, numero, opcao, questoes, tentar, trocar } from '../base.js';
import { atualizarContas } from '../principal.js';

export async function abrirResumo(raiz, endereco) {
  const id = endereco.partes[0];
  const imp = await api('GET', `/api/importacoes/${id}`);
  const propria = imp.caminho === 'propria';
  const conteudo = h('div');
  let r;

  async function carregar() {
    r = await api('POST', `/api/importacoes/${id}/resumo`);
    desenhar();
  }

  const irA = (q) => h('a.botao.pequeno', { href: `#/importar/${id}?questao=${q.id}` }, propria ? 'Ir para a questão' : `Ir para a questão ${q.numero ?? 'sem número'}`);

  function desenhar() {
    const impedida = r.incompletas.length > 0 || !r.total;
    const avisos = [
      r.com_duvida.length && [`${contar(r.com_duvida.length, 'questão com dúvida', 'questões com dúvida')}, que ${r.com_duvida.length === 1 ? 'será gravada como está' : 'serão gravadas como estão'}.`, r.com_duvida.slice(0, 5).map(irA)],
      r.faltando.length && [`${r.faltando.length === 1 ? 'Falta o número' : 'Faltam os números'} ${r.faltando.slice(0, 20).join(', ')}.`],
      r.sem_resposta && [`${contar(r.sem_resposta, 'questão sem gabarito', 'questões sem gabarito')}. ${r.sem_resposta === 1 ? 'Ela só poderá ser resolvida' : 'Elas só poderão ser resolvidas'} quando ele chegar.`],
      r.linhas_com_erro && [`${contar(r.linhas_com_erro, 'linha da planilha não entrou', 'linhas da planilha não entraram')}.`],
      r.textos_soltos > 0 && [`${contar(r.textos_soltos, 'texto associado não está ligado a nenhuma questão e não será gravado', 'textos associados não estão ligados a nenhuma questão e não serão gravados')}.`],
      r.descartadas && [`${contar(r.descartadas, 'questão descartada, que fica de fora', 'questões descartadas, que ficam de fora')}.`],
    ].filter(Boolean);
    const total = (rotulo, valor) => h('div', h('dt.apoio', rotulo), h('dd.numeros', numero(valor)));
    const gravar = botao(`Gravar ${questoes(r.total)}`, acaoGravar, { tipo: 'principal', id: 'gravar', disabled: impedida });

    // Pedido do usuário em 22/12/2026: avisar quando a prova parece já existir (a maior parte das questões já está numa prova).
    const parecida = r.parecida && h('div.faixa.atencao', { 'data-parecida': '' },
      h('div.pilha.junta',
        h('p', 'Esta prova parece já existir: ', h('a', { href: `#/provas/${r.parecida.prova}` }, r.parecida.nome),
          ` já tem ${numero(r.parecida.iguais)} das ${questoes(r.parecida.total)} desta.`),
        h('p.apoio', 'Completar põe nela só as questões que faltam. Se for outra prova, grave assim mesmo.')),
      botao('Completar a que existe', async () => {
        const feito = await tentar(() => api('POST', `/api/importacoes/${id}/completar`, { prova: r.parecida.prova }));
        if (feito) await abrirResumo(raiz, endereco);
      }, { tipo: 'principal' }));
    trocar(conteudo,
      parecida,
      impedida && h('div.faixa.falha', { role: 'alert' },
        h('p', r.total ? `Não dá para gravar ainda: ${contar(r.incompletas.length, 'questão está incompleta', 'questões estão incompletas')}. Complete ou descarte.` : 'Não há nenhuma questão para gravar.'),
        h('div.linha', r.incompletas.slice(0, 5).map(irA))),
      h('section.folha.pilha', h('h2', 'O que será gravado'),
        h('dl.totais.seis', total('Questões', r.total), total('Novas', r.novas), total('Reaproveitadas', r.reaproveitadas), total('Anuladas', r.anuladas), total('Sem gabarito', r.sem_resposta), total('Confirmadas', r.confirmadas)),
        avisos.length > 0 && h('ul.lista', avisos.map(([texto, acoes]) => h('li.pilha.junta', h('p.texto-duvida', texto), acoes && h('div.linha', acoes)))),
        !propria && !imp.destino && r.com_resposta > 0 && h('fieldset.pilha.junta', h('legend.rotulo', 'O gabarito usado é'), h('div.linha',
          opcao('radio', 'Preliminar', { name: 'gabarito', value: 'preliminar', checked: r.gabarito !== 'definitivo' }),
          opcao('radio', 'Definitivo', { name: 'gabarito', value: 'definitivo', checked: r.gabarito === 'definitivo' })))),
      r.repetidas.length > 0 && repetidas(),
      r.nos_novos.length > 0 && h('section.folha.pilha.junta', h('h2', `${contar(r.nos_novos.length, 'matéria ou assunto novo', 'matérias e assuntos novos')} na sua árvore`),
        h('div.rolagem.previa-caixa', h('ul', r.nos_novos.map((n) => h('li', n))))),
      h('div.linha.acoes-finais', gravar, h('a.botao', { href: `#/importar/${id}` }, 'Voltar à conferência')));
  }

  function repetidas() {
    const iguais = r.repetidas.filter((x) => !x.diferencas.length).length;
    const DIFERENCA = { resposta: 'a resposta é diferente', texto: 'o texto associado é diferente', imagens: 'as imagens são diferentes' };
    return h('section.folha.pilha', h('h2', contar(r.repetidas.length, 'questão que você já tem', 'questões que você já tem')),
      h('p.apoio', 'Usar a que já existe mantém o histórico, a anotação e a classificação, e liga a questão também a esta prova.',
        iguais < r.repetidas.length ? ' Quando algo é diferente, elas ficam separadas, a menos que você decida juntar.' : ''),
      h('ul.lista', r.repetidas.map((x) => {
        const escolha = (valor, texto) => opcao('radio', texto, {
          name: `repetida-${x.id}`, value: valor, checked: x.decisao === valor,
          onchange: () => tentar(async () => { await api('PUT', `/api/importacoes/${id}/questoes/${x.id}/repetida`, { codigo: x.codigo, decisao: valor }); await carregar(); conteudo.querySelector(`input[name="repetida-${x.id}"]:checked`)?.focus(); }),
        });
        const outraResposta = x.diferencas.includes('resposta');
        return h('li', h('fieldset.pilha.junta',
          h('legend', h('strong', propria ? 'Sua questão' : `Questão ${x.numero}`), `, igual à de código ${x.codigo}${x.provas.length ? `, de ${x.provas.join('; ')}` : ', que é sua'}`),
          h('p.apoio', x.enunciado),
          x.diferencas.length > 0 && h('p.texto-duvida', `Mas ${x.diferencas.map((d) => DIFERENCA[d]).join(' e ')}.${outraResposta ? ` A que existe: ${x.resposta_atual}. Esta: ${x.resposta_nova}.` : ''}`),
          escolha('usar', outraResposta ? `Usar a que já existe, com a resposta dela (${x.resposta_atual})` : 'Usar a que já existe'),
          outraResposta && escolha('usar_resposta_nova', `Usar a que já existe e mudar a resposta para ${x.resposta_nova}${x.respostas ? `, corrigindo de novo ${contar(x.respostas, 'resposta antiga', 'respostas antigas')}` : ''}`),
          escolha('separada', 'Gravar como outra questão')));
      })));
  }

  async function acaoGravar() {
    const gabarito = conteudo.querySelector('input[name=gabarito]:checked')?.value;
    const feito = await tentar(() => api('POST', `/api/importacoes/${id}/gravar`, { gabarito }));
    if (!feito) { await tentar(carregar); return; }
    atualizarContas();
    const total = feito.criadas + feito.reaproveitadas;
    const titulo = h('h1', { tabindex: -1 }, `${questoes(total)} ${total === 1 ? 'gravada' : 'gravadas'}`);
    trocar(raiz,
      h('div.cabeca', h('div', titulo, h('p', propria ? 'Ficam na lista de questões próprias.' : imp.dados.nome))),
      h('section.folha.pilha.largura-leitura',
        h('p', `${contar(feito.criadas, 'nova', 'novas')} e ${contar(feito.reaproveitadas, 'reaproveitada', 'reaproveitadas')}.${feito.respostas_alteradas ? ` ${contar(feito.respostas_alteradas, 'resposta antiga mudou', 'respostas antigas mudaram')} de resultado.` : ''}`),
        h('p', feito.sem_materia ? `${questoes(feito.sem_materia)} ainda sem matéria.` : 'Todas já têm matéria.'),
        h('div.linha',
          feito.sem_materia > 0 && h('a.botao.principal', { href: feito.prova ? `#/classificar?prova=${feito.prova}` : '#/classificar' }, 'Classificar agora'),
          h('a.botao', { classe: feito.sem_materia ? '' : 'principal', href: feito.prova ? `#/provas/${feito.prova}` : '#/provas/proprias' }, propria ? 'Ver as questões próprias' : 'Ver a prova'),
          h('a.botao', { href: '#/importar' }, 'Importar mais'))));
    titulo.focus();
  }

  trocar(raiz,
    h('div.cabeca', h('div', h('p.migalha', h('a', { href: '#/importar' }, 'Importar'), ' › ', h('a', { href: `#/importar/${id}` }, propria ? 'Questões próprias' : imp.dados.nome)),
      h('h1', 'Revisar e gravar'), h('p', imp.destino ? 'As questões entram na prova que já existe.' : 'Confira os totais. A gravação é de uma vez: ou entra tudo, ou nada muda.'))),
    conteudo);
  await carregar();
}
