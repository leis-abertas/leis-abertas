# Fontes da Constituição Federal

Páginas oficiais do Planalto usadas para gerar a [`constituicao.md`](https://github.com/leis-abertas/legislacao-federal/blob/main/constituicao.md), no repositório federal.

| Arquivo | Conteúdo |
| --- | --- |
| `constituicao-compilado.htm` | Texto compilado, do qual a `constituicao.md` é gerada |
| `constituicao-compilado.json` | Origem, data de obtenção e SHA-256 de `constituicao-compilado.htm` e `emc141.htm` |
| `constituicao.htm` | Captura anterior, mantida como histórico |
| `emc141.htm` | Emenda Constitucional 141/2026, consultada para a nota de transição |

Não edite nem reformate os `.htm`: eles preservam os bytes originais da fonte, dos quais depende o SHA-256
registrado. O
`.gitattributes` já impede que o Git altere as quebras de linha.

Para gerar o Markdown de novo, ou só conferir se ele corresponde à fonte:

```sh
python3 -I scripts/converter_constituicao.py
python3 -I scripts/converter_constituicao.py --check
```

Esta pasta não é a [`_fonte/`](https://github.com/clean-software-consulting/leis/blob/main/_fonte/README.md), que guarda registros de operações.
