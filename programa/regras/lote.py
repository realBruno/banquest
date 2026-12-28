"""Importar várias provas de uma vez (PLANO.md, etapa 8, parte 2; fora da especificação).

O lote recebe os PDFs escolhidos, separa as provas dos gabaritos pelo conteúdo, forma os pares pelo
nome do arquivo e sugere os dados da prova pela capa. O usuário completa o que falta numa tabela só.
Ao ler, cada prova vira um rascunho de importação comum, com a conferência de sempre: nada é gravado
sem a confirmação dele (critério 6). Um arquivo com problema não segura os outros (critério 5).

Pares pelo nome: prova e gabarito baixados da mesma página começam com o mesmo código
("0a1b2c3d-prova.pdf" e "0a1b2c3d-gabarito.pdf") ou com o mesmo endereço, até o ano
("advogado-ceal-fcc-2005-prova.pdf"). Sem isso, vale o resto do nome sem as palavras "prova" e
"gabarito" ("prova1.pdf" e "gab1.pdf"), dentro da mesma pasta.

O lote fica guardado nos dados (uma linha da tabela de preferências), para sobreviver a fechar a tela.
Só existe um lote por vez.
"""

import contextlib
import json
import re
import sqlite3
from collections import Counter

from programa.regras import arquivos, importacao, leitor, parecidas, provas
from programa.regras.banco import gravacao
from programa.regras.erros import Cancelada, ErroDeUso
from programa.regras.texto import chave, uma_linha

CHAVE = "lote.importacao"
CAMPOS = ("nome", "orgao", "cargo", "banca", "ano")
LIMITE_DE_ARQUIVOS = 400


# O lote guardado


def _vazio():
    return {"arquivos": [], "proximo": 1}


def _carregar(con):
    linha = con.execute("SELECT valor FROM preferencia WHERE chave = ?", (CHAVE,)).fetchone()
    return json.loads(linha[0]) if linha else _vazio()


def _salvar(con, lote):
    con.execute(
        "INSERT INTO preferencia (chave, valor) VALUES (?, ?) ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor",
        (CHAVE, json.dumps(lote, ensure_ascii=False)),
    )


def _mudar(con, funcao):
    """Lê, muda e guarda o lote numa transação só: a leitura em segundo plano e a tela não se atropelam."""
    with gravacao(con):
        lote = _carregar(con)
        resultado = funcao(lote)
        _salvar(con, lote)
    return resultado


def em_uso(con):
    """Os arquivos que o lote guarda, para a limpeza de sobras não apagar."""
    try:
        return {a["arquivo"] for a in _carregar(con)["arquivos"] if a.get("arquivo")}
    except Exception:
        return set()


def _arquivo(lote, numero):
    achado = next((a for a in lote["arquivos"] if a["id"] == numero), None)
    if not achado:
        raise ErroDeUso("Este arquivo não está mais no lote.", fazer="Atualize a tela.", codigo="sem_arquivo")
    return achado


# Nome do arquivo


def _base(nome):
    return re.sub(r"\.pdf$", "", (nome or "").strip().lower())


_PALAVRAS_DO_PAPEL = re.compile(r"provas?|cadernos?|gabaritos?|gab|definitivos?|preliminar(es)?|tipo|folha|[^a-z0-9]")


def chaves_do_nome(nome):
    """As chaves de par que o nome pode ter: {"endereco", "codigo", "resto"} (as que existirem)."""
    base = _base(nome)
    saida = {}
    m = re.match(r"^(.+?-(?:19|20)\d{2})-", base)
    if m:
        saida["endereco"] = m[1]
    m = re.match(r"^([0-9a-z]{8})-", base)
    if m:
        saida["codigo"] = m[1]
    resto = _PALAVRAS_DO_PAPEL.sub("", base)
    if resto:
        saida["resto"] = resto
    return saida


def papel_pelo_nome(nome):
    base = _base(nome)
    if re.search(r"(^|[^a-z])gab|gabarito", base):
        return "gabarito"
    return "prova"


def codigos_do_caderno(nome, capa_texto=""):
    """"prova_a07_tipo_001" → ["a07"]; na capa, "Caderno de Prova 'N01'" → ["n01"]."""
    base = _base(nome)
    for prefixo in chaves_do_nome(nome).get("codigo", ""), chaves_do_nome(nome).get("endereco", ""):
        if prefixo and base.startswith(prefixo):
            base = base[len(prefixo):]
            break
    achados = re.findall(r"(?<![a-z0-9])([a-z]{1,3}\d{1,3})(?![0-9])", base)
    achados += re.findall(r"prova[_\s-]+(\d{2,3})(?![0-9])", base)  # "prova_01_tipo_001"
    achados += re.findall(r"modelo[_\s-]*(?:prova[_\s-]*)?([a-z])(?![a-z0-9])", base)  # "cp_modelo_prova_b"
    achados += [m.lower() for m in re.findall(r"caderno de prova\s*['’‘\"]?\s*([A-Za-z]{1,3}\d{1,3})", capa_texto, re.I)]
    return list(dict.fromkeys(a for a in achados if not re.fullmatch(r"(tipo|tp)\d*", a)))


def tipo_do_nome(nome):
    m = re.search(r"tipo[_\s-]*0*(\d)", _base(nome))
    return m[1] if m else ""


# Conteúdo


def _texto(documento, paginas=None):
    return "\n".join(documento[k].get_text() for k in range(min(len(documento), paginas or len(documento))))


