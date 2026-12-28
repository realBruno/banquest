"""Revisão em um só lugar (paginas/revisao-unica.md, com D29 a D31): os recortes de erradas pendentes,
favoritas e anotadas, a lista com filtros e ordem, o caderno e a sessão de revisão.

Errada pendente (D29): a questão cuja última resposta, em qualquer lugar, foi errada. Um acerto tira
da lista; errar de novo mantém e soma um erro. Anuladas saem. Discursivas só entram por favorita ou
anotação. Questões só de provas na lixeira (ocultas) ficam de fora.
"""

import json
from datetime import date

from programa.regras import cadernos, espacada, respostas
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.estatisticas import _Arvore
from programa.regras.tempo import carimbo
from programa.regras.texto import uma_linha

RECORTES = {"pendentes": "Erradas pendentes", "favoritas": "Favoritas", "anotadas": "Anotadas", "espacada": "Na revisão espaçada"}
ORDENS = {"antigo": "Erro mais antigo", "recente": "Erro mais recente", "erros": "Mais erros", "materia": "Matéria",
          "volta": "Volta mais cedo"}
SEM_GRUPO = 0

_ULTIMAS = """SELECT questao, resultado FROM (
                SELECT questao, resultado,
                       row_number() OVER (PARTITION BY questao ORDER BY data DESC, id DESC) AS n
                FROM resposta WHERE resultado IN ('certa', 'errada'))
              WHERE n = 1"""
PENDENTES = f"""SELECT u.questao FROM ({_ULTIMAS}) u CROSS JOIN questao q ON q.codigo = u.questao
                WHERE u.resultado = 'errada' AND q.situacao <> 'anulada' AND q.tipo <> 'discursiva' AND q.oculta = 0"""


def pendentes(con):
    return {r[0] for r in con.execute(PENDENTES)}


def _favoritas(con):
    """Questão -> grupo (0 é "sem grupo")."""
    return {r[0]: r[1] or SEM_GRUPO for r in con.execute(
        "SELECT f.questao, f.grupo FROM favorita f CROSS JOIN questao q ON q.codigo = f.questao WHERE q.oculta = 0")}


def _anotadas(con):
    return {r[0] for r in con.execute(
        "SELECT a.questao FROM anotacao a CROSS JOIN questao q ON q.codigo = a.questao WHERE q.oculta = 0")}


def contar(con):
    """O total de cada recorte e, nas favoritas, de cada grupo, com quantas anotações ele tem."""
    favoritas, anotadas = _favoritas(con), _anotadas(con)
    grupos = [dict(r) for r in con.execute("SELECT id, nome FROM grupo WHERE excluido_em IS NULL ORDER BY chave")]
    for g in grupos + [sem := {"id": SEM_GRUPO, "nome": "Sem grupo"}]:
        dentro = [q for q, grupo in favoritas.items() if grupo == g["id"]]
        g["questoes"], g["anotacoes"] = len(dentro), sum(1 for q in dentro if q in anotadas)
    return {"pendentes": len(pendentes(con)), "favoritas": len(favoritas), "anotadas": len(anotadas),
            "espacada": len(espacada.situacoes(con)), "grupos": grupos, "sem_grupo": sem}


def _conferir_lista(valor, nome):
    if valor is None:
        return []
    if not isinstance(valor, list) or not all(type(v) is int and v >= 0 for v in valor):
        raise ErroDeUso(f"O filtro de {nome} não é válido.", codigo="filtro")
    return sorted(set(valor))


def _data(valor, qual):
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)).isoformat()
    except ValueError:
        raise ErroDeUso(f"A data {qual} não é válida.", fazer="Use o formato dia/mês/ano.", codigo="data") from None


