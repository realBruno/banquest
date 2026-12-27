import { api, avisar, botao, campo, confirmar, contar, formatar, h, opcao, tentar, trocar } from '../base.js';

async function desligar() {
  const certo = await confirmar('Desligar o programa?', ['Seus dados continuam gravados.', 'Para usar de novo, abra pelo ícone.'], 'Desligar');
  if (!certo || await tentar(() => api('POST', '/api/desligar', {})) === undefined) return;
  document.title = 'Programa desligado';
  trocar(document.body, h('main.folha.pilha.programa-desligado', { tabIndex: -1 }, h('h1', 'O programa foi desligado'),
    h('p', 'Seus dados estão gravados. Pode fechar esta aba.'), h('p.apoio', 'Para usar de novo, abra pelo ícone.')));
  document.querySelector('main').focus();
}

export async function abrir(raiz, endereco) {
  if (endereco.partes[0] === 'copia') {
    const { abrirCopia } = await import('./copia.js');
    return abrirCopia(raiz, endereco);
  }
  const [estado, metaAtual] = await Promise.all([api('GET', '/api/estado'), api('GET', '/api/meta')]);
  const { secaoNoCelular, secaoNoComputador } = await import('./celular.js');
  const celular = estado.no_celular ? { secao: secaoNoCelular(), sair: () => {} } : await secaoNoComputador();
  const p = estado.preferencias;
  const pagina = document.documentElement;

  const grupo = (titulo, chave, opcoes, apoio) => h('fieldset.pilha.junta', h('legend.rotulo', titulo),
    apoio && h('p.apoio', apoio),
    h('div.linha', opcoes.map(([valor, texto]) => opcao('radio', texto, {
      name: chave, value: valor, checked: p[chave] === valor,
      onchange: () => tentar(async () => {
        await api('PUT', '/api/preferencias', { [chave]: valor });
        pagina.dataset[chave] = valor;
      }),
    }))));

  // Sim ou não, guardado na hora.
  const simOuNao = (titulo, chave, apoio, { invertido = false } = {}) => {
    const ligado = invertido ? !p[chave] : p[chave];
    return h('fieldset.pilha.junta', { 'data-preferencia': chave }, h('legend.rotulo', titulo), apoio && h('p.apoio', apoio),
      h('div.linha', [[true, 'Sim'], [false, 'Não']].map(([valor, texto]) => opcao('radio', texto, {
        name: chave, value: String(valor), checked: ligado === valor,
        onchange: () => tentar(async () => {
          p[chave] = invertido ? !valor : valor;
          await api('PUT', '/api/preferencias', { [chave]: p[chave] });
        }),
      }))));
  };

  const meta = h('input', { type: 'number', min: 1, max: 200, step: 1, inputmode: 'numeric', value: metaAtual.meta, id: 'meta-diaria', 'aria-describedby': 'apoio-meta' });
  const guardarMeta = h('form.pilha.junta.campo-da-meta', {
    novalidate: true,
    onsubmit: async (e) => {
      e.preventDefault();
      const valor = Number(meta.value);
      meta.removeAttribute('aria-invalid');
      const r = await tentar(() => api('PUT', '/api/meta', { valor: Number.isInteger(valor) ? valor : meta.value }));
      if (r) avisar(`Meta diária: ${contar(r.meta, 'acerto', 'acertos')}. Os dias passados não mudam.`);
      else meta.setAttribute('aria-invalid', 'true');
    },
  }, h('div.linha', campo('Meta diária de acertos', meta), botao('Salvar a meta', null, { type: 'submit' })),
  h('p.apoio', { id: 'apoio-meta' }, 'De 1 a 200. Vale de hoje em diante; os dias passados continuam com a meta que tinham.'));

  trocar(raiz,
    h('div.cabeca', h('div', h('h1', 'Preferências'), h('p', 'Cada escolha é guardada na hora.'))),
    h('section.folha.pilha.largura-leitura', { 'aria-labelledby': 'titulo-estudo' }, h('h2', { id: 'titulo-estudo' }, 'Estudo'),
      guardarMeta,
      simOuNao('Acertos e erros no caderno', 'ocultar.placar', 'Mostra o placar enquanto você resolve. Com “Não”, o placar fica escondido até você pedir.', { invertido: true }),
      simOuNao('Animação da sequência', 'sequencia.animacao', 'Comemora quando você cumpre a meta do dia.'),
      grupo('Pontuação das estatísticas', 'estatisticas.pontuacao', [['normal', 'Normal'], ['liquida', 'Líquida (cada erro anula um acerto)']]),
      grupo('Respostas que contam nas estatísticas', 'estatisticas.contagem', [['todas', 'Todas as respostas'], ['ultima', 'Só a última de cada questão']])),
    h('section.folha.pilha.largura-leitura', h('h2', 'Aparência'),
      grupo('Tema', 'tema', [['sistema', 'Igual ao do sistema'], ['claro', 'Claro'], ['escuro', 'Escuro']]),
      grupo('Tamanho da letra nas telas de leitura', 'letra', [[90, 'Pequena'], [100, 'Normal'], [115, 'Média'], [130, 'Grande'], [150, 'Muito grande']]),
      grupo('Espaçamento nas telas de leitura', 'espacamento', [['compacto', 'Compacto'], ['normal', 'Normal'], ['amplo', 'Amplo']]),
      h('div.pilha.junta', h('p.rotulo', 'Como fica'), h('div.leitura.folha', { id: 'amostra' },
        formatar('Um reservatório com capacidade de 600 litros recebe água de duas torneiras.\nConsiderando que a primeira despeja **12 litros por minuto** e a segunda, 8, assinale a alternativa que indica o tempo necessário para enchê-lo.')))),
    celular.secao,
    h('section.folha.pilha.junta.largura-leitura', h('h2', 'Cópia de segurança'),
      h('p.apoio', estado.no_celular
        ? 'A única proteção contra um defeito no computador. Pelo celular, dá para ver como ela está; para mudar, use o computador.'
        : 'A única proteção contra um defeito no computador. Também é por aqui que se restaura uma cópia e se exporta para planilha.'),
      h('div.linha', h('a.botao', { href: '#/preferencias/copia' }, estado.no_celular ? 'Ver a cópia de segurança' : 'Abrir a cópia de segurança'))),
    h('section.folha.pilha.junta.largura-leitura', h('h2', 'Onde ficam seus dados'),
      h('p', { id: 'pasta-dos-dados' }, estado.pasta),
      h('p.apoio', 'Tudo fica nesta pasta, neste computador. Nada é enviado para a internet.')),
    estado.pode_desligar && h('section.folha.pilha.junta.largura-leitura', { 'data-desligar': '' }, h('h2', 'Desligar o programa'),
      h('p.apoio', `Fechar a aba do navegador não desliga o programa: ele continua em ${location.origin}, pronto para abrir de novo.`),
      h('div.linha', botao('Desligar o programa', desligar, { tipo: 'perigo' }))));
  return { sair: celular.sair };
}