def papel_pelo_conteudo(conteudo):
    """"gabarito", "prova" ou None (sem texto para decidir). Gabarito: poucas páginas, muitas respostas
    e quase nenhuma alternativa "(A)"."""
    documento = leitor.abrir(conteudo)
    texto = leitor.sem_marca_do_site(_texto(documento))
    respostas = sum(v["respostas"] for v in leitor.ler_gabarito(conteudo))
    alternativas = len(re.findall(r"(?m)^\s*\(?[A-Ea-e]\s*[).]", texto))
    if respostas >= 10 and alternativas < respostas / 2:
        return "gabarito"
    if alternativas < 5 or len(re.findall(r"[^\W\d_]", texto)) < max(100, 30 * len(documento)):
        return None  # sem respostas e sem alternativas para decidir (texto estranho, prova de certo ou errado): vale o nome
    return "prova"


_MESES = r"(?:jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-zç]*"
_INSTITUICAO = re.compile(
    r"\b(tribunal|defensoria|minist[ée]rio|prefeitura|secretaria|assembleia|c[âa]mara|companhia|universidade|ag[êe]ncia"
    r"|banco|departamento|pol[íi]cia|conselho|funda[çc][ãa]o|instituto|empresa|governo|procuradoria|metr[ôo]|caixa"
    r"|superintend[êe]ncia|controladoria|autarquia|servi[çc]o|munic[íi]pio|estado|hospital|corpo de bombeiros)\b",
    re.I,
)
_BANCA = re.compile(r"funda[çc][ãa]o carlos chagas|cebraspe|cespe|funda[çc][ãa]o getulio vargas|vunesp|cesgranrio", re.I)
_LIGACOES = {"de", "da", "do", "das", "dos", "e", "em", "para", "a", "o", "na", "no"}
_SIGLA = re.compile(r"^[A-Z]{2,5}(/[A-Z]{2})?$")


def _titulo(texto):
    """"DEFENSORIA PÚBLICA DO ESTADO DE SÃO PAULO" → "Defensoria Pública do Estado de São Paulo"."""
    palavras = []
    for k, p in enumerate(texto.split()):
        if p.lower() not in _LIGACOES and (re.fullmatch(r"[A-Z]{2}(/[A-Z]{2})?", p) or re.fullmatch(r"([A-Z]\.){2,}", p)):
            palavras.append(p)  # "SP", "S.A."
        elif k and p.lower() in _LIGACOES:
            palavras.append(p.lower())
        else:
            palavras.append(p[:1].upper() + p[1:].lower())
    return " ".join(palavras)


def _so_maiusculas(linha):
    letras = re.findall(r"[^\W\d_]", linha)
    return len(letras) >= 4 and all(c.isupper() for c in letras)


_DA_CAPA = re.compile(
    r"^(n[º°o]?\s*d[oe]|assinatura|nome d|concurso|conhecimentos|reda[çc][ãa]o|discursiva|p\s?r\s?o\s?v\s?a\b|provas?\b"
    r"|instru|voc[êe]|aten[çc]|verifique|col[ée]gio|sala\b|ordem\b|objetiva|caderno|tipo\b|www\.|marque|leia|n[ãa]o\b"
    r"|use\b|a dura|boa prova|cargo\b|n[ií]vel|turno|manh[ãa]|tarde|data\b|hor[áa]rio|inscri|documento|candidato|caso\b"
    r"|l[íi]ngua|matem[áa]tica|racioc[íi]nio|no[çc][õo]es|legisla[çc][ãa]o|atualidades|-|\(|\d)",
    re.I,
)


def capa(conteudo):
    """O que a capa da prova sugere: {"orgao", "cargo", "ano", "texto"} (o que achar)."""
    documento = leitor.abrir(conteudo)
    texto = _texto(documento, 2)
    def linhas_da(k):
        return [re.sub(r"\s+", " ", l).strip() for l in leitor.sem_marca_do_site(documento[k].get_text()).splitlines() if l.strip()]

    sem_numero = lambda l: re.sub(r"\d+", "", chave(l))  # noqa: E731
    # Cabeçalho e rodapé que se repetem nas páginas seguintes não são da capa.
    repetidas = {sem_numero(l) for k in range(1, min(len(documento), 4)) for l in linhas_da(k)}
    linhas = [l for l in linhas_da(0) if sem_numero(l) not in repetidas]
    saida = {"texto": "\n".join(linhas[:60])}
    m = re.search(rf"\b{_MESES}\s*/\s*((?:19|20)\d{{2}})\b", texto, re.I)
    if m:
        saida["ano"] = m[1]
    else:
        anos = Counter(re.findall(r"\b(19[89]\d|20[0-4]\d)\b", "\n".join(linhas)))
        if anos:
            saida["ano"] = anos.most_common(1)[0][0]
    # Órgão: o bloco de linhas em maiúsculas que cita uma instituição.
    blocos, atual = [], []
    for l in linhas[:40]:
        if _so_maiusculas(l) and not _DA_CAPA.match(l):
            atual.append(l)
        elif atual:
            blocos.append(atual)
            atual = []
    if atual:
        blocos.append(atual)
    orgao = next((" ".join(b) for b in blocos if _INSTITUICAO.search(" ".join(b)) and not _BANCA.search(" ".join(b))), "")
    if orgao:
        saida["orgao"] = _titulo(orgao)
    # Cargo: as linhas com letra minúscula que sobram perto do órgão ("Agente da Fiscalização Financeira",
    # "Informática - Redes, Telecomunicações e Segurança").
    cargo = []
    eh_capa = any(re.search(r"instru[çc][õo]es|caderno|concurso|inscri[çc][ãa]o", l, re.I) for l in linhas[:40])
    for l in linhas[:40] if eh_capa else []:
        if _BANCA.search(l) or re.search(r"diversos cargos|concursos p[úu]blicos", l, re.I):
            continue
        if _so_maiusculas(l) or _DA_CAPA.match(l) or re.search(rf"^{_MESES}\s*/", l, re.I) or len(l) > 90 or l.endswith((".", ":", ";")):
            if cargo:
                break
            continue
        if re.match(r"^[A-ZÁÉÍÓÚÂÊÔÃÕÇ]", l) and len(re.findall(r"[^\W\d_]", l)) >= 4:
            cargo.append(l)
            if len(cargo) == 2:
                break
    if cargo:
        saida["cargo"] = " – ".join(cargo)
    return saida


