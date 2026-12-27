"""Nome do produto, em um só lugar.

O nome Banquest foi escolhido pelo usuário em 22/12/2026 (DUVIDAS #8). Para trocar o nome, mude só
`produto.json` e rode `instalar_icone.py` de novo.
"""

import json
from pathlib import Path

_DADOS = json.loads((Path(__file__).parent / "produto.json").read_text(encoding="utf-8"))

NOME = _DADOS["nome"]
DESCRICAO = _DADOS["descricao"]

# Não muda com o nome: identifica a pasta de dados e as cópias de segurança.
IDENTIFICADOR = "plataforma-estudo"
