"""Junta as questões que estão duas vezes nos dados: a mesma questão, com a mesma resposta, em provas diferentes.

Ao trazer uma prova, o programa já reconhece a questão que tem. Mas só quando o texto de apoio e as figuras são iguais,
letra por letra; e a mesma prova, em dois cadernos, pode ter sido lida de dois jeitos. Aqui a comparação é menos rígida:

- o enunciado e as alternativas têm as mesmas letras e números, na mesma ordem, e a resposta é a mesma;
- o texto de apoio é o mesmo, ou quase, ou falta em uma delas (e aí fica a que tem);
- as figuras são parecidas quando vistas, ou faltam em uma delas (e aí fica a que tem).

Fica uma questão, ligada a todas as provas. Uma questão com algo seu (resposta, anotação, caderno...) nunca some:
se duas repetidas têm algo seu, as duas ficam. E as que estão na mesma prova, com dois números, também.
"""

import difflib
import hashlib
import re
from collections import defaultdict

import pymupdf

from programa.regras import arquivos, bancas, referencias, textos
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.texto import sem_marcas

_FIGURA = re.compile(r"\[figura \d+\]")
_SO_A_FIGURA = "aquestãocomoestánaprovaimpressa"  # a questão toda está na figura: as letras não dizem qual é
_SEU = ("resposta", "anotacao", "favorita", "caderno_item", "simulado_questao", "tentativa_marca", "cartao", "reporte")
BASTA_O_ENUNCIADO = 60  # letras: um enunciado deste tamanho não quer dizer duas coisas em provas diferentes
COMANDO = 260  # letras: um texto até este tamanho é só o comando ("Acerca de..., julgue os itens a seguir.")
LADO = 24  # as figuras são comparadas neste tamanho, em cinza


# O que não é letra nem número mas muda a questão: "x > 2" não é "x < 2".
_SINAIS = "<>=+−×÷±≤≥≠≡≈∈∉⊂⊃⊆∪∩∧∨→↔⇒⇔¬~√%/²³°"
_FORA = re.compile(rf"(?!-\d)[^\w{_SINAIS}]|_")


def _letras(texto):
    return _FORA.sub("", _FIGURA.sub("", sem_marcas(texto or "")).casefold())


def _mesmo_texto(a, b, enunciado):
    """a, b: (letras do texto de apoio, tem figura). `enunciado`: quantas letras tem a questão, com as alternativas."""
    if a == b:
        return True
    basta = enunciado >= BASTA_O_ENUNCIADO
    if not a[0] or not b[0]:
        return basta and not (a[1] and b[1])
    curto, longo = sorted((a[0], b[0]), key=len)
    if len(longo) <= COMANDO and not a[1] and not b[1]:
        return basta
    if len(curto) > 40 and curto in longo and len(curto) >= 0.7 * len(longo):
        return True
    if len(curto) < 0.8 * len(longo):
        return False
    comparador = difflib.SequenceMatcher(None, curto, longo, autojunk=False)
    return comparador.real_quick_ratio() > 0.93 and comparador.quick_ratio() > 0.93 and comparador.ratio() > 0.93


class _Figuras:
    """Compara as figuras pelo que se vê: a mesma figura, recortada de dois PDFs, não tem os mesmos bytes."""

    def __init__(self, pasta):
        self.pasta, self.vistas = pasta, {}

    def _ver(self, arquivo):
        if arquivo not in self.vistas:
            try:
                figura = pymupdf.Pixmap(str(arquivos.caminho(self.pasta, arquivo)))
                proporcao = figura.width / max(1, figura.height)
                if figura.alpha:
                    figura = pymupdf.Pixmap(figura, 0)
                figura = pymupdf.Pixmap(pymupdf.csGRAY, figura)
                self.vistas[arquivo] = proporcao, bytes(pymupdf.Pixmap(figura, LADO, LADO, None).samples)
            except Exception:  # figura que não abre não é igual a nenhuma
                self.vistas[arquivo] = None
        return self.vistas[arquivo]

    def iguais(self, a, b):
        if a == b:
            return True
        if len(a) != len(b):
            return False
        for um, outro in zip(a, b):
            if um == outro:
                continue
            x, y = self._ver(um), self._ver(outro)
            if not x or not y or not 0.85 < x[0] / y[0] < 1.18:
                return False
            if sum(abs(i - j) for i, j in zip(x[1], y[1])) / LADO**2 > 14:
                return False
        return True


