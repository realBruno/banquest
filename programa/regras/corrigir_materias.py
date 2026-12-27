"""Corrige a matéria das questões que já estão no programa, com as mesmas regras das que chegam (titulos.py).

Pedido do usuário em 24/12/2026 ("Pode corrigir as antigas também"):

1. A questão que está sob o título de uma matéria, na prova, passa a ser daquela matéria.
2. A questão de Processo Civil que fala da Justiça do Trabalho passa a ser de Processo do Trabalho.
3. A questão que pergunta da própria língua (crase, vírgula, "a expressão “uma vez que” (R.27)") passa a ser de Língua
   Portuguesa, e as que perguntam do mesmo texto que ela também: o classificador ia pelo assunto do texto.

Não muda a que você conferiu, mudou ou escreveu. A que muda fica só com a matéria: o assunto vem depois, com
programa.classificar_todas.
"""

from collections import Counter, defaultdict
from itertools import groupby

from programa.regras import titulos
from programa.regras.banco import gravacao
from programa.regras.correcao import _COMO_VEIO as COMO_VEIO


def _calado(parte, mensagem=""):
    pass


def corrigir(con, avisar=_calado):
    """Devolve (resumo, relatório). O relatório traz (questão, matéria de antes, matéria de agora, motivo)."""
    pai, nome = {}, {}
    for no, acima, n in con.execute("SELECT id, pai, nome FROM no").fetchall():
        pai[no], nome[no] = acima, n

    def materia_de(no):
        while no is not None and pai[no] is not None:
            no = pai[no]
        return no

    materias = {n: no for no, n in nome.items() if pai[no] is None}
    minhas = {r[0] for r in con.execute("SELECT questao FROM palpite WHERE conferido = 1")}
    destino = {}  # questão -> (matéria, motivo)
    antes = {}

    avisar(0, "Lendo os títulos das provas")
    linhas = con.execute(
        f"""SELECT qp.prova, pa.nome AS secao, q.codigo, q.no, q.enunciado, COALESCE(t.conteudo, '') AS apoio, {COMO_VEIO} AS como_veio,
                   (SELECT group_concat(texto, ' ') FROM alternativa a WHERE a.questao = q.codigo) AS alternativas
            FROM questao q JOIN questao_prova qp ON qp.questao = q.codigo AND qp.prova = q.prova_ref
                 JOIN parte pa ON pa.id = qp.parte LEFT JOIN texto_associado t ON t.id = q.texto
            ORDER BY qp.prova, qp.ordem"""
    )
    for (_, secao), grupo in groupby(linhas, key=lambda r: (r["prova"], r["secao"])):
        materia = titulos.materia_do_titulo(secao, materias)
        if materia is None:
            continue
        grupo = list(grupo)
        n = nome[materia]
        vistas = [(nome[materia_de(r["no"])] if r["no"] else None, titulos.combina(n, r["enunciado"], [r["alternativas"] or ""], r["apoio"])) for r in grupo]
        for r in grupo[: titulos.onde_vale(n, vistas)]:
            antes[r["codigo"]] = materia_de(r["no"])
            if antes[r["codigo"]] != materia and r["como_veio"] and r["codigo"] not in minhas:
                destino[r["codigo"]] = (materia, "título")

    avisar(0.6, "Procurando as de Processo do Trabalho")
    civil, trabalho = materias.get(titulos.CIVIL), materias.get(titulos.TRABALHISTA)
    if civil and trabalho:
        for r in con.execute(
            f"""SELECT q.codigo, q.enunciado, (SELECT group_concat(texto, ' ') FROM alternativa a WHERE a.questao = q.codigo) AS alternativas
                FROM questao q WHERE (q.no = ? OR q.no IN (SELECT id FROM no WHERE pai = ?)) AND {COMO_VEIO}""", (civil, civil)):  # fmt: skip
            if r["codigo"] in antes or r["codigo"] in minhas:  # a do título "Direito Processual Civil" fica
                continue
            if titulos.e_processo_do_trabalho(r["enunciado"], [r["alternativas"] or ""]):
                antes[r["codigo"]] = civil
                destino[r["codigo"]] = (trabalho, "palavras")

    avisar(0.75, "Procurando as de Língua Portuguesa")
    portuguesa = materias.get(titulos.PORTUGUESA)
    if portuguesa:
        do_texto = defaultdict(list)  # texto de apoio -> [(questão, nó, é da língua, pode mudar, enunciado)]
        linguas = {i: titulos.lingua_do_texto(t) for i, t in con.execute("SELECT id, conteudo FROM texto_associado")}
        for r in con.execute(f"SELECT q.codigo, q.no, q.texto, q.enunciado, {COMO_VEIO} AS como_veio FROM questao q WHERE q.no IS NOT NULL OR q.texto IS NOT NULL"):
            agora = destino[r["codigo"]][0] if r["codigo"] in destino else materia_de(r["no"])
            da_lingua = agora == portuguesa or titulos.e_de_portugues(r["enunciado"])
            livre = r["como_veio"] and r["codigo"] not in minhas and r["codigo"] not in antes and nome.get(agora, "").split(" ")[0] != "Língua"
            estrangeira = linguas.get(r["texto"]) not in (None, titulos.PORTUGUESA)
            if da_lingua and livre and not estrangeira:
                antes[r["codigo"]] = materia_de(r["no"])
                destino[r["codigo"]] = (portuguesa, "língua")
            if r["texto"] is not None:
                do_texto[r["texto"]].append((r["codigo"], r["no"], da_lingua or nome.get(agora) == linguas.get(r["texto"]), livre and (estrangeira or not da_lingua), r["enunciado"]))
        for texto, grupo in do_texto.items():
            materia = materias.get(linguas[texto], portuguesa)
            if sum(g[2] for g in grupo) >= max(2, 0.4 * len(grupo)):
                for codigo, no, _, muda, enunciado in grupo:
                    if muda and titulos.fala_do_texto(enunciado):
                        antes[codigo] = materia_de(no)
                        destino[codigo] = (materia, "língua")

    avisar(0.9, "Gravando")
    resumo, relatorio = Counter(), []
    with gravacao(con):
        for codigo, (materia, motivo) in destino.items():
            con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (materia, codigo))
            con.execute("DELETE FROM palpite WHERE questao = ?", (codigo,))
            resumo[motivo] += 1
            relatorio.append((codigo, nome.get(antes[codigo], "sem matéria"), nome[materia], motivo))
    avisar(1, "Pronto")
    return {"titulo": resumo["título"], "palavras": resumo["palavras"], "lingua": resumo["língua"]}, relatorio
