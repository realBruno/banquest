"""Trazer provas lidas dos sites oficiais das bancas (por enquanto, a FGV).

Decisão do usuário na dúvida 17 (ver PLANO-MAIS-QUESTOES.md): entram sem conferência, e cada prova fica
marcada assim. A leitura (programa/ler_provas.py) já deixou cada prova num arquivo .json, com as
figuras recortadas ao lado; aqui só se confere, classifica e grava.

- Prova sem texto (escaneada), sem gabarito que case com o cargo, ou com leitura duvidosa fica de fora.
- Questão com alternativas incompletas, ou sem resposta no gabarito, fica de fora; o relatório diz qual.
- A mesma questão em provas de cargos diferentes do mesmo concurso vira uma só, ligada a todas.
- A matéria vem do título impresso na prova, quando ele nomeia uma (titulos.py). As outras matérias e os
  assuntos vêm do classificador; o que ele não tem certeza vai para a fila.
- A gravação é uma só: ou entra tudo, ou nada. Uma prova já trazida antes não entra de novo.
"""

import json
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import groupby
from pathlib import Path

from programa.regras import arquivos, capa, chamadas, marcas, parecidas, provas, referencias, textos_soltos, titulos, titulos_colados
from programa.regras.banco import gravacao
from programa.regras.classificador import Classificador
from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS
from programa.regras.tempo import carimbo
from programa.regras.texto import impressao, limpar, separar_itens, uma_linha

LIMIAR_MATERIA = 0.9
LIMIAR_ASSUNTO = 0.8
CONSENSO = 2.0  # peso das outras questões da mesma seção na escolha da matéria
MINIMO_LIDO = 0.9  # fração do gabarito que a leitura precisa achar para a prova valer
DESCRICAO_DA_IMAGEM = "Figura recortada da prova original"
_PREFIXO_DO_TITULO = re.compile(r"^(concurso p[úu]blico|processo seletivo( simplificado| p[úu]blico)?|exame)\s+(para|de|do|da)\s+((o|a|os|as)\s+)?", re.I)


# O programa é só de concursos (pedido do usuário, 21/12/2026). Exame de suficiência de conselho
# profissional (como o do CFC) e Exame de Ordem da OAB não entram.
# Fórmula que o PDF não deixa ler: o caractere de substituição "�", ou letras de alfabetos indianos que
# certas fontes de fórmula usam no lugar dos símbolos ("8𝑎ଷ−27"). A questão sairia sem sentido.
_ILEGIVEL = re.compile("[\ufffd\u0900-\u0dff]")
_NAO_E_CONCURSO = re.compile(r"exame\s+de\s+sufici[êe]ncia|exame\s+d[ae]\s+ordem", re.I)


def e_concurso(titulo):
    """Falso para os exames que não são concurso, pelo título que a banca dá na página."""
    return not _NAO_E_CONCURSO.search(titulo or "")


def _calado(parte, mensagem=""):
    pass


# Leitura dos arquivos preparados


def lidas(fontes, banca):
    """Os .json de provas lidas de uma banca, na ordem dos nomes."""
    pasta = Path(fontes) / banca / "lidas"
    return sorted(p for p in pasta.rglob("*.json") if p.parent.name != "imagens")  # a IADES tem uma pasta a mais (o .zip)


def abrir(caminho):
    """Uma prova lida, já com os acertos feitos à mão.

    Quando a banca erra o nome do arquivo, ou o gabarito certo não tem como ser achado sozinho, a decisão fica
    escrita em `<banca>/acertos.json`, ao lado da pasta das provas lidas, e vale também depois de uma leitura nova:

        {"<externa da prova>": {"motivo": "por que", ...}}

    - "respostas": as respostas todas, da questão 1 em diante ("ABC*-": "*" é anulada; "-" não está no gabarito);
    - "trocar": só estas ({"12": "A", "13": null}); null é anulada;
    - "cargo": o cargo certo, quando a página da banca trocou o nome;
    - "tipo": "definitivo" ou "preliminar" (sem isto, fica o que já estava);
    - "questoes": campos de uma questão que o PDF deixou errados ({"12": {"enunciado": "..."}}), ou a questão inteira que a leitura não achou;
    - "tirar": números que não são questões, ou que não dá para aproveitar;
    - "textos": textos de apoio que a leitura perdeu, {"novo": "..."}; a questão aponta para eles com "texto": "novo";
    - "separar": {"1": {"ate": "(Fulano, 2010)", "questoes": [1, 2, 3]}}, o texto que ficou no enunciado da primeira;
    - "trocas": [["� Leitura", "→ Leitura"]], um pedaço por outro, em todas as questões e textos da prova;
    - "juntar": ["ti rinha", "uti lizada"], palavras partidas ao meio (a letra dupla "ti" ou "fi" da fonte), que voltam a ser uma só;
    - "fora": a prova não entra, e por quê.
    """
    caminho = Path(caminho)
    lida = json.loads(caminho.read_text(encoding="utf8"))
    acerto = _acertos(caminho).get(lida.get("externa"))
    lida = _acertar(lida, acerto) if acerto else lida
    capa.tirar(lida)
    for q in lida.get("questoes") or []:
        if q.get("enunciado"):
            q["enunciado"] = separar_itens(q["enunciado"])
    chamadas.levar_adiante(lida)
    chamadas.levar_o_que_abre_a_seguinte(lida)
    chamadas.tirar_a_anterior(lida)
    chamadas.devolver_o_fim(lida)
    chamadas.separar_o_comum(lida)
    for q in lida.get("questoes") or []:
        q["enunciado"], q["alternativas"] = titulos_colados.arrumar(q.get("enunciado"), q.get("alternativas") or [])
        q["enunciado"] = marcas.arrumar(q["enunciado"])
        q["alternativas"] = [marcas.arrumar(a) for a in q["alternativas"]]
    for t in (lida.get("textos") or {}).values():
        t["conteudo"] = marcas.arrumar(titulos_colados.do_texto(t["conteudo"]))
    textos_soltos.ligar(lida)
    return lida


