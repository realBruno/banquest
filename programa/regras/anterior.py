"""Trazer as questões do projeto anterior, montadas a partir das provas oficiais das bancas.

Decisão do usuário na dúvida 9 (ver PLANO-PROJETO-ANTERIOR.md):

- entram sem conferência, e cada prova fica marcada assim;
- as questões que a leitura do PDF estragou (`original = 1` lá) ficam para a etapa 3;
- a matéria incerta (confiança abaixo de LIMIAR) ou "Não classificada" vai para a fila.

O banco antigo é aberto só para leitura. As imagens são recortadas do PDF da prova antes da
gravação; a gravação é uma só, então ou entra tudo, ou nada. Imagem recortada que sobrar sem uso
some na próxima abertura do programa.
"""

import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from programa.regras import arquivos, arvore, provas, referencias
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS
from programa.regras.tempo import carimbo
from programa.regras.texto import chave, impressao, limpar

PREFIXO = "anterior:"
LIMIAR = 0.5
SEM_MATERIA = "Não classificada"
RESOLUCAO = 150  # pontos por polegada do recorte: nítido na tela sem pesar
PARTES = {"basicos": "Conhecimentos básicos", "especificos": "Conhecimentos específicos"}
NIVEL = {"Superior": "Superior", "Médio": "Médio", "Fundamental": "Fundamental"}
TIPOS = {"CE": "certo_errado", "ME": "multipla"}
DESCRICAO_DA_IMAGEM = "Figura recortada da prova original"


def _calado(parte, mensagem=""):
    pass


# Texto: o projeto anterior guarda HTML simples; aqui o texto tem marcas simples.

