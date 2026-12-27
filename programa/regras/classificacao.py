"""Fila de classificação: questões sem matéria, ou só com matéria, na ordem da prova."""

from programa.regras import arvore, questoes, sugestao, textos
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.classificar_todas import CONFERIR
from programa.regras.erros import ErroDeUso, NaoEncontrado

RECORTES = {
    "sem_materia": "q.no IS NULL",
    # O assunto é opcional, por isso estas ficam em um recorte próprio.
    "so_materia": "q.no IN (SELECT id FROM no WHERE pai IS NULL)",
    # A matéria foi escolhida pelo programa, com pouca certeza, e ninguém conferiu (ver classificar_todas.py).
    "conferir": f"EXISTS (SELECT 1 FROM palpite f WHERE f.questao = q.codigo AND f.no = q.no AND f.conferido = 0 AND f.chance < {CONFERIR})",
}
LIMITE = 100


def _onde(recorte, prova, parte):
    """Trecho da consulta, valores e campos da ordem."""
    if recorte not in RECORTES:
        recorte = "sem_materia"
    condicao = f"q.oculta = 0 AND {RECORTES[recorte]}"
    if not prova:
        return f"questao q WHERE {condicao}", [], ("q.prova_ref", "q.ordem_ref", "q.codigo")
    # CROSS JOIN fixa a ordem da busca: parte das questões da prova, que são poucas.
    tabela = f"questao_prova qp CROSS JOIN questao q ON q.codigo = qp.questao WHERE qp.prova = ? AND {condicao}"
    valores = [prova]
    if parte:
        tabela += " AND qp.parte = ?"
        valores.append(parte)
    return tabela, valores, ("qp.prova", "qp.ordem", "qp.questao")


def restam(con, recorte="sem_materia", prova=None, parte=None):
    tabela, valores, _ = _onde(recorte, prova, parte)
    return con.execute(f"SELECT count(*) FROM {tabela}", valores).fetchone()[0]


def fila(con, recorte="sem_materia", prova=None, parte=None, depois=None, limite=1, completas=False, sugestoes=False):
    """Um pedaço da fila. `depois` é o lugar da última questão vista, que veio em `lugar`. Com `sugestoes`,
    cada questão sem matéria leva a matéria sugerida pelas parecidas (ver sugestao.py)."""
    tabela, valores, ordem = _onde(recorte, prova, parte)
    limite = max(1, min(limite, LIMITE))
    marco = []
    corte = ""
    if depois:
        corte = f" AND ({', '.join(ordem)}) > (?, ?, ?)"
        marco = _lugar(depois)
    achadas = con.execute(
        f"""SELECT {ordem[0]} AS a, {ordem[1]} AS b, q.codigo, q.no, substr(q.enunciado, 1, 400) AS enunciado
            FROM {tabela}{corte} ORDER BY {', '.join(ordem)} LIMIT ?""",
        (*valores, *marco, limite + 1),
    ).fetchall()
    mostradas = achadas[:limite]
    onde = _onde_estao(con, [r["codigo"] for r in mostradas], prova)
    lista = [
        {
            "codigo": r["codigo"],
            "no": r["no"],
            "lugar": f"{r['a']}-{r['b']}-{r['codigo']}",
            "enunciado": textos.resumo(r["enunciado"]),
            **onde.get(r["codigo"], {"numero": None, "prova": None, "nome": "", "parte": ""}),
        }
        for r in mostradas
    ]
    if completas:
        inteiras = {q["codigo"]: q for q in questoes.carregar_varias(con, [q["codigo"] for q in lista])}
        for q in lista:
            q["questao"] = inteiras[q["codigo"]]
    if recorte == "conferir":
        chances = dict(con.execute(
            f"SELECT questao, chance FROM palpite WHERE questao IN ({marcas(lista)})", [q["codigo"] for q in lista]).fetchall()) if lista else {}  # fmt: skip
        for q in lista:
            q["chance"] = chances.get(q["codigo"])
    if sugestoes:
        sugeridas = sugestao.sugerir(con, [q["codigo"] for q in lista if q["no"] is None])
        for q in lista:
            q["sugestao"] = sugeridas.get(q["codigo"])
    return {"questoes": lista, "mais": len(achadas) > limite, "restam": restam(con, recorte, prova, parte)}