_guardados = {}  # acertos.json -> (quando mudou, o que diz)


def _acertos(caminho):
    pasta = next((p for p in Path(caminho).parents if p.name == "lidas"), None)
    arquivo = pasta.parent / "acertos.json" if pasta else None
    if not arquivo or not arquivo.is_file():
        return {}
    quando = arquivo.stat().st_mtime_ns
    if _guardados.get(arquivo, (None,))[0] != quando:
        _guardados[arquivo] = (quando, json.loads(arquivo.read_text(encoding="utf8")))
    return _guardados[arquivo][1]


def _separar_o_texto(lida, numero, onde):
    """O texto que a leitura deixou no enunciado da primeira questão: até `onde["ate"]` é dele, e serve às `onde["questoes"]`."""
    q = next((q for q in lida["questoes"] if _chave(q) == str(numero)), None)
    fim = q["enunciado"].find(onde["ate"]) + len(onde["ate"]) if q and onde["ate"] in q["enunciado"] else 0
    if not fim or not re.search(r"\w", q["enunciado"][fim:]):
        return
    fim += len(re.match(r"[)”\"*_.]*", q["enunciado"][fim:])[0])
    texto, resto = q["enunciado"][:fim].strip(), q["enunciado"][fim:].strip()
    figuras, vao = list(q.get("imagens") or []), len(re.findall(r"\[figura \d+\]", q["enunciado"][:fim]))
    lida["textos"][f"da {numero}"] = {"conteudo": texto, "imagens": figuras[:vao]}
    q["enunciado"], q["imagens"] = re.sub(r"\[figura (\d+)\]", lambda m: f"[figura {int(m[1]) - vao}]", resto), figuras[vao:]
    for outra in lida["questoes"]:
        if outra["numero"] in onde["questoes"]:
            outra["texto"] = f"da {numero}"


def _em_tudo(lida, mudar):
    """Aplica `mudar` aos enunciados, às alternativas e aos textos de apoio da prova."""
    for q in lida["questoes"]:
        q["enunciado"], q["alternativas"] = mudar(q.get("enunciado") or ""), [mudar(a) for a in q.get("alternativas") or []]
    for texto in (lida.get("textos") or {}).values():
        texto["conteudo"] = mudar(texto["conteudo"])


def _acertar(lida, acerto):
    gabarito = dict(lida.get("gabarito") or {"tipo": "definitivo", "respostas": {}})
    if "respostas" in acerto:
        gabarito["respostas"] = {str(n): None if r == "*" else r for n, r in enumerate(acerto["respostas"], 1) if r != "-"}
    if "trocar" in acerto:
        gabarito["respostas"] = {**gabarito["respostas"], **acerto["trocar"]}
    if "tipo" in acerto:
        gabarito["tipo"] = acerto["tipo"]
    tirar = {str(n) for n in acerto.get("tirar", ())}
    if gabarito["respostas"]:
        gabarito["respostas"] = {n: r for n, r in gabarito["respostas"].items() if str(n) not in tirar}
        lida["gabarito"] = gabarito
    campos = acerto.get("questoes", {})
    lida["questoes"] = [{**q, **campos.get(_chave(q), {})} for q in lida.get("questoes") or [] if _chave(q) not in tirar]
    lidas = {_chave(q) for q in lida["questoes"]}
    novas = [{"numero": int(n), "secao": "", "texto": None, "alternativas": [], "imagens": [], "imagens_alternativas": {}, **q}
             for n, q in campos.items() if n not in lidas and q.get("enunciado")]  # fmt: skip
    lida["questoes"] = sorted(lida["questoes"] + novas, key=lambda q: int(q["numero"])) if novas else lida["questoes"]
    for chave, texto in acerto.get("textos", {}).items():
        lida.setdefault("textos", {})[chave] = {"conteudo": texto, "imagens": []} if isinstance(texto, str) else texto
    for de, por in acerto.get("trocas", []):
        _em_tudo(lida, lambda texto, de=de, por=por: texto.replace(de, por))
    for partida in acerto.get("juntar", []):
        inteira = re.compile(rf"(?<![^\W_]){re.escape(partida)}(?![^\W_])")
        _em_tudo(lida, lambda texto, inteira=inteira, junta=partida.replace(" ", ""): inteira.sub(junta, texto))
    for numero, onde in acerto.get("separar", {}).items():
        _separar_o_texto(lida, numero, onde)
    if "cargo" in acerto:
        lida["cargo_pagina"], lida["cargo_pdf"] = acerto["cargo"], ""
    if "fora" in acerto:
        lida["fora"] = acerto["fora"]
    return lida


