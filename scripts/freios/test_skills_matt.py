import hashlib
import re
import unittest
from pathlib import Path

MATT = "mattpocock/skills@558baad362af1352fb24c7998d758ba15ed8d581"
PARA_A_TRAVA_DE_VAZAMENTO = " {16}← domain terms"
FORA_DO_ORIGINAL = {("grilling", "LAVISH.md"), ("domain-modeling", "CONTEXT-FORMAT.md")}
ORIGINAIS = {
    "research": "a6249157ec7f47797901f3085c65b08e38afae351e85b2ff3686f8af8de959a5",
    "prototype": "d12999edf4636bbcb7fe955f5044cb0a21573e4ca73b4ae4bf008b42eac44f3d",
    "domain-modeling": "fb176eabf26edc2787d3181813607eb6e5032fe2d558e4b4ab8759c8abd85c18",
    "grilling": "169187908a9a5ccee5e363f9c54431b02b04f0ab77b8c41191a7142ac5fbb812",
    "grill-with-docs": "82c1260cc740362f058733c764da971e16b3f0a16562f0d572485ce3f1a6f0c1",
    "wayfinder": "ae2469fa65c3cd581a7557922c6835e40d4a166d2483714fc00c944116b8d0e3",
}


class SkillsMatt(unittest.TestCase):
    def test_originais_exceto_pagina_lavish(self):
        for nome, esperado in ORIGINAIS.items():
            with self.subTest(skill=nome):
                self.assertEqual(self.hash_da_skill(nome), esperado, MATT)

    def hash_da_skill(self, nome):
        pasta = Path(__file__).resolve().parents[2] / ".agents/skills" / nome
        soma = hashlib.sha256()
        for arquivo in sorted(pasta.rglob("*")):
            caminho = arquivo.relative_to(pasta).as_posix()
            if not arquivo.is_file() or (nome, caminho) in FORA_DO_ORIGINAL:
                continue
            dados = arquivo.read_bytes()
            if caminho == "SKILL.md" and nome in ("grilling", "grill-with-docs", "wayfinder"):
                dados, n = re.subn(rb"\n## Decisions on a lavish page\n\n[^\n]*LAVISH.md[^\n]*\n", b"", dados)
                self.assertEqual(n, 1)
            if (nome, caminho) == ("domain-modeling", "SKILL.md"):
                dados, n = re.subn(PARA_A_TRAVA_DE_VAZAMENTO.encode(), b"", dados)
                self.assertEqual(n, 3)
            soma.update(caminho.encode() + b"\0" + dados)
        return soma.hexdigest()
