"""Quando rever cada questão: o algoritmo FSRS-6, o mesmo que o Anki usa (versão 26.11).

Escrito a partir das fórmulas públicas do FSRS-6 (projeto Open Spaced Repetition, "The Algorithm") e do
comportamento descrito no manual do Anki. Só contas: nada aqui conhece o banco nem as telas.

A memória de cada questão tem dois números: a estabilidade (em quantos dias a chance de lembrar cai para
90%) e a dificuldade (de 1 a 10). A cada resposta, os dois mudam conforme a nota e o tempo passado, e o
próximo prazo é o dia em que a chance de lembrar chega à retenção desejada.
"""

import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta

DE_NOVO, DIFICIL, BOM, FACIL = NOTAS = (1, 2, 3, 4)
APRENDENDO, REVISAO, REAPRENDENDO = "aprendendo", "revisao", "reaprendendo"

# Os 21 pesos padrão do FSRS-6, calculados pelos autores com milhões de revisões de usuários do Anki.
PESOS = (0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796, 1.4835, 0.0614,
         0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542)  # fmt: skip
ESTABILIDADE_MINIMA = 0.001
VIRA_O_DIA = 4  # hora em que começa o dia de estudo, como no Anki: quem estuda à meia-noite não muda de dia
ERROS_PARA_PARAR = 8  # lapsos até a questão ser suspensa ("sanguessuga"); depois, avisa a cada metade disso
_FAIXAS_DA_VARIACAO = ((2.5, 7.0, 0.15), (7.0, 20.0, 0.1), (20.0, math.inf, 0.05))


@dataclass(frozen=True)
class Opcoes:
    retencao: float = 0.9
    passos: tuple = (1, 10)  # minutos, para a questão que está sendo aprendida
    passos_de_novo: tuple = (10,)  # minutos, para a que foi esquecida
    maximo: int = 36500  # dias
    pesos: tuple = PESOS


@dataclass(frozen=True)
class Memoria:
    """A situação de uma questão. `vence` é o momento em que ela volta; `dias`, o prazo (0 nos passos em minutos)."""

    situacao: str
    passo: int
    estabilidade: float
    dificuldade: float
    ultima: datetime
    vence: datetime
    dias: int = 0
    revisoes: int = 0
    lapsos: int = 0


def dia_de(momento):
    """O dia de estudo de um momento: antes das 4 da manhã, ainda é o dia anterior."""
    return (momento - timedelta(hours=VIRA_O_DIA)).date()


def comeco_do_dia(dia, fuso):
    return datetime(dia.year, dia.month, dia.day, VIRA_O_DIA, tzinfo=fuso)


def _limitar(valor, menor, maior):
    return min(max(valor, menor), maior)


# As fórmulas do FSRS-6


def _fator(p):
    return 0.9 ** (-1 / p[20]) - 1


def lembranca(estabilidade, dias, pesos=PESOS):
    """A chance de lembrar depois de tantos dias, de 0 a 1."""
    return (1 + _fator(pesos) * dias / estabilidade) ** -pesos[20]


def prazo_exato(estabilidade, retencao, pesos=PESOS):
    """Em quantos dias (com fração) a chance de lembrar cai para a retenção desejada."""
    return estabilidade / _fator(pesos) * (retencao ** (-1 / pesos[20]) - 1)


def _dificuldade_inicial(nota, p):
    return p[4] - math.exp(p[5] * (nota - 1)) + 1


def _nova_dificuldade(d, nota, p):
    passo = -p[6] * (nota - 3) * (10 - d) / 9
    return _limitar(p[7] * _dificuldade_inicial(FACIL, p) + (1 - p[7]) * (d + passo), 1.0, 10.0)


