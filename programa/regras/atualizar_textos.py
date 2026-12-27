"""Provas de uma banca que já estão nos dados, lidas de novo por um leitor melhor: leva para a questão o que
a leitura antiga errou no texto.

1. O texto de apoio (ou os dados do grupo de questões) que faltava.
2. O título da matéria e o aviso do grupo, que tinham ficado no começo do enunciado da primeira questão, e o que
   era da página (o código do caderno, a data) e grudou no fim da última alternativa.
3. A resposta que mudou depois dos recursos (`mudou`, na prova lida).
4. A frase com lacunas numeradas (ou com sinais de equação), que tinha saído embaralhada ou sem a lacuna, e a questão que só
   tinha a imagem da página e agora saiu com o texto. Só quando as palavras são as mesmas.
5. O sublinhado que faltava numa questão que pergunta por ele (o leitor antigo perdia o da última linha da página), e a
   imagem da página no lugar de um texto sem figura em que a fração saiu embaralhada.
6. A letra repetida onde o PDF corta as palavras ("Com m relação ao formato de p páginas"), as palavras fora de ordem e o
   trecho da pergunta que tinha ficado de fora.
7. A forma: as mesmas letras, com as frases inteiras (e não partidas no meio da linha) e cada item na sua linha.

Só muda a questão que está como veio da banca (você não a mudou) e que é a mesma da leitura nova. Matéria,
respostas suas, anotações e comentários ficam. A data de mudança da questão também: ela marca só as suas.
"""

import re
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from programa.regras import arquivos, bancas, respostas, textos
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS
from programa.regras.texto import impressao, limpar, separar_itens, uma_linha

_FIGURA = re.compile(r"\[figura \d+\]")


def _letras(texto):
    return re.sub(r"[\W_]+", "", _FIGURA.sub("", texto)).lower()


# O que a leitura antiga perdia ou trocava: a lacuna numerada e os sinais desenhados ou da fonte de equações.
_LACUNA = re.compile(r"___(?:I{1,3}|IV|VI{0,3}|IX|X|[1-9]\d?|[A-H])___")
_SINAL = re.compile(r"\.{6}|ℓ|\|—|—\||→")
_IMPRESSA = "A questão, como está na prova impressa:"
_DESENHO = r"(?:figura|gr[áa]fico|tabela|quadro|desenho|esquema|diagrama|circuito|mapa|planta)s?\b"
_ONDE = r"(?:abaixo|acima|a seguir|seguintes?|ao lado|apresentad|indicad|mostra|representa|ilustra)"
_FALA_DE_FIGURA = re.compile(rf"{_DESENHO}[^.]{{0,40}}{_ONDE}|{_ONDE}[^.]{{0,40}}{_DESENHO}", re.I)
_SUBLINHADO = re.compile(r"__(?!_)((?:(?!__).)+)__")
_ENDERECO = re.compile(r"https?:|www\.")  # o editor sublinha sozinho
_PEDE_MARCA = re.compile(r"\b(?:sublinhad|grifad|destacad|assinalad)[oa]s?\b|\bem destaque\b|\bunderlined\b", re.I)
_NA_FIGURA = re.compile(r"Alternativa [A-E] da figura")


def _palavras(texto):
    """As palavras, sem o que a lacuna deixava solto (o número dela e os "K" dos pontinhos)."""
    texto = _LACUNA.sub(" ", _FIGURA.sub(" ", texto.replace(_IMPRESSA, " ")))
    texto = re.sub(r"(?<=\w)-\s+(?=[a-zà-ú])", "", re.sub(r"[*_ℓ]+", "", texto))
    return Counter(p for p in re.findall(r"\w+", texto.lower()) if not re.fullmatch(r"[ivxkql]+|\d|no|nº|o|a", p))


def _quanto_tem(partes, todo):
    """Que parte das palavras de `partes` está em `todo`."""
    return sum((partes & todo).values()) / max(1, sum(partes.values()))