def _grupos(con):
    """[[ficha...]]: as questões com as mesmas letras. Só as de prova que valem e não estão escondidas."""
    alternativas = defaultdict(list)
    for questao, texto in con.execute("SELECT questao, texto FROM alternativa ORDER BY questao, letra"):
        alternativas[questao].append(_letras(texto))
    grupos = defaultdict(list)
    for q in con.execute(
        """SELECT codigo, tipo, enunciado, resposta, situacao, texto, no FROM questao
           WHERE origem = 'prova' AND oculta = 0 AND desatualizada = 0 ORDER BY codigo"""
    ):
        letras = _letras(q["enunciado"])
        opcoes = alternativas.get(q["codigo"], [])
        if len(letras) < 8 or letras.startswith(_SO_A_FIGURA) or len(set(opcoes)) != len(opcoes):  # alternativas só com figura ou fórmula: as letras não bastam
            continue
        tamanho = len(letras) + sum(map(len, opcoes))
        marca = (q["tipo"], q["situacao"], q["resposta"] if q["situacao"] == "valida" else None, letras, *opcoes)
        grupos[hashlib.sha1("\x1f".join(p or "" for p in marca).encode()).digest()].append({"codigo": q["codigo"], "texto": q["texto"], "no": q["no"], "tamanho": tamanho})
    return [g for g in grupos.values() if len(g) > 1]


def _completar(con, grupos):
    codigos = [f["codigo"] for g in grupos for f in g]
    dos_textos = {f["texto"] for g in grupos for f in g if f["texto"]}
    conteudo, figuras_do_texto = {}, defaultdict(list)
    for lote in em_lotes(list(dos_textos)):
        for i, texto in con.execute(f"SELECT id, conteudo FROM texto_associado WHERE id IN ({marcas(lote)})", lote):
            conteudo[i] = _letras(texto)
        for i, arquivo in con.execute(f"SELECT texto, arquivo FROM imagem WHERE texto IN ({marcas(lote)}) ORDER BY texto, ordem", lote):
            figuras_do_texto[i].append(arquivo)
    figuras, provas, suas, certas = defaultdict(list), defaultdict(set), set(), set()
    for lote in em_lotes(codigos):
        onde = f"questao IN ({marcas(lote)})"
        for q, arquivo in con.execute(f"SELECT questao, arquivo FROM imagem WHERE {onde} AND lugar != 'anotacao' ORDER BY questao, lugar DESC, letra, ordem", lote):
            figuras[q].append(arquivo)
        for q, prova in con.execute(f"SELECT questao, prova FROM questao_prova WHERE {onde}", lote):
            provas[q].add(prova)
        for tabela in _SEU:
            suas |= {r[0] for r in con.execute(f"SELECT questao FROM {tabela} WHERE {onde}", lote)}
        suas |= {r[0] for r in con.execute(f"SELECT questao FROM comentario WHERE {onde} AND texto NOT LIKE '**Justificativa oficial%'", lote)}
        incertas = {r[0] for r in con.execute(f"SELECT questao FROM palpite WHERE {onde} AND conferido = 0 AND chance < 0.9", lote)}
        certas |= set(lote) - incertas
    for g in grupos:
        for f in g:
            c = f["codigo"]
            f |= {"letras": conteudo.get(f["texto"], ""), "do_texto": figuras_do_texto.get(f["texto"], []), "figuras": figuras[c],
                  "provas": provas[c], "sua": c in suas, "certa": f["no"] is not None and c in certas}  # fmt: skip


