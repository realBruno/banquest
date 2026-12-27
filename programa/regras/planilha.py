"""Planilha-modelo: criar o modelo e ler as questões preenchidas.

PROVISORIO: ver DUVIDAS #4 (tipo discursiva) e #5 (formato e marcas de texto).
"""

import csv
import io
import re
import zipfile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from programa.regras.erros import ErroDeUso
from programa.regras.questoes import LETRAS, TIPOS
from programa.regras.texto import chave, limpar, uma_linha

LIMITE_DE_LINHAS = 2000
ABA = "Questões"

COLUNAS = [
    ("numero", "Número", 10),
    ("parte", "Parte", 24),
    ("tipo", "Tipo", 20),
    ("texto", "Texto associado", 40),
    ("enunciado", "Enunciado", 60),
    *[(f"alternativa_{letra}", f"Alternativa {letra}", 30) for letra in LETRAS],
    ("resposta", "Resposta", 12),
    ("situacao", "Situação", 12),
    ("materia", "Matéria", 26),
    ("assunto", "Assunto", 34),
]

_EXEMPLOS = [
    {
        "numero": 1, "parte": "Conhecimentos gerais", "tipo": "Múltipla escolha",
        "texto": "O trem das nuvens parte às 8 horas da estação **Aurora** e para em três cidades inventadas.",
        "enunciado": "De acordo com o texto, de onde parte o trem das nuvens?",
        "alternativa_A": "Da estação Crepúsculo.", "alternativa_B": "Da estação Aurora.",
        "alternativa_C": "Da estação Maré.", "alternativa_D": "Do porto.", "alternativa_E": "Do aeroporto.",
        "resposta": "B", "situacao": "Válida", "materia": "Língua Portuguesa", "assunto": "Interpretação > Informação explícita",
    },
    {
        "numero": 2, "parte": "Conhecimentos gerais", "tipo": "Certo ou errado",
        "texto": "O trem das nuvens parte às 8 horas da estação **Aurora** e para em três cidades inventadas.",
        "enunciado": "O trem das nuvens para em *duas* cidades.", "resposta": "E", "situacao": "Válida",
        "materia": "Língua Portuguesa", "assunto": "Interpretação",
    },
    {
        "numero": 3, "parte": "Conhecimentos específicos", "tipo": "Discursiva",
        "enunciado": "Descreva, em até dez linhas, como você organizaria a biblioteca de Vila Inventada.",
        "materia": "Biblioteconomia",
    },
]  # fmt: skip

_INSTRUCOES = [
    ("Como preencher", ""),
    ("", "Preencha a aba “Questões”, uma linha para cada questão. A aba “Exemplo” é só para consulta e não é lida."),
    ("Número", "Obrigatório. O número da questão na prova."),
    ("Parte", "Opcional. Por exemplo: Conhecimentos gerais."),
    ("Tipo", "Múltipla escolha, Certo ou errado, ou Discursiva. Em branco, vale Múltipla escolha quando há alternativas."),
    ("Texto associado", "Opcional. Repita o mesmo texto em cada questão que depende dele: o programa guarda um só, e corrigir em uma corrige em todas."),
    ("Enunciado", "O texto da questão."),
    ("Alternativas A a F", "De 2 a 6, só na múltipla escolha."),
    ("Resposta", "A letra certa, ou C e E no certo ou errado. Pode ficar em branco e vir depois, com o gabarito."),
    ("Situação", "Válida ou Anulada. Em branco, vale Válida."),
    ("Matéria e Assunto", "Opcionais. Para assunto dentro de assunto, separe com >, como em: Atos > Anulação. O que não existir na sua árvore é criado ao gravar, depois de aparecer no resumo."),
    ("Negrito, itálico e sublinhado", "Escreva **negrito**, *itálico* e __sublinhado__."),
    ("Listas", "Comece cada linha com um hífen e um espaço."),
    ("Imagens", "Entram depois, na conferência."),
]


