# Para quem programa

Python com a biblioteca padrão e SQLite no servidor, e JavaScript sem framework nas telas. As únicas dependências são o
PyMuPDF e o openpyxl.

| Pasta | O que tem |
|---|---|
| `programa/regras` | as regras: banco de dados, leitura de PDF, cadernos, revisão, estatísticas |
| `programa/servidor` | o servidor local e as rotas |
| `programa/telas` | as telas |
| `programa/fontes` | um leitor para cada banca |
| `testes` | os testes, só com questões inventadas |

Para rodar sem Docker, veja o [INSTALAR.md](INSTALAR.md). Os comandos de coleta e leitura estão no
[PARA-A-IA.md](PARA-A-IA.md).

## Testes

Os testes de tela usam o Google Chrome.

```bash
.venv/bin/pip install -r requisitos-testes.txt
.venv/bin/python -m pytest
```

Não mande questões reais nem PDFs de provas: use só conteúdo inventado. Alguns comentários do código citam `PLANO.md`,
`DUVIDAS` e uma especificação. São notas internas, que não estão aqui.

## Licença

[AGPL-3.0](LICENSE). Quem mudar o programa e oferecer a versão mudada a outras pessoas, mesmo pela internet, precisa abrir
o código dela também.