def _mesma(a, b, ver):
    if a["provas"] & b["provas"] or (a["sua"] and b["sua"]):
        return False
    if a["figuras"] and b["figuras"] and not ver.iguais(a["figuras"], b["figuras"]):
        return False
    if bool(a["figuras"]) != bool(b["figuras"]) and a["tamanho"] < BASTA_O_ENUNCIADO:
        return False
    if a["do_texto"] and b["do_texto"] and a["letras"] != b["letras"] and not ver.iguais(a["do_texto"], b["do_texto"]):
        return False
    if a["texto"] == b["texto"]:
        return True
    # O texto que é só uma figura: vale o que se vê nela.
    if a["do_texto"] and b["do_texto"] and not ver.iguais(a["do_texto"], b["do_texto"]):
        return False
    return _mesmo_texto((a["letras"], bool(a["do_texto"])), (b["letras"], bool(b["do_texto"])), a["tamanho"])


def _melhor(f):
    """A que fica: a que tem algo seu; depois a mais completa; depois a mais antiga."""
    return (f["sua"], len(f["figuras"]) > 0, bool(f["letras"] or f["do_texto"]), len(f["do_texto"]) > 0, len(f["letras"]), -f["codigo"])


def procurar(con, pasta, avisar=bancas._calado):
    """[(a que fica, [as que saem])], com as fichas."""
    avisar(0.02, "Procurando questões iguais")
    grupos = _grupos(con)
    _completar(con, grupos)
    ver, juncoes = _Figuras(pasta), []
    for n, grupo in enumerate(grupos, 1):
        if n % 200 == 0:
            avisar(0.1 + 0.7 * n / len(grupos), f"Comparando: {n} de {len(grupos)}")
        restam = sorted(grupo, key=_melhor, reverse=True)
        while len(restam) > 1:
            fica, resto, saem = restam[0], [], []
            for f in restam[1:]:
                if _mesma(fica, f, ver):
                    saem.append(f)
                    fica["provas"] = fica["provas"] | f["provas"]
                else:
                    resto.append(f)
            if saem:
                juncoes.append((fica, saem))
            restam = resto
    return juncoes


def juntar(con, pasta, avisar=bancas._calado):
    """Devolve (resumo, [(código que ficou, [códigos que saíram])])."""
    juncoes = procurar(con, pasta, avisar)
    avisar(0.85, "Juntando")
    resumo = {"ficaram": len(juncoes), "sairam": 0, "materias": 0}
    with gravacao(con):
        for fica, saem in juncoes:
            codigo = fica["codigo"]
            if not fica["certa"]:  # a matéria de uma que é certa vale mais que um palpite
                certa = next((f for f in saem if f["certa"]), None)
                if certa and certa["no"] != fica["no"]:
                    con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (certa["no"], codigo))
                    con.execute("DELETE FROM palpite WHERE questao = ?", (codigo,))
                    con.execute("""INSERT INTO palpite (questao, no, chance, assunto, conferido)
                                   SELECT ?, no, chance, assunto, conferido FROM palpite WHERE questao = ?""", (codigo, certa["codigo"]))  # fmt: skip
                    resumo["materias"] += 1
            for f in saem:
                saiu = f["codigo"]
                con.execute("UPDATE OR IGNORE questao_prova SET questao = ? WHERE questao = ?", (codigo, saiu))
                con.execute("UPDATE OR IGNORE comentario SET questao = ? WHERE questao = ?", (codigo, saiu))
                con.execute("DELETE FROM questao WHERE codigo = ?", (saiu,))
                resumo["sairam"] += 1
        referencias.refazer(con, {fica["codigo"] for fica, _ in juncoes})
        textos.apagar_sem_uso(con)
    return resumo, [(fica["codigo"], [f["codigo"] for f in saem]) for fica, saem in juncoes]