def listar(con, recortes=("pendentes",), todos=False, grupos=None, nos=None, provas=None, de=None, ate=None,
           erros_min=None, ordem="antigo"):
    """As questões dos recortes marcados, sem repetir. `todos`: só as que estão em todos eles."""
    recortes = list(dict.fromkeys(recortes or []))
    if not recortes or any(r not in RECORTES for r in recortes):
        raise ErroDeUso("Marque ao menos um recorte.", codigo="recortes")
    if ordem not in ORDENS:
        raise ErroDeUso("Esta ordem não existe.", codigo="ordem")
    grupos = None if grupos is None else _conferir_lista(grupos, "grupos")
    nos, provas = _conferir_lista(nos, "matéria"), _conferir_lista(provas, "prova")
    de, ate = _data(de, "inicial"), _data(ate, "final")
    if erros_min is not None and (type(erros_min) is not int or erros_min < 0):
        raise ErroDeUso("A quantidade de erros precisa ser um número inteiro.", codigo="erros")

    conjuntos, favoritas, anotadas = [], _favoritas(con), _anotadas(con)
    pend = pendentes(con) if "pendentes" in recortes else set()
    if "pendentes" in recortes:
        conjuntos.append(pend)
    if "favoritas" in recortes:
        conjuntos.append({q for q, g in favoritas.items() if grupos is None or g in grupos})
    if "anotadas" in recortes:
        conjuntos.append(anotadas)
    prazos = espacada.situacoes(con)
    if "espacada" in recortes:
        conjuntos.append(set(prazos))
    codigos = set.intersection(*conjuntos) if todos else set().union(*conjuntos)
    if not codigos:
        return {"questoes": [], "total": 0, "sem_filtro": 0}
    linhas = _linhas(con, codigos, pend if "pendentes" in recortes else pendentes(con), favoritas, anotadas, prazos)
    sem_filtro = len(linhas)
    arvore = None
    if nos:
        arvore = _Arvore(con)
        ramo = {n for no in nos if no for n in arvore.ramo(no)}
        linhas = [l for l in linhas if (l["no"] in ramo) or (0 in nos and l["no"] is None)]  # 0: sem matéria
    if provas:
        nas_provas = set()
        for lote in em_lotes([l["codigo"] for l in linhas]):
            nas_provas |= {r[0] for r in con.execute(
                f"SELECT questao FROM questao_prova WHERE questao IN ({marcas(lote)}) AND prova IN ({marcas(provas)})",
                lote + provas)}
        linhas = [l for l in linhas if l["codigo"] in nas_provas]
    if de or ate:
        linhas = [l for l in linhas if l["ultimo_erro"] and (not de or l["ultimo_erro"][:10] >= de)
                  and (not ate or l["ultimo_erro"][:10] <= ate)]
    if erros_min:
        linhas = [l for l in linhas if l["erros"] >= erros_min]
    _ordenar(linhas, ordem, arvore or _Arvore(con))
    for l in linhas:
        del l["no"]
    return {"questoes": linhas, "total": len(linhas), "sem_filtro": sem_filtro}


def _linhas(con, codigos, pend, favoritas, anotadas, prazos):
    grupos = {r[0]: r[1] for r in con.execute("SELECT id, nome FROM grupo")}
    arvore = _Arvore(con)
    linhas = []
    for lote in em_lotes(sorted(codigos)):
        erros = {r[0]: (r[1], r[2]) for r in con.execute(
            f"""SELECT questao, count(*), max(data) FROM resposta
                WHERE resultado = 'errada' AND questao IN ({marcas(lote)}) GROUP BY questao""", lote)}
        textos = {r[0]: r[1] for r in con.execute(
            f"SELECT questao, texto FROM anotacao WHERE questao IN ({marcas(lote)})", lote)}
        for r in con.execute(
            f"""SELECT q.codigo, q.no, q.tipo, q.enunciado,
                       p.id AS prova, p.orgao, p.cargo, p.banca, p.ano, qp.numero
                FROM questao q
                LEFT JOIN questao_prova qp ON qp.questao = q.codigo
                  AND qp.prova = COALESCE(NULLIF(q.prova_ref, 0), (SELECT min(prova) FROM questao_prova WHERE questao = q.codigo))
                LEFT JOIN prova p ON p.id = qp.prova
                WHERE q.codigo IN ({marcas(lote)})""",
            lote,
        ):
            codigo = r["codigo"]
            motivos = []
            if codigo in pend:
                motivos.append("Errada pendente")
            if codigo in favoritas:
                g = favoritas[codigo]
                motivos.append(f"Favorita: {grupos.get(g, 'Sem grupo') if g else 'Sem grupo'}")
            if codigo in anotadas:
                motivos.append("Anotada")
            prazo = prazos.get(codigo)
            n, ultimo = erros.get(codigo, (0, None))
            no = r["no"] if r["no"] in arvore.nome else None
            linhas.append({
                "codigo": codigo, "no": no, "tipo": r["tipo"],
                "materia": " › ".join(arvore.caminho(no)) if no else "Sem matéria",
                "prova": " · ".join(str(x) for x in (r["banca"], r["orgao"], r["cargo"], r["ano"]) if x) if r["prova"] else "Questão própria",
                "numero": r["numero"], "inicio": uma_linha(r["enunciado"])[:140],
                "motivos": motivos, "prazo": prazo, "volta": prazo["volta"] if prazo else None, "erros": n, "ultimo_erro": ultimo,
                "anotacao": uma_linha(textos[codigo])[:120] if codigo in textos else None,
            })
    return linhas


