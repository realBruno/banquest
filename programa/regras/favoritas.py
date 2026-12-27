"""Favoritas e grupos de favoritas.

A favorita é da questão, não do caderno: aparece em qualquer lugar. Uma questão fica em um grupo
só, ou em "sem grupo" (D30). Excluir o grupo manda-o para a lixeira e leva as questões para "sem
grupo"; restaurá-lo traz de volta as que não foram para outro grupo nesse meio-tempo.
"""

from programa.regras import preferencias
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso, NaoEncontrado, exigir_confirmacao
from programa.regras.tempo import carimbo, ha_dias
from programa.regras.texto import chave, uma_linha

DIAS_NA_LIXEIRA = 30  # D35
PALAVRA_APAGAR = "APAGAR"


def _grupo(con, grupo, na_lixeira=False):
    linha = con.execute("SELECT * FROM grupo WHERE id = ?", (grupo,)).fetchone()
    if not linha or (linha["excluido_em"] and not na_lixeira):
        raise NaoEncontrado("Este grupo")
    return linha


def _nome(valor):
    nome = uma_linha(valor)
    if not nome:
        raise ErroDeUso("Falta o nome do grupo.", fazer="Escreva um nome.", codigo="nome")
    if len(nome) > 120:
        raise ErroDeUso("O nome passa de 120 letras.", fazer="Escreva um nome mais curto.", codigo="nome")
    return nome


def ultimo_grupo(con):
    """O grupo usado por último, que o painel sugere e o atalho usa (D31). None é "sem grupo"."""
    grupo = preferencias.ler(con, "favoritas.ultimo_grupo")
    if grupo is not None:
        linha = con.execute("SELECT excluido_em FROM grupo WHERE id = ?", (grupo,)).fetchone()
        if not linha or linha["excluido_em"]:
            return None
    return grupo


def grupos(con):
    lista = [
        dict(r)
        for r in con.execute(
            """SELECT g.id, g.nome, (SELECT count(*) FROM favorita f WHERE f.grupo = g.id) AS questoes
               FROM grupo g WHERE g.excluido_em IS NULL ORDER BY g.chave"""
        )
    ]
    sem = con.execute("SELECT count(*) FROM favorita WHERE grupo IS NULL").fetchone()[0]
    return {"grupos": lista, "sem_grupo": sem, "ultimo": ultimo_grupo(con)}


def criar_grupo(con, nome, guardar=None):
    """Cria o grupo. Com `guardar`, a questão já entra nele."""
    nome = _nome(nome)
    with gravacao(con):
        if con.execute("SELECT 1 FROM grupo WHERE chave = ? AND excluido_em IS NULL", (chave(nome),)).fetchone():
            raise ErroDeUso("Já existe um grupo com este nome.", fazer="Escolha outro nome.", codigo="repetido")
        grupo = con.execute("INSERT INTO grupo (nome, chave, criado_em) VALUES (?, ?, ?)", (nome, chave(nome), carimbo())).lastrowid
        if guardar is not None:
            favoritar(con, guardar, grupo)
    return grupo


def renomear_grupo(con, grupo, nome):
    nome = _nome(nome)
    _grupo(con, grupo)
    with gravacao(con):
        if con.execute("SELECT 1 FROM grupo WHERE chave = ? AND excluido_em IS NULL AND id <> ?", (chave(nome), grupo)).fetchone():
            raise ErroDeUso("Já existe um grupo com este nome.", fazer="Escolha outro nome.", codigo="repetido")
        con.execute("UPDATE grupo SET nome = ?, chave = ? WHERE id = ?", (nome, chave(nome), grupo))


def situacao(con, codigo):
    r = con.execute(
        "SELECT f.grupo, g.nome FROM favorita f LEFT JOIN grupo g ON g.id = f.grupo WHERE f.questao = ?", (codigo,)
    ).fetchone()
    return {"grupo": r["grupo"], "nome": r["nome"] or "Sem grupo"} if r else None


