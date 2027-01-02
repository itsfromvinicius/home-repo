import ast
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.freios.github_api import corpos_em_ordem, registro_datado
from scripts.freios.registro_da_pr import Pr, decidir
from scripts.freios.graves import grave, sim_registrado
from scripts.freios.test_registrar_na_pr import HEAD, REVISAO_ARGS, ClienteFalso, rodar

RAIZ = Path(__file__).resolve().parents[2]


def dependencias(nome):
    arvore = ast.parse((RAIZ / nome).read_text(encoding="utf-8"))
    for no in ast.walk(arvore):
        if not isinstance(no, (ast.Import, ast.ImportFrom)):
            continue
        modulo = getattr(no, "module", "") or ""
        for item in no.names:
            caminho = ".".join(filter(None, (modulo, item.name))).replace(".", "/")
            if caminho.startswith(("scripts/aprender/", "scripts/coletor/", "scripts/fabrica/")):
                yield caminho + ".py" if (RAIZ / (caminho + ".py")).is_file() else modulo.replace(".", "/") + ".py"


class Graves(unittest.TestCase):
    def revisao(self, *opcoes, nota=""):
        cliente = ClienteFalso()
        with patch.dict("os.environ", GITHUB_ACTIONS=""):
            codigo, saida = rodar(cliente, *REVISAO_ARGS, "--publicar", *opcoes, nota=nota)
        self.assertEqual(codigo, 0, saida)
        return cliente.escritas[0][2]["body"]

    def autorizado(self, corpo):
        dados = dict(body=corpo, commit_id=HEAD, author_association="OWNER", submitted_at="agora")
        return sim_registrado(registro_datado(dados), HEAD)

    def test_autorizacao_na_ida_e_volta_do_registrador(self):
        sim = ("--exige-pessoa", "sim", "--sim-do-dono", "de acordo")
        exemplo = self.revisao(*sim).splitlines()[-3:-1]
        nota = "\n".join(["Exemplo de preenchimento:", *exemplo, "Achados: ..."])
        self.assertFalse(self.autorizado(self.revisao("--exige-pessoa", "não", nota=nota)))
        self.assertTrue(self.autorizado(self.revisao(*sim, nota=nota)))

    def test_correcao_do_registro_so_veta_a_versao_indicada(self):
        revisao = dict(body=self.revisao("--exige-pessoa", "não"), author_association="OWNER", commit_id=HEAD)
        for sha, autor, libera in (
            (HEAD, "OWNER", False),
            (HEAD[:7].upper(), "OWNER", False),
            ("0" * 40, "OWNER", True),
            (HEAD, "NONE", True),
        ):
            with self.subTest(sha=sha, autor=autor):
                nota = dict(body=f"Correção do registro em `{sha}`: achado aberto", author_association=autor)
                registros = corpos_em_ordem([nota, dict(revisao, submitted_at="agora")])
                ok, motivo = decidir(Pr("Door: two-way", HEAD, registros=registros, arquivos=["docs/x.md"]))
                self.assertEqual(ok, libera, motivo)
                if not libera:
                    self.assertIn("correção do registro", motivo)

    def test_comentario_comum_nao_esconde_correcao_do_dono(self):
        comum = dict(body="Conferi a documentação.", author_association="MEMBER")
        veto = dict(body=f"Correção do registro em {HEAD}: achado aberto", author_association="OWNER")
        for notas in ([comum, veto], [veto, comum]):
            pr = Pr("Door: two-way", HEAD, registros=corpos_em_ordem(notas), arquivos=["docs/x.md"])
            ok, motivo = decidir(pr)
            self.assertFalse(ok, motivo)
            self.assertIn("correção do registro", motivo)

    def test_sha_fora_da_primeira_linha_nao_corrige_o_registro(self):
        for texto in (f"Correção do registro em {'0' * 40}\nOutra versão: {HEAD}", f"Sem correção do registro: {HEAD}"):
            nota = dict(body=texto, author_association="OWNER")
            pr = Pr("Door: two-way", HEAD, registros=corpos_em_ordem([nota]), arquivos=["docs/x.md"])
            ok, motivo = decidir(pr)
            self.assertTrue(ok, motivo)

    def test_cada_campo_do_cabecalho_e_unico(self):
        corpo = self.revisao("--muda-produto", "não", "--exige-pessoa", "sim", "--sim-do-dono", "de acordo")
        self.assertTrue(self.autorizado(corpo))
        for linha in corpo.splitlines()[2:-1]:
            with self.subTest(campo=linha.partition(":")[0]):
                self.assertFalse(self.autorizado(corpo.replace(linha, f"{linha}\n{linha}")))

    def test_tabela_das_etapas_e_grave(self):
        for nome in ("etapas.json", "fluxo_das_etapas.py"):
            self.assertTrue(grave([f"scripts/fabrica/{nome}"]), nome)

    def test_importacoes_da_trava(self):
        fila = {"scripts/aprender/vazamento.py", "scripts/aprender/apoio_vazamento.py"}
        vistos = set()
        while fila:
            nome = fila.pop()
            vistos.add(nome)
            with self.subTest(nome=nome):
                self.assertTrue(grave([nome]))
            fila.update(set(dependencias(nome)) - vistos)

    def test_permissoes_do_porteiro_e_entrada(self):
        for arquivo in ("porteiro.py", "entrada.py"):
            imports = set(dependencias("scripts/fabrica/" + arquivo))
            self.assertIn("scripts/fabrica/agente.py", imports)
            for nome in imports:
                self.assertTrue(grave([nome]), nome)

    def test_medidas_do_ticket_sozinho_exige_revisao(self):
        pr = Pr("Door: two-way", HEAD, registros=[], arquivos=["scripts/fabrica/medidas_do_ticket.py"])
        ok, motivo = decidir(pr)
        self.assertFalse(ok, motivo)

    def test_decisao_e_escrita(self):
        for nome in (
            "scripts/fabrica/passo.py",
            "scripts/fabrica/escolha_do_passo.py",
            "scripts/fabrica/laco.py",
            "scripts/fabrica/porteiro.py",
            "scripts/fabrica/entrada.py",
            "scripts/fabrica/dependencia_de_pr.py",
            "scripts/fabrica/cota_etapa.py",
            "scripts/fabrica/selecao.py",
            "scripts/fabrica/atualiza_pr.py",
            "scripts/fabrica/apoio_atualiza_pr.py",
            "scripts/fabrica/registro_do_revisor.py",
            "scripts/fabrica/porta.py",
            "scripts/fabrica/porta_crew.py",
            "scripts/fabrica/ligar.py",
            "scripts/fabrica/ligar_agente.py",
            "scripts/fabrica/blindar.sh",
            "scripts/fabrica/cercar.py",
            "scripts/fabrica/resolvido.py",
            "scripts/fabrica/selar.py",
            "scripts/fabrica/claude-gerenciado.json",
            "scripts/fabrica/chamada.yml",
            "scripts/fabrica/chamada-agente.yml",
            "scripts/fabrica/lista.json",
            "scripts/fabrica/fila.py",
            "scripts/fabrica/passo_do_mapa.py",
            "scripts/fabrica/achado.py",
            "scripts/fabrica/atualiza_git.py",
            "scripts/fabrica/atualiza_aviso.py",
        ):
            self.assertTrue(grave([nome]), nome)
        for nome in (
            "ensaio.py",
            "medicao.py",
            "novo.py",
            "__main__.py",
            "meta.py",
            "fila_extra.py",
        ):
            self.assertFalse(grave(["scripts/fabrica/" + nome]), nome)

    def test_excecoes(self):
        for nome in (
            "scripts/freios/test_graves.py",
            "scripts/posts_x/LEIAME.md",
            "scripts/posts_x/telas/outras.test.cjs",
            ".sandcastle/agent-workflows/implement/implement.test.ts",
            "scripts/crew_filtro.py",
            "scripts/crew_ciclo_recursos.py",
            "scripts/crew_cota.py",
        ):
            self.assertFalse(grave([nome]), nome)
        for nome in (
            ".github/workflows/test_x.yml",
            ".githooks/test_x",
            ".github/actions/a.test.ts",
            ".github/actions/a.test.cjs",
            ".githooks/a.test.cjs",
            "scripts/posts_x/telas/outras.test.mjs",
            "scripts/posts_x/telas/test.cjs",
            ".github/workflows/x.md",
            "scripts/crew_mesclar.py",
            ".pi/extensions/crew-trava.ts",
        ):
            self.assertTrue(grave([nome]), nome)
        self.assertTrue(grave(["scripts/freios/test_graves.py", "scripts/aprender/vazamento.py"]))
        self.assertTrue(grave([]))
