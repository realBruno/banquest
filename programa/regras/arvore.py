"""Árvore de matérias e assuntos, feita pelo usuário.

Matéria é o nó sem pai; assunto, qualquer outro. Cada mudança devolve um registro com o
estado anterior, que serve para desfazer.
"""

import re
import sqlite3

from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import carimbo
from programa.regras.texto import chave, limpar, uma_linha

LIMITE_DO_NOME = 300
LIMITE_DE_LINHAS = 5000
_CAMPOS = ("id", "pai", "nome", "chave", "ordem", "nota", "nota_em")


# Consultar


def ler(con):
    """Todos os nós, com o total de questões próprias e o que soma os filhos."""
    nos = {
        r["id"]: {"id": r["id"], "pai": r["pai"], "nome": r["nome"], "ordem": r["ordem"], "nota": r["tem_nota"], "proprias": 0, "total": 0}
        for r in con.execute("SELECT id, pai, nome, ordem, nota <> '' AS tem_nota FROM no ORDER BY pai, ordem, id")
    }
    for no, quantas in con.execute("SELECT no, count(*) FROM questao WHERE oculta = 0 AND no IS NOT NULL GROUP BY no"):
        nos[no]["proprias"] = quantas
        # Soma no próprio nó e em todos os de cima. Cada questão está em um nó só.
        subindo = no
        while subindo is not None:
            nos[subindo]["total"] += quantas
            subindo = nos[subindo]["pai"]
    return list(nos.values())


def obter(con, no):
    linha = con.execute("SELECT * FROM no WHERE id = ?", (no,)).fetchone()
    if not linha:
        raise NaoEncontrado("Esta matéria ou este assunto")
    return linha


def ramo(con, no):
    """O nó e tudo o que está dentro dele."""
    return [
        r[0]
        for r in con.execute(
            """WITH RECURSIVE dentro (id) AS (
                 SELECT ? UNION ALL SELECT no.id FROM no JOIN dentro ON no.pai = dentro.id)
               SELECT id FROM dentro""",
            (no,),
        )
    ]


def caminho(con, no):
    """Nomes da matéria até o nó."""
    nomes = []
    while no is not None:
        linha = obter(con, no)
        nomes.insert(0, linha["nome"])
        no = linha["pai"]
    return nomes


def pagina(con, no):
    linha = obter(con, no)
    nos = ramo(con, no)
    contas = {"total": 0, "anuladas": 0, "sem_resposta": 0, "na_lixeira": 0}
    for lote in em_lotes(nos):
        r = con.execute(
            f"""SELECT COALESCE(sum(oculta = 0), 0) AS total,
                  COALESCE(sum(oculta = 0 AND situacao = 'anulada'), 0) AS anuladas,
                  COALESCE(sum(oculta = 0 AND situacao = 'valida' AND tipo <> 'discursiva' AND resposta IS NULL), 0)
                    AS sem_resposta,
                  COALESCE(sum(oculta), 0) AS na_lixeira
                FROM questao WHERE no IN ({marcas(lote)})""",
            lote,
        ).fetchone()
        for c in contas:
            contas[c] += r[c]
    filhos = [
        dict(r) for r in con.execute("SELECT id, nome FROM no WHERE pai IS ? ORDER BY ordem, id", (no,))
    ]
    return {
        "id": no,
        "nome": linha["nome"],
        "pai": linha["pai"],
        "caminho": caminho(con, linha["pai"]) if linha["pai"] else [],
        "nota": linha["nota"],
        "nota_em": linha["nota_em"],
        "filhos": filhos,
        **contas,
    }


# Mudar


def _retrato(con):
    return {r["id"]: tuple(r[c] for c in _CAMPOS) for r in con.execute(f"SELECT {', '.join(_CAMPOS)} FROM no")}


class _Registro:
    """Guarda como a árvore estava, para desfazer só o que esta ação mudou."""

    def __init__(self, con, descricao):
        self.con = con
        self.descricao = descricao
        self.questoes = []  # (nó antigo, nó novo, códigos)
        self.dados = None

    def __enter__(self):
        self._gravacao = gravacao(self.con)
        self._gravacao.__enter__()
        self._antes = _retrato(self.con)
        return self

    def levar_questoes(self, de, para):
        codigos = [r[0] for r in self.con.execute("SELECT codigo FROM questao WHERE no = ?", (de,))]
        if codigos:
            self.questoes.append((de, para, codigos))
            self.con.execute("UPDATE questao SET no = ? WHERE no = ?", (para, de))
            if para is not None:
                self.con.execute("UPDATE palpite SET no = ? WHERE no = ?", (para, de))

    def __exit__(self, tipo, erro, rastro):
        if tipo is None:
            depois = _retrato(self.con)
            self.dados = {
                "descricao": self.descricao,
                "criados": [i for i in depois if i not in self._antes],
                "anteriores": [v for i, v in self._antes.items() if depois.get(i) != v],
                "questoes": self.questoes,
            }
        return self._gravacao.__exit__(tipo, erro, rastro)