def _cargo_da_versao(nome):
    """"A01 - AGENTE DE DEFENSORIA PÚBLICA - ADMINISTRADOR · Tipo 1" → "Agente de Defensoria Pública - Administrador"."""
    cargo = nome.split(" · ")[0]
    cargo = re.sub(r"^(?:[A-Za-z]{1,3}\d{0,3}|\d{1,3})\s*[-–:]\s*", "", cargo).strip()
    if not cargo or re.fullmatch(r"(tipo|gabarito)\b.*", cargo, re.I):
        return ""
    return _titulo(cargo) if cargo.upper() == cargo else cargo


def _palavras(texto):
    return {p for p in re.findall(r"[a-z]{3,}", chave(texto).replace("_", " ")) if p not in ("tipo", "gabarito", "prova", "folha", "pdf")}


def palavras_do_nome(nome):
    base = _base(nome)
    for prefixo in (chaves_do_nome(nome).get("codigo", ""), chaves_do_nome(nome).get("endereco", "")):
        if prefixo and base.startswith(prefixo):
            base = base[len(prefixo):]
            break
    return _palavras(base)


def escolher_versao(versoes, codigos, tipo="", palavras=()):
    """O índice da versão do gabarito que cita o código do caderno da prova (e o tipo, se houver mais de
    uma). Gabarito de uma versão só: ela. Sem certeza: None, e a escolha fica para o usuário."""
    if not versoes:
        return None
    def cita(versao, codigo):
        # Código curto ("b", "01") só vale no começo do nome da versão: "B - AGENTE ...", "01 - ADVOGADO".
        if len(codigo) <= 2 or codigo.isdigit():
            return re.match(rf"0*{re.escape(codigo.lstrip('0') or '0')}\s*[-–:]", chave(versao)) is not None if codigo.isdigit() else re.match(rf"{re.escape(codigo)}\s*[-–:]", chave(versao)) is not None
        return re.search(rf"(?<![a-z0-9]){re.escape(codigo)}(?![a-z0-9])", chave(versao)) is not None

    candidatas = [k for k, v in enumerate(versoes) if any(cita(v, c) for c in codigos)]
    if not candidatas and palavras:
        # Sem código no nome: a versão cujo cargo tem todas as palavras no nome do arquivo
        # ("agente_de_combate_as_endemias.pdf" e "B03 - AGENTE DE COMBATE ÀS ENDEMIAS").
        cabem = [(len(v), k) for k, nome in enumerate(versoes) if (v := _palavras(_cargo_da_versao(nome))) and v <= set(palavras)]
        maior = max((n for n, _ in cabem), default=0)
        candidatas = [k for n, k in cabem if n == maior]
    if not candidatas and tipo:
        candidatas = [k for k, v in enumerate(versoes) if re.search(rf"\btipo\s*0*{tipo}\b", v, re.I)]
    if len(candidatas) > 1 and tipo:
        com_tipo = [k for k in candidatas if re.search(rf"\btipo\s*0*{tipo}\b", versoes[k], re.I)]
        candidatas = com_tipo or candidatas
    if len(candidatas) == 1:
        return candidatas[0]
    if not candidatas and len(versoes) == 1:
        return 0
    return None


# Montar o lote


def acrescentar(con, pasta, conteudo, nome, origem=""):
    """Põe um PDF no lote e refaz os pares. `origem` é a pasta de onde veio ("FCC/2015"), quando houver."""
    nome = uma_linha(nome)[:200] or "arquivo.pdf"
    origem = uma_linha(origem)[:200]
    novo = {"nome": nome, "origem": origem, "tamanho": len(conteudo)}
    try:
        exame = leitor.examinar(conteudo)
        novo.update(paginas=exame["paginas"], legivel=exame["legivel"])
        papel = papel_pelo_conteudo(conteudo)
        novo["papel"] = papel or papel_pelo_nome(nome)
        if novo["papel"] == "gabarito":
            novo["versoes"] = [v["nome"] for v in leitor.ler_gabarito(conteudo)]
        elif exame["legivel"]:
            achado = capa(conteudo)
            novo["capa"] = {c: achado[c] for c in ("orgao", "cargo", "ano") if achado.get(c)}
            novo["codigos"] = codigos_do_caderno(nome, achado["texto"])
        else:
            novo["codigos"] = codigos_do_caderno(nome)
        novo["arquivo"] = arquivos.guardar(pasta, conteudo, "pdf")
        if novo["papel"] == "prova":
            novo["assinatura"] = _assinatura(conteudo)  # gabarito pode vir igual para várias provas
    except ErroDeUso as erro:
        novo.update(papel="defeito", motivo=erro.houve)

    def juntar(lote):
        igual = next((a for a in lote["arquivos"] if novo.get("arquivo") and (a.get("arquivo") == novo["arquivo"]
                      or (novo.get("assinatura") and a.get("assinatura") == novo["assinatura"]))), None)  # fmt: skip
        if igual:
            return {"repetido": True, "igual_a": igual["nome"]}
        if len(lote["arquivos"]) >= LIMITE_DE_ARQUIVOS:
            raise ErroDeUso(f"O lote já tem {LIMITE_DE_ARQUIVOS} arquivos.", fazer="Leia estes antes de escolher mais.", codigo="lote_cheio")
        novo["id"] = lote["proximo"]
        lote["proximo"] += 1
        lote["arquivos"].append(novo)
        _parear(lote)
        return {"repetido": False, "id": novo["id"]}

    return _mudar(con, juntar)