def favoritar(con, codigo, grupo=None):
    """Guarda a questão no grupo (ou troca de grupo). Esse passa a ser o último usado."""
    if not con.execute("SELECT 1 FROM questao WHERE codigo = ?", (codigo,)).fetchone():
        raise NaoEncontrado("Esta questão")
    if grupo is not None:
        _grupo(con, grupo)
    with gravacao(con):
        con.execute(
            "INSERT INTO favorita (questao, grupo, criada_em) VALUES (?, ?, ?)"
            " ON CONFLICT (questao) DO UPDATE SET grupo = excluded.grupo, grupo_excluido = NULL",
            (codigo, grupo, carimbo()),
        )
        preferencias.guardar(con, {"favoritas.ultimo_grupo": grupo})
    return situacao(con, codigo)


def favoritar_direto(con, codigo):
    """O atalho: guarda no último grupo, sem perguntar. Devolve também o que havia antes, para desfazer."""
    antes = situacao(con, codigo)
    depois = favoritar(con, codigo, ultimo_grupo(con))
    return {"antes": antes, "depois": depois}


def desfavoritar(con, codigo):
    with gravacao(con):
        con.execute("DELETE FROM favorita WHERE questao = ?", (codigo,))


def excluir_grupo(con, grupo):
    """O grupo vai para a lixeira; as questões ficam em "sem grupo" (D30)."""
    _grupo(con, grupo)
    with gravacao(con):
        con.execute("UPDATE favorita SET grupo = NULL, grupo_excluido = ? WHERE grupo = ?", (grupo, grupo))
        con.execute("UPDATE grupo SET excluido_em = ? WHERE id = ?", (carimbo(), grupo))


def restaurar_grupo(con, grupo):
    """Traz o grupo e as questões que continuam sem grupo desde que ele saiu."""
    linha = _grupo(con, grupo, na_lixeira=True)
    with gravacao(con):
        if con.execute("SELECT 1 FROM grupo WHERE chave = ? AND excluido_em IS NULL", (linha["chave"],)).fetchone():
            raise ErroDeUso("Já existe outro grupo com este nome.", fazer="Renomeie o outro grupo e tente de novo.", codigo="repetido")
        con.execute("UPDATE grupo SET excluido_em = NULL WHERE id = ?", (grupo,))
        voltaram = con.execute(
            "UPDATE favorita SET grupo = ?, grupo_excluido = NULL WHERE grupo_excluido = ? AND grupo IS NULL", (grupo, grupo)
        ).rowcount
    return {"voltaram": voltaram}


def na_lixeira(con):
    limite = carimbo(ha_dias(DIAS_NA_LIXEIRA))
    return [
        dict(r) | {"vence": r["excluido_em"] < limite}
        for r in con.execute(
            """SELECT g.id, g.nome, g.excluido_em,
                      (SELECT count(*) FROM favorita f WHERE f.grupo_excluido = g.id AND f.grupo IS NULL) AS questoes
               FROM grupo g WHERE g.excluido_em IS NOT NULL ORDER BY g.chave"""
        )
    ]


def apagar_grupo_de_vez(con, grupo, confirmacao):
    """As questões continuam favoritas, em "sem grupo"."""
    exigir_confirmacao(confirmacao, PALAVRA_APAGAR)
    _grupo(con, grupo, na_lixeira=True)
    with gravacao(con):
        con.execute("UPDATE favorita SET grupo_excluido = NULL WHERE grupo_excluido = ?", (grupo,))
        con.execute("DELETE FROM grupo WHERE id = ? AND excluido_em IS NOT NULL", (grupo,))


def esvaziar_vencidos(con):
    limite = carimbo(ha_dias(DIAS_NA_LIXEIRA))
    with gravacao(con):
        vencidos = [r[0] for r in con.execute("SELECT id FROM grupo WHERE excluido_em IS NOT NULL AND excluido_em < ?", (limite,))]
        for g in vencidos:
            con.execute("UPDATE favorita SET grupo_excluido = NULL WHERE grupo_excluido = ?", (g,))
            con.execute("DELETE FROM grupo WHERE id = ?", (g,))
    return len(vencidos)