def _ordenar(linhas, ordem, arvore):
    if ordem == "antigo":
        linhas.sort(key=lambda l: (l["ultimo_erro"] is None, l["ultimo_erro"] or "", l["codigo"]))
    elif ordem == "recente":
        linhas.sort(key=lambda l: l["codigo"])
        linhas.sort(key=lambda l: l["ultimo_erro"] or "", reverse=True)  # sem erro vai para o fim
    elif ordem == "erros":
        linhas.sort(key=lambda l: (-l["erros"], l["codigo"]))
    elif ordem == "volta":
        linhas.sort(key=lambda l: (l["volta"] is None, l["volta"] or "", l["codigo"]))
    else:
        linhas.sort(key=lambda l: (arvore.posicao.get(l["no"], 10**9), l["codigo"]))


def _em_algum(con):
    return pendentes(con) | set(_favoritas(con)) | _anotadas(con) | set(espacada.situacoes(con))


def filtros_dos_recortes(con):
    """As provas e as matérias para os filtros da revisão."""
    codigos = _em_algum(con)
    return {"provas": provas_dos_recortes(con, codigos), "materias": materias_dos_recortes(con, codigos)}


def provas_dos_recortes(con, codigos=None):
    """As provas das questões que estão em algum recorte, para o filtro de prova."""
    codigos = _em_algum(con) if codigos is None else codigos
    provas = {}
    for lote in em_lotes(sorted(codigos)):
        for r in con.execute(
            f"""SELECT DISTINCT p.id, p.banca, p.orgao, p.cargo, p.ano FROM questao_prova qp JOIN prova p ON p.id = qp.prova
                WHERE qp.questao IN ({marcas(lote)})""", lote):
            provas[r["id"]] = " · ".join(str(x) for x in (r["banca"], r["orgao"], r["cargo"], r["ano"]) if x)
    return [{"valor": i, "rotulo": n} for i, n in sorted(provas.items(), key=lambda x: x[1])]


def materias_dos_recortes(con, codigos=None):
    """As matérias e os assuntos das questões que estão em algum recorte, para o filtro de matéria."""
    codigos = _em_algum(con) if codigos is None else codigos
    arvore = _Arvore(con)
    nos, sem = set(), False
    for lote in em_lotes(sorted(codigos)):
        for (no,) in con.execute(f"SELECT DISTINCT no FROM questao WHERE codigo IN ({marcas(lote)})", lote):
            if no in arvore.nome:
                nos |= {no, arvore.materia(no)}
            else:
                sem = True
    lista = [{"valor": n, "rotulo": " › ".join(arvore.caminho(n))} for n in sorted(nos, key=lambda n: arvore.posicao.get(n, 0))]
    return lista + ([{"valor": 0, "rotulo": "Sem matéria"}] if sem else [])


def gerar_caderno(con, codigos, nome, pasta):
    """Caderno com a lista (ou a seleção), sem resposta."""
    if pasta is None:
        raise ErroDeUso("Escolha a pasta do caderno.", codigo="pasta", campos=["pasta"])
    codigos = _conferir_codigos(con, codigos)
    return {"caderno": cadernos.de_codigos(con, nome, codigos, pasta), "questoes": len(codigos)}


def _conferir_codigos(con, codigos):
    if not isinstance(codigos, list) or not codigos or not all(type(c) is int for c in codigos):
        raise ErroDeUso("A lista está vazia.", codigo="vazio")
    codigos = list(dict.fromkeys(codigos))
    existem = set()
    for lote in em_lotes(codigos):
        existem |= {r[0] for r in con.execute(f"SELECT codigo FROM questao WHERE codigo IN ({marcas(lote)})", lote)}
    codigos = [c for c in codigos if c in existem]
    if not codigos:
        raise ErroDeUso("As questões da lista não existem mais.", codigo="vazio")
    return codigos


# Sessão de revisão: lista fixa no começo, posição guardada, uma por vez


def _linha_da_sessao(con):
    return con.execute("SELECT * FROM sessao_revisao WHERE id = 1").fetchone()


def _que_existem(con, codigos):
    """Tira da lista as questões apagadas de vez depois que a sessão começou."""
    existem = set()
    for lote in em_lotes(codigos):
        existem.update(r[0] for r in con.execute(f"SELECT codigo FROM questao WHERE codigo IN ({marcas(lote)})", lote))
    return [c for c in codigos if c in existem]


