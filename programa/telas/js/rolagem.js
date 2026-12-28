// A rolagem da página: ao voltar, ela fica onde estava; ao trocar de questão, a nova começa no alto.

const FOLGA = 12;

/** Deixa o elemento no alto da janela, se o começo dele não estiver à vista. */
export function porNoAlto(el) {
  if (!el) return;
  const topo = el.getBoundingClientRect().top;
  if (topo >= 0 && topo <= window.innerHeight * 0.3) return;
  const conteudo = document.getElementById('conteudo');
  const alvo = Math.max(0, window.scrollY + topo - FOLGA);
  // Uma questão curta não alcançaria o alto: a página ganha a altura que falta, e a posição não muda de uma para outra.
  const inicio = window.scrollY + conteudo.getBoundingClientRect().top;
  conteudo.style.minHeight = `${Math.ceil(alvo + window.innerHeight - inicio)}px`;
  window.scrollTo(0, alvo);
}

let anotando = null;

/** Guarda a rolagem no endereço atual do histórico. `vale`: a tela do endereço é a que está aberta. */
export function acompanharRolagem(vale) {
  history.scrollRestoration = 'manual';
  window.addEventListener('scroll', () => {
    clearTimeout(anotando);
    anotando = setTimeout(() => {
      const altura = document.getElementById('conteudo')?.style.minHeight ?? '';
      if (vale()) history.replaceState({ ...history.state, rolagem: { y: Math.round(window.scrollY), altura } }, '');
    }, 100);
  }, { passive: true });
}

/** Volta à rolagem guardada. O fim da página pode chegar depois: insiste um pouco, até a pessoa mexer. */
export function voltarPara({ y, altura }, vale) {
  document.getElementById('conteudo').style.minHeight = altura;
  const ate = Date.now() + 3000;
  let parar = false;
  const desistir = () => { parar = true; };
  for (const e of ['wheel', 'keydown', 'pointerdown', 'touchstart']) window.addEventListener(e, desistir, { once: true, passive: true });
  const ir = () => {
    if (parar || !vale()) return;
    window.scrollTo(0, y);
    if (Math.abs(window.scrollY - y) > 2 && Date.now() < ate) setTimeout(ir, 40);
  };
  ir();
}
