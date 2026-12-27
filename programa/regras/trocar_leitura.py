"""O leitor de uma banca melhorou: leva para os dados o que ele leu de outro jeito, questão por questão.

Compara três coisas: a leitura antiga da prova, a nova e o que está nos dados. Onde os dados ainda têm a leitura
antiga, letra por letra, entra a nova: o enunciado com as alternativas e as figuras, ou o texto de apoio. O que foi
corrigido nos dados depois (por você ou por programa.corrigir_textos) não é igual à leitura antiga e fica como está.
O mesmo vale para o nome, o órgão, o cargo e o ano da prova.

Uma questão pode estar ligada a várias provas. Se a leitura antiga trocou os números de uma delas (o item 12 lido como 18),
essa prova ganha a questão certa e se separa das outras, que continuam com a que tinham.

É diferente de atualizar_textos.py, que não tem a leitura antiga e por isso só muda o que dá para provar pelo próprio texto.
Só serve quando a leitura nova foi conferida inteira, contra a antiga.
"""

import difflib
import json
import re
from collections import defaultdict
from pathlib import Path

from programa.regras import arquivos, bancas, provas, referencias, textos
from programa.regras.atualizar_textos import _FIGURA, _letras
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS
from programa.regras.tempo import carimbo
from programa.regras.texto import impressao, limpar, uma_linha


def _texto_de(lida, q):
    return lida["textos"].get(str(q["texto"])) if q.get("texto") else None


def _partes(q):
    return tuple(_letras(limpar(t)) for t in (q["enunciado"], *q["alternativas"]))


def _sinais(textos):
    """As letras e também os sinais: "P÷Q" que agora se lê "P→Q", "3 kS" que é "3 kΩ". Os espaços, os traços de união e as marcas não contam."""
    return tuple(re.sub(r"[\s*_\u00ad\u2010-\u2015-]+", "", _FIGURA.sub("§", limpar(t))) for t in textos)


def _figuras(q):
    return q["imagens"], {letra: nomes for letra, nomes in q["imagens_alternativas"].items() if nomes}


def _quase(a, b):
    """Dois jeitos de ler a mesma questão (uma palavra a mais, um fim cortado), e não duas questões."""
    a, b = sorted(("".join(a), "".join(b)), key=len)
    return a in b or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() > 0.8


class _Pedido:
    """O que a leitura nova de uma prova diz de uma questão dos dados."""

    def __init__(self, prova, nova, velha, q, t0, t1):
        self.prova, self.slug, self.arquivo, self.externa, self.q, self.texto = prova, nova["slug"], nova["arquivo"], nova["externa"], q, t1
        self.antes, self.agora = _partes(velha), _partes(q)
        self.letras0, self.letras1 = (_letras(limpar(t["conteudo"])) if t else None for t in (t0, t1))
        # As mesmas letras, com outros sinais ou outras figuras, também é outra leitura.
        self.sinais, self.sinais_do_texto = _sinais((q["enunciado"], *q["alternativas"])), _sinais((t1["conteudo"],)) if t1 else None
        self.figuras = q["imagens"] + [nome for letra in sorted(q["imagens_alternativas"]) for nome in q["imagens_alternativas"][letra]]
        so_o_resto = self.sinais != _sinais((velha["enunciado"], *velha["alternativas"])) or _figuras(velha) != _figuras(q)
        self.muda_a_questao = (self.antes != self.agora or so_o_resto) and len(velha["alternativas"]) == len(q["alternativas"])
        self.muda_o_texto = t1 is not None and (self.letras0 != self.letras1 or bool(t0) and (t0["imagens"] != t1["imagens"] or self.sinais_do_texto != _sinais((t0["conteudo"],))))


def _pedidos(con, antigas, fontes, banca, avisar):
    """({questão dos dados: [pedidos das provas que a leem de outro jeito]}, {prova: os dados novos dela})"""
    raiz, raiz_antiga = Path(fontes) / banca / "lidas", Path(antigas) / banca / "lidas"
    lidas = bancas.lidas(fontes, banca)
    if not lidas or not raiz_antiga.is_dir():
        raise ErroDeUso("Não achei as duas leituras desta banca.", preservado="Nada mudou.",
                        fazer="Indique a pasta que tem <banca>/lidas de antes.", codigo="bancas")  # fmt: skip
    prova_de = {externa: pid for pid, externa in con.execute("SELECT id, externa FROM prova WHERE externa LIKE ?", (f"{banca}:%",))}
    pedidos, nomes = defaultdict(list), {}
    for n, caminho in enumerate(lidas, 1):
        if n % 100 == 0:
            avisar(0.6 * n / len(lidas), f"Comparando: {n} de {len(lidas)} provas")
        antes = raiz_antiga / Path(caminho).relative_to(raiz)
        if not antes.is_file():
            continue
        nova = bancas.abrir(caminho)
        prova = prova_de.get(nova["externa"])
        if prova is None:
            continue
        antiga = json.loads(antes.read_text(encoding="utf8"))
        era, ficou = bancas.dados_da_prova(antiga), bancas.dados_da_prova(nova)
        if era != ficou and nova.get("ano"):
            nos_dados = provas.obter(con, prova)
            if all(uma_linha(str(nos_dados[c])) == uma_linha(era[c]) for c in era):
                nomes[prova] = nos_dados | ficou
        das_antigas = {q["numero"]: q for q in antiga["questoes"]}
        ligadas = {numero: codigo for codigo, numero in con.execute("SELECT questao, numero FROM questao_prova WHERE prova = ?", (prova,))}
        for q in bancas.conferir(nova)[0]:
            velha, codigo = das_antigas.get(q["numero"]), ligadas.get(q["numero"])
            if velha is None or codigo is None:
                continue
            pedido = _Pedido(prova, nova, velha, q, _texto_de(antiga, velha), _texto_de(nova, q))
            if pedido.muda_a_questao or pedido.muda_o_texto:
                pedidos[codigo].append(pedido)
    return pedidos, nomes


