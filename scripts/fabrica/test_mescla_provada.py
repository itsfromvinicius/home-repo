from unittest import mock

from scripts.fabrica import passo
from scripts.fabrica.test_passo import CORPO, HEAD, SEM_PROVA, VELHO, Cenario, registro


class MesclaProvada(Cenario):
    def test_rele_produto_e_prova_antes_de_juntar_e_desarma_se_mudaram(self):
        ler = passo.ler_estado
        self.github.pr["auto_merge"] = {"merge_method": "merge"}

        def trocar(*args):
            resultado = ler(*args)
            self.github.pr["body"] = CORPO.replace("**Muda o produto:** não", "**Muda o produto:** sim")
            return resultado

        with mock.patch.object(passo, "ler_estado", trocar):
            self.rodar()
        self.assertEqual(("pr", "merge", "12", "--disable-auto"), self.feitos[0])
        self.assertEqual("agent:blocked", self.feitos[1][-1])

    def test_sem_prova_concluida_deste_head_ate_baixa_para(self):
        self.github.pr["body"] = SEM_PROVA
        self.assertIn(": pessoa ", self.rodar())
        self.github.pr["body"] = CORPO.replace("PROVADO 100% REAL", "")
        self.assertIn(": juntar ", self.rodar())
        for marca in (
            "Prova depois de entrar",
            "PROVADO 100% REAL\nProva depois de entrar",
            "PROVADO 100% REAL\nNÃO COBERTO",
            "PROVADO 100% REAL\nProva depois de entrar:",
            "PROVADO 100% REAL\n## Prova real",
        ):
            self.github.pr["body"] = CORPO.replace("PROVADO 100% REAL", marca)
            self.assertIn(": pessoa ", self.rodar())
        self.github.pr["body"] = CORPO.replace(HEAD, VELHO)
        self.assertIn(": pessoa ", self.rodar())

    def test_alta_com_campos_de_prova_adiada_mesmo_sem_marca_visivel(self):
        for marca in ("", "<!-- Prova depois de entrar -->", "> Prova depois de entrar"):
            for campo in ("Primeiro caso real", "Provado agora"):
                with self.subTest(marca=marca, campo=campo):
                    self.github.pr["body"] = (
                        CORPO.replace("BAIXA", "ALTA") + f"\n{marca}\n**{campo}:** conferir na main"
                    )
                    self.assertIn(": pessoa ", self.rodar())

    def test_produto_exige_nao_explicito_do_autor_e_de_cada_revisor_independente(self):
        for resposta in ("", "sim", "talvez", "não sei", "não\nMuda o produto: sim"):
            self.github.pr["body"] = CORPO.replace("**Muda o produto:** não", f"Muda o produto: {resposta}")
            self.assertIn(": pessoa ", self.rodar())
            self.github.pr["body"] = CORPO
            outra = registro(HEAD)
            outra["body"] = outra["body"].replace("Muda o produto: não", f"Muda o produto: {resposta}")
            self.github.revisoes = [registro(HEAD), outra]
            self.assertIn(": pessoa ", self.rodar())
            self.github.revisoes = [registro(HEAD)]

    def test_registro_antigo_continua_valido_mas_nao_automatico(self):
        antigo = registro(HEAD)
        antigo["body"] = antigo["body"].replace("Muda o produto: não", "")
        self.github.pr["body"] = CORPO.replace("**Muda o produto:** não", "")
        self.github.revisoes = [antigo]
        with mock.patch.object(passo, "fazer") as fazer:
            self.rodar()
        vez, acao = fazer.call_args.args
        self.assertIsNone(vez.estado.falta_no_registro)
        self.assertEqual(passo.laco.PESSOA, acao.acao)

    def test_nao_herda_confirmacao_de_outro_head_ou_do_autor(self):
        atual = registro(HEAD)
        atual["body"] = atual["body"].replace("Muda o produto: não", "")
        self.github.revisoes = [registro(VELHO), atual]
        self.assertIn(": pessoa ", self.rodar())
        atual["body"] = registro(HEAD)["body"].replace("agent-review (execução 1)", "dono")
        self.assertIn(": pessoa ", self.rodar())

    def test_veto_por_caminho_inclusive_renomeado(self):
        for nome in (
            "scripts/apagar_teste.py",
            "scripts/chave_pagina.py",
            "scripts/robo_facebook/postar.py",
            "scripts/coletor/pessoa.py",
            "scripts/posts_x/gasto.py",
            "scripts/pods/api.py",
            "scripts/video/publicar/envio.py",
            "scripts/coletor/segredo.py",
            "scripts/crew_chefes_portao.py",
            "scripts/fabrica/passo.py",
            "scripts/fabrica/porta.py",
            "scripts/fabrica/porta_crew.py",
            "scripts/fabrica/laco.py",
            "scripts/freios/registro_da_pr.py",
            "scripts/crew_mesclar.py",
            "scripts/crew_porta.py",
            ".github/workflows/agent-loop.yml",
        ):
            with self.subTest(nome=nome):
                self.github.arquivos = [{"filename": "scripts/x.py", "previous_filename": nome}]
                self.assertIn(": pessoa ", self.rodar())
