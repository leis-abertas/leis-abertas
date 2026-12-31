"""Registro explícito de documentos preservados mas ainda sem íntegra validada."""
import json
from pathlib import Path, PurePosixPath
import re

REGISTRO = 'scripts/dados/pendencias-integralidade-publicadas.json'


def carregar(raiz):
    path = Path(raiz) / REGISTRO
    if not path.exists():
        return {}
    raw = path.read_bytes()
    dados = json.loads(raw)
    if not isinstance(dados.get('pendentes'), list):
        raise ValueError('registro de integralidade sem lista de pendentes')
    saida = {}
    for item in dados['pendentes']:
        nome = item['path']
        p = PurePosixPath(nome)
        if (p.is_absolute() or '..' in p.parts or p.suffix != '.md'
                or p.parts[0] not in {'federal', 'estaduais', 'reguladores', 'jurisprudencia', 'tratados', 'municipais'}
                or any(x.startswith(('_', '.')) for x in p.parts)):
            raise ValueError('caminho inválido no registro de integralidade: ' + nome)
        if nome in saida:
            raise ValueError('pendência duplicada: ' + nome)
        if not item.get('motivo') or not item.get('evidencia'):
            raise ValueError('pendência sem motivo ou evidência: ' + nome)
        if not re.fullmatch('[a-f0-9]{64}', item.get('sha256_md', '')):
            raise ValueError('pendência sem hash do documento auditado: ' + nome)
        saida[nome] = item
    return saida