def _ganhou_sublinhado(antigas, novas, pergunta):
    """As mesmas letras, com os sublinhados de antes e mais algum, numa questão que pergunta por eles."""
    if not _PEDE_MARCA.search(pergunta) or [_letras(t) for t in antigas] != [_letras(t) for t in novas]:
        return False
    a, n = (Counter(_letras(m) for t in textos for m in _SUBLINHADO.findall(t) if not _ENDERECO.search(m)) for textos in (antigas, novas))
    return sum(n.values()) > sum(a.values()) and all(any(velho in m for m in n) for velho in a)


_FRASE_PARTIDA = re.compile(r"(?:[a-zà-ú,]|\b(?:[AaOo]s?|[Ee]m?|d[aeo]s?|n[ao]s?|que|com|para|por|[Àà]s?|aos?|uma?|ou|se)|‐|-)\n(?=[a-zà-ú])"
                            r"|\b(?:as?|os?|e|em|d[aeo]s?|n[ao]s?|que|com|para|por|às?|aos?|uma?|ou|se)\n(?=[A-ZÀ-Ú][a-zà-ú])|(?<![*\n])\*\n\*(?=[^\s*])")


def _defeitos_da_forma(texto):
    return len(_FRASE_PARTIDA.findall(texto)) + max(0, separar_itens(texto).count("\n( )") - texto.count("\n( )"))


def _letras_sublinhadas(texto):
    return sum(len(_letras(m)) for m in _SUBLINHADO.findall(texto) if not _ENDERECO.search(m))


def _forma_melhor(antigos, novos):
    """As mesmas letras e figuras, com menos frases partidas no meio e menos itens grudados na mesma linha."""
    if len(antigos) != len(novos) or any(_letras(a) != _letras(n) or _FIGURA.findall(a) != _FIGURA.findall(n) for a, n in zip(antigos, novos)):
        return False
    if any(bancas._ILEGIVEL.search(x) or _IMPRESSA in x for x in antigos) or sum(map(_letras_sublinhadas, novos)) < sum(map(_letras_sublinhadas, antigos)):
        return False
    return sum(map(_defeitos_da_forma, novos)) < sum(map(_defeitos_da_forma, antigos))


def _leitura_melhor(antigo, antigas, novo, novas):
    """A leitura nova põe no lugar as lacunas e os sinais, ou tem o texto da questão que só tinha a imagem da página."""
    a, n = "\n".join([antigo, *antigas]), "\n".join([novo, *novas])
    if len(antigas) != len(novas) or bancas._ILEGIVEL.search(n) or any(not x.strip() for x in [novo, *novas]):
        return False
    if _IMPRESSA in novo:
        return not _FIGURA.search(a) and [_letras(x) for x in antigas] == [_letras(x) for x in novas]
    if _ganhou_sublinhado([antigo, *antigas], [novo, *novas], novo):
        return True
    pa, pn = _palavras(a), _palavras(n)
    if _IMPRESSA in antigo:
        if _FALA_DE_FIGURA.search(n) and not _FIGURA.search(novo):
            return False  # a figura faz falta
        so_a_imagem = all(_NA_FIGURA.fullmatch(x) for x in antigas)
        iguais = [_letras(x) for x in antigas] == [_letras(x) for x in novas]
        return (so_a_imagem or iguais) and len(novo) > 20 and _quanto_tem(_palavras(antigo), pn) >= 0.85
    if len(_LACUNA.findall(n)) <= len(_LACUNA.findall(a)) and len(_SINAL.findall(n)) <= len(_SINAL.findall(a)):
        return False
    return len(_FIGURA.findall(n)) == len(_FIGURA.findall(a)) and _quanto_tem(pa, pn) >= 0.85 and _quanto_tem(pn, pa) >= 0.85


def _so_perdeu_o_comeco(antes, depois):
    """O enunciado novo é o antigo sem o que estava antes dele."""
    a, d = _letras(antes), _letras(depois)
    return len(d) >= 3 and len(a) > len(d) and a.endswith(d)


