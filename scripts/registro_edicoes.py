"""O registro por edição de diário municipal: `municipais/_edicoes.jsonl`, uma linha por `fonte`.

Escrevem nele o coletor, a reconciliação e a `passada_edicoes_municipais`. Edição que não está nele,
ou está como "não lida", é "não verificada".

Campos de uma linha:

- `fonte`: o endereço do PDF, a chave da linha;
- `data_circulacao`;
- `situacao`: uma das de baixo;
- `atos`: quantos atos a edição tem;
- `falhas`: `codigo` e `erro` de cada ato com erro, com o mesmo motivo do `_falhas.jsonl`; vazia quando
  nenhum tem;
- `motivo`: por que a edição ficou "não lida";
- `passada`: o classificador e o extrator com que a passada a leu.

Linha "PDF diferente" não traz `atos` nem `falhas`. A "não lida" mantém os que já tinha.

Situações:

- "já atual": nenhuma norma publicada a atualizar. É a que o coletor e a reconciliação gravam;
- "só impressões": há impressões a atualizar, e nenhuma norma fica para revisão;
- "precisa de reconciliação": alguma norma fica para revisão, ou não tem `sha256_pdf` para comparar;
- "PDF diferente": o PDF baixado não é o gravado nas normas;
- "não lida": a passada não conseguiu baixar ou ler a edição.

O coletor só grava aqui: não usa o registro para saber onde parou. Quem usa é a passada, que pula as
linhas com a `passada` atual. "não lida" não leva a marca, e por isso é tentada de novo.
"""
import fcntl
import json
from pathlib import Path

from classificador_municipal import PENDENTE, SEM_MUNICIPIO

JA_ATUAL = "já atual"
SO_IMPRESSOES = "só impressões"
RECONCILIACAO = "precisa de reconciliação"
PDF_DIFERENTE = "PDF diferente"
NAO_LIDA = "não lida"


def mensagem_da_falha(ato):
    """O motivo que o _falhas.jsonl e o registro recebem; "" quando o ato não tem erro."""
    if ato.erro == PENDENTE:
        return f"cabeçalho normativo não reconhecido, código {ato.codigo}: {ato.cabecalho}"
    if ato.erro == SEM_MUNICIPIO:
        return f"{SEM_MUNICIPIO}, código {ato.codigo}"
    return ato.erro


def linha_da_edicao(fonte, data, situacao, atos, aceitos=()):
    """`atos` são os do `classificar`; `aceitos`, os códigos com o alerta confirmado em revisão."""
    falhas = [{"codigo": ato.codigo, "erro": mensagem_da_falha(ato)}
              for ato in atos if ato.erro and ato.codigo not in aceitos]
    return {"fonte": fonte, "data_circulacao": str(data), "situacao": situacao,
            "atos": len(atos), "falhas": falhas}


def carregar(municipais):
    """{fonte: linha}."""
    caminho = Path(municipais) / "_edicoes.jsonl"
    if not caminho.exists():
        return {}
    linhas = [json.loads(linha) for linha in caminho.read_text(encoding="utf-8").splitlines() if linha]
    return {linha["fonte"]: linha for linha in linhas}


def _combinar(anterior, nova):
    """A marca da passada só fica em edição lida; "não lida" não apaga o que já se sabia."""
    if nova["situacao"] == NAO_LIDA:
        return {chave: valor for chave, valor in {**anterior, **nova}.items() if chave != "passada"}
    marca = {"passada": anterior["passada"]} if "passada" in anterior else {}
    return {**marca, **nova}


def registrar(municipais, nova):
    """Troca a linha da fonte; o arquivo sai ordenado por fonte, para o diff ser pequeno."""
    municipais = Path(municipais)
    trava = municipais / "_indice/edicoes.lock"
    trava.parent.mkdir(parents=True, exist_ok=True)
    with trava.open("a") as arquivo_de_trava:
        fcntl.flock(arquivo_de_trava, fcntl.LOCK_EX)
        linhas = carregar(municipais)
        linhas[nova["fonte"]] = _combinar(linhas.get(nova["fonte"], {}), nova)
        temporario = municipais / "_edicoes.jsonl.tmp"
        temporario.write_text("".join(json.dumps(linhas[fonte], ensure_ascii=False) + "\n"
                                      for fonte in sorted(linhas)), encoding="utf-8")
        temporario.replace(municipais / "_edicoes.jsonl")
