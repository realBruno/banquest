// Ícones do programa, desenhados aqui: traço fino numa grade de 24 por 24. São enfeite: o nome do botão ou
// da ligação está sempre no texto ou no aria-label.

const NS = 'http://www.w3.org/2000/svg';

const DESENHOS = {
  inicio: 'M4 11.2 12 4.5l8 6.7 M6 9.8V19.5h12V9.8 M10 19.5v-5h4v5',
  cadernos: 'M7 4h11.5v16H7a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M9.5 4v16 M12.5 8.5h3 M12.5 12h3',
  filtro: 'M4 7h9 M17 7h3 M4 17h3 M11 17h9 M15 7m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0 M9 17m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
  busca: 'M11 11m-6.5 0a6.5 6.5 0 1 0 13 0a6.5 6.5 0 1 0-13 0 M16 16l4 4',
  revisao: 'M19.5 12a7.5 7.5 0 1 1-2.3-5.4 M19.8 4v4h-4 M12 8.2V12l2.6 1.7',
  simulados: 'M12 13m-7 0a7 7 0 1 0 14 0a7 7 0 1 0-14 0 M12 9.3V13l2.4 1.6 M9.5 3.5h5 M12 3.5V6',
  estatisticas: 'M4.5 19.5h15 M7.5 16v-4 M12 16V6 M16.5 16V9',
  'raio-x': 'M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8 M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8 M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16 M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16 M8.5 15.5v-3 M12 15.5v-7 M15.5 15.5v-5',
  importar: 'M12 4v10.5 M8 10.8l4 4 4-4 M5 16.5v1.8A1.7 1.7 0 0 0 6.7 20h10.6a1.7 1.7 0 0 0 1.7-1.7v-1.8',
  provas: 'M6.5 3.8h7.2L18 8.1v12.1H6.5z M13.5 4v4.4H18 M9.5 12.3h5 M9.5 15.8h5',
  arvore: 'M5 4.5h5v4H5z M14 10h5v4h-5z M14 16.5h5v4h-5z M7.5 8.5v10H14 M7.5 12H14',
  classificar: 'M4.5 5.5v6l8.2 8.2a1.6 1.6 0 0 0 2.3 0l4.7-4.7a1.6 1.6 0 0 0 0-2.3L11.5 4.5h-6a1 1 0 0 0-1 1z M8.4 8.4h.01',
  lixeira: 'M5 7h14 M9.5 7V4.5h5V7 M6.8 7l.8 12.5h8.8L17.2 7 M10.3 10.5v5.5 M13.7 10.5v5.5',
  preferencias: 'M12 12m-3 0a3 3 0 1 0 6 0a3 3 0 1 0-6 0 M12 3.8v2.4 M12 17.8v2.4 M3.8 12h2.4 M17.8 12h2.4 M6.2 6.2l1.7 1.7 M16.1 16.1l1.7 1.7 M6.2 17.8l1.7-1.7 M16.1 7.9l1.7-1.7',
  olho: 'M3 12s3.3-6 9-6 9 6 9 6-3.3 6-9 6-9-6-9-6z M12 12m-2.6 0a2.6 2.6 0 1 0 5.2 0a2.6 2.6 0 1 0-5.2 0',
  'olho-fechado': 'M4 4l16 16 M9.5 6.4A8.6 8.6 0 0 1 12 6c5.7 0 9 6 9 6a15 15 0 0 1-2.6 3.2 M6.4 8A15 15 0 0 0 3 12s3.3 6 9 6c1.4 0 2.6-.3 3.7-.8',
  comentario: 'M5 5h14v10.5h-7.5L7.5 19v-3.5H5z M8.5 8.8h7 M8.5 11.8h4.5',
  teoria: 'M12 7c-1.8-1.5-4-2-7.5-2v12.5c3.5 0 5.7.5 7.5 2 1.8-1.5 4-2 7.5-2V5C16 5 13.8 5.5 12 7z M12 7v12.5',
  favorita: 'M12 4.3l2.4 4.9 5.4.8-3.9 3.8.9 5.4-4.8-2.5-4.8 2.5.9-5.4-3.9-3.8 5.4-.8z',
  anotacao: 'M5 19l.8-3.7L15.5 5.6a1.7 1.7 0 0 1 2.4 0l.5.5a1.7 1.7 0 0 1 0 2.4L8.7 18.2z M13.8 7.3l2.9 2.9',
  desempenho: 'M4 16.5l4.8-5 3.7 3.2L20 7 M15.5 7H20v4.5',
  informacoes: 'M12 12m-8 0a8 8 0 1 0 16 0a8 8 0 1 0-16 0 M12 11v5 M12 8h.01',
  reporte: 'M12 4.5L20.5 19h-17z M12 10v4.2 M12 16.6h.01',
  mais: 'M6 12h.01 M12 12h.01 M18 12h.01',
  anterior: 'M14.5 5.5L8 12l6.5 6.5',
  proxima: 'M9.5 5.5L16 12l-6.5 6.5',
  pausar: 'M9 6v12 M15 6v12',
  continuar: 'M8 5.5v13l10.5-6.5z',
  leitura: 'M4.5 9V4.5H9 M15 4.5h4.5V9 M19.5 15v4.5H15 M9 19.5H4.5V15',
  largura: 'M8 8l-4 4 4 4 M16 8l4 4-4 4 M4.5 12h15',
  menu: 'M4.5 7h15 M4.5 12h15 M4.5 17h15',
  fechar: 'M6.5 6.5l11 11 M17.5 6.5l-11 11',
  pasta: 'M4 7a1.5 1.5 0 0 1 1.5-1.5h4l2 2.3h7A1.5 1.5 0 0 1 20 9.3v8a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.3z',
  novo: 'M12 5v14 M5 12h14',
  certo: 'M5 12.5l4.5 4.5L19 7.5',
  bandeira: 'M6 20V4.5 M6 5h11.5l-2.5 4 2.5 4H6',
  chama: 'M12 3.5c.5 3.5 5.5 5.5 5.5 10.5a5.5 5.5 0 0 1-11 0c0-2 1-3.5 2.2-4.6.2 1.7 1 2.6 1.9 2.9C10.2 9 10.5 6 12 3.5z',
};

export function icone(nome, { cheio = false } = {}) {
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', `desenho${cheio ? ' cheio' : ''}`);
  const traco = document.createElementNS(NS, 'path');
  traco.setAttribute('d', DESENHOS[nome] ?? '');
  svg.append(traco);
  return svg;
}