_EMENDA = re.compile(r"([^\W\d_])\s+\1", re.I)  # "Com m relação": o PDF repete a letra em que corta a palavra
_CABECALHO = re.compile(r"tipo\d|cor(?:br|az|am|ve|ro)|p[áa]gin|concursop|projet|n?[íi]vel(?:superior|m[ée]dio|fundamental)|20[012]\d|fgv|prova", re.I)
_COMECO_DE_FRASE = re.compile(r"(?!\*\*[^a-zà-ú]+\*\*)[*_“\"(]*[A-ZÀ-Ú\d]")
_DUAS_ALTERNATIVAS = re.compile(r"\(([A-D])\).*\([B-E]\)", re.S)
# O fim do rodapé da página anterior, que a leitura deixa antes da primeira questão da página: "– Órgão – 2013",
# "Tipo 1 – Cor Bra / anca".
_RESTO_DE_RODAPE = re.compile(
    r"\A(?:– [\w/]{2,30} – 20\d\d\n|[A-Z] – 20\d\d\n|Tipo \d – Cor Bra(?: N[íi]ve\nel [^\n]{5,80}?|\n)anca (?:P[áa]gina a? ?\d+ )?"
    r"|Concurso Público para [oa] [A-ZÀ-Ú][\w ]{10,80} [–‐-] (?:SUDEN\s|INEA‐RJ\n(?:FGV ‐ Projetos\n)?)?|Nível Médio – [^\n]{5,90} Traba\nlho )")
TRECHO = 12  # letras de um trecho que basta para reconhecer


def _sem_repetir(texto):
    return re.sub(r"(.)\1+", r"\1", _letras(texto))


def _mais_certa(antiga, antigas, nova, novas, de_outras):
    """O defeito que a leitura nova conserta, com as mesmas alternativas e sem trazer nada de outra questão:
    "emenda" (a letra repetida onde o PDF cortava a palavra), "ordem" (as mesmas letras, em outra ordem) ou "falta" (um
    trecho que não estava na questão). None quando não dá para ter certeza. `de_outras`: as letras das outras questões."""
    a, n = antiga.replace(_IMPRESSA, ""), " ".join([nova, *novas])
    if len(antigas) != len(novas) or _IMPRESSA in antiga + nova or bancas._ILEGIVEL.search(n) or any(not x.strip() for x in [nova, *novas]):
        return None
    if _quantas_figuras(nova, novas) < _quantas_figuras(antiga, antigas):
        return None
    velhas, atuais = _letras(" ".join([a, *antigas])), _letras(n)
    if velhas == atuais:
        return None
    if sorted(velhas) == sorted(atuais):
        return "ordem"
    repetidas = len(_EMENDA.findall(" ".join([a, *antigas]))) - len(_EMENDA.findall(n))
    if repetidas >= 3 and repetidas > 0.05 * len(n.split()):
        v, w = _sem_repetir(" ".join([a, *antigas])), _sem_repetir(n)
        passos = [x for x in SequenceMatcher(None, v, w, autojunk=False).get_opcodes() if x[0] != "equal"]
        entrou, saiu = [w[x[3] : x[4]] for x in passos], [v[x[1] : x[2]] for x in passos]
        outras = re.sub(r"(.)\1+", r"\1", de_outras)
        so_mudou_de_lugar = all(len(t) <= 4 or t[2:-2] in v for t in entrou)
        if so_mudou_de_lugar and all(len(t) < TRECHO or t[2:-2] in w or _CABECALHO.search(t) or t[2:-2] in outras for t in saiu):
            return "emenda"
        # Muito fora do lugar: vale se as letras são as mesmas, sem quase nada a mais nem a menos.
        a_mais, a_menos = Counter(w) - Counter(v), Counter(v) - Counter(w)
        return "emenda" if sum(a_mais.values()) <= 0.01 * len(w) and sum(a_menos.values()) <= 0.06 * len(w) else None
    if [_letras(x) for x in antigas] != [_letras(x) for x in novas]:
        return None
    palavras = [[p for p in (_letras(x) for x in _FIGURA.sub("", t).split()) if p] for t in (a, nova)]
    passos = [x for x in SequenceMatcher(None, *palavras, autojunk=False).get_opcodes() if x[0] != "equal"]
    entrou = ["".join(palavras[1][x[3] : x[4]]) for x in passos]
    if passos and passos[0][1] == 0 and not _COMECO_DE_FRASE.match(_FIGURA.sub("", nova).strip()) or _DUAS_ALTERNATIVAS.search(nova):
        return None  # o fim da questão anterior, um título
    if passos and passos[0][1] == 0 and " ".join(nova.split()[:3]).isupper():
        return None  # um título ou o cabeçalho da página
    if passos and all(x[0] == "insert" for x in passos) and all(TRECHO <= len(t) and t[:60] not in de_outras and t[-60:] not in de_outras for t in entrou):
        return "falta"
    return None