def _orgao_e_sigla(lida):
    titulo = uma_linha(_PREFIXO_DO_TITULO.sub("", lida.get("concurso") or ""))
    sigla = None
    final = re.search(r"\s[-–]\s*([A-ZÀ-Ý0-9][A-ZÀ-Ý0-9./ -]{1,20})(\s+\d{4})?$", titulo)
    if final and final[1].strip().upper() == final[1].strip():
        sigla = final[1].strip()
        titulo = titulo[: final.start()].strip()
    titulo = re.sub(r"\s+\d{4}$", "", titulo)
    if not sigla and "sigla" in lida:
        sigla = lida["sigla"] or ""  # a banca disse a sigla (ou que não há): o código do concurso não serve
    elif not sigla:
        letras = re.match(r"[a-z.]+", lida["slug"])
        sigla = letras[0].replace(".", " ").strip().upper() if letras else ""
    orgao = titulo or (lida.get("orgao_pdf") or "").title() or sigla or "Órgão não informado"
    return orgao[:200], sigla


def dados_da_prova(lida):
    orgao, sigla = _orgao_e_sigla(lida)
    cargo = uma_linha(lida.get("cargo_pagina") or "") or uma_linha(lida.get("cargo_pdf") or "").title() or "Cargo não informado"
    ano = lida.get("ano")
    nome = " – ".join(x for x in (" ".join(str(v) for v in (sigla or orgao, ano) if v), cargo) if x)
    return {"nome": nome[:300], "orgao": orgao, "cargo": cargo[:200], "banca": lida["banca"], "ano": str(ano or "")}


def conferir(lida):
    """(questões aceitas, problemas). Se a prova toda fica de fora, as questões vêm vazias."""
    problemas = []
    if lida.get("fora"):  # decidido à mão, olhando o arquivo (ver fontes/baixadas.py)
        return [], [lida["fora"]]
    if not lida.get("com_texto"):
        return [], ["o PDF não tem texto (parece escaneado)"]
    gabarito = lida.get("gabarito")
    if not gabarito:
        return [], ["não achei o gabarito deste cargo"]
    questoes = lida.get("questoes") or []
    if not questoes:
        return [], ["a leitura não achou questões"]
    if lida.get("repete"):
        return [], [f"é outra versão do caderno {lida['repete']}: as mesmas questões, em outra ordem"]
    if not lida.get("ano"):
        return [], ["não achei o ano da prova"]
    respostas = {str(n): r for n, r in gabarito["respostas"].items()}
    if all(q.get("tipo") == "certo_errado" for q in questoes):
        return _conferir_certo_errado(questoes, respostas)
    quantas = Counter(len(q["alternativas"]) for q in questoes).most_common(1)[0][0]
    if quantas not in (4, 5):
        return [], [f"as questões têm {quantas} alternativas, e o normal é 4 ou 5"]
    aceitas = []
    for q in questoes:
        n = _chave(q)
        if len(q["alternativas"]) != quantas and not q.get("so_estas"):  # "so_estas": a prova imprimiu mesmo uma a menos
            problemas.append(f"questão {n}: achei {len(q['alternativas'])} alternativas, e as outras têm {quantas}")
        elif not q["enunciado"].strip() and not q["imagens"]:
            problemas.append(f"questão {n}: enunciado vazio")
        elif any(not a.strip() for a in q["alternativas"]):
            problemas.append(f"questão {n}: alternativa vazia")
        elif _ILEGIVEL.search(q["enunciado"] + "".join(q["alternativas"])):
            problemas.append(f"questão {n}: tem fórmula ou símbolo que o PDF não deixa ler")
        elif n not in respostas:
            problemas.append(f"questão {n}: o gabarito não tem resposta para ela")
        elif respostas[n] is not None and LETRAS.index(respostas[n]) >= len(q["alternativas"]):
            problemas.append(f"questão {n}: o gabarito diz {respostas[n]}, mas ela só vai até {LETRAS[len(q['alternativas']) - 1]}")
        else:
            aceitas.append({**q, "resposta": respostas[n]})
    lidos = {_chave(q) for q in questoes}
    sobram = set(respostas) - lidos
    if sobram:
        problemas.append(f"o gabarito tem {len(sobram)} questões que a leitura não achou ({_faixas(sorted(int(k) for k in sobram))})")
    if len(aceitas) < MINIMO_LIDO * len(respostas):
        return [], problemas + [f"só {len(aceitas)} de {len(respostas)} questões saíram inteiras; a prova fica de fora"]
    return aceitas, problemas


