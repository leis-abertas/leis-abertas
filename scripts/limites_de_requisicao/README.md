# Limites de requisição dos sites

Registra o intervalo que cada site de legislação pede entre requisições, para que os coletores não sobrecarreguem os servidores.

## Como os coletores usam

O [`../ritmo.py`](../ritmo.py) aplica o `intervalos.json` a toda requisição feita com `urllib`, inclusive redirecionamentos e novas tentativas. Ele vale entre os processos de um mesmo computador, com o estado em `~/.cache/leis-abertas/`.

- Cada site espera o seu `intervalo_s`; quem tem `servidor` espera também o limite somado do servidor.
- Um site fora da lista usa o `intervalo_padrao_s`, com um aviso.
- `--rps` só deixa a coleta mais lenta.
- Depois de um 429 ou 503 com `Retry-After`, o site espera pelo menos o tempo pedido.
- O coletor **para**, com código de saída 77, fora do `horario_utc` e nos caminhos proibidos de um site que proíbe `/`. Para liberar com autorização do órgão, preencha o campo `autorizacao`.
- Proibições parciais (sem `/`) ainda não são verificadas.

Um coletor novo só precisa importar `comum` ou `ritmo`. Se precisar de um opener próprio, use `ritmo.criar_opener`.

| Arquivo | O que é |
|---|---|
| [`coletar_limites_de_requisicao.py`](coletar_limites_de_requisicao.py) | Lê o `robots.txt` de cada site e atualiza o JSON |
| [`intervalos.json`](intervalos.json) | A lista de sites e seus limites. É a entrada e a saída do script |
| [`test_coletar_limites_de_requisicao.py`](test_coletar_limites_de_requisicao.py) | Testes, que não acessam a internet |

## Como usar

Na raiz do repositório (precisa do `curl`):

```sh
python3 -I scripts/limites_de_requisicao/coletar_limites_de_requisicao.py              # todos os sites, ~20 minutos
python3 -I scripts/limites_de_requisicao/coletar_limites_de_requisicao.py --pendentes  # só os que falharam
python3 -I scripts/limites_de_requisicao/test_coletar_limites_de_requisicao.py         # testes
```

O script faz uma requisição por site e, no total, no máximo uma por segundo, porque as câmaras com SAPL dividem o mesmo servidor. Se um site falhar, os limites lidos antes são mantidos.

## Estrutura do JSON

O `intervalos.json` tem três partes:

| Campo | Tipo | Significado |
|---|---|---|
| `intervalo_padrao_s` | número | Segundos entre requisições para um site que não está na lista |
| `servidores` | objeto | Servidores que atendem vários sites. O `intervalo_s` de cada um vale para a **soma** das requisições a todos eles |
| `sites` | objeto | Limites de cada site. A chave é o endereço, em minúsculas, sem `https://` e com a porta, se houver |

```text
{
  "intervalo_padrao_s": 1,
  "servidores": {
    "<nome do servidor>": { "intervalo_s": 0.5 }
  },
  "sites": {
    "<endereço do site>": { <campos do site> },
    "<endereço do site>": { <campos do site> }
  }
}
```

O script só atualiza `sites`. `intervalo_padrao_s` e `servidores` são definidos por nós e preenchidos à mão.

Um site com `servidor` obedece aos **dois** limites. Por exemplo, `sapl.al.ac.leg.br` pede 60 segundos entre requisições e fica no servidor `interlegis`: o coletor espera 60 segundos entre as requisições a esse site e 0,5 segundo entre requisições a quaisquer sites do Interlegis.

Exemplo de um site que publica limites, com a lista de pastas proibidas resumida:

```json
{
  "sites": {
    "legisladocexterno.curitiba.pr.gov.br": {
      "grupo": "municipal",
      "intervalo_proposto_s": 1,
      "robots": "lido",
      "conferido_em": "2026-12-30",
      "intervalo_publicado_s": 5.0,
      "pastas_proibidas": ["/", "*.pdf"],
      "pastas_permitidas": ["*.html"],
      "horario_utc": "0400-0645",
      "intervalo_s": 5.0,
      "origem": "robots.txt"
    }
  }
}
```