def _quantas_figuras(enunciado, alternativas):
    return len(_FIGURA.findall(" ".join([enunciado, *alternativas])))


COMECO_CURTO = 70  # letras: um título de matéria, um rodapé
O_FIM = 30  # letras do fim de um trecho que bastam para achar onde ele está agora
_RODAPE = re.compile(r"\bP[áa]gin?\s*\w* ?\w*\s*\d{1,2}\s*$")


def _pode_sair(antes, depois, lida, q, texto_atual):
    """O que saiu do começo não faz falta: é curto, está no texto de apoio, ou é de outra questão da prova."""
    letras = _letras(antes)
    perdido = letras[: len(letras) - len(_letras(depois))]
    if len(perdido) < COMECO_CURTO:
        return True
    corte = next(n for n in range(len(antes) + 1) if len(_letras(antes[:n])) >= len(perdido))
    if _DUAS_ALTERNATIVAS.search(antes[:corte]) or _RODAPE.search(antes[:corte]):
        return True
    fim = perdido[-O_FIM:]
    if fim in _letras(texto_atual or "") or q.get("texto") and fim in _letras(limpar(lida["textos"][str(q["texto"])]["conteudo"])):
        return True
    return any(fim in _letras(" ".join([o["enunciado"], *o["alternativas"]])) for o in lida["questoes"] if o["numero"] != q["numero"])


# Nas outras bancas, os textos de apoio foram revistos nos dados (programa.corrigir_textos), e não na leitura: a que
# está sem texto só ganha um se ele estava grudado no começo do enunciado dela, ou no da questão que o divide com ela.
# E o que falta no começo de um texto foi cortado de propósito.
TEXTOS_CERTOS_NA_LEITURA = ("fcc", "vunesp")


def _textos_que_saem_do_enunciado(enunciados, lida, questoes):
    """Os textos de apoio que a leitura antiga deixou grudados no começo do enunciado de uma questão."""
    saem = set()
    for q in questoes:
        antes = enunciados.get(q["numero"])
        if q.get("texto") and antes and _so_perdeu_o_comeco(antes, limpar(q["enunciado"])):
            perdido = _letras(antes)[: -len(_letras(limpar(q["enunciado"])))]
            if len(perdido) >= O_FIM and perdido[-O_FIM:] in _letras(limpar(lida["textos"][str(q["texto"])]["conteudo"])):
                saem.add(q["texto"])
    return saem