def _nova_estabilidade(s, d, dias, nota, p):
    if dias < 1:  # outra resposta no mesmo dia
        aumento = math.exp(p[17] * (nota - 3 + p[18])) * s ** -p[19]
        return max(s * (aumento if nota == DE_NOVO else max(aumento, 1.0)), ESTABILIDADE_MINIMA)
    r = lembranca(s, dias, p)
    if nota == DE_NOVO:
        esquecida = p[11] * d ** -p[12] * ((s + 1) ** p[13] - 1) * math.exp((1 - r) * p[14])
        return max(min(esquecida, s / math.exp(p[17] * p[18])), ESTABILIDADE_MINIMA)
    peso = {DIFICIL: p[15], BOM: 1.0, FACIL: p[16]}[nota]
    return max(s * (1 + math.exp(p[8]) * (11 - d) * s ** -p[9] * (math.exp((1 - r) * p[10]) - 1) * peso), ESTABILIDADE_MINIMA)


# Prazos


def _redondo(valor):
    return math.floor(valor + 0.5)  # meio dia sobe (o round do Python às vezes desce)


def _faixa(prazo, menor, maior):
    """O menor e o maior prazo, em dias inteiros, depois da pequena variação do Anki."""
    prazo = _limitar(prazo, menor, maior)
    baixo = alto = _redondo(prazo)
    if prazo >= 2.5:
        folga = 1.0 + sum(peso * max(min(prazo, fim) - inicio, 0.0) for inicio, fim, peso in _FAIXAS_DA_VARIACAO)
        baixo, alto = _redondo(prazo - folga), _redondo(prazo + folga)
    baixo, alto = _limitar(baixo, menor, maior), _limitar(alto, menor, maior)
    if alto == baixo and alto > 2 and alto < maior:
        alto = baixo + 1
    return baixo, alto


def _variar(prazo, sorte, menor, maior):
    """O prazo com a variação, para as questões estudadas juntas não voltarem sempre no mesmo dia.
    `sorte`, de 0 a 1, é fixa para cada resposta: o botão mostra exatamente o que vai acontecer."""
    baixo, alto = _faixa(prazo, menor, maior)
    return baixo + math.floor(sorte * (1 + alto - baixo))


def _menor_prazo(prazo, antes, maior):
    """Quem acertou não volta antes do prazo que já tinha só por causa da variação."""
    if _redondo(prazo) > antes:
        return antes + 1
    return antes if antes <= _faixa(prazo, 1, maior)[1] else 0