def _assinatura(conteudo):
    """O texto do PDF sem a marca do site: o mesmo arquivo baixado duas vezes tem a mesma assinatura. O texto é o que veio no
    arquivo, e não o consertado: quando o conserto melhora, a prova que já está no programa continua a ser a mesma."""
    import hashlib

    documento = leitor.abrir(conteudo, como_veio=True)
    texto = re.sub(r"\s+", " ", leitor.sem_marca_do_site(_texto(documento))).strip()
    if len(texto) < 200:
        return None  # PDF só de imagem: não dá para comparar pelo texto
    return hashlib.sha256(texto.encode()).hexdigest()[:24]


def _parear(lote):
    """Liga cada prova ao gabarito do mesmo par, sem mexer nas escolhas feitas à mão nem nas já lidas."""
    validos = [a for a in lote["arquivos"] if a["papel"] in ("prova", "gabarito")]
    soltas = [a for a in validos if a["papel"] == "prova" and not a.get("a_mao") and not a.get("importacao")]
    for a in soltas:
        a.pop("gabarito", None)
    gabaritos = [a for a in validos if a["papel"] == "gabarito"]
    for tipo in ("endereco", "codigo", "resto"):
        for prova in soltas:
            if prova.get("gabarito"):
                continue
            minha = chaves_do_nome(prova["nome"]).get(tipo)
            if not minha:
                continue
            iguais = [g for g in gabaritos if chaves_do_nome(g["nome"]).get(tipo) == minha
                      and (tipo != "resto" or g.get("origem") == prova.get("origem"))]  # fmt: skip
            if tipo == "codigo" and any(chaves_do_nome(g["nome"]).get("endereco") for g in iguais) and chaves_do_nome(prova["nome"]).get("endereco"):
                continue  # "advogado-..." começa com 8 letras e um traço, mas é endereço
            if not iguais:
                continue
            definitivos = [g for g in iguais if re.search(r"definitiv", g["nome"], re.I)]
            escolhido = (definitivos or iguais)[0]
            prova["gabarito"] = escolhido["id"]
    for prova in soltas:
        g = next((x for x in gabaritos if x["id"] == prova.get("gabarito")), None)
        prova["versao"] = escolher_versao(g.get("versoes", []), prova.get("codigos", []), tipo_do_nome(prova["nome"]), palavras_do_nome(prova["nome"])) if g else None
        if g:
            prova["situacao_do_gabarito"] = "preliminar" if re.search(r"prelim", g["nome"], re.I) else "definitivo"


def _sugeridos(con, prova, lote, bancas):
    """Os dados da prova que o lote sugere: a versão do gabarito dá o cargo; a capa, o órgão e o ano; a pasta
    ou o endereço, a banca."""
    capa_ = prova.get("capa", {})
    dados = {c: capa_.get(c, "") for c in CAMPOS}
    g = next((x for x in lote["arquivos"] if x["id"] == prova.get("gabarito")), None)
    if g and prova.get("versao") is not None and prova["versao"] < len(g.get("versoes", [])):
        dados["cargo"] = _cargo_da_versao(g["versoes"][prova["versao"]]) or dados["cargo"]
    endereco = chaves_do_nome(prova["nome"]).get("endereco", "")
    m = re.search(r"-([a-z0-9]+)-((?:19|20)\d{2})$", endereco)
    if m and not dados["ano"]:
        dados["ano"] = m[2]
    pasta = (prova.get("origem") or "").split("/")[0]
    conhecida = {chave(b): b for b in bancas}
    for candidata in (pasta, m[1] if m else ""):
        if candidata:
            dados["banca"] = conhecida.get(chave(candidata), candidata.upper() if len(candidata) <= 6 else candidata)
            break
    return dados


def sigla(orgao):
    """"Tribunal de Contas do Estado de São Paulo" → "TCESP"; "Companhia ... - Metrô" → "Metrô";
    "Petróleo Brasileiro S.A. (Petrobras)" → "Petrobras"."""
    m = re.search(r"\(([^)]{2,20})\)\s*$", orgao) or re.search(r"\s[-–]\s*([^-–]{2,20})$", orgao)
    if m:
        return m[1].strip()
    palavras = [p for p in re.split(r"[\s-]+", orgao) if p and p.lower() not in _LIGACOES]
    return "".join(p[0].upper() for p in palavras if p[0].isalpha())[:8]


def _nome_sugerido(dados):
    if not (dados["orgao"] and dados["ano"] and dados["cargo"]):
        return ""
    return f"{sigla(dados['orgao'])} {dados['ano']} – {dados['cargo']}"


def _dados(con, prova, lote, bancas, mais_no_cargo=""):
    sugeridos = _sugeridos(con, prova, lote, bancas)
    editados = prova.get("dados") or {}
    if mais_no_cargo and "cargo" not in editados and sugeridos["cargo"]:
        sugeridos["cargo"] += mais_no_cargo
    if "nome" not in editados:
        sugeridos["nome"] = _nome_sugerido({c: str(editados.get(c, sugeridos[c]) or "").strip() for c in CAMPOS})
    return {c: str(editados.get(c, sugeridos[c]) or "").strip() for c in CAMPOS}


def _chave(dados):
    try:
        return provas.chave_da_prova(provas.conferir_dados(dados))
    except ErroDeUso:
        return None


def _codigo_da_versao(prova, lote):
    """"E05 - tipo 1" → "E05": o código do caderno, quando o nome do arquivo não traz."""
    g = next((x for x in lote["arquivos"] if x["id"] == prova.get("gabarito")), None)
    if not g or prova.get("versao") is None or prova["versao"] >= len(g.get("versoes", [])):
        return ""
    m = re.match(r"([A-Za-z]{1,3}\d{1,3})\s*[-–:]", g["versoes"][prova["versao"]])
    return m[1] if m else ""


