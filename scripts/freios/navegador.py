import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.freios import partes

RAIZ = Path(__file__).resolve().parents[2]
PASTA = "scripts/posts_x"
NAO_COBRE = (
    ".agents/",
    ".claude/",
    ".pi/",
    "docs/adr/",
    "docs/video/",
    "docs/decisoes.md",
    "docs/fabrica.md",
    "public-skills/",
    "wiki/",
    "scripts/aprender/",
    "scripts/crew",
    "scripts/decisoes/",
    "scripts/fabrica/",
    "scripts/pesquisa/",
    "scripts/secondmate",
    "scripts/test_crew",
    "scripts/test_secondmate",
    ".sandcastle/",
    "scripts/mutar/",
    "scripts/radar/",
    "AGENTS.md",
    "CLAUDE.md",
    "CODING_STANDARDS.md",
    "GLOSSARY.md",
    "model_routing.json",
)
SEGUNDOS = {
    "test_vps": 129,
    "test_site": 86,
    "test_sininho_pagina": 58,
    "test_pacote_navegador": 42,
    "test_tela_pagina": 40,
    "test_tela_cheia": 31,
    "test_tela_anotar": 21,
    "test_tela_pc": 17,
    "test_tela_desfazer": 14,
    "test_tela_responder": 9,
    "test_primeiro_envio": 7,
    "test_achados_app": 6,
    "test_video_na_tela": 4,
    "test_sugestao": 4,
}
SEGUNDOS_DOS_OUTROS = 1
ABERTO = re.compile(r"\) += \d+<(.+)>$", re.MULTILINE)
COMPILADO = re.compile(r"__pycache__/([^/]+?)\.cpython-\d+\.pyc$")


def coberto(arquivo):
    return not arquivo.startswith(NAO_COBRE)


def mudados(base, raiz=RAIZ):
    if not base:
        return []
    pedido = ["git", "-c", "core.quotePath=false", "diff", "--name-only", "--no-renames", f"{base}...HEAD"]
    feito = subprocess.run(pedido, cwd=raiz, capture_output=True, text=True, encoding="utf-8", check=False)
    return feito.stdout.splitlines() if feito.returncode == 0 else []


def precisa(arquivos):
    return not arquivos or any(map(coberto, arquivos))


def decidir(arquivos):
    if precisa(arquivos):
        return "rodar=sim", "navegador: estes testes vão rodar"
    motivo = f"nenhum dos {len(arquivos)} arquivos mudados está no que eles cobrem (lista NAO_COBRE em scripts/freios/navegador.py)"
    return "rodar=nao", f"navegador: os testes do X NÃO rodaram: {motivo}"


def abertos(registro, raiz=RAIZ):
    inicio = f"{raiz}{os.sep}"
    dentro = {c for c in ABERTO.findall(registro) if c.startswith(inicio)}
    if not dentro:
        raise ValueError("o registro do strace não tem nenhum arquivo do repositório: a conferência não viu nada")
    nomes = {COMPILADO.sub(r"\1.py", c[len(inicio) :]) for c in dentro if not os.path.isdir(c)}
    return {nome for nome in nomes if not coberto(nome)}


def pesos(testes):
    return {nome: SEGUNDOS.get(nome.rpartition(".")[2], SEGUNDOS_DOS_OUTROS) for nome in map(partes.modulo, testes)}


def da_parte(testes, qual, quantas):
    donos = partes.dividir(pesos(testes), quantas)
    return [teste for teste in testes if donos[partes.modulo(teste)] == qual - 1]


def tocados(evento, dados, raiz=RAIZ):
    if evento == "open":
        textos = [dados[0]]
    elif evento == "subprocess.Popen":
        textos = dados[1] if isinstance(dados[1], (list, tuple)) else [dados[1]]
    else:
        return set()
    inteiros = [os.path.abspath(os.fsdecode(t)) for t in textos if isinstance(t, (str, bytes, os.PathLike))]
    dentro = [t[len(f"{raiz}{os.sep}") :].replace(os.sep, "/") for t in inteiros if t.startswith(f"{raiz}{os.sep}")]
    return {t for t in dentro if not coberto(t)}


def conferir_o_que_abre(vistos):
    class OQueOsTestesAbrem(unittest.TestCase):
        def test_nada_que_a_lista_diz_nao_cobrir(self):
            self.assertEqual(
                sorted(vistos),
                [],
                "tire estes de NAO_COBRE, em scripts/freios/navegador.py: mudá-los precisa rodar o navegador",
            )

    return OQueOsTestesAbrem("test_nada_que_a_lista_diz_nao_cobrir")


def load_tests(_carregador, _testes, _padrao):
    qual, quantas = partes.pedida(os.environ.get("PARTE", ""))
    vistos = set()
    sys.addaudithook(lambda evento, dados: vistos.update(tocados(evento, dados)))
    carregador = unittest.TestLoader()
    testes = list(partes.achatar(carregador.discover(str(RAIZ / PASTA), top_level_dir=str(RAIZ))))
    if carregador.errors:
        raise ImportError("\n".join(carregador.errors))
    meus = da_parte(testes, qual, quantas)
    if not meus:
        raise ValueError(f"a parte {qual} de {quantas} ficou sem nenhum teste")
    sys.stderr.write(f"navegador, parte {qual} de {quantas}: {len(meus)} dos {len(testes)} testes\n")
    return unittest.TestSuite([*meus, conferir_o_que_abre(vistos)])


def main(argumentos):
    if not argumentos:
        saida, aviso = decidir(mudados(os.environ.get("BASE", "")))
        print(saida)
        print(aviso, file=sys.stderr)
        return 0
    achados = sorted(abertos(Path(argumentos[0]).read_text(encoding="utf-8", errors="replace")))
    for achado in achados:
        print(
            f"os testes do navegador abriram {achado}: tire de NAO_COBRE, em scripts/freios/navegador.py",
            file=sys.stderr,
        )
    return 1 if achados else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