def _separadas(con, codigo, pedidos, nos_dados):
    """As provas que, na leitura nova, têm outra questão no lugar desta: [[pedidos]], um grupo por questão nova.
    A questão continua com as provas que não a mudam; se todas mudam, com o grupo maior."""
    grupos = []
    for p in pedidos:
        if p.muda_a_questao:
            grupo = next((g for g in grupos if _quase(g[0].agora, p.agora)), None)
            grupos.append([p]) if grupo is None else grupo.append(p)
    mudam = {p.prova for g in grupos for p in g}
    ficam = [r[0] for r in con.execute("SELECT prova FROM questao_prova WHERE questao = ?", (codigo,)) if r[0] not in mudam]
    parecidos = [g for g in grupos if _quase(g[0].agora, nos_dados)]
    if ficam or parecidos:
        return [g for g in grupos if g not in parecidos]
    grupos.sort(key=len, reverse=True)
    return grupos[1:]


def trocar(con, pasta, antigas, fontes, banca, avisar=bancas._calado):
    """`antigas` e `fontes`: as pastas com <banca>/lidas de antes e de agora. Devolve (resumo, relatório)."""
    imagens = Path(fontes) / banca / "lidas" / "imagens"
    pedidos, nomes = _pedidos(con, antigas, fontes, banca, avisar)
    resumo = {"nomes": len(nomes), "provas": 0, "enunciados": 0, "textos": 0, "separadas": 0, "outra_questao": 0, "mudadas_por_voce": 0, "corrigidas_depois": 0}
    feitas, mudancas, novas = defaultdict(list), [], []
    for codigo, da_questao in pedidos.items():
        atual = con.execute("SELECT * FROM questao WHERE codigo = ?", (codigo,)).fetchone()
        if not (atual["externa"] or "").startswith(f"{banca}:"):
            continue
        if atual["alterada_em"] != atual["criada_em"]:
            resumo["mudadas_por_voce"] += 1
            continue
        alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
        texto = con.execute("SELECT conteudo FROM texto_associado WHERE id = ?", (atual["texto"],)).fetchone()
        nos_dados = tuple(_letras(t) for t in (atual["enunciado"], *alternativas))
        sinais, sinais_do_texto = _sinais((atual["enunciado"], *alternativas)), _sinais(texto) if texto else None
        figuras = [Path(r[0]).name for r in con.execute("SELECT arquivo FROM imagem WHERE questao = ? AND lugar IN ('enunciado', 'alternativa') ORDER BY lugar DESC, letra, ordem", (codigo,))]
        do_texto = [Path(r[0]).name for r in con.execute("SELECT arquivo FROM imagem WHERE texto = ? AND lugar = 'texto' ORDER BY ordem", (atual["texto"],))]
        sairam = set()
        for grupo in _separadas(con, codigo, da_questao, nos_dados):
            grupo = [p for p in grupo if p.antes == nos_dados]
            if grupo:
                novas.append((codigo, grupo))
                sairam |= {p.prova for p in grupo}
                resumo["separadas"] += 1
                for p in grupo:
                    feitas[p.arquivo].append((p.q["numero"], "separada"))
        trocada, corrigida = False, False
        # O texto e o enunciado podem vir de provas diferentes: vale a primeira que ainda tem a leitura antiga.
        feito_enunciado = feito_texto = None
        for p in da_questao:
            if p.prova in sairam:
                continue
            troca_a_questao = p.muda_a_questao and feito_enunciado is None and nos_dados == p.antes and (sinais, figuras) != (p.sinais, p.figuras)
            troca_o_texto = p.muda_o_texto and feito_texto is None and (_letras(texto[0]) if texto else None) == p.letras0 \
                and (sinais_do_texto, do_texto) != (p.sinais_do_texto, p.texto["imagens"])
            ja_estava = (not p.muda_a_questao or nos_dados == p.agora) and (not p.muda_o_texto or texto and _letras(texto[0]) == p.letras1)
            if troca_a_questao:
                feito_enunciado = p
            if troca_o_texto:
                feito_texto = p
            if troca_a_questao or troca_o_texto:
                trocada = True
                feitas[p.arquivo].append((p.q["numero"], ", ".join(["enunciado"] * troca_a_questao + ["texto"] * troca_o_texto)))
            elif not ja_estava:
                corrigida = True
        if trocada:
            outra = feito_enunciado is not None and not _quase(nos_dados, feito_enunciado.agora)
            mudancas.append((codigo, atual["tipo"], feito_enunciado, feito_texto, outra))
            resumo["enunciados"] += feito_enunciado is not None
            resumo["textos"] += feito_texto is not None
            resumo["outra_questao"] += outra
        elif corrigida and not sairam:
            resumo["corrigidas_depois"] += 1
    resumo["provas"] = len(feitas)

    guardadas, criados = {}, {}

    def guardar(nome):
        if nome not in guardadas:
            guardadas[nome] = arquivos.guardar_imagem(pasta, (imagens / nome).read_bytes())
        return guardadas[nome]

    def gravar_a_questao(codigo, tipo, q):
        enunciado, alternativas = limpar(q["enunciado"]), [limpar(a) for a in q["alternativas"]]
        con.execute("DELETE FROM alternativa WHERE questao = ?", (codigo,))
        con.executemany("INSERT INTO alternativa (questao, letra, texto) VALUES (?, ?, ?)", [(codigo, letra, a) for letra, a in zip(LETRAS, alternativas)])
        con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?", (enunciado, impressao(tipo, enunciado, alternativas), codigo))
        con.execute("DELETE FROM imagem WHERE questao = ? AND lugar IN ('enunciado', 'alternativa')", (codigo,))
        figuras = [("enunciado", None, k, nome) for k, nome in enumerate(q["imagens"])]
        figuras += [("alternativa", letra, k, nome) for letra, nomes in sorted(q["imagens_alternativas"].items()) for k, nome in enumerate(nomes)]
        con.executemany("INSERT INTO imagem (arquivo, descricao, lugar, questao, letra, ordem) VALUES (?, ?, ?, ?, ?, ?)",
                        [(guardar(nome), bancas.DESCRICAO_DA_IMAGEM, lugar, codigo, letra, k) for lugar, letra, k, nome in figuras])  # fmt: skip

    def gravar_o_texto(codigo, pedido):
        chave = (pedido.slug, limpar(pedido.texto["conteudo"]), tuple(pedido.texto["imagens"]))
        if chave not in criados:
            criados[chave] = con.execute("INSERT INTO texto_associado (conteudo) VALUES (?)", (chave[1],)).lastrowid
            con.executemany("INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, ?, 'texto', ?, ?)",
                            [(guardar(nome), bancas.DESCRICAO_DA_IMAGEM, criados[chave], k) for k, nome in enumerate(pedido.texto["imagens"])])  # fmt: skip
        con.execute("UPDATE questao SET texto = ? WHERE codigo = ?", (criados[chave], codigo))

    avisar(0.75, "Gravando")
    momento, criadas = carimbo(), []
    with gravacao(con):
        for codigo, grupo in novas:
            p = grupo[0]
            tipo = con.execute("SELECT tipo FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]
            nova = con.execute(
                "INSERT INTO questao (tipo, origem, enunciado, resposta, situacao, impressao, criada_em, alterada_em, externa) VALUES (?, 'prova', '', ?, ?, '', ?, ?, ?)",
                (tipo, p.q["resposta"], "valida" if p.q["resposta"] else "anulada", momento, momento, f"{p.externa}#{p.q['numero']}"),
            ).lastrowid
            gravar_a_questao(nova, tipo, p.q)
            if p.texto:
                gravar_o_texto(nova, p)
            con.executemany("UPDATE questao_prova SET questao = ? WHERE questao = ? AND prova = ?", [(nova, codigo, x.prova) for x in grupo])
            criadas += [codigo, nova]
        for codigo, tipo, da_questao, do_texto, outra in mudancas:
            if da_questao:
                gravar_a_questao(codigo, tipo, da_questao.q)
            if do_texto:
                gravar_o_texto(codigo, do_texto)
            if outra:  # a matéria era a da questão que estava ali: volta para a fila, para ser classificada de novo
                con.execute("UPDATE questao SET no = NULL WHERE codigo = ? AND NOT EXISTS (SELECT 1 FROM palpite WHERE questao = codigo AND conferido = 1)", (codigo,))
                con.execute("DELETE FROM palpite WHERE questao = ? AND conferido = 0", (codigo,))
        for prova, dados in nomes.items():
            provas.editar(con, prova, dados)
        referencias.refazer(con, criadas)
        textos.apagar_sem_uso(con)
    avisar(1, "Pronto")
    return resumo, [(arquivo, ["questões " + ", ".join(f"{n} ({o_que})" for n, o_que in lista)]) for arquivo, lista in feitas.items()]
