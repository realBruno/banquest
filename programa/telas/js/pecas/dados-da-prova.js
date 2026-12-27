// Formulário com os dados da prova.

import { api, campo, h, novoId } from '../base.js';

const CAMPOS = [
  ['nome', 'Nome da prova', true], ['orgao', 'Órgão', true], ['cargo', 'Cargo', true], ['banca', 'Banca', true], ['ano', 'Ano', true],
  ['data', 'Data', false], ['carreira', 'Carreira', false], ['area', 'Área', false], ['especialidade', 'Especialidade', false],
  ['escolaridade', 'Escolaridade', false], ['formacao', 'Formação', false], ['regiao', 'Região', false], ['versao', 'Versão da prova', false],
];

export async function formularioDaProva(dados = {}, aoMudar = () => {}) {
  const sugestoes = await api('GET', '/api/provas/sugestoes');
  const entradas = {};
  const listas = [];
  const montar = ([nome, rotulo, obrigatorio]) => {
    const entrada = h('input', {
      type: nome === 'data' ? 'date' : 'text', name: nome, value: dados[nome] ?? '', required: obrigatorio,
      inputmode: nome === 'ano' ? 'numeric' : undefined, autocomplete: 'off',
      oninput: () => { entrada.removeAttribute('aria-invalid'); aoMudar(); },
    });
    if (sugestoes[nome]?.length) {
      const lista = h('datalist', { id: novoId('sugestoes') }, sugestoes[nome].map((v) => h('option', { value: v })));
      entrada.setAttribute('list', lista.id);
      listas.push(lista);
    }
    entradas[nome] = entrada;
    const apoio = nome === 'versao' ? 'Quando a prova tem mais de uma, como Tipo 1 ou Caderno Azul.' : undefined;
    return campo(rotulo, entrada, { larga: nome === 'nome', apoio });
  };
  const obrigatorios = h('div.grade', CAMPOS.filter((c) => c[2]).map(montar));
  const opcionais = h('details', { open: CAMPOS.some((c) => !c[2] && dados[c[0]]) },
    h('summary', 'Mais dados (opcional)'), h('p.apoio', 'Ajudam a filtrar depois.'), h('div.grade', CAMPOS.filter((c) => !c[2]).map(montar)));
  return {
    caixa: h('div.pilha', obrigatorios, opcionais, listas),
    ler: () => Object.fromEntries(Object.entries(entradas).map(([n, e]) => [n, e.value])),
    completo: () => CAMPOS.every(([n, , obrigatorio]) => !obrigatorio || entradas[n].value.trim()),
    apontar(campos = []) {
      for (const n of campos) entradas[n]?.setAttribute('aria-invalid', 'true');
      entradas[campos[0]]?.focus();
    },
    focar: () => entradas.nome.focus(),
  };
}