def desfazer(con, dados):
    """Volta a árvore ao que era antes de uma ação. Respostas não são tocadas."""
    try:
        with gravacao(con):
            con.execute("PRAGMA defer_foreign_keys = ON")
            antigos = [v[0] for v in dados["anteriores"]]
            for lote in em_lotes(antigos):
                # Nome provisório, para não esbarrar na regra de nomes iguais no meio do caminho.
                con.execute(f"UPDATE no SET chave = char(1) || id WHERE id IN ({marcas(lote)})", lote)
            for lote in em_lotes(dados["criados"]):
                con.execute(f"DELETE FROM no WHERE id IN ({marcas(lote)})", lote)
            con.executemany(
                f"INSERT INTO no ({', '.join(_CAMPOS)}) VALUES ({marcas(_CAMPOS)}) ON CONFLICT (id) DO UPDATE SET "
                + ", ".join(f"{c} = excluded.{c}" for c in _CAMPOS[1:]),
                dados["anteriores"],
            )
            for de, para, codigos in reversed(dados["questoes"]):
                for lote in em_lotes(codigos):
                    # Só as que continuam onde a ação deixou; uma classificação mais nova é mantida.
                    con.execute(
                        f"UPDATE questao SET no = ? WHERE no IS ? AND codigo IN ({marcas(lote)})", (de, para, *lote)
                    )
                    if de is not None:
                        con.execute(f"UPDATE palpite SET no = ? WHERE no IS ? AND questao IN ({marcas(lote)})", (de, para, *lote))
    except sqlite3.IntegrityError:
        raise ErroDeUso(
            "Não dá mais para desfazer, porque a árvore mudou depois disso.",
            preservado="A árvore continua como está na tela.",
            fazer="Faça a correção com os comandos da árvore.",
            codigo="desfazer",
        ) from None


def _nome(valor):
    nome = uma_linha(valor)
    if not nome:
        raise ErroDeUso("O nome está vazio.", fazer="Digite um nome.", codigo="nome")
    if len(nome) > LIMITE_DO_NOME:
        raise ErroDeUso(
            f"O nome passa de {LIMITE_DO_NOME} letras.", fazer="Use um nome mais curto.", codigo="nome"
        )
    return nome


def _irmao(con, pai, nome, fora=None):
    """Nó de mesmo nome no mesmo nível, se houver."""
    return con.execute(
        "SELECT id, nome FROM no WHERE pai IS ? AND chave = ? AND id IS NOT ?", (pai, chave(nome), fora)
    ).fetchone()


def _recusar_repetido(con, pai, nome, fora=None, fazer="Escolha outro nome."):
    igual = _irmao(con, pai, nome, fora)
    if igual:
        raise ErroDeUso(
            f"Já existe “{igual['nome']}” neste mesmo nível.",
            fazer=fazer,
            codigo="nome_repetido",
            existente=igual["id"],
        )


def _inserir(con, pai, nome):
    return con.execute(
        "INSERT INTO no (pai, nome, chave, ordem)"
        " VALUES (?, ?, ?, (SELECT COALESCE(max(ordem), 0) + 1 FROM no WHERE pai IS ?))",
        (pai, nome, chave(nome), pai),
    ).lastrowid


def criar(con, nome, pai=None):
    nome = _nome(nome)
    if pai is not None:
        obter(con, pai)
    with _Registro(con, f"Criar “{nome}”") as registro:
        _recusar_repetido(con, pai, nome)
        novo = _inserir(con, pai, nome)
    return novo, registro.dados


def renomear(con, no, nome):
    nome = _nome(nome)
    antigo = obter(con, no)
    with _Registro(con, f"Renomear “{antigo['nome']}”") as registro:
        _recusar_repetido(con, antigo["pai"], nome, fora=no, fazer="Escolha outro nome, ou use Unir para juntar os dois.")
        con.execute("UPDATE no SET nome = ?, chave = ? WHERE id = ?", (nome, chave(nome), no))
    return registro.dados


def _recusar_dentro_de_si(con, no, destino, acao):
    if destino is not None and destino in ramo(con, no):
        raise ErroDeUso(
            f"Não dá para {acao} “{obter(con, no)['nome']}” com destino nele mesmo ou em algo que está dentro dele.",
            fazer="Escolha outro destino.",
            codigo="dentro_de_si",
        )


