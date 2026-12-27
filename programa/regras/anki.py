"""Exporta questões para o Anki, num arquivo .apkg: frente com a questão, verso com a resposta e o comentário.

O .apkg é um zip com um banco SQLite no formato antigo do Anki (o que todas as versões leem) e as imagens.
Exportar de novo as mesmas questões atualiza os cartões no Anki, sem repetir: a identificação sai do código.
Vão só as questões, sem os prazos: no Anki, elas começam como novas.
"""

import hashlib
import html
import io
import json
import re
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

from programa.regras import arquivos, cadernos, questoes
from programa.regras.banco import em_lotes, marcas
from programa.regras.erros import ErroDeUso
from programa.regras.texto import uma_linha

MAXIMO = 5000
MODELO = 1766620800001  # número fixo do tipo de nota: exportar de novo não cria outro
CAMPOS = ("Pergunta", "Resposta", "Comentário", "Origem", "Código")
_MARCAS = (
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), "b"),
    (re.compile(r"(?<!_)__(?=[^\s_])(.+?)(?<=[^\s_])__(?!_)"), "u"),
    (re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])"), "i"),
)
_ESTILO = """
.card { font: 18px/1.55 system-ui, "Segoe UI", Roboto, sans-serif; text-align: left; max-width: 46rem; margin: 0 auto; padding: 0.75rem; color: #171a21; background: #fff; }
.card p { margin: 0 0 0.7em; } .card img { max-width: 100%; height: auto; }
.texto { padding: 0.75rem 1rem; margin-bottom: 1rem; border-left: 3px solid #d3d8e1; font-size: 0.92em; }
.alternativas { list-style: none; padding: 0; margin: 0.5rem 0; } .alternativas li { display: flex; gap: 0.6rem; padding: 0.35rem 0; }
.alternativas b { flex: none; } .alternativas p { margin: 0 0 0.3em; }
.resposta { font-weight: 650; color: #11734a; } .origem { font-size: 0.8em; color: #5a6372; }
.nightMode .card, .card.nightMode { color: #e9ebf0; background: #181b22; } .nightMode .resposta { color: #6fd3a0; } .nightMode .origem { color: #a4acba; }
"""


def _marcar(texto):
    for expressao, etiqueta in _MARCAS:
        texto = expressao.sub(rf"<{etiqueta}>\1</{etiqueta}>", texto)
    return texto


def em_html(texto, imagens, juntar):
    """O texto com marcas do programa, em HTML. `juntar(arquivo)` põe a imagem no pacote e devolve o nome dela."""
    partes, usadas, lista = [], set(), False

    def figura(i):
        usadas.add(i)
        return f'<p><img src="{juntar(imagens[i]["arquivo"])}" alt="{html.escape(imagens[i]["descricao"] or "")}"></p>'

    for linha in (texto or "").split("\n"):
        sozinha = re.fullmatch(r"\s*\[figura (\d+)\]\s*", linha, re.I)
        item = re.match(r"\s*[-•]\s+", linha)
        if item and not lista:
            partes.append("<ul>")
        elif lista and not item:
            partes.append("</ul>")
        lista = bool(item)
        if sozinha and 0 < int(sozinha[1]) <= len(imagens):
            partes.append(figura(int(sozinha[1]) - 1))
        elif item:
            partes.append(f"<li>{_marcar(html.escape(linha[item.end():], quote=False))}</li>")
        elif linha.strip():
            partes.append(f"<p>{_marcar(html.escape(linha, quote=False))}</p>")
    if lista:
        partes.append("</ul>")
    partes += [figura(i) for i in range(len(imagens)) if i not in usadas]
    return "".join(partes)


