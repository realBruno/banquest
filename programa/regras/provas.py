"""Provas: dados, lista, página da prova e lixeira."""

import datetime

from programa.regras import referencias, textos
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado, exigir_confirmacao
from programa.regras.tempo import carimbo, ha_dias
from programa.regras.texto import chave, uma_linha

OBRIGATORIOS = {
    "orgao": "Órgão",
    "cargo": "Cargo",
    "banca": "Banca",
    "ano": "Ano",
    "nome": "Nome da prova",
}
OPCIONAIS = {
    "data": "Data",
    "carreira": "Carreira",
    "area": "Área",
    "especialidade": "Especialidade",
    "escolaridade": "Escolaridade",
    "formacao": "Formação",
    "regiao": "Região",
    "versao": "Versão da prova",
}
CAMPOS = (*OBRIGATORIOS, *OPCIONAIS)
# Campos que sugerem valores já usados, para não criar o mesmo órgão com dois nomes.
COM_SUGESTAO = tuple(c for c in CAMPOS if c not in ("ano", "data"))

PALAVRA_APAGAR = "APAGAR"
DIAS_NA_LIXEIRA = 30


def conferir_dados(dados):
    """Devolve os dados limpos, ou um erro dizendo o que falta."""
    limpos = {c: uma_linha(dados.get(c)) for c in CAMPOS}
    faltam = [c for c in OBRIGATORIOS if not limpos[c]]
    if faltam:
        nomes = ", ".join(OBRIGATORIOS[c] for c in faltam)
        raise ErroDeUso(
            f"Falta preencher: {nomes}.",
            preservado="O que você já digitou continua na tela.",
            fazer="Preencha e tente de novo.",
            codigo="dados_da_prova",
            campos=faltam,
        )
    limite = datetime.date.today().year + 2
    if not limpos["ano"].isdigit() or not 1950 <= int(limpos["ano"]) <= limite:
        raise ErroDeUso(
            f"O ano precisa ser um número entre 1950 e {limite}.",
            preservado="O que você já digitou continua na tela.",
            fazer="Corrija o ano.",
            codigo="dados_da_prova",
            campos=["ano"],
        )
    limpos["ano"] = int(limpos["ano"])
    if limpos["data"]:
        try:
            datetime.date.fromisoformat(limpos["data"])
        except ValueError:
            raise ErroDeUso(
                "A data da prova não é válida.",
                preservado="O que você já digitou continua na tela.",
                fazer="Corrija ou apague a data.",
                codigo="dados_da_prova",
                campos=["data"],
            ) from None
    return limpos


def chave_da_prova(dados):
    """Duas provas são a mesma quando órgão, cargo, ano, banca e nome são iguais."""
    return "|".join(chave(dados[c]) for c in ("orgao", "cargo", "ano", "banca", "nome"))


def _busca(dados):
    return chave(" ".join(str(dados[c]) for c in ("nome", "orgao", "cargo", "banca", "ano", "especialidade")))


def criar(con, dados, gabarito="sem", conferida=True, externa=None):
    """`conferida=False` marca a prova trazida de fora sem conferência; `externa` diz de onde veio."""
    dados = conferir_dados(dados)
    colunas = ", ".join(CAMPOS)
    with gravacao(con):
        cursor = con.execute(
            f"INSERT INTO prova ({colunas}, gabarito, chave, busca, criada_em, conferida, externa)"
            f" VALUES ({marcas(CAMPOS)}, ?, ?, ?, ?, ?, ?)",
            (*(dados[c] for c in CAMPOS), gabarito, chave_da_prova(dados), _busca(dados), carimbo(),
             int(conferida), externa),
        )
    return cursor.lastrowid


def editar(con, prova, dados):
    obter(con, prova)
    dados = conferir_dados(dados)
    atribuicoes = ", ".join(f"{c} = ?" for c in CAMPOS)
    with gravacao(con):
        con.execute(
            f"UPDATE prova SET {atribuicoes}, chave = ?, busca = ? WHERE id = ?",
            (*(dados[c] for c in CAMPOS), chave_da_prova(dados), _busca(dados), prova),
        )
    return obter(con, prova)


