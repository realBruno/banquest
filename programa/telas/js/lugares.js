// Onde a pessoa parou em cada lista de questões (filtro, busca, revisão): ao voltar, a mesma questão abre.
// Fica no navegador, uma questão por combinação de filtros; as combinações mais antigas saem.

const ONDE = 'lugares';
const MAXIMO = 80;

function ler() {
  try { return JSON.parse(localStorage.getItem(ONDE) || '{}') || {}; } catch { return {}; }
}

export const lugarGuardado = (chave) => ler()[chave] ?? null;

export function guardarLugar(chave, codigo) {
  const todos = ler();
  delete todos[chave]; // volta para o fim da fila: é o mais recente
  todos[chave] = codigo;
  const nomes = Object.keys(todos);
  for (const nome of nomes.slice(0, Math.max(0, nomes.length - MAXIMO))) delete todos[nome];
  try { localStorage.setItem(ONDE, JSON.stringify(todos)); } catch { /* sem guardar */ }
}
