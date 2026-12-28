"""As respostas das questões que já estão nos dados, conferidas com o gabarito da prova lida.

A folha de uma prova pode mudar depois que ela entrou: a banca publica o gabarito definitivo (e anula questões),
ou descobrimos que o gabarito usado era de outra prova. A leitura nova já sabe disso; a questão nos dados, não.

Só muda a questão que está como veio da banca. Vale o gabarito da prova de onde a questão veio; o das outras provas
que têm a mesma questão, só quando a prova dela não a tem mais.
"""

import json
from collections import defaultdict
from pathlib import Path

from programa.regras import bancas, provas, respostas
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso


def lidas_de_todas(fontes):
    """As bancas que têm provas lidas guardadas."""
    return sorted(p.name for p in Path(fontes).iterdir() if (p / "lidas").is_dir()) if Path(fontes).is_dir() else []


def _a_resposta(dela, externa):
    """{prova: resposta} -> (a resposta que vale, se sabemos qual é)."""
    if externa.rsplit("#", 1)[0] in dela:
        return dela[externa.rsplit("#", 1)[0]], True
    todas = set(dela.values())
    return (todas.pop(), True) if len(todas) == 1 else (None, False)


_SEU = ("resposta", "anotacao", "favorita", "caderno_item", "simulado_questao", "tentativa_marca", "cartao", "reporte")


def _tem_coisa_sua(con, prova):
    """A prova tem alguma questão que você já respondeu, anotou, marcou ou comentou?"""
    da_prova = "questao IN (SELECT questao FROM questao_prova WHERE prova = ?)"
    if any(con.execute(f"SELECT 1 FROM {t} WHERE {da_prova} LIMIT 1", (prova,)).fetchone() for t in _SEU):
        return True
    return bool(con.execute(f"SELECT 1 FROM comentario WHERE {da_prova} AND texto NOT LIKE '**Justificativa oficial%' LIMIT 1", (prova,)).fetchone())


def _tirar(con, tirar, resumo, relatorio):
    """Tira dos dados as provas marcadas como "fora" (a mesma prova duas vezes, por exemplo). As que têm algo seu ficam."""
    resumo["provas_tiradas"] = 0
    for prova, nome, motivo in tirar:
        if _tem_coisa_sua(con, prova):
            relatorio[nome].append(f"devia sair ({motivo}), mas tem algo seu; ficou")
            continue
        with gravacao(con):
            provas._apagar(con, prova)
        resumo["provas_tiradas"] += 1
        relatorio[nome].append(f"a prova saiu: {motivo}")


def atualizar(con, pasta, fontes, banca, avisar=bancas._calado):
    lidas = bancas.lidas(fontes, banca)
    if not lidas:
        raise ErroDeUso("Não achei provas lidas desta banca.", preservado="Nada mudou.",
                        fazer="Rode antes a leitura (programa.ler_provas).", codigo="bancas")  # fmt: skip
    prova_de = {externa: (pid, nome, tipo) for pid, externa, nome, tipo in
                con.execute("SELECT id, externa, nome, gabarito FROM prova WHERE externa LIKE ?", (f"{banca}:%",))}  # fmt: skip
    nas_provas = defaultdict(dict)  # questão -> {prova: resposta do gabarito lido}
    onde, tipos = {}, []  # tipos: o gabarito que era preliminar e virou definitivo
    tirar = []
    for n, caminho in enumerate(lidas, 1):
        if n % 100 == 0:
            avisar(0.8 * n / len(lidas), f"Conferindo: {n} de {len(lidas)} provas")
        lida = bancas.abrir(caminho)
        if lida["externa"] not in prova_de:
            continue
        prova, nome, tipo = prova_de[lida["externa"]]
        if lida.get("fora"):
            tirar.append((prova, nome, lida["fora"]))
            continue
        if tipo != "definitivo" and (lida.get("gabarito") or {}).get("tipo") == "definitivo":
            tipos.append(("definitivo", prova))
        ligadas = {str(numero): codigo for codigo, numero in con.execute("SELECT questao, numero FROM questao_prova WHERE prova = ?", (prova,))}
        for q in bancas.conferir(lida)[0]:
            codigo = ligadas.get(bancas._chave(q))
            if codigo is not None:
                nas_provas[codigo][lida["externa"]] = q["resposta"]
                onde.setdefault(codigo, (nome, bancas._chave(q)))
    resumo = {"conferidas": len(nas_provas), "questoes": 0, "provas": 0, "anuladas": 0, "mudadas_por_voce": 0, "em_duvida": 0}
    mudancas, relatorio = [], defaultdict(list)
    for codigo, dela in nas_provas.items():
        atual = con.execute("SELECT resposta, externa, alterada_em != criada_em AS mudada FROM questao WHERE codigo = ?", (codigo,)).fetchone()
        if not (atual["externa"] or "").startswith(f"{banca}:"):
            continue  # veio de outra banca; esta prova só a repete
        certa, sabemos = _a_resposta(dela, atual["externa"])
        if sabemos and certa == atual["resposta"]:
            continue
        nome, numero = onde[codigo]
        if not sabemos:
            if atual["resposta"] not in dela.values():
                resumo["em_duvida"] += 1
                relatorio[nome].append(f"questão {numero}: as provas que a têm não concordam; ficou como está")
        elif atual["mudada"]:
            resumo["mudadas_por_voce"] += 1
            relatorio[nome].append(f"questão {numero}: você mudou a questão; ficou como está")
        else:
            mudancas.append((certa, "valida" if certa else "anulada", codigo))
            resumo["anuladas"] += certa is None
            relatorio[nome].append(f"questão {numero}: {atual['resposta'] or 'anulada'} → {certa or 'anulada'}")
    resumo["questoes"] = len(mudancas)
    resumo["provas"] = len({onde[codigo][0] for _, _, codigo in mudancas})
    avisar(0.9, "Gravando")
    with gravacao(con):
        for certa, situacao, codigo in mudancas:
            con.execute("UPDATE questao SET resposta = ?, situacao = ? WHERE codigo = ?", (certa, situacao, codigo))
        con.executemany("UPDATE prova SET gabarito = ? WHERE id = ?", tipos)
        respostas.recalcular(con, [codigo for _, _, codigo in mudancas])
    _tirar(con, tirar, resumo, relatorio)
    avisar(1, "Pronto")
    return resumo, sorted(relatorio.items())