def _conferir_certo_errado(questoes, respostas):
    """Provas de certo ou errado (o Cebraspe): cada item com enunciado e resposta C, E ou anulado."""
    problemas, aceitas = [], []
    for q in questoes:
        n = _chave(q)
        if n not in respostas:
            problemas.append(f"item {n}: o gabarito não tem resposta para ele")
        elif not q["enunciado"].strip() and not q["imagens"]:
            problemas.append(f"item {n}: enunciado vazio")
        elif _ILEGIVEL.search(q["enunciado"]):
            problemas.append(f"item {n}: tem fórmula ou símbolo que o PDF não deixa ler")
        elif respostas[n] not in (None, "C", "E"):
            problemas.append(f"item {n}: o gabarito diz {respostas[n]}, e o item é de certo ou errado")
        else:
            aceitas.append({**q, "resposta": respostas[n]})
    sobram = set(respostas) - {_chave(q) for q in questoes}
    if sobram:
        problemas.append(f"o gabarito tem {len(sobram)} itens que a leitura não achou ({_faixas(sorted(int(k) for k in sobram))})")
    if len(aceitas) < MINIMO_LIDO * len(respostas):
        return [], problemas + [f"só {len(aceitas)} de {len(respostas)} itens saíram inteiros; a prova fica de fora"]
    return aceitas, problemas


def _chave(q):
    """Como a questão aparece no gabarito."""
    return str(q["numero"])


def _faixas(numeros):
    partes, inicio = [], None
    for n, seguinte in zip(numeros, numeros[1:] + [None]):
        inicio = n if inicio is None else inicio
        if seguinte != n + 1:
            partes.append(str(inicio) if inicio == n else f"{inicio} a {n}")
            inicio = None
    return ", ".join(partes)


# Classificação


def classificar_prova(modelo, questoes, textos=None):
    """[(nó ou None, matéria, chance)] para cada questão: a matéria do título impresso na prova, quando ele nomeia
    uma, ou a que o classificador escolhe, com o consenso de cada seção. `textos`: os textos de apoio da prova."""
    questoes = [dict(q) for q in questoes]
    materias = {modelo.nome[no]: no for no, pai in modelo.pai.items() if pai is None}
    pelo_titulo = _pelo_titulo(modelo, materias, questoes, textos or {})
    chances = [modelo.materias.chances(_palavras(q), modelo._reforcadas(q.get("secao", ""))) for q in questoes]
    soma = defaultdict(lambda: defaultdict(float))
    for q, ch in zip(questoes, chances):
        for c, p in ch:
            soma[_grupo(q)][c] += p
    tamanho = Counter(_grupo(q) for q in questoes)
    nomes = {no: n for n, no in materias.items()}
    saida = []
    for k, (q, ch) in enumerate(zip(questoes, chances)):
        if k in pelo_titulo:
            saida.append((_assunto(modelo, pelo_titulo[k], q), pelo_titulo[k], 1.0))
            continue
        if not ch:
            saida.append((None, None, 0.0))
            continue
        proprio = dict(ch)
        outras = tamanho[_grupo(q)] - 1
        if outras >= 3:
            grupo = soma[_grupo(q)]
            peso = {c: (grupo[c] - proprio.get(c, 0) + 0.05) / (outras + 0.05 * len(grupo)) for c in proprio}
            proprio = {c: p * peso[c] ** CONSENSO for c, p in proprio.items()}
        total = sum(proprio.values()) or 1
        materia = max(proprio, key=proprio.get)
        chance = proprio[materia] / total
        if materia == materias.get(titulos.CIVIL) and titulos.TRABALHISTA in materias:
            if titulos.e_processo_do_trabalho(q["enunciado"], q["alternativas"]):
                materia = materias[titulos.TRABALHISTA]
        if titulos.PORTUGUESA in materias and nomes.get(materia, "").split(" ")[0] != "Língua" and titulos.e_de_portugues(q["enunciado"]):
            materia, chance = materias[titulos.PORTUGUESA], 1.0  # a pergunta é da língua, e não do assunto do texto
        saida.append((None if chance < LIMIAR_MATERIA else _assunto(modelo, materia, q), materia, chance))
    return saida


def _assunto(modelo, materia, q):
    """O assunto da questão dentro da matéria, ou a própria matéria se não há um provável."""
    assuntos = modelo.assuntos[materia].chances(_palavras(q)) if materia in modelo.assuntos else []
    return assuntos[0][0] if assuntos and assuntos[0][1] >= LIMIAR_ASSUNTO else materia