def _campos(q, comentario, juntar):
    frente = ""
    if q["texto"]:
        frente += f'<div class="texto">{em_html(q["texto"]["conteudo"], q["texto"]["imagens"], juntar)}</div>'
    frente += em_html(q["enunciado"], q["imagens"], juntar)
    if q["tipo"] == "multipla":
        itens = "".join(
            f'<li><b>{letra}</b><div>{em_html(a["texto"], a["imagens"], juntar)}</div></li>'
            for letra, a in zip("ABCDEFGHIJ", q["alternativas"]) if a["texto"].strip() or a["imagens"])
        frente += f'<ul class="alternativas">{itens}</ul>'
        certa = dict(zip("ABCDEFGHIJ", q["alternativas"])).get(q["resposta"])
        resposta = f'<div class="resposta">{q["resposta"]}</div>' + (em_html(certa["texto"], certa["imagens"], juntar) if certa else "")
    else:
        frente += "<p>Certo ou errado?</p>"
        resposta = f'<div class="resposta">{"Certo" if q["resposta"] == "C" else "Errado"}</div>'
    p = q["provas"][0] if q["provas"] else None
    origem = " · ".join(html.escape(str(x)) for x in (p["banca"], p["orgao"], p["cargo"], p["ano"]) if x) if p else "Questão própria"
    if p and p["numero"]:
        origem += f' · nº {p["numero"]}'
    return [frente, resposta, em_html(comentario, [], juntar) if comentario else "", origem, str(q["codigo"])]


def _numero_de(texto):
    """Número fixo para um nome (o baralho da mesma matéria é sempre o mesmo)."""
    return 1_500_000_000_000 + int(hashlib.sha1(texto.encode()).hexdigest()[:10], 16) % 100_000_000_000


def _baralho(numero, nome, agora):
    return {"id": numero, "name": nome, "mod": agora, "usn": -1, "collapsed": False, "browserCollapsed": False, "desc": "", "dyn": 0, "conf": 1,
            "extendNew": 0, "extendRev": 0, "newToday": [0, 0], "revToday": [0, 0], "lrnToday": [0, 0], "timeToday": [0, 0]}


def _modelo(agora):
    return {
        "id": MODELO, "name": "Banquest: questão", "type": 0, "mod": agora, "usn": -1, "sortf": 4, "did": 1, "tags": [], "vers": [], "css": _ESTILO,
        "latexPre": "", "latexPost": "", "req": [[0, "any", [0]]],
        "flds": [{"name": n, "ord": i, "sticky": False, "rtl": False, "font": "Arial", "size": 20, "media": []} for i, n in enumerate(CAMPOS)],
        "tmpls": [{
            "name": "Questão", "ord": 0, "did": None, "bqfmt": "", "bafmt": "",
            "qfmt": '{{Pergunta}}<p class="origem">{{Origem}}</p>',
            "afmt": "{{FrontSide}}<hr id=answer>{{Resposta}}{{#Comentário}}<h4>Comentário</h4>{{Comentário}}{{/Comentário}}",
        }],
    }


_TABELAS = """
CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null, ver integer not null,
  dty integer not null, usn integer not null, ls integer not null, conf text not null, models text not null, decks text not null,
  dconf text not null, tags text not null);
CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null, usn integer not null,
  tags text not null, flds text not null, sfld integer not null, csum integer not null, flags integer not null, data text not null);
CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null, mod integer not null,
  usn integer not null, type integer not null, queue integer not null, due integer not null, ivl integer not null, factor integer not null,
  reps integer not null, lapses integer not null, left integer not null, odue integer not null, odid integer not null, flags integer not null,
  data text not null);
CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null, ivl integer not null,
  lastIvl integer not null, factor integer not null, time integer not null, type integer not null);
CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);
CREATE INDEX ix_notes_usn ON notes (usn); CREATE INDEX ix_cards_usn ON cards (usn); CREATE INDEX ix_revlog_usn ON revlog (usn);
CREATE INDEX ix_cards_nid ON cards (nid); CREATE INDEX ix_cards_sched ON cards (did, queue, due);
CREATE INDEX ix_revlog_cid ON revlog (cid); CREATE INDEX ix_notes_csum ON notes (csum);
"""