def sessao(con):
    """A sessão em andamento (ou a terminada, com o resumo), ou None."""
    s = _linha_da_sessao(con)
    if not s:
        return None
    questoes, no_inicio = (_que_existem(con, json.loads(s[c])) for c in ("questoes", "pendentes"))
    if not questoes:
        return None  # todas foram apagadas de vez
    dadas = {int(c): r for c, r in json.loads(s["respostas"]).items()}
    resultados = {}
    ids = list(dadas.values())
    for lote in em_lotes(ids):
        resultados |= {r[0]: r[1] for r in con.execute(f"SELECT id, resultado FROM resposta WHERE id IN ({marcas(lote)})", lote)}
    por_questao = {c: resultados.get(i) for c, i in dadas.items() if i in resultados}
    agora_pendentes = pendentes(con)
    erradas = [c for c in questoes if por_questao.get(c) == "errada"]
    return {
        "questoes": questoes, "posicao": min(s["posicao"], len(questoes) - 1), "total": len(questoes),
        "respondidas": len(por_questao), "acertos": sum(1 for r in por_questao.values() if r == "certa"),
        "erros": len(erradas), "resultados": {str(c): r for c, r in por_questao.items()},
        "pendentes_no_inicio": len(no_inicio),
        "sairam": sum(1 for c in no_inicio if c not in agora_pendentes),
        "restam": sum(1 for c in no_inicio if c in agora_pendentes),
        "erradas_de_novo": erradas, "terminada": bool(s["terminada"]), "criada_em": s["criada_em"],
    }


def iniciar(con, codigos, descartar=False):
    """Começa uma sessão com a lista. Com uma em andamento, pergunta antes (descartar=True confirma).
    Descartar não apaga respostas."""
    codigos = _conferir_codigos(con, codigos)
    atual = _linha_da_sessao(con)
    if atual and not atual["terminada"] and not descartar:
        raise ErroDeUso(
            "Já há uma sessão de revisão em andamento.",
            fazer="Retome a sessão ou descarte-a para começar outra. Descartar não apaga as respostas.",
            codigo="sessao_em_andamento",
        )
    agora = pendentes(con)
    with gravacao(con):
        con.execute("DELETE FROM sessao_revisao")
        con.execute(
            "INSERT INTO sessao_revisao (id, questoes, pendentes, criada_em) VALUES (1, ?, ?, ?)",
            (json.dumps(codigos), json.dumps([c for c in codigos if c in agora]), carimbo()),
        )
    return sessao(con)


def _em_andamento(con):
    s = _linha_da_sessao(con)
    if not s:
        raise NaoEncontrado("A sessão de revisão")
    return s


def ir(con, posicao):
    s = _em_andamento(con)
    total = len(_que_existem(con, json.loads(s["questoes"])))
    if type(posicao) is not int:
        raise ErroDeUso("A posição não é válida.", codigo="posicao")
    with gravacao(con):
        con.execute("UPDATE sessao_revisao SET posicao = ? WHERE id = 1", (max(0, min(posicao, total - 1)),))
    return sessao(con)


def responder(con, codigo, alternativa, tempo=None, nota=None, chave=None):
    """Responde dentro da sessão. Entra no histórico como fora de cadernos (origem "revisão";
    PROVISORIO: ver DUVIDAS #42). Uma questão
    acertada continua na sessão até o fim, mas sai das pendentes na hora."""
    s = _em_andamento(con)
    questoes = _que_existem(con, json.loads(s["questoes"]))
    if codigo not in questoes:
        raise ErroDeUso("Esta questão não está na sessão de revisão.", codigo="fora_da_sessao")
    dadas = json.loads(s["respostas"])
    with gravacao(con):
        novo = respostas.ja_enviada(con, chave, codigo)
        repetida = novo is not None
        if not repetida:
            novo = respostas.registrar(con, codigo, alternativa, tempo, "revisao", nota=nota, chave=chave)
        dadas[str(codigo)] = novo
        con.execute("UPDATE sessao_revisao SET respostas = ?, posicao = ? WHERE id = 1",
                    (json.dumps(dadas), questoes.index(codigo)))
    r = con.execute("SELECT * FROM resposta WHERE id = ?", (novo,)).fetchone()
    gabarito = con.execute("SELECT resposta, situacao FROM questao WHERE codigo = ?", (codigo,)).fetchone()
    saida = {"resultado": r["resultado"], "alternativa": r["alternativa"], "correta": gabarito["resposta"],
             "data": r["data"], "tempo": r["tempo"], "nota": r["nota"], "sessao": sessao(con)}
    return saida | {"repetida": True} if repetida else saida


def terminar(con):
    _em_andamento(con)
    with gravacao(con):
        con.execute("UPDATE sessao_revisao SET terminada = 1 WHERE id = 1")
    return sessao(con)


def repetir_erradas(con):
    """Nova sessão só com as que errou de novo na que terminou."""
    s = sessao(con)
    if not s or not s["erradas_de_novo"]:
        raise ErroDeUso("Nenhuma questão errada nesta sessão.", codigo="vazio")
    return iniciar(con, s["erradas_de_novo"], descartar=True)


def descartar(con):
    with gravacao(con):
        con.execute("DELETE FROM sessao_revisao")