# As provas do projeto anterior não têm leitura guardada: o que se descobriu depois (gabarito de outro caderno,
# gabarito definitivo que saiu, nome do cargo trocado) fica escrito à mão em <fontes>/anterior/acertos.json:
# {"anterior:<prova>": {"motivo", "respostas": {"12": "A", "13": null}, "gabarito": "definitivo", "cargo", "fora": "por quê"}}

ANTERIOR = "anterior"


def arquivo_da_anterior(fontes):
    return Path(fontes) / ANTERIOR / "acertos.json"


def acertar_anterior(con, fontes):
    """Aplica os acertos escritos à mão. Pode rodar de novo: o que já está certo não muda."""
    caminho = arquivo_da_anterior(fontes)
    acertos = json.loads(caminho.read_text(encoding="utf8")) if caminho.is_file() else {}
    resumo = {"conferidas": 0, "questoes": 0, "provas": 0, "anuladas": 0, "mudadas_por_voce": 0, "em_duvida": 0, "cargos": 0}
    mudancas, fichas, relatorio, pedidas, tirar = {}, [], defaultdict(list), defaultdict(set), []
    for externa, acerto in acertos.items():
        prova = con.execute("SELECT * FROM prova WHERE externa = ?", (externa,)).fetchone()
        if not prova:
            continue
        if acerto.get("fora"):
            tirar.append((prova["id"], prova["nome"], acerto["fora"]))
            continue
        ficha = {c: acerto[c] for c in ("cargo", "gabarito") if c in acerto and acerto[c] != prova[c]}
        if ficha:
            fichas.append((prova, ficha))
            resumo["cargos"] += "cargo" in ficha
            relatorio[prova["nome"]] += [f"{c}: {prova[c]} → {valor}" for c, valor in ficha.items()]
        novas = acerto.get("respostas") or {}
        for q in con.execute(
            """SELECT q.codigo, q.tipo, q.resposta, q.alterada_em != q.criada_em AS mudada, qp.numero,
                      (SELECT group_concat(letra, '') FROM alternativa WHERE questao = q.codigo) AS letras
               FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao WHERE qp.prova = ?""",
            (prova["id"],),
        ).fetchall():
            if str(q["numero"]) not in novas:
                continue
            certa = novas[str(q["numero"])]
            resumo["conferidas"] += 1
            pedidas[q["codigo"]].add(certa)
            if certa == q["resposta"]:
                continue
            if certa is not None and certa not in ("CE" if q["tipo"] == "certo_errado" else q["letras"] or ""):
                raise ErroDeUso(f"A resposta {certa} não cabe na questão {q['numero']} de {externa}.", codigo="acertos")
            if q["mudada"]:
                resumo["mudadas_por_voce"] += 1
                relatorio[prova["nome"]].append(f"questão {q['numero']}: você mudou a questão; ficou como está")
                continue
            mudancas[q["codigo"]] = (certa, prova["nome"], q["numero"], q["resposta"])
    for codigo in [c for c in mudancas if len(pedidas[c]) > 1]:
        _, nome, numero, _ = mudancas.pop(codigo)
        resumo["em_duvida"] += 1
        relatorio[nome].append(f"questão {numero}: as provas que a têm não concordam; ficou como está")
    for certa, nome, numero, velha in mudancas.values():
        resumo["anuladas"] += certa is None
        relatorio[nome].append(f"questão {numero}: {velha or 'anulada'} → {certa or 'anulada'}")
    resumo["questoes"], resumo["provas"] = len(mudancas), len({m[1] for m in mudancas.values()})
    with gravacao(con):
        for codigo, (certa, *_) in mudancas.items():
            con.execute("UPDATE questao SET resposta = ?, situacao = ? WHERE codigo = ?", (certa, "valida" if certa else "anulada", codigo))
        for prova, ficha in fichas:
            if "cargo" in ficha:  # o nome da prova traz o cargo
                nome = prova["nome"].replace(prova["cargo"], ficha["cargo"]) if prova["cargo"] else prova["nome"]
                provas.editar(con, prova["id"], dict(prova) | {"cargo": ficha["cargo"], "nome": nome})
            if "gabarito" in ficha:
                con.execute("UPDATE prova SET gabarito = ? WHERE id = ?", (ficha["gabarito"], prova["id"]))
        respostas.recalcular(con, list(mudancas))
    _tirar(con, tirar, resumo, relatorio)
    return resumo, sorted(relatorio.items())
