import { api, botao, dataHora, gravarSozinho, h, numero, questoes, trocar } from '../base.js';
import { criarCaderno } from '../pecas/criar-caderno.js';

export async function abrirAssunto(raiz, endereco) {
  const id = endereco.partes[0];
  const a = await api('GET', `/api/arvore/${id}`);
  endereco.titulo(a.nome);
  const quando = h('p.apoio', { role: 'status' }, a.nota_em ? `Guardada ${dataHora(a.nota_em)}` : 'Guarda sozinha enquanto você escreve.');
  const nota = h('textarea.leitura', { rows: 14, value: a.nota, id: 'nota', 'aria-label': 'Nota do assunto' });
  const gravador = gravarSozinho(async () => {
    const r = await api('PUT', `/api/arvore/${id}/nota`, { nota: nota.value }, { quieto: true });
    quando.textContent = `Guardada ${dataHora(r.nota_em)}`;
  });
  nota.addEventListener('input', () => { quando.textContent = 'Guardando…'; gravador.marcar(); });
  nota.addEventListener('blur', () => gravador.agora());
  const total = (rotulo, valor) => h('div', h('dt.apoio', rotulo), h('dd.numeros', numero(valor)));

  trocar(raiz,
    h('div.cabeca', h('div',
      h('p.migalha', h('a', { href: '#/arvore' }, 'Matérias e assuntos'), a.caminho.map((c) => ` › ${c}`)),
      h('h1', a.nome),
      h('p', `${questoes(a.total)}${a.filhos.length ? ', somando os assuntos de dentro' : ''}.`)),
      a.total > 0 && botao('Criar caderno', () => criarCaderno({
        origem: [{ tipo: 'no', no: Number(id) }], nome: a.nome, titulo: `Caderno de ${a.nome}`,
        apoio: a.filhos.length ? 'Os assuntos de dentro entram junto.' : undefined,
      }), { tipo: 'principal' })),
    h('div.duas-colunas',
      h('section.folha.pilha.junta', h('h2', 'Minha nota'), nota, quando),
      h('div',
        h('section.folha', h('h2', 'Totais'), h('dl.totais', total('Questões', a.total), total('Anuladas', a.anuladas), total('Sem gabarito', a.sem_resposta)),
          h('p', h('a', { href: '#/estatisticas/desempenho' }, 'Ver o desempenho por assunto'))),
        a.filhos.length > 0 && h('section.folha', h('h2', 'Assuntos de dentro'), h('ul.pilha.junta', a.filhos.map((f) => h('li', h('a', { href: `#/arvore/${f.id}` }, f.nome))))))));
  return { sair: () => gravador.agora() };
}
