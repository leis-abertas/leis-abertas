"""Testes do runner privado CONFAZ; nunca executam --apply real."""
import copy
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from pular import pular_se_faltar
with pular_se_faltar():
    from confaz_promover110_privado_20261027 import BASE, CANDIDATES, QA, sha, verify_manifest, validate_candidate, create_exclusive


class PromoverCONFAZ(unittest.TestCase):
    def test_gravacao_exclusiva_nao_sobrescreve(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source, target = base / 'pronto', base / 'norma'
            source.write_bytes(b'integral')
            create_exclusive(source, target)
            self.assertFalse(source.exists())
            source2 = base / 'outro'
            source2.write_bytes(b'diferente')
            with self.assertRaises(FileExistsError):
                create_exclusive(source2, target)
            self.assertEqual(target.read_bytes(), b'integral')

    def test_symlink_ja_existente_nao_e_seguido(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / 'pronto'
            source.write_bytes(b'integral')
            target = base / 'norma'
            target.symlink_to(base / 'ausente')
            with self.assertRaises(FileExistsError):
                create_exclusive(source, target)
            self.assertFalse((base / 'ausente').exists())

    def test_manifesto_detecta_artefato_alterado(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            base = Path(tmp)
            source = base / 'fonte'
            source.write_bytes(b'oficial')
            manifest = base / 'manifesto.json'
            manifest.write_text(json.dumps(dict(arquivos=[dict(arquivo=str(source.relative_to(ROOT)), sha256=sha(source.read_bytes()), bytes=7)])))
            expected = sha(manifest.read_bytes())
            verify_manifest(manifest, expected)
            source.write_bytes(b'alterado')
            with self.assertRaises(ValueError):
                verify_manifest(manifest, expected)

if __name__ == '__main__':
    unittest.main()
