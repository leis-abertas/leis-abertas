# Scripts

Código que baixa, converte, audita e mede o acervo. Os requisitos e os comandos de uso estão em
[Reproduzir e atualizar](../README.md#reproduzir-e-atualizar), no README da raiz. Rode tudo a partir
da raiz do repositório.

## Por onde começar

| Script | Para que serve |
| --- | --- |
| [`ligar_repositorios.py`](ligar_repositorios.py) | Cria os links para os repositórios de legislação clonados ao lado |
| [`clonar_repositorios.sh`](clonar_repositorios.sh), [`.cmd`](clonar_repositorios.cmd) | Clonam o código e os repositórios de legislação, todos ou algumas UFs (macOS/Linux e Windows) |
| [`repositorios.py`](repositorios.py) | A tabela desses links e a leitura do *index* de cada clone |
| [`clones_de_teste.py`](clones_de_teste.py) | Monta repositórios temporários para os testes |
| [`coletor.py`](coletor.py) | Classe base dos coletores: confere os links antes de coletar |
| [`plano.py`](plano.py) | Define o escopo: cada tipo de norma, sua pasta, meta e fonte |
| [`pastas.py`](pastas.py) | A regra das pastas divididas por mês, classe ou faixa |
| [`dividir_pastas.py`](dividir_pastas.py) | Move para essas pastas o que estiver fora do lugar |
| [`classificador_municipal.py`](classificador_municipal.py) | Decide o que cada ato de um diário municipal é; seu SHA-256 vai no cabeçalho das normas |
| [`vocabulario.py`](vocabulario.py) | Os tipos de norma canônicos, usados pelos coletores e pelo classificador |
| [`data_do_corpo.py`](data_do_corpo.py) | Lê a data no corpo do ato quando a epígrafe não a traz; entra no SHA-256 do classificador |
| [`data_extenso.py`](data_extenso.py) | Lê datas escritas por extenso; entra no SHA-256 do classificador |
| [`atualizar_impressoes_municipais.py`](atualizar_impressoes_municipais.py) | Atualiza as impressões das normas municipais cujo conteúdo não mudou; só grava com `--aplicar` |
| [`reconciliar_diarios_municipais.py`](reconciliar_diarios_municipais.py) | Gera de novo as normas de uma edição; só substitui norma publicada diferente com `--confirmar-substituicao CODIGO`; [libera](#liberar-um-alerta-de-cabeçalho) alerta de cabeçalho conferido no PDF |
| [`completar_copias_do_registro.py`](completar_copias_do_registro.py) | Preenche o `copia_pdf` que falta no registro das reconciliações; publica o PDF no Internet Archive |
| [`passada_edicoes_municipais.py`](passada_edicoes_municipais.py) | Backfill (a "passada"): relê as edições publicadas e preenche o registro; só altera norma com `--atualizar-impressoes` |
| [`registro_edicoes.py`](registro_edicoes.py) | O `municipais/_edicoes.jsonl`: uma linha por edição, com a situação e os atos com erro |
| [`comparar_normas_municipais.py`](comparar_normas_municipais.py) | Compara a norma publicada com a gerada de novo; usado pelos dois acima |
| [`comum.py`](comum.py) | Funções compartilhadas: rede com limite de taxa, conversão e gravação |
| [`internet_archive_client.py`](internet_archive_client.py) | Envia originais ao Internet Archive e confere a cópia; chaves no `.env` |
| [`html2md.py`](html2md.py) | Converte o HTML das normas em Markdown |
| [`ocr.swift`](ocr.swift) | OCR de PDFs escaneados, com o framework Vision do macOS |
| [`auditar.py`](auditar.py) | Confere o formato e a origem dos arquivos; `--staged` examina o próximo commit dos repositórios de legislação |
| [`normalizar.py`](normalizar.py) | Padroniza pastas, tipos e cabeçalhos |
| [`progresso.py`](progresso.py) | Gera `PROGRESSO.md` e `progresso.svg` |
| [`relatorio.py`](relatorio.py) | Gera `COBERTURA.md` |
| [`estatisticas.py`](estatisticas.py) | Gera `estatisticas.html` |
| [`fila.sh`](fila.sh) | Encadeia as coletas longas, uma fila por servidor de origem |

## Liberar um alerta de cabeçalho

Um ato com "cabeçalho normativo não reconhecido" trava a gravação da edição. Depois de conferi-lo no PDF, libere o código na reconciliação:

1. Rode sem `--aplicar` e copie o `sha256_bloco` do ato em `falhas`, no manifesto indicado na última linha da saída.
2. Escreva o arquivo de revisão, com um item por código:

   ```json
   {"alertas": [{"fonte": "https://...", "codigo": "B8DF4BCF",
                 "sha256_bloco": "...", "confirmar_alerta_cabecalho": true}]}
   ```

3. Rode com `--revisao revisao.json --aplicar`. A liberação fica registrada em `municipais/_reparos_colunas.json`: commite-o neste repositório, com o manifesto e o arquivo de revisão que ele cita (`git add -f`, porque `_indice/` é ignorada).

Com as chaves do Internet Archive, `--aplicar` envia o PDF da edição, se nenhuma norma já citar a cópia, e grava o endereço em `copia_pdf`. Sem cópia, `copia_pdf` fica `null`: rode [`completar_copias_do_registro.py`](completar_copias_do_registro.py) depois.

A liberação não cria norma e deixa de valer se o bloco mudar. É recusada para código sem esse erro ou de norma já publicada a partir da mesma fonte, mesmo que a revisão também peça a retirada dela.

## Como os nomes se organizam

O começo do nome indica a função:

| Prefixo | Função |
| --- | --- |
| `baixar_` | Coleta normas em uma fonte oficial |
| `fila_` | Executa coletas em sequência, com retomada |
| `converter_` | Gera o Markdown de um documento específico |
| `auditar_`, `verificar_`, `conferir_`, `comparar_` | Conferem documentos ou lotes |
| `selecionar_`, `preparar_`, `materializar_`, `empacotar_` | Etapas da montagem de um lote |
| `dividir_` | Redistribui arquivos entre pastas |
| `atualizar_` | Atualizam campos de normas já publicadas, sem mudar o texto |
| `corrigir_`, `recuperar_`, `preservar_` | Corrigem ou recuperam textos |
| `test_` | Testes automatizados |

Scripts com data, versão (`_v2`) ou `privado` no nome foram feitos para um lote específico. Eles
ficam aqui para que o lote possa ser verificado de novo. Para uma coleta nova, prefira os scripts sem
esses sufixos.

## Subpastas

- `estados/`: coletores dos estados e do DF, com seus testes, manifestos e snapshots de lotes.
- `dados/`: manifestos, hashes, listas e resultados que os scripts leem ou registram.
- [`limites_de_requisicao/`](limites_de_requisicao/README.md): intervalo que cada site pede entre requisições.

## Testes

Para rodar um arquivo de teste:

```sh
uv run --group test python -I -m unittest discover -s scripts -p test_progresso_integralidade.py
```

O README de cada pasta não é uma norma. Um script novo que percorra os `.md` do acervo deve ignorar
os arquivos `README.md`.
