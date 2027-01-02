import re
import unittest
from pathlib import Path

from scripts.fabrica import atualiza_aviso, estado

RAIZ = Path(__file__).resolve().parents[2]
MAPA = "".join(
    (RAIZ / "docs" / f"fabrica-mapa{parte}.md").read_text(encoding="utf-8") for parte in ("", "-etapas", "-conflito")
)
AGENTES = RAIZ / ".sandcastle/agent-workflows"
FLUXOS = RAIZ / ".github/workflows"
COMUM = (AGENTES / "shared/common.ts").read_text(encoding="utf-8")
PADRAO = "modelo padrão do Claude Code"
CODIGOS = {
    "implement": AGENTES / "implement/implement.ts",
    "implement-pr": AGENTES / "implement-pr/implement-pr.ts",
    "review": AGENTES / "review/review.ts",
    "update-branch": RAIZ / ".sandcastle/update-branch/update-branch.ts",
    "destrava": AGENTES / "destrava/destrava.ts",
    "explore": AGENTES / "explore/explore.ts",
    "research": AGENTES / "explore/explore.ts",
    "spec": AGENTES / "spec/spec.ts",
    "triage": AGENTES / "explore/explore.ts",
    "prototype": AGENTES / "explore/explore.ts",
    "benchmark": AGENTES / "explore/explore.ts",
}
CITA_MODELO = re.compile(rf"(?:Opus|Sonnet|Haiku|Fable) [\d.]*\d|{PADRAO}")
CITA_ETAPA = re.compile(
    r"(?<![\w:-])(implement-pr|implement|review|update-branch|destrava|explore|research|spec|tickets"
    r"|triage|prototype|benchmark)(?![\w-])"
)
CAIXA = re.compile(r'\w+[\[{]"([^"]+)"[\]}]')


def modelos():
    tabela = re.search(r"const models = \{([^}]+)\}", COMUM)[1]
    dos_papeis = dict(re.findall(r'(\w+): "claude-([a-z0-9-]+)"', tabela))
    dos_tickets = (FLUXOS / "agent-tickets.yml").read_text(encoding="utf-8")
    pedidos = {"tickets": re.search(r"claude -p --model claude-([a-z0-9-]+)", dos_tickets)[1]}
    assert pedidos["tickets"] == dos_papeis["analysis"]
    achados = {}
    for etapa, pedido in pedidos.items():
        familia, _, versao = pedido.partition("-")
        achados[etapa] = f"{familia.title()} {versao.replace('-', '.')}"
    for etapa, arquivo in CODIGOS.items():
        pedido = re.search(r"claudeAgent\(([^)]+)\)", arquivo.read_text(encoding="utf-8"))[1]
        papel = re.findall(r'"(\w+)"', pedido)[-1 if arquivo.name == "explore.ts" and etapa != "explore" else 0]
        familia, _, versao = dos_papeis[papel].partition("-")
        achados[etapa] = f"{familia.title()} {versao.replace('-', '.')}"
    return achados


def codigo():
    nomes = [*RAIZ.glob("scripts/**/*.py"), *FLUXOS.glob("*.yml")]
    return "".join(n.read_text(encoding="utf-8") for n in nomes if not n.name.startswith("test_"))


class Mapa(unittest.TestCase):
    def test_toda_etiqueta_de_estado_esta_no_mapa(self):
        for etiqueta in estado.ESTADOS | {atualiza_aviso.ROTULO}:
            with self.subTest(etiqueta=etiqueta):
                self.assertRegex(MAPA, rf"(?<![\w-]){etiqueta}(?![\w-])")

    def test_o_mapa_nao_cita_etiqueta_que_nao_existe(self):
        fonte = codigo()
        for etiqueta in set(re.findall(r"agent:[a-z]+(?:-[a-z]+)*", MAPA)):
            with self.subTest(etiqueta=etiqueta):
                base = etiqueta.removesuffix("-queued")
                self.assertRegex(fonte, rf"{base}(?![a-z-]|:)|{etiqueta}(?![a-z-])")

    def test_os_fluxos_do_mapa_sao_os_do_repositorio(self):
        existentes = {arquivo.stem for arquivo in FLUXOS.glob("agent-*.yml")}
        self.assertEqual(set(re.findall(r"agent-[a-z]+(?:-[a-z]+)*", MAPA)), existentes)

    def test_cada_caixa_com_llm_mostra_o_modelo_da_etapa(self):
        reais, vistas = modelos(), set()
        for caixa in CAIXA.findall("".join(re.findall(r"```mermaid\n(.*?)```", MAPA, re.S))):
            with self.subTest(caixa=caixa):
                etapas, citados = CITA_ETAPA.findall(caixa), CITA_MODELO.findall(caixa)
                self.assertEqual(citados, [reais[etapa] for etapa in etapas])
                vistas.update(etapas)
        self.assertEqual(vistas, set(reais))

    def test_a_tabela_dos_fluxos_mostra_o_modelo(self):
        reais = modelos()
        reais |= {"etapa": reais["explore"]}
        self.assertIn(reais["research"], MAPA.split("| `agent-etapa` |")[1].splitlines()[0])
        for nome, quem in re.findall(r"^\| `agent-([a-z-]+)` \|[^|]+\| ([^|]+) \|$", MAPA, re.M):
            with self.subTest(fluxo=nome):
                self.assertTrue(quem.startswith(reais.get(nome, "código")), quem)

    def test_so_o_explore_define_esforco(self):
        self.assertEqual(COMUM.count("effort"), 1)
        self.assertIn('trial || role === "selection" ? { effort: "low" as const }', COMUM)
        explore = CODIGOS["explore"].read_text(encoding="utf-8")
        self.assertIn('claudeAgent(selecting ? "selection" : "analysis")', explore)
        for arquivo in CODIGOS.values():
            self.assertNotIn("effort", arquivo.read_text(encoding="utf-8"))
        self.assertNotIn("--effort", codigo())
        for caixa in CAIXA.findall(MAPA):
            with self.subTest(caixa=caixa):
                self.assertEqual("esforço low" in caixa, "explore" in CITA_ETAPA.findall(caixa))


if __name__ == "__main__":
    unittest.main()