def _comparar(atual, alternativas, texto_atual, lida, q, com_texto=True, completar=True, de_outras=None):
    """O que a leitura nova corrige nesta questão: {"enunciado", "texto", "resposta"}, ou None se não é a mesma."""
    antes, depois = [_letras(a) for a in alternativas], [_letras(a) for a in q["alternativas"]]
    novo = {}
    melhor = _leitura_melhor(atual["enunciado"], alternativas, limpar(q["enunciado"]), [limpar(a) for a in q["alternativas"]])
    if not melhor and de_outras and not _so_perdeu_o_comeco(atual["enunciado"], limpar(q["enunciado"])):
        if antes != depois or _letras(atual["enunciado"]) != _letras(limpar(q["enunciado"])):
            melhor = _mais_certa(atual["enunciado"], alternativas, limpar(q["enunciado"]), [limpar(a) for a in q["alternativas"]], de_outras())
    if melhor:
        novo["leitura"] = (limpar(q["enunciado"]), [limpar(a) for a in q["alternativas"]])
    elif antes != depois:
        if len(antes) != len(depois) or antes[:-1] != depois[:-1] or not depois[-1] or not antes[-1].startswith(depois[-1]):
            return None
        if alternativas[-1].rstrip()[-1:] in ".;!?" and q["alternativas"][-1].rstrip()[-1:] not in ".;!?" and alternativas[0].rstrip()[-1:] in ".;!?":
            return None  # a leitura nova é que perdeu o fim da frase
        novo["alternativa"] = limpar(q["alternativas"][-1])
    enunciado = limpar(q["enunciado"])
    if not melhor and antes == depois and _forma_melhor([atual["enunciado"], *alternativas], [enunciado, *(limpar(a) for a in q["alternativas"])]):
        novo["forma"] = (enunciado, [limpar(a) for a in q["alternativas"]])
    if melhor:
        pass
    elif _so_perdeu_o_comeco(atual["enunciado"], enunciado):
        if not _pode_sair(atual["enunciado"], enunciado, lida, q, texto_atual):
            return None
        novo["enunciado"] = enunciado
    elif _letras(atual["enunciado"]) != _letras(enunciado):
        return None
    if q.get("texto"):
        t = lida["textos"][str(q["texto"])]
        conteudo = limpar(t["conteudo"])
        if (atual["texto"] is None and com_texto and (conteudo or t["imagens"]) or completar and texto_atual and _so_perdeu_o_comeco(conteudo, texto_atual)
                or texto_atual and (_leitura_melhor(texto_atual, [], conteudo, []) or _ganhou_sublinhado([texto_atual], [conteudo], q["enunciado"])
                                 or _mais_certa(texto_atual, [], conteudo, [], "") in ("emenda", "ordem"))):  # fmt: skip
            novo["texto"] = (conteudo, tuple(t["imagens"]))
        elif texto_atual and _forma_melhor([texto_atual], [conteudo]):
            novo["forma_do_texto"] = conteudo
    if atual["resposta"] != q["resposta"]:
        if str(q["numero"]) not in lida.get("mudou", {}):
            return None
        novo["resposta"] = q["resposta"]
    return novo