def _lugar(texto):
    try:
        a, b, codigo = (int(x) for x in str(texto).split("-"))
    except ValueError:
        raise ErroDeUso("Este ponto da fila não existe.", fazer="Volte ao começo da fila.") from None
    return [a, b, codigo]


def _onde_estao(con, codigos, prova):
    """Prova e número de cada questão: os da prova pedida ou os da primeira fora da lixeira."""
    if not codigos:
        return {}
    achados = {}
    for r in con.execute(
        f"""SELECT qp.questao, qp.numero, qp.prova, p.nome, COALESCE(pa.nome, '') AS parte
            FROM questao_prova qp JOIN prova p ON p.id = qp.prova LEFT JOIN parte pa ON pa.id = qp.parte
            WHERE qp.questao IN ({marcas(codigos)}) AND p.excluida_em IS NULL ORDER BY qp.prova""",
        codigos,
    ):
        if r["questao"] not in achados or r["prova"] == prova:
            achados[r["questao"]] = {c: r[c] for c in ("numero", "prova", "nome", "parte")}
    return achados


def classificar(con, codigos, no):
    """Põe todas no nó, ou nenhuma. Devolve onde cada uma estava, para desfazer."""
    codigos = list(dict.fromkeys(int(c) for c in codigos or []))
    if not codigos:
        raise ErroDeUso("Nenhuma questão foi marcada.", fazer="Marque ao menos uma questão da lista.")
    with gravacao(con):
        if no is not None:
            arvore.obter(con, no)
        anteriores = []
        for lote in em_lotes(codigos):
            anteriores += [
                [r["codigo"], r["no"]]
                for r in con.execute(f"SELECT codigo, no FROM questao WHERE codigo IN ({marcas(lote)})", lote)
            ]
            con.execute(f"UPDATE questao SET no = ? WHERE codigo IN ({marcas(lote)})", (no, *lote))
            con.execute(f"UPDATE palpite SET conferido = 1 WHERE questao IN ({marcas(lote)})", lote)
        if len(anteriores) != len(codigos):
            raise NaoEncontrado("Uma das questões")
    return anteriores


def desfazer(con, anteriores, no):
    """Devolve cada questão ao lugar de antes, se ela ainda está onde a classificação a pôs."""
    voltaram = 0
    with gravacao(con):
        existem = {r[0] for r in con.execute("SELECT id FROM no")}
        for codigo, antes in anteriores or []:
            voltaram += con.execute(
                "UPDATE questao SET no = ? WHERE codigo = ? AND no IS ?",
                (antes if antes in existem else None, codigo, no),
            ).rowcount
            # Volta para a lista das que faltam conferir, se estava nela.
            con.execute("UPDATE palpite SET conferido = 0 WHERE questao = ? AND no IS (SELECT no FROM questao WHERE codigo = questao)", (codigo,))
    return voltaram


def aceitar_as_seguras(con, prova=None, parte=None, avisar=lambda parte, mensagem="": None):
    """Olha a fila das sem matéria (toda, ou da prova) e classifica as que têm sugestão de confiança alta.
    Nada muda antes do fim: cancelar no meio não grava nada. Devolve o que desfazer, por nó.
    Fora da especificação: pedido do usuário em 22/12/2026 (ver sugestao.py)."""
    tabela, valores, ordem = _onde("sem_materia", prova, parte)
    codigos = [r[0] for r in con.execute(f"SELECT q.codigo FROM {tabela} ORDER BY {', '.join(ordem)}", valores)]
    sugestor = sugestao.Sugestor(con)
    grupos = {}
    for k, codigo in enumerate(codigos):
        if k % 25 == 0:
            avisar(k / max(1, len(codigos)), f"Olhando {k} de {len(codigos)}: {sum(map(len, grupos.values()))} com sugestão de confiança alta")
        s = sugestor.sugerir(codigo)
        if s and s["segura"]:
            grupos.setdefault(s["no"], []).append(codigo)
    avisar(1, "Classificando")
    desfazer_depois = [{"no": no, "anteriores": classificar(con, lista, no)} for no, lista in grupos.items()]
    return {"olhadas": len(codigos), "classificadas": sum(map(len, grupos.values())), "desfazer": desfazer_depois}
