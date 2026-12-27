"""Lugar da questão na fila, guardado junto dela para ganhar velocidade.

`oculta` é 1 quando a questão só existe em provas que estão na lixeira.
PROVISORIO: ver DUVIDAS #2 (essas questões saem da fila, dos totais da árvore e do filtro).
"""

from programa.regras.banco import em_lotes, marcas

_ATIVA = """
  SELECT {campo} FROM questao_prova qp JOIN prova p ON p.id = qp.prova
  WHERE qp.questao = questao.codigo AND p.excluida_em IS NULL
  ORDER BY qp.prova LIMIT 1
"""

_REFAZER = f"""
UPDATE questao SET
  prova_ref = COALESCE(({_ATIVA.format(campo="qp.prova")}), 0),
  ordem_ref = COALESCE(({_ATIVA.format(campo="qp.ordem")}), 0),
  oculta = CASE
    WHEN origem = 'propria' OR EXISTS ({_ATIVA.format(campo="1")}) THEN 0 ELSE 1 END
"""


def refazer_da_prova(con, prova):
    con.execute(
        _REFAZER + " WHERE codigo IN (SELECT questao FROM questao_prova WHERE prova = ?)", (prova,)
    )


def refazer(con, questoes):
    for lote in em_lotes(questoes):
        con.execute(_REFAZER + f" WHERE codigo IN ({marcas(lote)})", lote)


def refazer_tudo(con):
    con.execute(_REFAZER)