def atualizar(con, pasta, fontes, banca, avisar=bancas._calado):
    lidas = bancas.lidas(fontes, banca)
    if not lidas:
        raise ErroDeUso("Não achei provas lidas desta banca.", preservado="Nada mudou.",
                        fazer="Rode antes a leitura (programa.ler_provas).", codigo="bancas")  # fmt: skip
    prova_de = {externa: pid for pid, externa in con.execute("SELECT id, externa FROM prova WHERE externa LIKE ?", (f"{banca}:%",))}
    resumo = {"provas": 0, "questoes": 0, "ganharam_texto": 0, "texto_completado": 0, "enunciado_limpo": 0,
              "alternativa_limpa": 0, "resposta_mudou": 0, "leitura_melhor": 0, "forma": 0,
              "mudadas_por_voce": 0, "diferentes": 0}  # fmt: skip
    relatorio, mudancas, secoes, vistas = [], [], {}, set()
    for n, caminho in enumerate(lidas, 1):
        if n % 100 == 0:
            avisar(0.6 * n / len(lidas), f"Comparando: {n} de {len(lidas)} provas")
        lida = bancas.abrir(caminho)
        prova = prova_de.get(lida["externa"])
        if prova is None:
            continue
        ligadas = {numero: codigo for codigo, numero in con.execute("SELECT questao, numero FROM questao_prova WHERE prova = ?", (prova,))}
        feitas, questoes = [], bancas.conferir(lida)[0]
        for q in questoes:
            q["enunciado"] = _RESTO_DE_RODAPE.sub("", q["enunciado"])
        saem = None
        if banca not in TEXTOS_CERTOS_NA_LEITURA:
            enunciados = dict(con.execute("SELECT qp.numero, q.enunciado FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao WHERE qp.prova = ?", (prova,)))
            saem = _textos_que_saem_do_enunciado(enunciados, lida, questoes)
        letras_das_outras = {}

        def de_outras(numero):
            if not letras_das_outras:
                for n, *partes in con.execute(
                    """SELECT qp.numero, q.enunciado, (SELECT group_concat(texto, ' ') FROM alternativa WHERE questao = q.codigo)
                       FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao WHERE qp.prova = ?""", (prova,)):  # fmt: skip
                    letras_das_outras[n] = _letras(" ".join(p or "" for p in partes))
            return "|".join(t for n, t in letras_das_outras.items() if n != numero)

        for q in questoes:
            codigo = ligadas.get(q["numero"])
            if codigo is None or codigo in vistas:
                continue
            atual = con.execute("SELECT * FROM questao WHERE codigo = ?", (codigo,)).fetchone()
            if not (atual["externa"] or "").startswith(f"{banca}:"):
                continue
            alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
            texto = con.execute("SELECT conteudo FROM texto_associado WHERE id = ?", (atual["texto"],)).fetchone()
            novo = _comparar(atual, alternativas, texto and texto[0], lida, q, saem is None or q.get("texto") in saem, saem is None,
                             lambda q=q: de_outras(q["numero"]))  # fmt: skip
            if novo is None:
                resumo["diferentes"] += 1
                continue
            if not novo:
                continue
            vistas.add(codigo)
            if atual["alterada_em"] != atual["criada_em"]:
                resumo["mudadas_por_voce"] += 1
                continue
            resumo["ganharam_texto"] += "texto" in novo and atual["texto"] is None
            resumo["texto_completado"] += "texto" in novo and atual["texto"] is not None
            resumo["enunciado_limpo"] += "enunciado" in novo
            resumo["alternativa_limpa"] += "alternativa" in novo
            resumo["resposta_mudou"] += "resposta" in novo
            resumo["leitura_melhor"] += "leitura" in novo
            resumo["forma"] += "forma" in novo or "forma_do_texto" in novo
            if "alternativa" in novo:
                alternativas[-1] = novo["alternativa"]
            mudancas.append((codigo, lida["slug"], novo, q, atual["tipo"], novo.get("enunciado", atual["enunciado"]), alternativas))
            feitas.append(f"{q['numero']} ({', '.join(novo)})")
        if feitas:
            resumo["provas"] += 1
            relatorio.append((lida["arquivo"], ["questões " + ", ".join(feitas)]))
            secoes[prova] = [(ligadas[q["numero"]], uma_linha(q.get("secao") or "")) for q in lida["questoes"] if q["numero"] in ligadas]
    resumo["questoes"] = len(mudancas)

    imagens_da_banca, guardadas, criados = Path(fontes) / banca / "lidas" / "imagens", {}, {}

    def guardar(nome):
        if nome not in guardadas:
            guardadas[nome] = arquivos.guardar_imagem(pasta, (imagens_da_banca / nome).read_bytes())
        return guardadas[nome]

    def texto_id(slug, conteudo, imagens):
        if (slug, conteudo, imagens) not in criados:
            novo = con.execute("INSERT INTO texto_associado (conteudo) VALUES (?)", (conteudo,)).lastrowid
            con.executemany("INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, ?, 'texto', ?, ?)",
                            [(guardar(nome), bancas.DESCRICAO_DA_IMAGEM, novo, k) for k, nome in enumerate(imagens)])  # fmt: skip
            criados[slug, conteudo, imagens] = novo
        return criados[slug, conteudo, imagens]

    avisar(0.7, "Gravando")
    with gravacao(con):
        for codigo, slug, novo, q, tipo, enunciado, alternativas in mudancas:
            if "leitura" in novo:
                enunciado, alternativas = novo["leitura"]
                con.executemany("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", [(a, codigo, letra) for letra, a in zip(LETRAS, alternativas)])
                con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?", (enunciado, impressao(tipo, enunciado, alternativas), codigo))
                con.execute("DELETE FROM imagem WHERE questao = ? AND lugar IN ('enunciado', 'alternativa')", (codigo,))
                figuras = [("enunciado", None, k, nome) for k, nome in enumerate(q["imagens"])]
                figuras += [("alternativa", letra, k, nome) for letra, nomes in sorted(q["imagens_alternativas"].items()) for k, nome in enumerate(nomes)]
                con.executemany("INSERT INTO imagem (arquivo, descricao, lugar, questao, letra, ordem) VALUES (?, ?, ?, ?, ?, ?)",
                                [(guardar(nome), bancas.DESCRICAO_DA_IMAGEM, lugar, codigo, letra, k) for lugar, letra, k, nome in figuras])  # fmt: skip
            if "forma" in novo:
                enunciado, alternativas = novo["forma"]
                con.executemany("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", [(a, codigo, letra) for letra, a in zip(LETRAS, alternativas)])
                con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?", (enunciado, impressao(tipo, enunciado, alternativas), codigo))
            if "forma_do_texto" in novo:  # o texto é o mesmo, também nas outras questões dele
                con.execute("UPDATE texto_associado SET conteudo = ? WHERE id = (SELECT texto FROM questao WHERE codigo = ?)", (novo["forma_do_texto"], codigo))
            if "alternativa" in novo:
                con.execute("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", (alternativas[-1], codigo, LETRAS[len(alternativas) - 1]))
            if "enunciado" in novo or "alternativa" in novo:
                con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?",
                            (enunciado, impressao(tipo, enunciado, alternativas), codigo))  # fmt: skip
            if "enunciado" in novo:
                con.execute("DELETE FROM imagem WHERE questao = ? AND lugar = 'enunciado'", (codigo,))
                con.executemany("INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES (?, ?, 'enunciado', ?, ?)",
                                [(guardar(nome), bancas.DESCRICAO_DA_IMAGEM, codigo, k) for k, nome in enumerate(q["imagens"])])  # fmt: skip
            if "texto" in novo:
                con.execute("UPDATE questao SET texto = ? WHERE codigo = ?", (texto_id(slug, *novo["texto"]), codigo))
            if "resposta" in novo:
                con.execute("UPDATE questao SET resposta = ?, situacao = ? WHERE codigo = ?",
                            (novo["resposta"], "valida" if novo["resposta"] else "anulada", codigo))  # fmt: skip
        respostas.recalcular(con, [codigo for codigo, _, novo, *_ in mudancas if "resposta" in novo])
        for prova, ligadas in secoes.items():
            _refazer_as_partes(con, prova, ligadas)
        textos.apagar_sem_uso(con)
    avisar(1, "Pronto")
    return resumo, relatorio


def _refazer_as_partes(con, prova, ligadas):
    """As partes da prova pelos títulos da leitura nova, na ordem em que aparecem."""
    if con.execute("SELECT 1 FROM parte WHERE prova = ? AND peca IS NOT NULL", (prova,)).fetchone():
        return
    con.execute("DELETE FROM parte WHERE prova = ?", (prova,))
    partes = {}
    for codigo, secao in ligadas:
        if secao and secao not in partes:
            partes[secao] = con.execute("INSERT INTO parte (prova, nome, ordem) VALUES (?, ?, ?)",
                                        (prova, secao[:200], len(partes) + 1)).lastrowid  # fmt: skip
        con.execute("UPDATE questao_prova SET parte = ? WHERE prova = ? AND questao = ?", (partes.get(secao), prova, codigo))