def _pelo_titulo(modelo, materias, questoes, textos):
    """{posição: matéria} das questões cujo título de seção nomeia a matéria. As do fim da seção que são de outra
    parte da prova perdem o título, que não é delas, e o classificador escolhe."""
    saida = {}
    for secao, grupo in groupby(range(len(questoes)), key=lambda k: questoes[k].get("secao") or ""):
        grupo = list(grupo)
        materia = titulos.materia_do_titulo(secao, materias)
        if materia is None or any(questoes[k].get("grupo") for k in grupo):  # no Cebraspe, quem diz é o comando
            continue
        nome, vistas = modelo.nome[materia], []
        for q in (questoes[k] for k in grupo):
            chances = modelo.materias.chances(_palavras(q))
            apoio = textos.get(str(q.get("texto")), {}).get("conteudo", "")
            vistas.append((modelo.nome[chances[0][0]] if chances else None, titulos.combina(nome, q["enunciado"], q["alternativas"], apoio)))
        vale = titulos.onde_vale(nome, vistas)
        saida |= {k: materia for k in grupo[:vale]}
        for k in grupo[vale:]:
            questoes[k] |= {"secao": "", "grupo": f"fim de {secao} {grupo[0]}"}
    return saida


def _grupo(q):
    """As questões que se ajudam na escolha da matéria: as da mesma seção, ou, no Cebraspe, as do mesmo comando."""
    return q.get("grupo") or q.get("secao", "")


def _palavras(q):
    from programa.regras.classificador import palavras

    return palavras(q["enunciado"], *q["alternativas"], q.get("pista", ""))


# Trazer


AMOSTRA_DA_PROVA = 20  # questões conferidas para saber se a prova já está no banco