def dados_do_lote(con, lote):
    """{arquivo: dados} de cada prova. Duas provas diferentes com os mesmos dados sugeridos (o mesmo cargo em
    dois cadernos) ganham o código do caderno no cargo: "Psicólogo (R03)"."""
    bancas = [r[0] for r in con.execute("SELECT DISTINCT banca FROM prova WHERE banca <> ''")]
    da_prova = [a for a in lote["arquivos"] if a["papel"] == "prova"]
    saida = {a["id"]: _dados(con, a, lote, bancas) for a in da_prova}
    vezes = Counter(c for a in da_prova if not a.get("importacao") and (c := _chave(saida[a["id"]])))
    for a in da_prova:
        if a.get("importacao") or vezes.get(_chave(saida[a["id"]]), 0) < 2:
            continue
        codigo = (a.get("codigos") or [""])[0] or _codigo_da_versao(a, lote)
        if codigo:
            saida[a["id"]] = _dados(con, a, lote, bancas, f" ({codigo.upper()})")
    return saida


# A tabela


def vista(con):
    lote = _carregar(con)
    bancas = [r[0] for r in con.execute("SELECT DISTINCT banca FROM prova WHERE banca <> ''")]
    todos = dados_do_lote(con, lote)
    gabaritos = {a["id"]: a for a in lote["arquivos"] if a["papel"] == "gabarito"}
    usados = set()
    linhas, chaves_no_lote = [], Counter()
    for a in lote["arquivos"]:
        if a["papel"] != "prova":
            continue
        dados = todos[a["id"]]
        g = gabaritos.get(a.get("gabarito"))
        if g:
            usados.add(g["id"])
        linha = {
            "id": a["id"], "nome": a["nome"], "origem": a.get("origem", ""), "paginas": a.get("paginas"),
            "legivel": a.get("legivel", False), "dados": dados, "gabarito": g and {"id": g["id"], "nome": g["nome"], "versoes": g.get("versoes", [])},
            "versao": a.get("versao"), "situacao_do_gabarito": a.get("situacao_do_gabarito", "definitivo"),
            "outra": bool(a.get("outra")), "importacao": a.get("importacao"), "resultado": a.get("resultado"),
        }  # fmt: skip
        linha.update(_situacao(con, linha))
        if linha["situacao"] in ("falta", "pronta_para_ler", "ja_existe") and (c := _chave(dados)):
            chaves_no_lote[c] += 1
            linha["_chave"] = c
        linhas.append(linha)
    for linha in linhas:
        if chaves_no_lote.get(linha.pop("_chave", None), 0) > 1 and linha["situacao"] == "pronta_para_ler":
            linha["situacao"], linha["motivo"] = "repetida_no_lote", "Outra prova do lote tem os mesmos dados. Mude o cargo de uma delas."
    contas = Counter(l["situacao"] for l in linhas)
    return {
        "provas": linhas,
        "gabaritos": [{"id": g["id"], "nome": g["nome"], "versoes": g.get("versoes", []), "usado": g["id"] in usados} for g in gabaritos.values()],
        "defeituosos": [{"id": a["id"], "nome": a["nome"], "motivo": a.get("motivo", "")} for a in lote["arquivos"] if a["papel"] == "defeito"],
        "contas": dict(contas),
        "arquivos": len(lote["arquivos"]),
        "lendo": bool(lote.get("lendo")),
        "bancas": bancas,
    }


def _situacao(con, linha):
    """Antes de ler: falta (dados), ja_existe, pronta_para_ler. Depois: sem_texto, erro, pronta, com_duvida,
    sem_gabarito, gravada, descartada."""
    imp = linha["importacao"]
    resultado = linha["resultado"] or {}
    if imp:
        existe = con.execute("SELECT destino FROM importacao WHERE id = ?", (imp,)).fetchone()
        if not existe:
            if n := resultado.get("nada_falta"):
                return {"situacao": "nada_falta", "prova": n, "motivo": resultado.get("nome_da_prova", "")}
            # Gravada pela lista, o número da prova fica na linha; gravada pela conferência, acha-se pelos dados.
            if n := resultado.get("prova"):
                p = con.execute("SELECT excluida_em FROM prova WHERE id = ?", (n,)).fetchone()
                if p and not p[0]:
                    return {"situacao": "gravada", "prova": n}
            gravada = provas.iguais(con, linha["dados"]) if all(linha["dados"].values()) else []
            if gravada and not gravada[0]["excluida_em"]:
                return {"situacao": "gravada", "prova": gravada[0]["id"]}
            return {"situacao": "descartada"}
        if resultado.get("codigo") == "sem_texto":
            return {"situacao": "sem_texto", "motivo": resultado.get("houve", "")}
        if resultado.get("codigo"):
            return {"situacao": "erro", "motivo": resultado.get("houve", "")}
        s = importacao.situacao(con, imp)
        conta = {"prontas": s["contas"]["pronta"], "com_duvida": s["contas"]["duvida"], "incompletas": s["contas"]["incompleta"],
                 "total": s["total"], "faltando": s["faltando"][:20], "confirmadas": s["confirmadas"]}  # fmt: skip
        mais = {}
        if existe[0]:  # completa uma prova que já existe
            destino = con.execute("SELECT nome FROM prova WHERE id = ?", (existe[0],)).fetchone()
            mais["completa"] = {"prova": existe[0], "nome": destino[0] if destino else ""}
        elif (p := resultado.get("parecida")) and con.execute(
            "SELECT 1 FROM prova WHERE id = ? AND excluida_em IS NULL", (p["prova"],)
        ).fetchone():
            return {"situacao": "parece_existir", "parecida": p, "leitura": conta}
        if not resultado.get("gabarito") and not existe[0]:
            return {"situacao": "sem_gabarito", "leitura": conta, "motivo": resultado.get("aviso_do_gabarito", ""), **mais}
        if conta["com_duvida"] or conta["incompletas"] or conta["faltando"]:
            return {"situacao": "com_duvida", "leitura": conta, **mais}
        return {"situacao": "pronta", "leitura": conta, **mais}
    if resultado.get("codigo"):
        return {"situacao": "erro", "motivo": resultado.get("houve", "")}
    faltam = [c for c in CAMPOS if not linha["dados"][c]]
    if faltam:
        return {"situacao": "falta", "faltam": faltam}
    try:
        existentes = provas.iguais(con, linha["dados"])
    except ErroDeUso as erro:
        return {"situacao": "falta", "faltam": erro.extra.get("campos", []) or ["ano"], "motivo": erro.houve}
    if existentes and not linha["outra"]:
        return {"situacao": "ja_existe", "existentes": existentes[:3]}
    return {"situacao": "pronta_para_ler"}