def proximas(memoria, agora, opcoes=Opcoes(), semente=0):
    """Como a questão fica com cada uma das quatro notas: {nota: Memoria}. É o que os botões mostram, e é
    exatamente o que acontece quando um deles é escolhido. `memoria` None: a questão nunca foi vista."""
    p = opcoes.pesos
    dias = max(0, (dia_de(agora) - dia_de(memoria.ultima)).days) if memoria else 0
    revisoes = memoria.revisoes + 1 if memoria else 1
    sorte = random.Random(f"{semente}-{revisoes}").random()
    novas = {}
    for nota in NOTAS:
        if memoria is None:
            s, d = max(p[nota - 1], ESTABILIDADE_MINIMA), _limitar(_dificuldade_inicial(nota, p), 1.0, 10.0)
        else:
            s = _nova_estabilidade(memoria.estabilidade, memoria.dificuldade, dias, nota, p)
            d = _nova_dificuldade(memoria.dificuldade, nota, p)
        novas[nota] = (s, d)

    situacao = memoria.situacao if memoria else APRENDENDO
    passo = memoria.passo if memoria else 0
    lapsos = memoria.lapsos if memoria else 0
    saida, anterior = {}, 0  # `anterior`: o prazo em dias da nota de baixo, para os botões não empatarem

    def em_dias(nota):
        nonlocal anterior
        prazo, menor = prazo_exato(novas[nota][0], opcoes.retencao, p), anterior + 1
        if situacao != REVISAO:
            prazo = max(_redondo(prazo), 1)
        elif nota != DE_NOVO:
            menor = max(menor, _menor_prazo(prazo, memoria.dias, opcoes.maximo))
        anterior = _variar(prazo, sorte, min(menor, opcoes.maximo), opcoes.maximo)
        return anterior

    def em_minutos(minutos, nova_situacao, novo_passo, nota, **mais):
        vence, prazo = agora + timedelta(minutes=minutos), 0
        if dia_de(vence) > dia_de(agora):  # passou do dia: vira prazo em dias, como no Anki
            prazo = (dia_de(vence) - dia_de(agora)).days
            vence = comeco_do_dia(dia_de(vence), agora.tzinfo)
        saida[nota] = montar(nota, nova_situacao, novo_passo, vence, prazo, **mais)

    def montar(nota, nova_situacao, novo_passo, vence, prazo, **mais):
        s, d = novas[nota]
        return Memoria(nova_situacao, novo_passo, s, d, agora, vence, prazo, revisoes, mais.get("lapsos", lapsos))

    def para_revisao(nota, **mais):
        prazo = em_dias(nota)
        vence = comeco_do_dia(dia_de(agora) + timedelta(days=prazo), agora.tzinfo)
        saida[nota] = montar(nota, REVISAO, 0, vence, prazo, **mais)

    if situacao == REVISAO:
        if opcoes.passos_de_novo:
            em_minutos(opcoes.passos_de_novo[0], REAPRENDENDO, 0, DE_NOVO, lapsos=lapsos + 1)
        else:
            para_revisao(DE_NOVO, lapsos=lapsos + 1)
            anterior = 0
        for nota in (DIFICIL, BOM, FACIL):
            para_revisao(nota)
        return saida

    passos = opcoes.passos if situacao == APRENDENDO else opcoes.passos_de_novo
    if not passos:
        for nota in NOTAS:
            para_revisao(nota)
        return saida
    passo = min(passo, len(passos) - 1)
    em_minutos(passos[0], situacao, 0, DE_NOVO)
    if passo > 0:
        espera = passos[passo]
    elif len(passos) > 1:
        espera = (passos[0] + passos[1]) / 2
    else:
        espera = min(passos[0] * 1.5, passos[0] + 24 * 60)
    em_minutos(espera, situacao, passo, DIFICIL)
    if passo + 1 < len(passos):
        em_minutos(passos[passo + 1], situacao, passo + 1, BOM)
        em_dias(BOM)  # o "Fácil" fica um dia além do que o "Bom" daria
    else:
        para_revisao(BOM)
    para_revisao(FACIL)
    return saida


def responder(memoria, nota, agora, opcoes=Opcoes(), semente=0):
    return proximas(memoria, agora, opcoes, semente)[nota]


def parou(lapsos, limite=ERROS_PARA_PARAR):
    """A questão que não fixa: no 8º lapso e, depois, a cada 4 (12, 16…)."""
    return lapsos >= limite and (lapsos - limite) % max(1, math.ceil(limite / 2)) == 0


def por_extenso(memoria, agora):
    """Quando a questão volta, como nos botões do Anki: "10 min", "3 dias", "1,4 mês"."""
    if memoria.dias == 0:
        minutos = max(1, round((memoria.vence - agora).total_seconds() / 60))
        if minutos < 60:
            return f"{minutos} min"
        horas = minutos / 60
        return f"{horas:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " h"
    d = memoria.dias
    if d < 31:
        return "1 dia" if d == 1 else f"{d} dias"
    if d < 365:
        meses = f"{d / 30.4375:.1f}".removesuffix(".0").replace(".", ",")
        return f"{meses} mês" if meses == "1" else f"{meses} meses"
    anos = f"{d / 365.25:.1f}".removesuffix(".0").replace(".", ",")
    return f"{anos} ano" if anos == "1" else f"{anos} anos"


def guardar(memoria):
    """Para gravar no banco (JSON)."""
    if memoria is None:
        return None
    return {**memoria.__dict__, "ultima": memoria.ultima.isoformat(timespec="seconds"),
            "vence": memoria.vence.isoformat(timespec="seconds")}


def ler(dados):
    if dados is None:
        return None
    return Memoria(**{**dados, "ultima": datetime.fromisoformat(dados["ultima"]), "vence": datetime.fromisoformat(dados["vence"])})