def _ja_no_banco(con, questoes, da_banca, procura=None):
    """A prova do banco, vinda de outra fonte (o projeto anterior, um PDF importado à mão), que já tem a
    maior parte destas questões; ou None. Confere uma amostra espalhada pela prova, para ser rápido.
    As provas desta mesma banca não contam: provas de cargos do mesmo concurso repetem as questões
    de conhecimentos básicos e são provas diferentes."""
    passo = max(1, len(questoes) // AMOSTRA_DA_PROVA)
    itens = [{"id": k, "tipo": q.get("tipo") or "multipla", "enunciado": q["enunciado"],
              "alternativas": [{"texto": a, "imagens": []} for a in q.get("alternativas") or []]}
             for k, q in enumerate(questoes[::passo][:AMOSTRA_DA_PROVA])]  # fmt: skip
    return parecidas.prova_parecida(con, itens, ignorar=da_banca, procura=procura)


def _o_que_falta(con, prova, questoes):
    """As questões lidas que ainda não estão na prova dos dados. Nada, se a prova está na lixeira."""
    if con.execute("SELECT excluida_em FROM prova WHERE id = ?", (prova,)).fetchone()[0]:
        return set()
    return {q["numero"] for q in questoes} - {r[0] for r in con.execute("SELECT numero FROM questao_prova WHERE prova = ?", (prova,))}


def _que_passaram(lida, questoes, conferidas):
    """(as questões que a conferência deixou entrar, os motivos das outras)."""
    from programa.regras import conferencia

    if conferidas is None or not questoes:
        return questoes, []
    if lida["externa"] not in conferidas:
        return [], ["ainda não passou pela conferência (programa.conferir_provas)"]
    return conferencia.tirar_as_vermelhas(conferidas[lida["externa"]], questoes)


def trazer(con, pasta, fontes, banca="fgv", avisar=_calado, modelo=None, completar=False, conferidas=None):
    """Traz as provas lidas que ainda não estão nos dados. Com `completar`, a prova que já está ganha também
    as questões que faltavam nela (o leitor melhorou ou saiu o gabarito). `conferidas`: o que a conferência achou
    (conferencia.guardada); com ela, só entra o que passou. Devolve o resumo e o relatório."""
    arquivos_lidos = lidas(fontes, banca)
    if not arquivos_lidos:
        raise ErroDeUso(
            "Não achei provas lidas desta banca.",
            preservado="Nada mudou.",
            fazer="Rode antes a coleta e a leitura (programa.coletar e programa.ler_provas).",
            codigo="bancas",
        )
    ja = {r[0]: r[1] for r in con.execute("SELECT externa, id FROM prova WHERE externa LIKE ?", (f"{banca}:%",))}
    da_banca = set(ja.values())
    resumo = {"provas": 0, "questoes": 0, "reaproveitadas": 0, "classificadas": 0, "so_materia": 0, "na_fila": 0,
              "imagens": 0, "ja_estavam": 0, "provas_de_fora": 0, "questoes_de_fora": 0, "completadas": 0}  # fmt: skip
    relatorio = []
    aceitas = []  # (lida, questões, None ou os números que faltavam na prova que já está)
    procura = None  # para saber se a prova já está no banco por outra fonte
    avisar(0, "Conferindo as provas lidas")
    for caminho in arquivos_lidos:
        lida = abrir(caminho)
        if lida["externa"] in ja:
            resumo["ja_estavam"] += 1
            if completar and not lida.get("fora"):
                questoes = _que_passaram(lida, conferir(lida)[0], conferidas)[0]
                faltavam = _o_que_falta(con, ja[lida["externa"]], questoes)
                if faltavam:
                    aceitas.append((lida, questoes, faltavam))
                    relatorio.append((lida["arquivo"], [f"a prova já estava; faltavam as questões {_faixas(sorted(faltavam))}"]))
            continue
        if not e_concurso(lida.get("concurso")):
            resumo["provas_de_fora"] += 1
            relatorio.append((lida["arquivo"], ["não é concurso (exame de suficiência ou da OAB)"]))
            continue
        questoes, problemas = conferir(lida)
        questoes, espera = _que_passaram(lida, questoes, conferidas)
        if problemas + espera:
            relatorio.append((lida["arquivo"], problemas + espera))
        if not questoes:
            resumo["provas_de_fora"] += 1
            continue
        procura = procura or parecidas.Procura(con)
        repetida = _ja_no_banco(con, questoes, da_banca, procura)
        if repetida:
            resumo["provas_de_fora"] += 1
            relatorio.append((lida["arquivo"], [f"já está no banco, por outra fonte: {repetida['nome']} "
                                                f"({repetida['iguais']} de {repetida['total']} questões conferidas são iguais)"]))  # fmt: skip
            continue
        resumo["questoes_de_fora"] += len(lida["questoes"]) - len(questoes)
        aceitas.append((lida, questoes, None))
    if not aceitas:
        return resumo, relatorio

    if modelo is None:
        modelo = Classificador.do_banco(con, lambda p, m="": avisar(0.05, m))
    avisar(0.2, "Classificando")
    lugares = [classificar_prova(modelo, questoes, lida["textos"]) for lida, questoes, _ in aceitas]

    imagens_da_banca = Path(fontes) / banca / "lidas" / "imagens"
    guardadas = {}

    def guardar(nome):
        if nome not in guardadas:
            guardadas[nome] = arquivos.guardar_imagem(pasta, (imagens_da_banca / nome).read_bytes())
        return guardadas[nome]

    avisar(0.4, "Gravando")
    momento = carimbo()
    with gravacao(con):
        textos_do_concurso = {}  # (slug, conteúdo, imagens) -> id
        existentes = defaultdict(dict)
        for r in con.execute(
            """SELECT q.codigo, q.impressao, q.resposta, q.situacao, coalesce(t.conteudo, '') AS texto,
                      (SELECT group_concat(coalesce(letra, '') || ':' || arquivo, char(31)) FROM
                         (SELECT letra, arquivo FROM imagem i WHERE i.questao = q.codigo ORDER BY lugar, letra, ordem)) AS imagens
               FROM questao q LEFT JOIN texto_associado t ON t.id = q.texto
               WHERE q.externa LIKE ?""",
            (f"{banca}:%",),
        ):
            existentes[r["impressao"]][(r["resposta"], r["situacao"], r["texto"], r["imagens"] or "")] = r["codigo"]

        for n, ((lida, questoes, faltavam), lugar) in enumerate(zip(aceitas, lugares), 1):
            if n % 100 == 0:
                avisar(0.4 + 0.55 * n / len(aceitas), f"Gravando: {n} de {len(aceitas)} provas")
            if faltavam is None:
                dados = dados_da_prova(lida)
                tipo = lida["gabarito"]["tipo"] if lida["gabarito"]["tipo"] in ("preliminar", "definitivo") else "sem"
                prova = provas.criar(con, dados, tipo, conferida=False, externa=lida["externa"])
                resumo["provas"] += 1
                partes = {}
            else:
                prova = ja[lida["externa"]]
                resumo["completadas"] += 1
                partes = {r[0]: r[1] for r in con.execute("SELECT nome, id FROM parte WHERE prova = ? ORDER BY ordem DESC", (prova,))}
            for q in questoes:
                secao = uma_linha(q.get("secao") or "")
                if secao and secao not in partes:
                    partes[secao] = con.execute(
                        "INSERT INTO parte (prova, nome, ordem) VALUES (?, ?, ?)", (prova, secao[:200], len(partes) + 1)
                    ).lastrowid
            ligacoes = []
            for ordem, (q, (no, _, _)) in enumerate(zip(questoes, lugar), 1):
                if faltavam is not None and q["numero"] not in faltavam:
                    con.execute("UPDATE questao_prova SET ordem = ? WHERE prova = ? AND numero = ?", (ordem, prova, q["numero"]))
                    continue
                texto_id, texto_conteudo = None, ""
                if q.get("texto"):
                    t = lida["textos"][str(q["texto"])]
                    texto_conteudo = limpar(t["conteudo"])
                    nomes = tuple(guardar(i) for i in t["imagens"])
                if texto_conteudo or (q.get("texto") and nomes):  # texto vazio não vale nada
                    chave_texto = (lida["slug"], texto_conteudo, nomes)
                    if chave_texto not in textos_do_concurso:
                        texto_id = con.execute("INSERT INTO texto_associado (conteudo) VALUES (?)", (texto_conteudo,)).lastrowid
                        con.executemany(
                            "INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, ?, 'texto', ?, ?)",
                            [(nome, DESCRICAO_DA_IMAGEM, texto_id, k) for k, nome in enumerate(nomes)],
                        )
                        textos_do_concurso[chave_texto] = texto_id
                    texto_id = textos_do_concurso[chave_texto]
                enunciado = limpar(q["enunciado"])
                alternativas = [limpar(a) for a in q["alternativas"]]
                figuras = [("enunciado", None, k, guardar(i)) for k, i in enumerate(q["imagens"])]
                for letra in sorted(q["imagens_alternativas"]):
                    figuras += [("alternativa", letra, k, guardar(i)) for k, i in enumerate(q["imagens_alternativas"][letra])]
                situacao = "anulada" if q["resposta"] is None else "valida"
                tipo_da_questao = q.get("tipo") or "multipla"
                marca = impressao(tipo_da_questao, enunciado, alternativas)
                assinatura = "\x1f".join(f"{letra or ''}:{nome}" for lugar_, letra, _, nome in
                                         sorted(figuras, key=lambda f: (f[0], f[1] or "", f[2])))  # fmt: skip
                igual = (q["resposta"], situacao, texto_conteudo, assinatura)
                codigo = existentes[marca].get(igual)
                if codigo:
                    resumo["reaproveitadas"] += 1
                else:
                    codigo = con.execute(
                        "INSERT INTO questao (tipo, origem, enunciado, resposta, situacao, no, texto, impressao,"
                        " criada_em, alterada_em, externa) VALUES (?, 'prova', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (tipo_da_questao, enunciado, q["resposta"], situacao, no, texto_id, marca, momento, momento,
                         f"{lida['externa']}#{_chave(q)}"),
                    ).lastrowid  # fmt: skip
                    existentes[marca][igual] = codigo
                    con.executemany(
                        "INSERT INTO alternativa (questao, letra, texto) VALUES (?, ?, ?)",
                        [(codigo, letra, a) for letra, a in zip(LETRAS, alternativas)],
                    )
                    con.executemany(
                        "INSERT INTO imagem (arquivo, descricao, lugar, questao, letra, ordem) VALUES (?, ?, ?, ?, ?, ?)",
                        [(nome, DESCRICAO_DA_IMAGEM, lugar_, codigo, letra, k) for lugar_, letra, k, nome in figuras],
                    )
                    resumo["questoes"] += 1
                    if no is None:
                        resumo["na_fila"] += 1
                    elif modelo.pai.get(no) is None:
                        resumo["so_materia"] += 1
                    else:
                        resumo["classificadas"] += 1
                ligacoes.append((prova, codigo, partes.get(uma_linha(q.get("secao") or "")), q["numero"], ordem))
            con.executemany(
                "INSERT OR IGNORE INTO questao_prova (prova, questao, parte, numero, ordem) VALUES (?, ?, ?, ?, ?)",
                ligacoes,
            )
        resumo["imagens"] = len(set(guardadas.values()))
        avisar(0.96, "Arrumando a fila")
        referencias.refazer_tudo(con)
    avisar(1, "Pronto")
    return resumo, relatorio