def exportar(con, pasta, codigos, nome="Banquest"):
    """O pacote com as questões objetivas pedidas. Devolve (bytes, quantas foram, quantas ficaram de fora)."""
    if not isinstance(codigos, list) or not codigos or not all(type(c) is int for c in codigos):
        raise ErroDeUso("Escolha ao menos uma questão.", codigo="vazio")
    codigos = list(dict.fromkeys(codigos))
    if len(codigos) > MAXIMO:
        raise ErroDeUso(f"São {len(codigos)} questões, e cada arquivo leva até {MAXIMO}.", fazer="Marque menos questões e exporte em partes.",
                        codigo="muitas")
    nome = uma_linha(nome or "").replace("::", " ")[:100] or "Banquest"
    agora = int(time.time())
    midia, nomes = [], {}

    def juntar(arquivo):
        if arquivo not in nomes:
            nomes[arquivo] = f"banquest-{arquivo}"
            midia.append(arquivo)
        return nomes[arquivo]

    baralhos = {1: _baralho(1, "Default", agora)}
    notas, cartas, foram = [], [], 0
    for lote in em_lotes(codigos):
        comentarios = {r[0]: r[1] for r in con.execute(f"SELECT questao, texto FROM comentario WHERE questao IN ({marcas(lote)})", lote)}
        for q in questoes.carregar_varias(con, lote):
            if q["tipo"] == "discursiva" or q["situacao"] == "anulada" or not q["resposta"]:
                continue
            caminho = cadernos._caminho_do_no(con, q["no"]) if q["no"] else ["Sem matéria"]
            baralho = "::".join([nome, *(uma_linha(c).replace("::", " ") for c in caminho[:1])])
            numero = _numero_de(baralho)
            baralhos.setdefault(numero, _baralho(numero, baralho, agora))
            campos = _campos(q, comentarios.get(q["codigo"]), juntar)
            etiquetas = " ".join(re.sub(r"\s+", "_", uma_linha(c)) for c in caminho[1:])
            identidade = 1_600_000_000_000 + q["codigo"]
            soma = int(hashlib.sha1(re.sub(r"<[^>]+>", "", campos[0]).encode()).hexdigest()[:8], 16)
            notas.append((identidade, f"banquest-{q['codigo']}", MODELO, agora, -1, f" {etiquetas} " if etiquetas else "", "\x1f".join(campos),
                          campos[4], soma, 0, ""))
            foram += 1
            cartas.append((identidade, identidade, numero, 0, agora, -1, 0, 0, foram, 0, 0, 0, 0, 0, 0, 0, 0, ""))
    if not foram:
        raise ErroDeUso("Nenhuma destas questões serve para o Anki: são anuladas, discursivas ou sem gabarito.", codigo="vazio")
    padrao = {"1": {"id": 1, "name": "Default", "mod": 0, "usn": 0, "maxTaken": 60, "autoplay": True, "timer": 0, "replayq": True, "dyn": False,
                    "new": {"bury": False, "delays": [1.0, 10.0], "initialFactor": 2500, "ints": [1, 4, 0], "order": 1, "perDay": 20},
                    "rev": {"bury": False, "ease4": 1.3, "ivlFct": 1.0, "maxIvl": 36500, "perDay": 200, "hardFactor": 1.2},
                    "lapse": {"delays": [10.0], "leechAction": 1, "leechFails": 8, "minInt": 1, "mult": 0.0}}}
    with tempfile.TemporaryDirectory() as temporaria:
        caminho_do_banco = Path(temporaria) / "collection.anki2"
        novo = sqlite3.connect(caminho_do_banco)
        novo.executescript(_TABELAS)
        novo.execute("INSERT INTO col VALUES (1, ?, ?, ?, 11, 0, 0, 0, ?, ?, ?, ?, '{}')", (
            agora - agora % 86400, agora * 1000, agora * 1000, json.dumps({"nextPos": foram + 1, "curDeck": 1, "activeDecks": [1], "sortType": "noteFld"}),
            json.dumps({str(MODELO): _modelo(agora)}), json.dumps({str(k): v for k, v in baralhos.items()}), json.dumps(padrao)))
        novo.executemany(f"INSERT INTO notes VALUES ({marcas(range(11))})", notas)
        novo.executemany(f"INSERT INTO cards VALUES ({marcas(range(18))})", cartas)
        novo.commit()
        novo.close()
        saida = io.BytesIO()
        with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
            pacote.write(caminho_do_banco, "collection.anki2")
            lista = {}
            for arquivo in midia:
                original = arquivos.caminho(pasta, arquivo)
                if original.is_file():
                    lista[str(len(lista))] = nomes[arquivo]
                    pacote.write(original, str(len(lista) - 1), zipfile.ZIP_STORED)
            pacote.writestr("media", json.dumps(lista))
    return saida.getvalue(), foram, len(codigos) - foram