def mover(con, no, destino=None):
    """Leva o nó com os filhos e as questões. Sem destino, vira matéria."""
    origem = obter(con, no)
    if destino is not None:
        obter(con, destino)
    _recusar_dentro_de_si(con, no, destino, "mover")
    with _Registro(con, f"Mover “{origem['nome']}”") as registro:
        _recusar_repetido(con, destino, origem["nome"], fora=no, fazer="Use Unir para juntar os dois, ou renomeie antes.")
        if origem["pai"] != destino:
            con.execute(
                "UPDATE no SET pai = ?, ordem = (SELECT COALESCE(max(ordem), 0) + 1 FROM no WHERE pai IS ?) WHERE id = ?",
                (destino, destino, no),
            )
    return registro.dados


def reordenar(con, no, passo):
    """Sobe (-1) ou desce (1) entre os irmãos."""
    atual = obter(con, no)
    irmaos = [r[0] for r in con.execute("SELECT id FROM no WHERE pai IS ? ORDER BY ordem, id", (atual["pai"],))]
    onde = irmaos.index(no)
    novo = min(max(onde + passo, 0), len(irmaos) - 1)
    if novo == onde:
        return None
    irmaos.insert(novo, irmaos.pop(onde))
    with _Registro(con, f"Mudar a ordem de “{atual['nome']}”") as registro:
        con.executemany("UPDATE no SET ordem = ? WHERE id = ?", [(i, n) for i, n in enumerate(irmaos, 1)])
    return registro.dados


def impacto(con, no):
    """Totais para as confirmações de unir e de excluir."""
    nos = ramo(con, no)
    visiveis = ocultas = notas = 0
    for lote in em_lotes(nos):
        v, o = con.execute(
            f"SELECT COALESCE(sum(oculta = 0), 0), COALESCE(sum(oculta), 0) FROM questao WHERE no IN ({marcas(lote)})", lote
        ).fetchone()
        visiveis, ocultas = visiveis + v, ocultas + o
        notas += con.execute(f"SELECT count(*) FROM no WHERE nota <> '' AND id IN ({marcas(lote)})", lote).fetchone()[0]
    return {"nome": obter(con, no)["nome"], "questoes": visiveis, "na_lixeira": ocultas, "assuntos": len(nos) - 1, "notas": notas}


def unir(con, no, destino):
    """Junta questões, filhos e notas no destino. O primeiro deixa de existir."""
    origem = obter(con, no)
    obter(con, destino)
    if no == destino:
        raise ErroDeUso("Escolha outro assunto para unir.", codigo="dentro_de_si")
    _recusar_dentro_de_si(con, no, destino, "unir")
    with _Registro(con, f"Unir “{origem['nome']}”") as registro:
        _unir(con, registro, no, destino)
    return registro.dados


def _unir(con, registro, no, destino):
    registro.levar_questoes(no, destino)
    origem = obter(con, no)
    if origem["nota"]:
        nota = obter(con, destino)["nota"]
        con.execute(
            "UPDATE no SET nota = ?, nota_em = ? WHERE id = ?",
            (f"{nota}\n\n{origem['nota']}" if nota else origem["nota"], carimbo(), destino),
        )
    # Nome provisório: o destino pode ser o pai e receber um filho com este mesmo nome.
    con.execute("UPDATE no SET chave = char(1) || id WHERE id = ?", (no,))
    for filho in con.execute("SELECT id, nome FROM no WHERE pai = ? ORDER BY ordem, id", (no,)).fetchall():
        igual = _irmao(con, destino, filho["nome"])
        if igual:
            # PROVISORIO: ver DUVIDAS #6 (filhos de mesmo nome também são unidos).
            _unir(con, registro, filho["id"], igual["id"])
        else:
            con.execute(
                "UPDATE no SET pai = ?, ordem = (SELECT COALESCE(max(ordem), 0) + 1 FROM no WHERE pai = ?) WHERE id = ?",
                (destino, destino, filho["id"]),
            )
    con.execute("DELETE FROM no WHERE id = ?", (no,))


def excluir(con, no):
    """Exclui o nó e os assuntos de dentro. As questões voltam à fila, com as respostas."""
    nome = obter(con, no)["nome"]
    with _Registro(con, f"Excluir “{nome}”") as registro:
        nos = ramo(con, no)
        for n in nos:
            registro.levar_questoes(n, None)
        for n in reversed(nos):
            con.execute("DELETE FROM no WHERE id = ?", (n,))
    return registro.dados


def guardar_nota(con, no, texto):
    obter(con, no)
    momento = carimbo()
    with gravacao(con):
        con.execute("UPDATE no SET nota = ?, nota_em = ? WHERE id = ?", (limpar(texto), momento, no))
    return momento


# Colar


_NUMERADA = re.compile(r"^(\d+(?:\.\d+)*)(?:[.)\]]\s*|\s*[-–—]\s+|\s+)(?=\D)(.+)$")
_MARCADOR = re.compile(r"^[-–—•*·]\s+")