def obter(con, prova):
    linha = con.execute("SELECT * FROM prova WHERE id = ?", (prova,)).fetchone()
    if not linha:
        raise NaoEncontrado("Esta prova")
    dados = dict(linha)
    dados.pop("chave")
    dados.pop("busca")
    return dados


def iguais(con, dados):
    """Provas já gravadas com os mesmos dados, inclusive as que estão na lixeira."""
    linhas = con.execute(
        """SELECT id, nome, orgao, cargo, banca, ano, excluida_em,
                  (SELECT count(*) FROM questao_prova WHERE prova = prova.id) AS questoes
           FROM prova WHERE chave = ? ORDER BY excluida_em IS NOT NULL, id""",
        (chave_da_prova(conferir_dados(dados)),),
    )
    return [dict(r) for r in linhas]


def sugestoes(con):
    return {
        campo: [
            r[0]
            for r in con.execute(
                f"SELECT DISTINCT {campo} FROM prova WHERE {campo} <> '' ORDER BY {campo} COLLATE NOCASE"
            )
        ]
        for campo in COM_SUGESTAO
    }


def listar(con, busca="", pular=0, limite=50):
    """Provas fora da lixeira, da mais nova para a mais antiga."""
    termos = chave(busca).split()
    onde = "excluida_em IS NULL" + " AND busca LIKE ? ESCAPE '\\'" * len(termos)
    valores = [
        "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for t in termos
    ]
    total = con.execute(f"SELECT count(*) FROM prova WHERE {onde}", valores).fetchone()[0]
    linhas = con.execute(
        f"""SELECT id, nome, orgao, cargo, banca, ano, gabarito, criada_em, conferida,
              (SELECT count(*) FROM questao_prova WHERE prova = prova.id) AS questoes,
              -- CROSS JOIN fixa a ordem da busca: parte da prova, e não de todas as sem matéria.
              (SELECT count(*) FROM questao_prova qp CROSS JOIN questao q ON q.codigo = qp.questao
                WHERE qp.prova = prova.id AND q.no IS NULL) AS sem_materia
            FROM prova WHERE {onde} ORDER BY id DESC LIMIT ? OFFSET ?""",
        (*valores, limite, pular),
    )
    return {"total": total, "provas": [dict(r) for r in linhas]}


def partes(con, prova):
    return [
        dict(r)
        for r in con.execute(
            """SELECT id, nome, ordem, (SELECT count(*) FROM questao_prova WHERE parte = parte.id) AS questoes
               FROM parte WHERE prova = ? ORDER BY ordem""",
            (prova,),
        )
    ]


def pagina(con, prova):
    dados = obter(con, prova)
    dados["partes"] = partes(con, prova)
    dados["arquivos"] = [
        dict(r)
        for r in con.execute(
            "SELECT id, papel, nome, tamanho FROM prova_arquivo WHERE prova = ? ORDER BY id", (prova,)
        )
    ]
    dados["questoes"] = [
        {**dict(r), "enunciado": textos.resumo(r["enunciado"])}
        for r in con.execute(
            """SELECT q.codigo, qp.numero, qp.parte, q.tipo, q.resposta, q.situacao, q.no,
                      substr(q.enunciado, 1, 400) AS enunciado,
                      (SELECT count(*) FROM resposta WHERE questao = q.codigo) AS respostas,
                      (SELECT count(*) FROM questao_prova WHERE questao = q.codigo) AS provas,
                      EXISTS (SELECT 1 FROM comentario WHERE questao = q.codigo AND texto <> '') AS comentada
               FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao
               WHERE qp.prova = ? ORDER BY qp.ordem""",
            (prova,),
        )
    ]
    dados["anuladas"] = sum(q["situacao"] == "anulada" for q in dados["questoes"])
    dados["sem_resposta"] = sum(
        q["situacao"] == "valida" and q["tipo"] != "discursiva" and q["resposta"] is None
        for q in dados["questoes"]
    )
    return dados


# Lixeira


def excluir(con, prova):
    """Manda para a lixeira. Nada se perde."""
    obter(con, prova)
    with gravacao(con):
        con.execute(
            "UPDATE prova SET excluida_em = ? WHERE id = ? AND excluida_em IS NULL", (carimbo(), prova)
        )
        referencias.refazer_da_prova(con, prova)


