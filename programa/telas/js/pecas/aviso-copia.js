// Aviso no início quando a cópia de segurança precisa de atenção.

import { acompanhar, api, dataHora, h, trocar } from '../base.js';

export function textoDaSituacao(s) {
  const ultima = s.ultima_boa ? ` A última cópia boa é de ${dataHora(s.ultima_boa.data)}.` : ' Ainda não há nenhuma cópia.';
  switch (s.estado) {
    case 'sem_pasta': return s.vazio ? 'Escolha uma pasta para a cópia de segurança, de preferência em um disco externo. Ela é a única proteção contra um defeito no computador.' : 'Suas questões e respostas ainda não têm cópia de segurança. Escolha uma pasta, de preferência em um disco externo.';
    case 'nunca': return s.vazio ? 'A pasta já foi escolhida. A primeira cópia é feita quando houver questões.' : 'A pasta já foi escolhida, mas ainda não há nenhuma cópia.';
    case 'indisponivel': return `A pasta das cópias não está disponível. Se ela fica em um disco externo, ligue o disco: a cópia é feita quando ele voltar.${ultima}`;
    case 'falhou': return `A cópia de segurança falhou ${dataHora(s.ultima_falha.data)}. ${s.ultima_falha.motivo}${ultima}`;
    case 'atrasada': return `A última cópia de segurança boa é de ${dataHora(s.ultima_boa.data)}, há mais de 7 dias.`;
    default: return `Cópia em dia, feita ${dataHora(s.ultima_boa.data)}.`;
  }
}

export async function avisoDaCopia(lugar) {
  const s = await api('GET', '/api/copia');
  if (s.tarefa) {
    // A cópia automática está rodando. O aviso só aparece se ela falhar.
    acompanhar(s.tarefa).catch(() => {}).then(() => { if (lugar.isConnected) avisoDaCopia(lugar).catch(() => {}); });
  }
  const mostrar = !s.tarefa && (s.precisa_de_atencao || s.estado === 'sem_pasta');
  trocar(lugar, mostrar && h('div.faixa', { classe: ['falhou', 'indisponivel'].includes(s.estado) ? 'falha' : 'atencao', 'data-copia': s.estado },
    h('p', textoDaSituacao(s)),
    h('a.botao', { href: '#/preferencias/copia' }, s.estado === 'sem_pasta' ? 'Escolher a pasta' : 'Abrir a cópia de segurança')));
}
