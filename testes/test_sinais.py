"""Os sinais das fontes sem nome: reconhecidos pelo desenho, e só eles. Tudo inventado."""

import json
from pathlib import Path

import pymupdf
import pytest

from programa.regras import pdf, sinais
from testes.prova_nucepe_em_pdf import NORMAL, disponivel


def _span(fonte, texto, tamanho=10):
    return {"font": fonte, "text": texto, "size": tamanho}


def _bloco(*spans):
    return {"lines": [{"dir": (1, 0), "spans": list(spans)}]}


def _cru(bloco):
    linhas = [{**l, "spans": [{"font": s["font"], "size": s["size"], "chars": [{"c": c, "origin": (0, 0), "bbox": (0, 0, 8, 10)} for c in s["text"]]} for s in l["spans"]]}
              for l in bloco["lines"]]  # fmt: skip
    return {"lines": linhas}


class _Pagina(dict):
    """A página inventada: o que está desenhado em cada letra e o que o documento inteiro escreve."""

    def __init__(self, desenhos=(), documento=()):
        super().__init__(desenhos)
        self.parent, self.documento = [self], list(documento)

    def get_text(self, _):
        return {"blocks": self.documento}


@pytest.fixture
def desenhos(monkeypatch):
    """No lugar da página, cada fonte inventada sabe o que está desenhado em cada letra dela."""
    guardados = {(s["letra"], s["sinal"]): ([int(c, 16) for c in s["desenho"]], s["largura"]) for s in json.loads(Path(sinais.__file__).with_name("sinais.json").read_text(encoding="utf-8"))}
    em_branco, vezes = ([0] * sinais.LADO**2, 0.6), []

    def desenho(pagina, letra, tamanho):
        vezes.append(letra["c"])
        return guardados.get((letra["c"], pagina.get(letra["c"])), em_branco)

    monkeypatch.setattr(sinais, "desenho", desenho)
    return vezes


def test_cada_letra_vira_o_sinal_do_desenho_dela(desenhos):
    pagina = _Pagina({"÷": "→", "v": "∧", "w": "∨", "R": "ℓ", "!": "−"})
    bloco = _bloco(_span("TT1A0o00", "a forma P"), _span("TT1A1o00", "÷"), _span("TT1A0o00", "(Q"), _span("TT1A1o00", "v"), _span("TT1A0o00", "R) vale, na linha "), _span("TTE1A2oI00", "R"), _span("TT1A0o00", ".3"))
    sinais.Sinais().acertar(pagina, [bloco], lambda: [_cru(bloco)])
    assert "".join(s["text"] for s in bloco["lines"][0]["spans"]) == "a forma P→(Q∧R) vale, na linha ℓ.3"


def test_letra_que_e_mesmo_a_letra_fica(desenhos):
    bloco = _bloco(_span("TT1A0o00", "v"), _span("Times-Roman", "÷"), _span("TT1A0o00", "P"))
    sinais.Sinais().acertar(_Pagina(), [bloco], lambda: [_cru(bloco)])
    assert [s["text"] for s in bloco["lines"][0]["spans"]] == ["v", "÷", "P"]


def test_a_letra_solta_da_fonte_que_escreve_palavras_e_ela_mesma(desenhos):
    """O "r" itálico, sozinho num pedaço de linha, parecia a seta de um vetor e sumia do documento inteiro: aqui, com o "v"."""
    palavras = [_bloco(_span("TT1A1o00", palavra)) for palavra in ("muralha", "de fogo no servidor", "cavalo")]
    for documento, esperado in ((palavras, "v"), ([], "∧")):
        bloco = _bloco(_span("TT1A0o00", "o P"), _span("TT1A1o00", "v"))
        sinais.Sinais().acertar(_Pagina({"v": "∧"}, documento), [bloco], lambda bloco=bloco: [_cru(bloco)])
        assert bloco["lines"][0]["spans"][1]["text"] == esperado


def test_cada_letra_de_cada_fonte_e_olhada_uma_vez_so(desenhos):
    trocas = sinais.Sinais()
    for _ in range(3):
        cru = _cru(_bloco(_span("TT1A1o00", "÷"), _span("TT1A1o00", "÷"), _span("TT9F0o00", "÷")))
        trocas.acertar(_Pagina({"÷": "→"}), [cru], None)
        assert [c["c"] for s in cru["lines"][0]["spans"] for c in s["chars"]] == ["→"] * 3
    assert desenhos == ["÷", "÷"]


@pytest.mark.skipif(not disponivel, reason="sem a fonte DejaVu")
def test_o_desenho_nao_depende_do_tamanho_nem_da_cor():
    documento = pymupdf.open()
    pagina = documento.new_page(width=300, height=300)
    pagina.insert_font(fontname="dvs", fontfile=str(NORMAL))
    pagina.draw_rect((150, 150, 300, 300), color=None, fill=(0.8, 0.8, 0.8))
    for x, y, sinal, tamanho, cor in ((40, 60, "→", 10, (0, 0, 0)), (40, 120, "→", 22, (1, 0.4, 0)), (200, 200, "→", 12, (0, 0, 0)), (40, 200, "÷", 12, (0, 0, 0)), (40, 260, "−", 12, (0, 0, 0))):
        pagina.insert_text((x, y), sinal, fontname="dvs", fontsize=tamanho, color=cor)
    vistos = [(c["c"], sinais.suave(sinais.desenho(pagina, c, s["size"])[0])) for b in pagina.get_text("rawdict")["blocks"] for l in b["lines"] for s in l["spans"] for c in s["chars"]]
    setas, outros = [d for c, d in vistos if c == "→"], [d for c, d in vistos if c != "→"]
    assert len(setas) == 3 and len(outros) == 2
    assert all(sinais.diferenca(setas[0], d) < sinais.PARECIDO for d in setas[1:])
    assert all(sinais.diferenca(setas[0], d) > sinais.PARECIDO for d in outros)