def restaurar(con, prova):
    obter(con, prova)
    with gravacao(con):
        con.execute("UPDATE prova SET excluida_em = NULL WHERE id = ?", (prova,))
        referencias.refazer_da_prova(con, prova)


def _so_desta(con, prova):
    """Questões que sairiam junto: só as que não estão em outra prova."""
    return [
        r[0]
        for r in con.execute(
            """SELECT qp.questao FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao
               WHERE qp.prova = ? AND q.origem = 'prova'
                 AND NOT EXISTS (SELECT 1 FROM questao_prova o
                                 WHERE o.questao = qp.questao AND o.prova <> qp.prova)""",
            (prova,),
        )
    ]


def perdas(con, prova):
    """O que será perdido ao apagar de vez, para informar antes."""
    questoes = _so_desta(con, prova)
    conta = {"questoes": len(questoes), "respostas": 0, "anotacoes": 0, "comentarios": 0}
    for lote in em_lotes(questoes):
        for nome, tabela in (("respostas", "resposta"), ("anotacoes", "anotacao"), ("comentarios", "comentario")):
            conta[nome] += con.execute(
                f"SELECT count(*) FROM {tabela} WHERE questao IN ({marcas(lote)})", lote
            ).fetchone()[0]
    total = con.execute("SELECT count(*) FROM questao_prova WHERE prova = ?", (prova,)).fetchone()[0]
    conta["mantidas"] = total - len(questoes)
    return conta


def lixeira(con):
    provas = []
    for r in con.execute(
        "SELECT id, nome, orgao, cargo, banca, ano, excluida_em FROM prova"
        " WHERE excluida_em IS NOT NULL ORDER BY excluida_em DESC"
    ).fetchall():
        item = dict(r)
        item["perdas"] = perdas(con, r["id"])
        item["vencida"] = r["excluida_em"] <= carimbo(ha_dias(DIAS_NA_LIXEIRA))
        provas.append(item)
    return provas


def apagar_de_vez(con, prova, confirmacao, informado):
    """Remove a prova e as questões que são só dela.

    `informado` são os números que a tela mostrou. Se mudaram, o usuário precisa ver de novo.
    """
    dados = obter(con, prova)
    if not dados["excluida_em"]:
        raise ErroDeUso("Só uma prova que está na lixeira pode ser apagada de vez.", codigo="lixeira")
    exigir_confirmacao(confirmacao, PALAVRA_APAGAR)
    with gravacao(con):
        conta = perdas(con, prova)
        if any(informado.get(c) != conta[c] for c in ("questoes", "respostas")):
            raise ErroDeUso(
                "A quantidade do que será perdido mudou desde que a tela foi aberta.",
                fazer="Confira os números novos e confirme de novo.",
                codigo="mudou",
                perdas=conta,
            )
        _apagar(con, prova)
    return conta


def _apagar(con, prova):
    questoes = _so_desta(con, prova)
    outras = [
        r[0] for r in con.execute("SELECT questao FROM questao_prova WHERE prova = ?", (prova,))
    ]
    for lote in em_lotes(questoes):
        con.execute(f"DELETE FROM questao WHERE codigo IN ({marcas(lote)})", lote)
    con.execute("DELETE FROM prova WHERE id = ?", (prova,))
    con.execute("UPDATE parte SET peca = NULL WHERE peca = ?", (prova,))  # a parte fica, sem poder separar
    referencias.refazer(con, set(outras) - set(questoes))
    textos.apagar_sem_uso(con)


def esvaziar_vencidas(con):
    """Roda ao abrir o programa.

    PROVISORIO: ver DUVIDAS #1. Depois de 30 dias, a prova sem respostas some sozinha. A que
    tem respostas fica na lixeira até o usuário confirmar, vendo o que será perdido.
    """
    apagadas = []
    limite = carimbo(ha_dias(DIAS_NA_LIXEIRA))
    with gravacao(con):
        vencidas = con.execute(
            "SELECT id, nome FROM prova WHERE excluida_em IS NOT NULL AND excluida_em <= ?", (limite,)
        ).fetchall()
        for prova in vencidas:
            conta = perdas(con, prova["id"])
            if conta["respostas"] == 0 and conta["anotacoes"] == 0 and conta["comentarios"] == 0:
                _apagar(con, prova["id"])
                apagadas.append(prova["nome"])
    return apagadas