def editar(con, numero, mudancas):
    """Muda uma linha da tabela: dados, gabarito, versão, situação do gabarito, "outra" ou o papel do arquivo."""
    if not isinstance(mudancas, dict):
        raise ErroDeUso("Nada para mudar.", codigo="mudancas")

    def mudar(lote):
        if lote.get("lendo"):
            raise ErroDeUso("O lote está sendo lido.", fazer="Espere terminar para mudar.", codigo="lendo")
        a = _arquivo(lote, numero)
        if a.get("importacao"):
            raise ErroDeUso("Esta prova já foi lida.", fazer="Mude os dados na conferência dela.", codigo="lida")
        if "papel" in mudancas:
            if mudancas["papel"] not in ("prova", "gabarito") or a["papel"] == "defeito":
                raise ErroDeUso("Este tipo de arquivo não existe.", codigo="papel")
            a["papel"] = mudancas["papel"]
            for b in lote["arquivos"]:
                if b.get("gabarito") == a["id"]:
                    b.pop("gabarito", None)
                    b["versao"] = None
                    b.pop("a_mao", None)
            if a["papel"] == "gabarito":
                a.setdefault("versoes", [])
            _parear(lote)
            return
        if a["papel"] != "prova":
            raise ErroDeUso("Este arquivo não é uma prova.", codigo="papel")
        if isinstance(mudancas.get("dados"), dict):
            dados = a.setdefault("dados", {})
            for c, v in mudancas["dados"].items():
                if c in CAMPOS:
                    dados[c] = uma_linha(v)[:200]
        if "gabarito" in mudancas:
            g = mudancas["gabarito"]
            if g is not None and not any(b["id"] == g and b["papel"] == "gabarito" for b in lote["arquivos"]):
                raise ErroDeUso("Este gabarito não está no lote.", codigo="gabarito")
            a["gabarito"], a["a_mao"] = g, True
            gab = next((b for b in lote["arquivos"] if b["id"] == g), None)
            a["versao"] = escolher_versao(gab.get("versoes", []), a.get("codigos", []), tipo_do_nome(a["nome"]), palavras_do_nome(a["nome"])) if gab else None
        if "versao" in mudancas:
            v = mudancas["versao"]
            gab = next((b for b in lote["arquivos"] if b["id"] == a.get("gabarito")), None)
            if v is not None and not (gab and isinstance(v, int) and 0 <= v < len(gab.get("versoes", []))):
                raise ErroDeUso("Esta versão do gabarito não existe.", codigo="versao")
            a["versao"], a["a_mao"] = v, True
        if mudancas.get("situacao_do_gabarito") in ("preliminar", "definitivo"):
            a["situacao_do_gabarito"] = mudancas["situacao_do_gabarito"]
        if "outra" in mudancas:
            a["outra"] = bool(mudancas["outra"])
        a.pop("resultado", None)

    _mudar(con, mudar)
    return vista(con)


def mudar_papel(con, pasta, numero, papel):
    """Prova que era gabarito, ou o contrário. Lê as versões do gabarito quando precisa."""
    lote = _carregar(con)
    a = _arquivo(lote, numero)
    versoes = None
    if papel == "gabarito" and a.get("arquivo"):
        try:
            versoes = [v["nome"] for v in leitor.ler_gabarito(arquivos.caminho(pasta, a["arquivo"]).read_bytes())]
        except (ErroDeUso, OSError):
            versoes = []
    if versoes is not None:
        _mudar(con, lambda l: _arquivo(l, numero).update(versoes=versoes))
    return editar(con, numero, {"papel": papel})


def preencher(con, campo, valor):
    """Põe o valor em todas as provas do lote ainda não lidas que estão com o campo vazio."""
    if campo not in CAMPOS:
        raise ErroDeUso("Este campo não existe.", codigo="campo")
    valor = uma_linha(valor)[:200]
    if not valor:
        raise ErroDeUso("Escreva o valor antes.", codigo="valor")
    atuais = {l["id"]: l["dados"][campo] for l in vista(con)["provas"] if not l["importacao"]}

    def mudar(lote):
        if lote.get("lendo"):
            raise ErroDeUso("O lote está sendo lido.", fazer="Espere terminar para mudar.", codigo="lendo")
        quantas = 0
        for a in lote["arquivos"]:
            if a["id"] in atuais and not atuais[a["id"]]:
                a.setdefault("dados", {})[campo] = valor
                quantas += 1
        return quantas

    quantas = _mudar(con, mudar)
    return vista(con) | {"preenchidas": quantas}