# Atualizar as provas que já estão nos dados

PARECIDO = 0.6  # quanto o texto lido de novo precisa lembrar o que está nos dados (0 a 1)
_MARCA = re.compile(r"\[figura \d+\]")


def _sem_marcas(enunciado, alternativas):
    texto = " ".join([enunciado, *alternativas])
    return re.sub(r"\s+", " ", _MARCA.sub(" ", texto)).strip().lower()


def atualizar_figuras(con, pasta, fontes, banca="fgv", avisar=_calado):
    """Provas da banca que já estão nos dados: a questão em que a leitura nova achou mais figuras
    passa a ter a leitura nova (enunciado, alternativas e figuras).

    Só muda a questão que está como veio da banca (você não a mudou no programa) e que é a mesma da
    leitura nova: mesma resposta, mesmo número de alternativas, texto associado nos dois ou em
    nenhum, e texto parecido. Matéria, respostas suas, anotações e comentários ficam. A data de
    mudança da questão fica a mesma: ela continua marcando só as mudanças feitas por você.
    """
    arquivos_lidos = lidas(fontes, banca)
    if not arquivos_lidos:
        raise ErroDeUso(
            "Não achei provas lidas desta banca.",
            preservado="Nada mudou.",
            fazer="Rode antes a leitura (programa.ler_provas).",
            codigo="bancas",
        )
    prova_de = {externa: pid for pid, externa in con.execute("SELECT id, externa FROM prova WHERE externa LIKE ?", (f"{banca}:%",))}
    resumo = {"provas": 0, "questoes": 0, "imagens": 0, "mudadas_por_voce": 0, "diferentes": 0}
    relatorio = []
    mudancas, vistas = [], set()
    for n, caminho in enumerate(arquivos_lidos, 1):
        if n % 200 == 0:
            avisar(0.6 * n / len(arquivos_lidos), f"Comparando: {n} de {len(arquivos_lidos)} provas")
        lida = abrir(caminho)
        prova = prova_de.get(lida["externa"])
        if prova is None:
            continue
        aceitas, _ = conferir(lida)
        ligadas = {str(numero): codigo for codigo, numero in con.execute("SELECT questao, numero FROM questao_prova WHERE prova = ?", (prova,))}
        mudou_a_prova = False
        for q in aceitas:
            novas = len(q["imagens"]) + sum(len(v) for v in q["imagens_alternativas"].values())
            codigo = ligadas.get(_chave(q))
            if not novas or codigo is None or codigo in vistas:
                continue
            atual = con.execute(
                """SELECT q.*, (SELECT count(*) FROM imagem i WHERE i.questao = q.codigo AND i.lugar IN ('enunciado', 'alternativa'))
                   AS figuras FROM questao q WHERE codigo = ?""", (codigo,)).fetchone()  # fmt: skip
            if atual["figuras"] >= novas or not (atual["externa"] or "").startswith(f"{banca}:"):
                continue
            vistas.add(codigo)
            alternativas_atuais = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
            enunciado = limpar(q["enunciado"])
            alternativas = [limpar(a) for a in q["alternativas"]]
            if atual["alterada_em"] != atual["criada_em"]:
                resumo["mudadas_por_voce"] += 1
                relatorio.append((lida["arquivo"], [f"questão {_chave(q)}: você mudou a questão; ficou como está"]))
                continue
            parecido = SequenceMatcher(None, _sem_marcas(atual["enunciado"], alternativas_atuais),
                                       _sem_marcas(enunciado, alternativas), autojunk=False).ratio()  # fmt: skip
            if (atual["resposta"] != q["resposta"] or len(alternativas_atuais) != len(alternativas)
                    or bool(atual["texto"]) != bool(q.get("texto")) or parecido < PARECIDO):  # fmt: skip
                resumo["diferentes"] += 1
                relatorio.append((lida["arquivo"], [f"questão {_chave(q)}: a leitura nova não parece a mesma questão; ficou como está"]))
                continue
            figuras = [("enunciado", None, k, i) for k, i in enumerate(q["imagens"])]
            for letra in sorted(q["imagens_alternativas"]):
                figuras += [("alternativa", letra, k, i) for k, i in enumerate(q["imagens_alternativas"][letra])]
            mudancas.append((codigo, enunciado, alternativas, figuras))
            mudou_a_prova = True
        resumo["provas"] += mudou_a_prova

    imagens_da_banca = Path(fontes) / banca / "lidas" / "imagens"
    guardadas = {}
    avisar(0.7, "Gravando")
    with gravacao(con):
        for codigo, enunciado, alternativas, figuras in mudancas:
            for _, _, _, nome in figuras:
                if nome not in guardadas:
                    guardadas[nome] = arquivos.guardar_imagem(pasta, (imagens_da_banca / nome).read_bytes())
            con.execute("DELETE FROM imagem WHERE questao = ? AND lugar IN ('enunciado', 'alternativa')", (codigo,))
            con.executemany(
                "INSERT INTO imagem (arquivo, descricao, lugar, questao, letra, ordem) VALUES (?, ?, ?, ?, ?, ?)",
                [(guardadas[nome], DESCRICAO_DA_IMAGEM, lugar, codigo, letra, k) for lugar, letra, k, nome in figuras],
            )
            con.executemany("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?",
                            [(a, codigo, letra) for letra, a in zip(LETRAS, alternativas)])  # fmt: skip
            con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?",
                        (enunciado, impressao("multipla", enunciado, alternativas), codigo))  # fmt: skip
            resumo["questoes"] += 1
            resumo["imagens"] += len(figuras)
    avisar(1, "Pronto")
    return resumo, relatorio


def escrever_relatorio(destino, resumo, relatorio):
    """Relatório em texto simples: o que entrou e, prova por prova, o que ficou de fora e por quê."""
    linhas = ["Resumo:"] + [f"  {k}: {v}" for k, v in resumo.items()] + ["", "Provas com algum problema:"]
    for arquivo, problemas in relatorio:
        linhas.append(f"- {arquivo}")
        linhas += [f"    {p}" for p in problemas]
    Path(destino).write_text("\n".join(linhas) + "\n", encoding="utf8")
