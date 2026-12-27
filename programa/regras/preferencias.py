"""Preferências do usuário. O que não foi escolhido usa o valor padrão."""

import json

from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso

PADRAO = {
    "tema": "sistema",
    "letra": 100,
    "espacamento": "normal",
    "ordem_arvore": "usuario",
    "copia.pasta": "",
    "copia.montagem": "",
    "copia.frequencia": "diaria",
    "copia.guardar": 10,
    "copia.originais": True,
    "copia.ultima_boa": None,
    "copia.ultima_falha": None,
    "copia.serie": "",
    "ocultar.placar": False,
    "ocultar.assunto": False,
    "ocultar.origem": False,
    "favoritas.ultimo_grupo": None,
    "estatisticas.pontuacao": "normal",
    "estatisticas.contagem": "todas",
    "sequencia.animacao": True,
    "painel.recolhidos": [],
    # Uso pelo celular: começa desligado (regras-gerais.md). A porta é fixa, para o endereço não mudar.
    # PROVISORIO: ver DUVIDAS #48
    "celular.ligado": False,
    "celular.porta": 8642,
    # Revisão espaçada: os valores de fábrica do Anki. PROVISORIO: ver DUVIDAS #53 e #54
    "espacada.entrada": "erradas",
    "espacada.retencao": 90,
    "espacada.novas": 20,
    "espacada.revisoes": 200,
    "espacada.passos": [1, 10],
    "espacada.passos_de_novo": [10],
    "espacada.maximo": 36500,
    "espacada.limite_de_erros": 8,
    "espacada.ao_passar_do_limite": "marcar",
}

_ESCOLHAS = {
    "tema": ("sistema", "claro", "escuro"),
    "letra": (90, 100, 115, 130, 150),
    "espacamento": ("compacto", "normal", "amplo"),
    "ordem_arvore": ("usuario", "alfabetica"),
    "copia.frequencia": ("diaria", "semanal", "desligada"),
    "copia.originais": (True, False),
    "ocultar.placar": (True, False),
    "ocultar.assunto": (True, False),
    "ocultar.origem": (True, False),
    "estatisticas.pontuacao": ("normal", "liquida"),
    "estatisticas.contagem": ("todas", "ultima"),
    "sequencia.animacao": (True, False),
    "celular.ligado": (True, False),
    "espacada.entrada": ("erradas", "todas", "nenhuma"),
    "espacada.ao_passar_do_limite": ("marcar", "suspender"),
}
# Números inteiros com limites: o menor, o maior e o nome que aparece no erro.
_NUMEROS = {
    "espacada.retencao": (70, 97, "A retenção desejada"),
    "espacada.novas": (0, 9999, "O número de questões novas por dia"),
    "espacada.revisoes": (0, 9999, "O número de revisões por dia"),
    "espacada.maximo": (1, 36500, "O prazo máximo"),
    "espacada.limite_de_erros": (1, 99, "O limite de esquecimentos"),
}
_PASSOS = ("espacada.passos", "espacada.passos_de_novo")
MAIOR_PASSO = 30 * 24 * 60  # minutos
_BLOCOS_DO_PAINEL = ("desempenho", "sequencia", "cadernos")


def ler(con, chave=None):
    if chave is not None:
        linha = con.execute("SELECT valor FROM preferencia WHERE chave = ?", (chave,)).fetchone()
        return json.loads(linha[0]) if linha else PADRAO[chave]
    valores = dict(PADRAO)
    for linha in con.execute("SELECT chave, valor FROM preferencia"):
        if linha["chave"] in valores:
            valores[linha["chave"]] = json.loads(linha["valor"])
    return valores


def validar(chave, valor):
    if chave not in PADRAO:
        raise ErroDeUso("Esta preferência não existe.", codigo="preferencia")
    if chave in _ESCOLHAS and valor not in _ESCOLHAS[chave]:
        raise ErroDeUso("Este valor não vale para a preferência.", codigo="preferencia")
    if chave == "favoritas.ultimo_grupo" and not (valor is None or type(valor) is int):
        raise ErroDeUso("Este valor não vale para a preferência.", codigo="preferencia")
    if chave == "painel.recolhidos" and not (isinstance(valor, list) and all(v in _BLOCOS_DO_PAINEL for v in valor)):
        raise ErroDeUso("Este valor não vale para a preferência.", codigo="preferencia")
    if chave == "celular.porta" and not (type(valor) is int and 1024 <= valor <= 65535):
        raise ErroDeUso(
            "A porta precisa ser um número entre 1024 e 65535.",
            fazer="Escolha outro número.",
            codigo="porta",
            campos=["porta"],
        )
    if chave in _NUMEROS:
        menor, maior, nome = _NUMEROS[chave]
        if type(valor) is not int or not menor <= valor <= maior:
            raise ErroDeUso(f"{nome} precisa ficar entre {menor} e {maior}.", fazer="Escolha outro número.",
                            codigo="preferencia", campos=[chave])
    if chave in _PASSOS and not (isinstance(valor, list) and len(valor) <= 10
                                 and all(type(v) is int and 1 <= v <= MAIOR_PASSO for v in valor)):
        raise ErroDeUso("Os passos precisam ser tempos como 1m, 10m, 1h ou 1d, separados por espaço.",
                        fazer="Escreva até 10 tempos, cada um de 1 minuto a 30 dias.", codigo="preferencia", campos=[chave])
    if chave == "copia.guardar" and not (type(valor) is int and 1 <= valor <= 365):
        raise ErroDeUso(
            "O número de cópias guardadas precisa ficar entre 1 e 365.",
            fazer="Escolha outro número.",
            codigo="preferencia",
        )


def guardar(con, valores):
    for chave, valor in valores.items():
        validar(chave, valor)
    with gravacao(con):
        con.executemany(
            "INSERT INTO preferencia (chave, valor) VALUES (?, ?)"
            " ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
            [(c, json.dumps(v, ensure_ascii=False)) for c, v in valores.items()],
        )