def tirar(con, numero, descartar=False):
    """Tira o arquivo do lote. Com `descartar`, o rascunho da prova lida vai junto (a prova repetida)."""
    if descartar:
        a = _arquivo(_carregar(con), numero)
        if a.get("importacao") and con.execute("SELECT 1 FROM importacao WHERE id = ?", (a["importacao"],)).fetchone():
            importacao.descartar(con, a["importacao"])

    def mudar(lote):
        if lote.get("lendo"):
            raise ErroDeUso("O lote está sendo lido.", fazer="Espere terminar para mudar.", codigo="lendo")
        _arquivo(lote, numero)
        lote["arquivos"] = [a for a in lote["arquivos"] if a["id"] != numero]
        for a in lote["arquivos"]:
            if a.get("gabarito") == numero:
                a.pop("gabarito", None)
                a.pop("a_mao", None)
                a["versao"] = None
        _parear(lote)

    _mudar(con, mudar)
    return vista(con)


def esvaziar(con):
    """Tira tudo do lote. Os rascunhos já criados continuam na lista de rascunhos."""
    with gravacao(con):
        lote = _carregar(con)
        if lote.get("lendo"):
            raise ErroDeUso("O lote está sendo lido.", fazer="Cancele a leitura antes.", codigo="lendo")
        con.execute("DELETE FROM preferencia WHERE chave = ?", (CHAVE,))
    return vista(con)


# A leitura


def para_ler(con):
    return [l["id"] for l in vista(con)["provas"] if l["situacao"] == "pronta_para_ler"]


def comecar_leitura(con):
    numeros = para_ler(con)
    if not numeros:
        raise ErroDeUso("Nenhuma prova do lote está pronta para ler.", fazer="Complete os dados que faltam na tabela.", codigo="nada_para_ler")

    def marcar(lote):
        if lote.get("lendo"):
            raise ErroDeUso("O lote já está sendo lido.", codigo="lendo")
        lote["lendo"] = True

    _mudar(con, marcar)
    return numeros


def terminar_leitura(con):
    _mudar(con, lambda lote: lote.pop("lendo", None))


# Gravar direto da lista: só a prova lida sem nenhuma dúvida, depois de o usuário ver o resumo dela.
# Decisão do usuário em 22/12/2026, depois do relatório da etapa 8.


def _linha_lida(con, numero):
    lote = _carregar(con)
    a = _arquivo(lote, numero)
    linha = {"importacao": a.get("importacao"), "resultado": a.get("resultado"), "dados": dados_do_lote(con, lote)[numero], "outra": bool(a.get("outra"))}
    linha.update(_situacao(con, linha))
    return a, linha


def _so_sem_duvidas(linha):
    if linha["situacao"] == "gravada":
        raise ErroDeUso("Esta prova já foi gravada.", fazer="Atualize a tela.", codigo="gravada")
    if linha["situacao"] != "pronta":
        raise ErroDeUso(
            "Só a prova lida sem nenhuma dúvida é gravada direto da lista.",
            preservado="Nada foi gravado. O rascunho continua guardado." if linha["importacao"] else "Nada foi gravado.",
            fazer="Abra a conferência dela para resolver as dúvidas e gravar.",
            codigo="nao_pronta",
        )


def resumo_para_gravar(con, numero):
    """O que será gravado de uma prova lida sem dúvidas: os mesmos totais da revisão."""
    a, linha = _linha_lida(con, numero)
    _so_sem_duvidas(linha)
    imp = a["importacao"]
    dados = json.loads(con.execute("SELECT dados FROM importacao WHERE id = ?", (imp,)).fetchone()[0])
    return {"importacao": imp, "dados": dados, "resumo": importacao.resumo(con, imp)}


def gravar(con, numero, situacao_do_gabarito=None):
    """Grava como o botão da revisão. A situação é conferida de novo aqui: se a prova ganhou alguma dúvida
    depois que a lista foi desenhada (na conferência, por exemplo), ou se agora parece já existir, nada é
    gravado."""
    a, linha = _linha_lida(con, numero)
    _so_sem_duvidas(linha)
    if achada := importacao.parecida(con, a["importacao"]):
        _guardar_no_resultado(con, numero, parecida=achada)
        raise ErroDeUso(
            f"Esta prova parece já existir: “{achada['nome']}” tem {achada['iguais']} das {achada['total']} questões dela.",
            preservado="Nada foi gravado. O rascunho continua guardado.",
            fazer="Complete a prova que já existe, ou grave pela conferência se for outra prova.",
            codigo="parece_existir",
        )
    feito = importacao.gravar(con, a["importacao"], situacao_do_gabarito)
    _marcar_parecidas_com(con, feito["prova"], numero)

    def marcar(lote):
        b = next((x for x in lote["arquivos"] if x["id"] == numero), None)
        if b is not None:
            b["resultado"] = {**(b.get("resultado") or {}), "prova": feito["prova"]}

    _mudar(con, marcar)
    resumo = {k: feito[k] for k in ("prova", "criadas", "reaproveitadas", "respostas_alteradas", "sem_materia")}
    return {"feito": resumo, "vista": vista(con)}


def _guardar_no_resultado(con, numero, tirar=(), **valores):
    def mudar(lote):
        b = next((x for x in lote["arquivos"] if x["id"] == numero), None)
        if b is not None:
            r = {k: v for k, v in (b.get("resultado") or {}).items() if k not in tirar}
            b["resultado"] = {**r, **valores}

    _mudar(con, mudar)