_SOBRESCRITO = dict(zip("0123456789+-−=()niao", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿⁱªº"))


def _sobrescrito(achado):
    valor = html.unescape(re.sub(r"<[^>]+>", "", achado[1])).strip()
    if valor and all(c in _SOBRESCRITO for c in valor):
        return "".join(_SOBRESCRITO[c] for c in valor)
    return f"^{valor}" if len(valor) == 1 else f"^({valor})" if valor else ""


def _negrito(achado):
    antes, miolo, depois = achado[1], achado[2].strip(), achado[3]
    return f"{antes}**{miolo}**{depois}" if miolo else antes + depois


def texto_de_html(valor):
    """HTML do projeto anterior -> texto com marcas. `[[figN]]` vira a linha `[figura N+1]`."""
    if not valor:
        return ""
    texto = re.sub(r"\[\[fig(\d+)\]\]", lambda m: f"\n[figura {int(m[1]) + 1}]\n", valor)
    texto = re.sub(r"<sup>(.*?)</sup>", _sobrescrito, texto, flags=re.S | re.I)
    texto = re.sub(r"<(?:b|strong)>(\s*)(.*?)(\s*)</(?:b|strong)>", _negrito, texto, flags=re.S | re.I)
    texto = re.sub(r"</p\s*>|<br\s*/?>|</li\s*>|</tr\s*>", "\n", texto, flags=re.I)
    texto = html.unescape(re.sub(r"<[^>]+>", " ", texto))
    linhas = (re.sub(r"[ \t\u00a0]+", " ", linha).strip() for linha in texto.split("\n"))
    return limpar("\n".join(linha for linha in linhas if linha))


def _figuras_usadas(texto, quantas):
    """Imagens que o texto não chama vão para o fim, na ordem."""
    chamadas = {int(n) for n in re.findall(r"^\[figura (\d+)\]$", texto, re.M)}
    sobram = [n for n in range(1, quantas + 1) if n not in chamadas]
    return texto + "".join(f"\n[figura {n}]" for n in sobram)


# Provas


def dados_da_prova(p):
    """Dados no formato da prova daqui. O nome junta sigla, ano, cargo e parte, como na lista."""
    parte = PARTES.get(p["parte"], "")
    nome = " – ".join(x for x in (f"{p['sigla'] or p['orgao']} {p['ano']}", p["cargo"], parte) if x)
    return {
        "nome": nome[:300],
        "orgao": p["orgao"] or p["sigla"] or "Órgão não informado",
        "cargo": p["cargo"] or "Cargo não informado",
        "banca": p["banca"],
        "ano": str(p["ano"]),
        "escolaridade": NIVEL.get(p["nivel"] or "", ""),
    }


# Leitura do banco antigo


def abrir_antigo(projeto):
    arquivo = Path(projeto) / "dados" / "questoes.db"
    if not arquivo.is_file():
        raise ErroDeUso(
            f"Não achei o banco do projeto anterior em {arquivo}.",
            preservado="Nada foi trazido.",
            fazer="Confira a pasta do projeto anterior.",
            codigo="anterior",
        )
    con = sqlite3.connect(f"{arquivo.resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _ler(antigo):
    materias = {r["id"]: r["nome"] for r in antigo.execute("SELECT id, nome FROM materias")}
    assuntos = {r["id"]: r["nome"] for r in antigo.execute("SELECT id, nome FROM assuntos")}
    provas_ = {r["id"]: dict(r) for r in antigo.execute("SELECT * FROM provas")}
    questoes = [dict(r) for r in antigo.execute("SELECT * FROM questoes WHERE original = 0 ORDER BY ordem, id")]
    usados = {q["texto_id"] for q in questoes if q["texto_id"]}
    textos = {r["id"]: dict(r) for r in antigo.execute("SELECT id, html, figs FROM textos") if r["id"] in usados}
    aparicoes = antigo.execute("SELECT questao_id, prova_id, numero FROM aparicoes").fetchall()
    ficam = antigo.execute("SELECT count(*) FROM questoes WHERE original <> 0").fetchone()[0]
    return materias, assuntos, provas_, questoes, textos, aparicoes, ficam


# Imagens


def _recortar(pdf, figura, pasta_temporaria):
    """PNG do retângulo [página (a partir de 0), x0, y0, x1, y1], em pontos, da página do PDF."""
    pagina, x0, y0, x1, y1 = figura
    escala = RESOLUCAO / 72
    saida = Path(tempfile.mkdtemp(dir=pasta_temporaria)) / "recorte"
    try:
        subprocess.run(
            ["pdftoppm", "-png", "-r", str(RESOLUCAO), "-f", str(pagina + 1), "-l", str(pagina + 1),
             "-x", str(int(x0 * escala)), "-y", str(int(y0 * escala)),
             "-W", str(max(1, round((x1 - x0) * escala))), "-H", str(max(1, round((y1 - y0) * escala))),
             "-singlefile", str(pdf), str(saida)],
            check=True, capture_output=True, timeout=120,
        )  # fmt: skip
        return Path(f"{saida}.png").read_bytes()
    finally:
        shutil.rmtree(saida.parent, ignore_errors=True)


def recortar_todas(pasta, projeto, pedidos, avisar=_calado):
    """{(pdf, figura)} -> nome do arquivo guardado, ou None se não deu para recortar."""
    if pedidos and not shutil.which("pdftoppm"):
        raise ErroDeUso(
            "Falta o programa pdftoppm, que recorta as imagens dos PDFs.",
            preservado="Nada foi trazido.",
            fazer="Instale o pacote poppler-utils e tente de novo.",
            codigo="anterior",
        )
    temporaria = Path(pasta) / "temporario"
    temporaria.mkdir(exist_ok=True)
    pedidos = sorted(pedidos)
    feitos = {}

    def um(pedido):
        pdf, figura = pedido
        try:
            return pedido, arquivos.guardar_imagem(pasta, _recortar(Path(projeto) / "dados" / pdf, json.loads(figura), temporaria))
        except (OSError, subprocess.SubprocessError, ErroDeUso):
            return pedido, None

    with ThreadPoolExecutor(max(2, (os.cpu_count() or 2))) as grupo:
        for n, (pedido, nome) in enumerate(grupo.map(um, pedidos), 1):
            feitos[pedido] = nome
            if n % 50 == 0 or n == len(pedidos):
                avisar(n / len(pedidos), f"Recortando as imagens: {n} de {len(pedidos)}")
    return feitos


def _figuras(valor):
    try:
        lista = json.loads(valor or "[]")
    except ValueError:
        return []
    return [json.dumps(f) for f in lista if isinstance(f, list) and len(f) == 5]


# Trazer


def ja_trazido(con):
    return con.execute("SELECT 1 FROM prova WHERE externa LIKE ? LIMIT 1", (PREFIXO + "%",)).fetchone() is not None


def trazer(con, pasta, projeto, avisar=_calado):
    """Traz tudo do projeto anterior para estes dados. Devolve os totais do que entrou e do que ficou."""
    if ja_trazido(con):
        raise ErroDeUso(
            "As questões do projeto anterior já foram trazidas para estes dados.",
            preservado="Nada mudou.",
            fazer="Não é preciso trazer de novo.",
            codigo="anterior",
        )
    avisar(0, "Lendo o projeto anterior")
    with closing(abrir_antigo(projeto)) as antigo:
        materias, assuntos, provas_antigas, questoes, textos, aparicoes, ficam = _ler(antigo)

    pdf_de = {pid: p["pdf"] for pid, p in provas_antigas.items()}
    pedidos = set()
    for q in questoes:
        pedidos.update((pdf_de[q["prova_id"]], f) for f in _figuras(q["figs"]))
    pdf_do_texto = {q["texto_id"]: pdf_de[q["prova_id"]] for q in questoes if q["texto_id"]}
    for tid, t in textos.items():
        pedidos.update((pdf_do_texto[tid], f) for f in _figuras(t["figs"]))
    recortes = recortar_todas(pasta, projeto, pedidos, lambda p, m: avisar(0.05 + 0.6 * p, m))

    def imagens_de(pdf, figs):
        nomes = [recortes[(pdf, f)] for f in _figuras(figs)]
        return None if None in nomes else nomes

    avisar(0.66, "Gravando")
    resumo = {"provas": 0, "questoes": 0, "reaproveitadas": 0, "classificadas": 0, "na_fila": 0,
              "comentarios": 0, "imagens": len({n for n in recortes.values() if n}),
              "sem_imagem": 0, "ficam_para_a_etapa_3": ficam}  # fmt: skip
    momento = carimbo()
    with gravacao(con):
        # Provas, cada uma com a sua parte
        prova_de, parte_de = {}, {}
        for pid, p in provas_antigas.items():
            nova = provas.criar(con, dados_da_prova(p), p["gab_tipo"] if p["gab_tipo"] in ("preliminar", "definitivo") else "sem",
                                conferida=False, externa=f"{PREFIXO}{pid}")  # fmt: skip
            prova_de[pid] = nova
            nome = PARTES.get(p["parte"])
            if nome:
                parte_de[pid] = con.execute("INSERT INTO parte (prova, nome, ordem) VALUES (?, ?, 1)", (nova, nome)).lastrowid
        resumo["provas"] = len(prova_de)

        # Matérias e assuntos usados, criados em ordem alfabética
        def lugar_de(q):
            materia = materias.get(q["materia_id"])
            if not materia or materia == SEM_MATERIA or (q["confianca"] or 0) < LIMIAR:
                return None
            return materia, assuntos.get(q["assunto_id"])

        nos = {}
        for materia, assunto in sorted({lugar_de(q) for q in questoes} - {None}, key=lambda m: (chave(m[0]), chave(m[1] or ""))):
            if materia not in nos:
                nos[materia] = arvore.garantir(con, None, materia)[0]
            if assunto and (materia, assunto) not in nos:
                nos[materia, assunto] = arvore.garantir(con, nos[materia], assunto)[0]

        def no_de(q):
            lugar = lugar_de(q)
            return None if lugar is None else nos[lugar] if lugar[1] else nos[lugar[0]]

        # Textos associados
        texto_de, textos_sem_imagem = {}, set()
        for tid, t in textos.items():
            imagens = imagens_de(pdf_do_texto[tid], t["figs"])
            if imagens is None:
                textos_sem_imagem.add(tid)
                continue
            conteudo = _figuras_usadas(texto_de_html(t["html"]), len(imagens))
            novo = con.execute("INSERT INTO texto_associado (conteudo) VALUES (?)", (conteudo,)).lastrowid
            con.executemany(
                "INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, ?, 'texto', ?, ?)",
                [(nome, DESCRICAO_DA_IMAGEM, novo, n) for n, nome in enumerate(imagens)],
            )
            texto_de[tid] = novo

        # Questões
        existentes = {}
        for r in con.execute(
            """SELECT codigo, impressao, resposta, situacao, texto,
                      (SELECT group_concat(arquivo, char(31)) FROM (SELECT arquivo FROM imagem
                        WHERE questao = q.codigo AND lugar = 'enunciado' ORDER BY ordem)) AS imagens
               FROM questao q
               WHERE NOT EXISTS (SELECT 1 FROM imagem i WHERE i.questao = q.codigo AND i.lugar = 'alternativa')"""
        ):
            imagens = tuple(r["imagens"].split("\x1f")) if r["imagens"] else ()
            existentes.setdefault(r["impressao"], {})[(r["resposta"], r["situacao"], r["texto"], imagens)] = r["codigo"]
        codigo_de = {}
        for n, q in enumerate(questoes, 1):
            if n % 5000 == 0:
                avisar(0.66 + 0.3 * n / len(questoes), f"Gravando as questões: {n} de {len(questoes)}")
            imagens = imagens_de(pdf_de[q["prova_id"]], q["figs"])
            if imagens is None or (q["texto_id"] and q["texto_id"] in textos_sem_imagem):
                resumo["sem_imagem"] += 1
                continue
            tipo = TIPOS[q["tipo"]]
            anulada = q["gabarito"] == "X" or bool(q["anulada"])
            resposta = None if anulada else (q["gabarito"] or None)
            enunciado = _figuras_usadas(texto_de_html(q["enunciado"]), len(imagens))
            alternativas = [texto_de_html(a) for a in json.loads(q["alts"] or "[]")][: len(LETRAS)] if tipo == "multipla" else []
            marca = impressao(tipo, enunciado, alternativas)
            situacao = "anulada" if anulada else "valida"
            texto = texto_de.get(q["texto_id"])
            # Só é a mesma questão se nada mudar: o item "O texto é narrativo." depende do texto e da figura.
            igual = (resposta, situacao, texto, tuple(imagens))
            if igual in existentes.get(marca, ()):
                codigo_de[q["id"]] = existentes[marca][igual]
                resumo["reaproveitadas"] += 1
                continue
            no = no_de(q)
            codigo = con.execute(
                "INSERT INTO questao (tipo, origem, enunciado, resposta, situacao, no, texto, impressao,"
                " criada_em, alterada_em, externa) VALUES (?, 'prova', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tipo, enunciado, resposta, situacao, no, texto, marca, momento, momento, f"{PREFIXO}{q['id']}"),
            ).lastrowid
            codigo_de[q["id"]] = codigo
            existentes.setdefault(marca, {})[igual] = codigo
            resumo["questoes"] += 1
            resumo["classificadas" if no else "na_fila"] += 1
            con.executemany(
                "INSERT INTO alternativa (questao, letra, texto) VALUES (?, ?, ?)",
                [(codigo, letra, a) for letra, a in zip(LETRAS, alternativas)],
            )
            con.executemany(
                "INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES (?, ?, 'enunciado', ?, ?)",
                [(nome, DESCRICAO_DA_IMAGEM, codigo, n) for n, nome in enumerate(imagens)],
            )
            comentario = texto_de_html(q["comentario"])
            if comentario:
                con.execute(
                    "INSERT INTO comentario (questao, texto, alterada_em) VALUES (?, ?, ?)",
                    (codigo, "**Justificativa oficial da banca**\n" + comentario, momento),
                )
                resumo["comentarios"] += 1

        # Em que provas cada questão aparece
        con.executemany(
            "INSERT OR IGNORE INTO questao_prova (prova, questao, parte, numero, ordem) VALUES (?, ?, ?, ?, ?)",
            [(prova_de[pid], codigo_de[qid], parte_de.get(pid), numero, numero)
             for qid, pid, numero in aparicoes if qid in codigo_de and pid in prova_de],
        )  # fmt: skip
        # Prova sem nenhuma questão que entrou fica de fora: só confundiria a lista.
        vazias = [prova_de[pid] for pid in prova_de
                  if not con.execute("SELECT 1 FROM questao_prova WHERE prova = ? LIMIT 1", (prova_de[pid],)).fetchone()]  # fmt: skip
        for prova in vazias:
            con.execute("DELETE FROM prova WHERE id = ?", (prova,))
        resumo["provas"] -= len(vazias)
        resumo["provas_vazias"] = len(vazias)
        avisar(0.97, "Arrumando a fila")
        referencias.refazer_tudo(con)
    avisar(1, "Pronto")
    return resumo