def entender_colagem(texto):
    """Transforma o texto em uma lista de (nível, nome). O nível começa em 0.

    Com numeração (1, 1.1, 1.1.1), ela define o nível, e uma linha sem número vale como
    título acima das numeradas. Sem numeração, quem define é o recuo.
    """
    linhas = []
    for bruta in texto.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not bruta.strip():
            continue
        aberta = bruta.expandtabs(4).replace("\u00a0", " ")
        conteudo = _MARCADOR.sub("", aberta.strip())
        numerada = _NUMERADA.match(conteudo)
        linhas.append(
            {
                "recuo": len(aberta) - len(aberta.lstrip()),
                "numero": numerada.group(1).count(".") + 1 if numerada else 0,
                "com": uma_linha(numerada.group(2)) if numerada else None,
                "sem": uma_linha(conteudo),
            }
        )
    if len(linhas) > LIMITE_DE_LINHAS:
        raise ErroDeUso(
            f"O texto passa de {LIMITE_DE_LINHAS} linhas.", fazer="Cole em partes menores.", codigo="colagem"
        )
    numeradas = [linha for linha in linhas if linha["numero"]]
    por_numero = len(numeradas) * 2 >= len(linhas) and bool(numeradas)
    niveis_no_numero = max((linha["numero"] for linha in numeradas), default=0)
    recuos = {linha["recuo"] for linha in linhas}
    if por_numero and niveis_no_numero == 1 and len(recuos) > 1:
        # "1. Nome" em todos os níveis: quem manda é o recuo, e o número só enfeita.
        return _por_recuo(linhas, tirar_numero=True)
    if por_numero:
        tem_titulo = len(numeradas) < len(linhas)
        chaves = [(linha["numero"] + (1 if tem_titulo else 0) if linha["numero"] else 1) for linha in linhas]
        return _empilhar(chaves, [linha["com"] or linha["sem"] for linha in linhas])
    return _por_recuo(linhas, tirar_numero=False)


def _por_recuo(linhas, tirar_numero):
    nomes = [(linha["com"] or linha["sem"]) if tirar_numero else linha["sem"] for linha in linhas]
    return _empilhar([linha["recuo"] for linha in linhas], nomes)


def _empilhar(medidas, nomes):
    """Cada linha fica dentro da última que tem medida menor. Pular um nível não cria buraco."""
    pilha, saida = [], []
    for medida, nome in zip(medidas, nomes):
        while pilha and pilha[-1] >= medida:
            pilha.pop()
        saida.append((len(pilha), _nome(nome)))
        pilha.append(medida)
    return saida


def previa_da_colagem(con, texto, pai=None):
    """O que será criado e o que já existe, sem gravar nada."""
    if pai is not None:
        obter(con, pai)
    trilha, linhas, vistos = [], [], {}
    for nivel, nome in entender_colagem(texto):
        del trilha[nivel:]
        acima = trilha[-1] if trilha else ("no", pai)
        lugar = (acima, chave(nome))
        if lugar in vistos:
            atual, situacao = vistos[lugar], "repetido"
        else:
            existe = _irmao(con, acima[1], nome) if acima[0] == "no" else None
            atual = ("no", existe["id"]) if existe else ("novo", len(linhas))
            situacao = "existe" if existe else "novo"
            vistos[lugar] = atual
        trilha.append(atual)
        linhas.append({"nivel": nivel, "nome": nome, "situacao": situacao})
    return {
        "linhas": linhas,
        "novos": sum(linha["situacao"] == "novo" for linha in linhas),
        "aproveitados": sum(linha["situacao"] != "novo" for linha in linhas),
    }


def colar(con, texto, pai=None):
    """Cria os nós do texto. Os que já existem no mesmo lugar são aproveitados."""
    if pai is not None:
        obter(con, pai)
    linhas = entender_colagem(texto)
    if not linhas:
        raise ErroDeUso("Não há nenhuma linha para criar.", fazer="Cole o texto da árvore.", codigo="colagem")
    criados = 0
    with _Registro(con, "Colar árvore") as registro:
        trilha = []
        for nivel, nome in linhas:
            del trilha[nivel:]
            acima = trilha[-1] if trilha else pai
            no, novo = garantir(con, acima, nome)
            criados += novo
            trilha.append(no)
    return {"criados": criados, "aproveitados": len(linhas) - criados}, registro.dados


def garantir(con, pai, nome):
    """Acha o nó com este nome no nível, ou cria. Devolve o nó e se ele é novo."""
    existe = _irmao(con, pai, nome)
    return (existe["id"], False) if existe else (_inserir(con, pai, _nome(nome)), True)
