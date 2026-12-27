// Página de um aparelho sem acesso (regras-gerais.md, "Uso pelo celular"). Ela não usa nenhum dado:
// só pede acesso, mostra o código e espera a autorização feita no computador.

const $ = (seletor) => document.querySelector(seletor);
let relogio = null;

function mostrar(parte) {
  for (const nome of ['inicio', 'esperando', 'parou']) $(`[data-${nome}]`).hidden = nome !== parte;
}

async function pedir(metodo, caminho) {
  const resposta = await fetch(caminho, { method: metodo, headers: { 'X-Programa': '1' }, credentials: 'same-origin' });
  const dados = await resposta.json();
  if (!resposta.ok) throw new Error(dados.erro?.houve || 'O programa recusou o pedido.');
  return dados;
}

function parar(motivo) {
  clearTimeout(relogio);
  $('[data-motivo]').textContent = motivo;
  mostrar('parou');
  $('[data-de-novo]').focus();
}

async function acompanhar() {
  let r;
  try {
    r = await pedir('GET', '/acesso/situacao');
  } catch {
    $('[data-situacao]').textContent = 'Sem resposta do computador. Confira se o programa está aberto e se este aparelho está na mesma rede.';
    relogio = setTimeout(acompanhar, 3000);
    return;
  }
  if (r.situacao === 'autorizado') {
    $('[data-situacao]').textContent = 'Autorizado. Abrindo o programa…';
    window.location.replace('/');
    return;
  }
  if (r.situacao === 'recusado') return parar('O pedido foi recusado no computador.');
  if (r.situacao === 'expirado') return parar('O pedido passou de 10 minutos sem autorização.');
  $('[data-situacao]').textContent = 'Esperando a autorização. O pedido vale por 10 minutos.';
  relogio = setTimeout(acompanhar, 2000);
}

async function comecar() {
  try {
    const r = await pedir('POST', '/acesso/pedido');
    $('[data-codigo]').textContent = `${r.codigo.slice(0, 3)} ${r.codigo.slice(3)}`;
    $('[data-codigo]').setAttribute('aria-label', `Código: ${r.codigo.split('').join(' ')}`);
    mostrar('esperando');
    relogio = setTimeout(acompanhar, 2000);
  } catch (erro) {
    parar(erro.message);
  }
}

$('[data-pedir]').addEventListener('click', comecar);
$('[data-de-novo]').addEventListener('click', comecar);
