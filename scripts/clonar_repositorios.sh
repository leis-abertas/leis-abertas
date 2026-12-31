#!/bin/sh
# Sistema operacional: macOS e Linux. No Windows, use clonar_repositorios.cmd.
# Clona o código e os repositórios de legislação numa pasta base, lado a lado, e os liga.
#   sh clonar_repositorios.sh            todos
#   sh clonar_repositorios.sh to sp      só esses (nomes sem o prefixo "legislacao-")
# Pula os já clonados.
TODOS="federal ac al am ap ba ce df es go ma mg ms mt pa pb pe pi pr rj rn ro rr rs sc se sp to"

pedidos=$(echo "${*:-$TODOS}" | tr '[:upper:]' '[:lower:]')
for nome in $pedidos; do
  case " $TODOS " in
    *" $nome "*) ;;
    *) echo "Repositório desconhecido: $nome. Use: $TODOS" >&2; exit 2 ;;
  esac
done

# dentro de um clone do código, a base é a pasta acima dele; baixado sozinho, é ./leis-abertas
aqui=$(cd "$(dirname "$0")" && pwd) || exit 1
if [ -f "$aqui/repositorios.py" ]; then
  base=$(cd "$aqui/../.." && pwd)
elif [ "$(basename "$PWD")" = leis-abertas ]; then
  base=$PWD
else
  base=$PWD/leis-abertas
fi
mkdir -p "$base" || exit 1

falhas=
clonar() {
  if [ -f "$base/$1/README.md" ]; then
    echo "$1: já clonado"
  else
    git clone "https://github.com/leis-abertas/$1" "$base/$1" || falhas="$falhas $1"
  fi
}

clonar leis-abertas
for nome in $pedidos; do
  clonar "legislacao-$nome"
done

python3 -I "$base/leis-abertas/scripts/ligar_repositorios.py" || falhas="$falhas ligação"

if [ -n "$falhas" ]; then
  echo "Falharam:$falhas" >&2
  exit 1
fi