def test_os_desenhos_guardados_nao_se_confundem():
    for letra, conhecidos in sinais._conhecidos().items():
        for sinal, largura, desenho in conhecidos:
            for outro, outra_largura, outro_desenho in conhecidos:
                if outro != sinal and abs(largura - outra_largura) <= 0.06:
                    assert sinais.diferenca(desenho, outro_desenho) > sinais.PARECIDO, (letra, sinal, outro)


def test_o_leitor_usa_os_sinais(monkeypatch):
    """O leitor troca os sinais antes de juntar a linha."""
    documento = pymupdf.open()
    documento.new_page(width=300, height=300).insert_text((40, 60), "a forma PvQ da pipa", fontsize=10)
    monkeypatch.setattr(sinais.Sinais, "acertar", lambda self, pagina, blocos, _: [s.update(text=s["text"].replace("v", "∧")) for b in blocos for l in b["lines"] for s in l["spans"]])
    assert [i.simples for i in pdf.ler(documento).itens] == ["a forma P∧Q da pipa"]


def test_a_tabela_da_fonte_symbol():
    bloco = _bloco(_span("ABCDEF+SymbolMT", "\uf06c"), _span("Arial", " = 20 "), _span("Symbol", "\uf0b0"), _span("Arial", "C e x "), _span("Symbol", "\uf0a3\uf0e6"), _span("Wingdings-Regular", "\uf0e0"), _span("Wingdings3", "\uf0c0"))
    sinais.Sinais().acertar(_Pagina(), [bloco], lambda: [_cru(bloco)])
    assert "".join(s["text"] for s in bloco["lines"][0]["spans"]) == "λ = 20 °C e x ≤→"


def test_as_setas_da_wingdings_3_e_as_marcas_da_wingdings_2():
    """"A → B", de dependência funcional, usa a Wingdings 3: a seta sumia e ficava "A B"."""
    bloco = _bloco(_span("Arial", "A"), _span("ABCDEF+Wingdings3", "\uf022"), _span("Arial", "B "), _span("Wingdings 2", "\uf050\uf06a"), _span("Wingdings", "\uf081\uf0ab"))
    sinais.Sinais().acertar(_Pagina(), [bloco], lambda: [_cru(bloco)])
    assert "".join(s["text"] for s in bloco["lines"][0]["spans"]) == "A→B ✓①①★"
    bloco = _bloco(_span("Arial", "aux "), _span("Wingdings-Regular", "Å"), _span("Arial", " 10; Æ; "), _span("Webdings", "\uf03d"), _span("Wingdings3", "\uf044"))
    sinais.Sinais().acertar(_Pagina(), [bloco], lambda: [_cru(bloco)])
    assert "".join(s["text"] for s in bloco["lines"][0]["spans"]) == "aux ← 10; Æ; ->⇌"


def test_na_fonte_sem_nome_o_desenho_diz_se_e_a_symbol(monkeypatch):
    monkeypatch.setattr(sinais, "desenho", lambda pagina, letra, tamanho: pagina[letra["c"]])
    monkeypatch.setattr(sinais, "suave", lambda pontos: pontos)
    monkeypatch.setattr(sinais, "_da_symbol", lambda codigo: [codigo] * 10)
    monkeypatch.setattr(sinais, "diferenca", lambda a, b: 0 if a == b else 1)
    bloco = _bloco(_span("CIDFont+F5", "\uf0d9"), _span("CIDFont+F6", "\uf0da"))
    pagina = {"\uf0d9": ([0xD9] * 10, 1), "\uf0da": ([0] * 10, 1)}
    sinais.Sinais().acertar(pagina, [bloco], lambda: [_cru(bloco)])
    assert [s["text"] for s in bloco["lines"][0]["spans"]] == ["∧", "\uf0da"], "o que não é da Symbol fica, e o leitor o tira"


def test_o_sinal_sozinho_no_pe_da_pagina_sai():
    class Pagina:
        rect = pymupdf.Rect(0, 0, 595, 842)

        def get_textpage(self, flags):
            return None

        def get_text(self, modo, textpage=None):
            linha = lambda y, texto, fonte="Symbol": {"dir": (1, 0), "bbox": (40, y, 60, y + 10), "spans": [{"font": fonte, "text": texto, "size": 8, "flags": 0, "color": 0, "bbox": (40, y, 60, y + 10)}]}
            return {"blocks": [{"number": 0, "lines": [linha(400, "\uf022"), linha(794, "\uf022\uf020"), linha(794, "Página 3", "Arial")]}]}

    assert [l.simples for l in pdf._linhas_da_pagina(Pagina(), 0, [], [])] == ["∀", "Página 3"]
