import re
import unittest
from pathlib import Path

from scripts import texto_ao_modelo

RAIZ = Path(__file__).resolve().parent
CHAMADA = re.compile(r"""\[\s*["'](pi|claude)["'],|["']bin["'], ["']agy["']|comando_da_agy\(""")
SEM_TEXTO_PELA_LIMPEZA = {
    "agy_isolada.py",
    "agy_preso.py",
    "crew_agy.py",
    "crew_cota_inline.py",
    "video/montar/depois.py",
    "video/revisar/neon.py",
}


def sem_limpeza(arquivos):
    return sorted(
        nome
        for nome, fonte in arquivos.items()
        if CHAMADA.search(fonte) and "texto_ao_modelo" not in fonte and nome not in SEM_TEXTO_PELA_LIMPEZA
    )


class TextoAoModelo(unittest.TestCase):
    def test_vai_sem_arroba_e_volta_igual(self):
        texto = "@/a @~/b fala com @ana em a@example.com"
        self.assertNotIn("@", texto_ao_modelo.limpar(texto))
        self.assertEqual(texto_ao_modelo.voltar(texto_ao_modelo.limpar(texto)), texto)

    def test_toda_chamada_a_um_modelo_passa_pela_limpeza(self):
        arquivos = {
            a.relative_to(RAIZ).as_posix(): a.read_text(encoding="utf-8")
            for a in RAIZ.rglob("*.py")
            if not a.name.startswith("test_")
        }
        self.assertEqual(sem_limpeza(arquivos), [])

    def test_chamada_nova_sem_limpeza_reprova(self):
        novas = {
            "a.py": 'run(["pi", "-p"])',
            "b.py": 'c = [\n    "claude",\n    "-p",\n]',
            "c.py": 'Path(x, "bin", "agy")',
        }
        self.assertEqual(sem_limpeza(novas), ["a.py", "b.py", "c.py"])


if __name__ == "__main__":
    unittest.main()