def modelo():
    """Arquivo .xlsx com as colunas, um exemplo inventado e as instruções."""
    livro = Workbook()
    principal = livro.active
    principal.title = ABA
    exemplo = livro.create_sheet("Exemplo")
    for aba in (principal, exemplo):
        aba.append([titulo for _, titulo, _ in COLUNAS])
        for n, (_, _, largura) in enumerate(COLUNAS, 1):
            celula = aba.cell(1, n)
            celula.font = Font(bold=True, color="FFFFFF")
            celula.fill = PatternFill("solid", fgColor="1F3FA8")
            aba.column_dimensions[get_column_letter(n)].width = largura
        aba.freeze_panes = "B2"
    for q in _EXEMPLOS:
        exemplo.append([q.get(nome) for nome, _, _ in COLUNAS])
    for linha in exemplo.iter_rows(min_row=2):
        for celula in linha:
            celula.alignment = Alignment(wrap_text=True, vertical="top")
    posicao = {nome: get_column_letter(n) for n, (nome, _, _) in enumerate(COLUNAS, 1)}
    for coluna, valores in (("tipo", ",".join(TIPOS.values())), ("situacao", "Válida,Anulada")):
        lista = DataValidation(type="list", formula1=f'"{valores}"', allow_blank=True, showErrorMessage=False)
        principal.add_data_validation(lista)
        lista.add(f"{posicao[coluna]}2:{posicao[coluna]}{LIMITE_DE_LINHAS + 1}")
    ajuda = livro.create_sheet("Instruções")
    ajuda.column_dimensions["A"].width = 30
    ajuda.column_dimensions["B"].width = 110
    for campo, texto in _INSTRUCOES:
        ajuda.append([campo, texto])
        ajuda.cell(ajuda.max_row, 1).font = Font(bold=True)
        ajuda.cell(ajuda.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def _danificada(motivo):
    return ErroDeUso(
        motivo,
        preservado="Os dados da prova continuam preenchidos.",
        fazer="Abra o arquivo no LibreOffice, salve como .xlsx ou .csv e escolha de novo.",
        codigo="planilha",
    )


def _linhas_do_xlsx(conteudo):
    if conteudo[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise _danificada("A planilha está protegida por senha ou em um formato antigo (.xls).")
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, EOFError):
        raise _danificada("Não foi possível abrir a planilha. O arquivo parece danificado.") from None
    try:
        nomes = {chave(n): n for n in livro.sheetnames}
        aba = livro[nomes.get(chave(ABA), livro.sheetnames[0])]
        return [list(linha) for linha in aba.iter_rows(values_only=True, max_col=40)]
    except Exception:
        raise _danificada("A planilha abriu, mas o conteúdo dela está danificado.") from None
    finally:
        livro.close()


def _linhas_do_csv(conteudo):
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            texto = conteudo.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise _danificada("Não foi possível ler o texto da planilha.")
    if "\x00" in texto:
        raise _danificada("O arquivo não é uma planilha de texto (.csv).")
    primeira = texto.lstrip().split("\n", 1)[0]
    separador = max(";,\t", key=primeira.count)
    csv.field_size_limit(10_000_000)
    return list(csv.reader(io.StringIO(texto, newline=""), delimiter=separador))


def _valor(celula):
    """Texto da célula. Número inteiro sai sem o ".0"."""
    if isinstance(celula, float) and celula.is_integer():
        celula = int(celula)
    return limpar(celula)


def ler(conteudo, nome):
    """Devolve (questões, erros). Uma linha com erro é apontada, e as outras seguem."""
    extensao = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if extensao not in ("xlsx", "csv"):
        raise ErroDeUso(
            "Este arquivo não é uma planilha .xlsx nem .csv.",
            preservado="Os dados da prova continuam preenchidos.",
            fazer="Use a planilha-modelo.",
            codigo="planilha",
        )
    linhas = _linhas_do_xlsx(conteudo) if extensao == "xlsx" else _linhas_do_csv(conteudo)
    titulos = {chave(titulo): campo for campo, titulo, _ in COLUNAS}
    inicio = next((i for i, linha in enumerate(linhas[:20]) if "enunciado" in {chave(c) for c in linha if c}), None)
    if inicio is None:
        raise ErroDeUso(
            "A planilha não tem a coluna “Enunciado”.",
            preservado="Os dados da prova continuam preenchidos.",
            fazer="Use a planilha-modelo, sem mudar os títulos das colunas.",
            codigo="planilha",
        )
    colunas = {}
    for i, titulo in enumerate(linhas[inicio]):
        campo = titulos.get(chave(titulo)) if titulo else None
        if campo and campo not in colunas.values():
            colunas[i] = campo
    if "numero" not in colunas.values():
        raise ErroDeUso(
            "A planilha não tem a coluna “Número”.",
            preservado="Os dados da prova continuam preenchidos.",
            fazer="Use a planilha-modelo, sem mudar os títulos das colunas.",
            codigo="planilha",
        )
    questoes, erros = [], []
    for n, linha in enumerate(linhas[inicio + 1 :], inicio + 2):
        campos = {campo: _valor(linha[i]) if i < len(linha) else "" for i, campo in colunas.items()}
        if not any(campos.values()):
            continue
        if len(questoes) + len(erros) >= LIMITE_DE_LINHAS:
            raise ErroDeUso(
                f"A planilha passa de {LIMITE_DE_LINHAS} questões.",
                preservado="Os dados da prova continuam preenchidos.",
                fazer="Divida em mais de uma planilha, uma para cada prova.",
                codigo="planilha",
            )
        try:
            questoes.append({**_questao(campos), "linha": n})
        except ValueError as erro:
            erros.append({"linha": n, "motivo": str(erro)})
    if not questoes and not erros:
        raise ErroDeUso(
            "A planilha está sem questões.",
            preservado="Os dados da prova continuam preenchidos.",
            fazer="Preencha a aba “Questões”, salve e escolha de novo.",
            codigo="planilha",
        )
    return questoes, erros


_TIPOS = {
    "multipla escolha": "multipla", "multipla": "multipla", "me": "multipla", "objetiva": "multipla",
    "certo ou errado": "certo_errado", "certo/errado": "certo_errado", "certo e errado": "certo_errado", "ce": "certo_errado",
    "discursiva": "discursiva", "dissertativa": "discursiva",
}  # fmt: skip
_SITUACOES = {"": "valida", "valida": "valida", "anulada": "anulada", "anulado": "anulada"}


def _questao(c):
    """Uma linha vira uma questão. ValueError traz o motivo, em palavras."""
    c = {campo: c.get(campo, "") for campo, _, _ in COLUNAS}
    numero = c["numero"].rstrip(".)ªº ")
    if not numero:
        raise ValueError("Falta o número da questão.")
    if not re.fullmatch(r"\d{1,5}", numero) or int(numero) == 0:
        raise ValueError(f"O número “{c['numero'][:40]}” não é um número de questão.")
    alternativas = [c[f"alternativa_{letra}"] for letra in LETRAS]
    while alternativas and not alternativas[-1]:
        alternativas.pop()
    resposta = chave(c["resposta"]).strip(" .)(")
    if c["tipo"]:
        tipo = _TIPOS.get(chave(c["tipo"]))
        if not tipo:
            raise ValueError(f"O tipo “{c['tipo'][:40]}” não existe. Use Múltipla escolha, Certo ou errado ou Discursiva.")
    elif alternativas:
        tipo = "multipla"
    elif resposta in ("c", "e", "certo", "errado"):
        tipo = "certo_errado"
    else:
        raise ValueError("Falta o tipo, e não dá para saber qual é sem alternativas.")
    if tipo != "multipla" and alternativas:
        raise ValueError(f"O tipo {TIPOS[tipo]} não tem alternativas, mas a linha tem.")
    situacao = _SITUACOES.get(chave(c["situacao"]))
    if situacao is None:
        raise ValueError(f"A situação “{c['situacao'][:40]}” não existe. Use Válida ou Anulada.")
    if resposta in ("anulada", "anulado", "x", "*"):
        resposta, situacao = "", "anulada"
    if tipo == "certo_errado":
        resposta = {"certo": "c", "errado": "e"}.get(resposta, resposta)
    if resposta and (tipo == "discursiva" or not re.fullmatch("[ce]" if tipo == "certo_errado" else "[a-f]", resposta)):
        aceitas = {"multipla": "uma letra de A a F", "certo_errado": "C ou E", "discursiva": "a célula em branco"}[tipo]
        raise ValueError(f"A resposta “{c['resposta'][:40]}” não vale. Use {aceitas}.")
    if c["assunto"] and not c["materia"]:
        raise ValueError("Há assunto, mas falta a matéria.")
    return {
        "numero": int(numero),
        "parte": uma_linha(c["parte"]),
        "tipo": tipo,
        "texto": c["texto"],
        "enunciado": c["enunciado"],
        "alternativas": [{"texto": a} for a in alternativas],
        "resposta": resposta.upper() or None,
        "situacao": situacao,
        "materia": uma_linha(c["materia"]),
        "assunto": uma_linha(c["assunto"]),
    }