Leitura do exemplo: esperar 5 segundos entre requisições, acessar só arquivos `.html` e só das 4h às 6h45 UTC (1h às 3h45 em Brasília).

### Campos de cada site

| Campo | Tipo | Quando aparece | Significado |
|---|---|---|---|
| `grupo` | texto | Sempre | Tipo de fonte: `federal`, `estadual`, `estadual/sapl`, `municipal`, `municipal/sapl`, `jurisprudencia` ou `apoio` (catálogos, sem normas) |
| `servidor` | texto | Se o site divide o servidor com outros | Nome do servidor em `servidores`. Preenchido à mão, pelo endereço IP ou pelo catálogo do Interlegis |
| **`intervalo_s`** | número | Sempre | **Segundos entre requisições: é o valor a usar** |
| `origem` | texto | Sempre | De onde vem o `intervalo_s`: `robots.txt` (publicado pelo site) ou `proposto` (definido por nós) |
| `intervalo_proposto_s` | número | Sempre | Segundos a usar quando o site não publica nenhum valor. Preenchido à mão |
| `intervalo_publicado_s` | número ou `null` | Se o site já foi lido | `Crawl-delay` ou `Request-rate` do `robots.txt`, em segundos; `null` se o site não publica |
| `pastas_proibidas` | lista de textos | Se o site já foi lido | Regras `Disallow`. **`/` quer dizer que o site inteiro é proibido**, exceto o que estiver em `pastas_permitidas`. Lista vazia: nada é proibido |
| `pastas_permitidas` | lista de textos | Se o site publica | Regras `Allow` |
| `horario_utc` | texto `HHMM-HHMM` | Se o site publica | Horário em que o site aceita robôs (`Visit-time`), em UTC |
| `cabecalhos_de_limite` | objeto (nome: valor) | Se a resposta traz | `Retry-After`, `RateLimit-*` e `X-RateLimit-*`, como em `{"retry-after": "30"}`. Não mudam o `intervalo_s`: o `Retry-After` diz quanto esperar depois de uma recusa |
| `autorizacao` | objeto | Se preenchido à mão | Decisão nossa de coletar em um site que proíbe robôs, com `motivo` e `data`, como em `{"motivo": "autorização do órgão, protocolo 123", "data": "2027-01-15"}`. Nenhum site tem esse campo hoje |
| `limite_documentado` | texto | Se preenchido à mão | Limite que só aparece na documentação do site |
| `limite_documentado_em` | texto (URL) | Se preenchido à mão | Página onde o limite está documentado |
| `robots` | texto | Sempre | Resultado da última leitura: `lido`, `sem robots.txt`, `sem resposta` ou o status HTTP do erro, como `HTTP 403` |
| `conferido_em` | texto `AAAA-MM-DD` | Sempre | Data da última tentativa de leitura |

"Sempre" vale depois da primeira execução do script. Um site recém-adicionado tem só `grupo` e `intervalo_proposto_s`.

### Como ler as pastas proibidas e permitidas

As regras seguem o `robots.txt` ([RFC 9309](https://www.rfc-editor.org/rfc/rfc9309.html)): `*` vale por qualquer texto e `$` marca o fim do endereço. Quando uma regra proibida e uma permitida valem para o mesmo endereço, vence a **mais longa**; em caso de empate, a permitida. Por isso, `dadosabertos.almg.gov.br` proíbe `/`, mas libera `/api/v2/`.

## Adicionar um site

Inclua o endereço em `sites`, com `grupo` e `intervalo_proposto_s` (e `servidor`, se ele dividir o servidor com outros da lista), e rode o script com `--pendentes`:

```json
"exemplo.leg.br": {"grupo": "municipal", "intervalo_proposto_s": 1}
```