def _marcar_parecidas_com(con, prova, menos):
    """Depois de gravar uma prova do lote, as outras lidas que têm a maior parte das questões dela passam a
    "parece já existir". Só pelo texto igual: é rápido, e é o caso da mesma prova baixada de dois lugares."""
    if not prova:
        return
    marcas = {r[0] for r in con.execute(
        "SELECT q.impressao FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao WHERE qp.prova = ?", (prova,))}  # fmt: skip
    nome = con.execute("SELECT nome FROM prova WHERE id = ?", (prova,)).fetchone()[0]
    for a in _carregar(con)["arquivos"]:
        r = a.get("resultado") or {}
        if a["id"] == menos or not a.get("importacao") or r.get("codigo") or r.get("parecida"):
            continue
        linha = con.execute("SELECT destino FROM importacao WHERE id = ?", (a["importacao"],)).fetchone()
        if not linha or linha[0]:
            continue
        deste = importacao.impressoes(con, a["importacao"])
        iguais = sum(m in marcas for m in deste)
        if iguais >= parecidas.MINIMO_DE_QUESTOES and iguais > parecidas.PARTE_MINIMA * len(deste):
            _guardar_no_resultado(con, a["id"], parecida={"prova": prova, "nome": nome, "iguais": iguais, "total": len(deste)})


def completar(con, numero):
    """A prova lida que parece já existir completa a que existe: entram só as questões que faltam nela.
    Quando não falta nenhuma, o rascunho é descartado e a linha diz que a prova já estava inteira."""
    lote = _carregar(con)
    a = _arquivo(lote, numero)
    p = (a.get("resultado") or {}).get("parecida")
    if not a.get("importacao") or not p:
        raise ErroDeUso("Esta prova não parece já existir.", fazer="Atualize a tela.", codigo="sem_parecida")
    feito = importacao.completar(con, a["importacao"], p["prova"])
    if feito["restam"] == 0:
        importacao.descartar(con, a["importacao"])
        _guardar_no_resultado(con, numero, tirar=("parecida",), nada_falta=p["prova"], nome_da_prova=feito["nome"])
    else:
        _guardar_no_resultado(con, numero, tirar=("parecida",))
    return {"feito": feito, "vista": vista(con)}


def ler(con, pasta, numeros, avisar=None, trava=None):
    """Lê as provas uma por vez. Cada uma vira um rascunho de importação; o problema de uma fica na linha
    dela e a leitura segue para a próxima. Cancelar para entre uma página e outra: a prova do meio não
    fica com rascunho, as anteriores ficam."""
    feitas = 0
    try:
        for k, numero in enumerate(numeros):
            def andamento(parte, mensagem, k=k):
                if avisar:
                    avisar((k + parte) / len(numeros), f"Prova {k + 1} de {len(numeros)}: {mensagem}")

            andamento(0, "começando")
            with trava or contextlib.nullcontext():  # a trava dos arquivos, uma prova por vez
                _ler_uma(con, pasta, numero, andamento)
            feitas += 1
    finally:
        terminar_leitura(con)
    return {"lidas": feitas, "total": len(numeros)}


def _ler_uma(con, pasta, numero, andamento):
    lote = _carregar(con)
    a = next((x for x in lote["arquivos"] if x["id"] == numero), None)
    if not a or a.get("importacao"):
        return
    dados = dados_do_lote(con, lote)[numero]
    g = next((x for x in lote["arquivos"] if x["id"] == a.get("gabarito")), None)
    imp = None
    resultado = {}
    try:
        imp = importacao.criar(con, "pdf", dados, "outra" if a.get("outra") else None)
        conteudo = arquivos.caminho(pasta, a["arquivo"]).read_bytes()
        importacao.escolher_arquivo(con, pasta, imp, "prova", conteudo, a["nome"], " ".join(a.get("codigos", [])).upper())
        if g:
            importacao.escolher_arquivo(con, pasta, imp, "gabarito", arquivos.caminho(pasta, g["arquivo"]).read_bytes(), g["nome"])
        if not a.get("legivel"):
            raise ErroDeUso("Este PDF não tem texto legível: parece uma prova escaneada.", codigo="sem_texto",
                            fazer="Abra o rascunho e digite as questões com a página ao lado.")  # fmt: skip
        importacao.ler_pdf(con, pasta, imp, andamento)
        if g and a.get("versao") is not None:
            versoes = importacao.versoes_do_gabarito(con, pasta, imp)["versoes"]
            if a["versao"] < len(versoes):
                importacao.aplicar_gabarito(con, imp, versoes[a["versao"]]["texto"], a.get("situacao_do_gabarito", "definitivo"))
                resultado["gabarito"] = versoes[a["versao"]]["nome"]
        elif g and not g.get("versoes"):
            resultado["aviso_do_gabarito"] = "O gabarito não tem respostas legíveis (parece imagem). Cole ou digite o gabarito na conferência."
        elif g:
            resultado["aviso_do_gabarito"] = "Escolha a versão do gabarito na conferência."
        else:
            resultado["aviso_do_gabarito"] = "Nenhum gabarito no lote para esta prova."
    except Cancelada:
        if imp:
            importacao.descartar(con, imp)
        raise
    except ErroDeUso as erro:
        resultado = {"codigo": erro.codigo or "erro", "houve": erro.houve}
        if erro.codigo not in ("sem_texto", "sem_questoes") and imp:
            importacao.descartar(con, imp)
            imp = None
    except Exception as erro:  # um arquivo estranho não para o lote
        resultado = {"codigo": "erro", "houve": f"Não foi possível ler este arquivo ({type(erro).__name__})."}
        if imp:
            importacao.descartar(con, imp)
            imp = None

    if imp and not resultado.get("codigo"):
        try:
            if achada := importacao.parecida(con, imp):
                resultado["parecida"] = achada
        except sqlite3.Error:
            pass  # o aviso de prova repetida ajuda, mas a falta dele não segura a leitura

    def guardar(lote):
        b = next((x for x in lote["arquivos"] if x["id"] == numero), None)
        if b is not None:
            b["importacao"], b["resultado"] = imp, resultado
            b["dados"] = dados

    _mudar(con, guardar)
