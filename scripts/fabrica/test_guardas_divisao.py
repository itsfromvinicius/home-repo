import unittest
from unittest.mock import patch

from scripts.fabrica import divisao, fila
from scripts.fabrica.simulador import ROBO
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, LISTA, PAI, PLANO, SPEC, GitHub, Recusa
from scripts.fabrica.test_retomada_spec import criar


class Tamanho(unittest.TestCase):
    def test_lista_cabe_no_limite_com_acentos_sem_escapes(self):
        fatia = dict(PLANO[1])
        plano = [PLANO[0], fatia]
        tamanho = len(divisao.lista(plano, "selo", "fonte"))
        fatia["criterios"] = [fatia["criterios"][0] + "a" * (65536 - tamanho)]
        texto = divisao.lista(plano, "selo", "fonte")
        self.assertIn('"titulo":"Histórico"', texto)
        self.assertEqual(len(texto), 65536)
        fatia["criterios"][0] += "a"
        with self.assertRaisesRegex(Recusa, "plano não cabe"):
            divisao.lista(plano, "selo", "fonte")

    def test_previsao_reserva_vinte_digitos_por_dependencia(self):
        confirmada = GitHub().recursos[PAI], "fonte"
        anteriores = {1: {"number": 10**19}}
        fatia = dict(PLANO[1])
        tamanho = len(divisao.tarefa(confirmada, 2, fatia, anteriores)["body"])
        fatia["entrega"] += "a" * (65536 - tamanho)
        divisao.prever_tarefas(confirmada, [PLANO[0], fatia])
        self.assertEqual(len(divisao.tarefa(confirmada, 2, fatia, anteriores)["body"]), 65536)
        fatia["entrega"] += "a"
        with self.assertRaisesRegex(Recusa, "tarefa não cabe"):
            divisao.prever_tarefas(confirmada, [PLANO[0], fatia])


class Autoridade(unittest.TestCase):
    def test_permissao_e_identidade_sao_necessarias(self):
        gh = GitHub()
        for identidade in (41, 43):
            self.assertFalse(divisao.escreve(gh, dict(DONO, id=identidade)))
        gh.recursos["collaborators/dono/permission"]["permission"] = "read"
        self.assertFalse(divisao.escreve(gh, DONO))
        for login in ("aaa", "zzz"):
            autor = dict(DONO, login=login)
            gh.recursos[f"collaborators/{login}/permission"] = {"user": autor, "permission": "write"}
            self.assertTrue(divisao.autoria(gh, {"user": autor, "body": SPEC}))

    def test_bot_com_uma_unica_origem(self):
        gh = GitHub()
        bot = dict(ROBO, id=41898282)
        self.assertTrue(divisao.autoria(gh, {"user": bot, "body": SPEC}))
        for identidade in (41898281, 41898283):
            self.assertFalse(divisao.autoria(gh, {"user": dict(bot, id=identidade), "body": SPEC}))
        for corpo in (SPEC + SPEC, SPEC + "texto"):
            self.assertFalse(divisao.autoria(gh, {"user": bot, "body": corpo}))

    def test_sem_escrita_nao_pode_atestar_plano_nem_conclusao(self):
        for prefixo in (divisao.PLANO, divisao.FIM):
            gh = criar(7)
            intruso = {"id": 9, "login": "visitante"}
            gh.recursos["collaborators/visitante/permission"] = {"permission": "read", "user": intruso}
            for item in gh.recursos[COMENTARIOS]:
                if item["body"].startswith(prefixo):
                    item["user"] = intruso
            self.assertFalse(divisao.livre(gh, gh.recursos["issues/3"]["body"], 3))

    def test_versao_e_etiqueta_exatas(self):
        gh = criar(0)
        spec = gh.recursos[PAI]
        for selo in ("0" * 64, "f" * 64):
            with self.assertRaises(Recusa):
                divisao.ler(gh, 2, selo, DONO)
        for nome in ("agent:a", "agent:z"):
            spec["labels"] = [{"name": nome}]
            with self.assertRaises(Recusa):
                divisao.ler(gh, 2, divisao.versao(spec), DONO)

    def test_mapa_e_decisoes_sao_obrigatorios(self):
        for trecho in ("## Decisões de implementação", "<!-- spec-do-mapa:1 -->"):
            gh = GitHub(SPEC.replace(trecho, ""))
            gh.confirmar()
            with self.assertRaisesRegex(Recusa, "formato de spec"):
                divisao.ler(gh, 2, divisao.versao(gh.recursos[PAI]), DONO)

    def test_endereco_e_etiqueta_do_mapa(self):
        gh = criar(0)
        spec = gh.recursos[PAI]
        for numero, nome in ((0, "wayfinder:map"), (9, "wayfinder:map"), (1, "wayfinder:a"), (1, "wayfinder:z")):
            spec["parent_issue_url"] = f"https://api.github.com/repos/dono/repo/issues/{numero}"
            gh.recursos["issues/1"] = {"labels": [{"name": nome}]}
            with self.assertRaisesRegex(Recusa, "filha do mapa"):
                divisao.ler(gh, 2, divisao.versao(spec), DONO)

    def test_admissao_recusa_versao_e_corpo_divergentes(self):
        gh = criar(7)
        corpo = gh.recursos["issues/3"]["body"]
        selo = divisao.versao(gh.recursos[PAI])
        for outro in ("0" * 64, "f" * 64):
            with patch.object(gh, "todas", side_effect=self.fail):
                self.assertFalse(divisao.livre(gh, corpo.replace(selo, outro), 3))
        for prefixo in ("!", "z"):
            self.assertFalse(divisao.livre(gh, prefixo + corpo, 3))

    def test_troca_de_aceite_antes_de_gravar(self):
        for identidade in (101, 10):
            gh = criar(0)
            gh.trocar_depois(
                COMENTARIOS, lambda recursos, numero=identidade: recursos[COMENTARIOS][0].update(id=numero)
            )
            with self.assertRaisesRegex(Recusa, "confirmação mudou"):
                gh.dividir()
            self.assertFalse(gh.efeitos)

    def test_tarefa_alterada_para_antes_do_vinculo(self):
        for titulo in ("!", "z"):
            gh = criar(2)
            gh.recursos["issues/3"]["title"] = titulo
            with self.assertRaisesRegex(Recusa, "já criada mudou"):
                gh.dividir()
            self.assertEqual(len(gh.efeitos), 2)


class Conjunto(unittest.TestCase):
    def test_lotes_e_fronteiras_de_pagina(self):
        for tamanho in (99, 100, 101, 201):
            gh = criar(2)
            registros = [{} for _ in range(tamanho - 1)] + [gh.recursos["issues/3"]]
            for inicio in range(0, tamanho + 1, 100):
                gh.recursos[LISTA[:-1] + str(inicio // 100 + 1)] = registros[inicio : inicio + 100]
            with patch.object(gh, "pedir", side_effect=self.paginas(gh, tamanho)):
                self.assertEqual(divisao.existentes(gh, 2), {1: registros[-1]})

    def test_lote_acima_do_limite_nao_e_fim_de_lista(self):
        for tamanho in (101, 201):
            gh = criar(2)
            gh.recursos[LISTA[:-1] + "2"] = gh.recursos[LISTA]
            gh.recursos[LISTA] = [{} for _ in range(tamanho)]
            with patch.object(gh, "pedir", side_effect=self.paginas(gh, tamanho)):
                self.assertEqual(divisao.existentes(gh, 2), {1: gh.recursos["issues/3"]})

    def paginas(self, gh, tamanho):
        pedir = gh.pedir
        pendentes = iter(range(1, tamanho // 100 + 2))

        def ler(metodo, rota):
            if rota.startswith("issues?"):
                self.assertEqual(rota, LISTA[:-1] + str(next(pendentes)))
            return pedir(metodo, rota)

        return ler

    def test_terceira_entrega_depende_da_segunda(self):
        nova = "3. Como dona quero exportar o histórico."
        gh = GitHub(SPEC.replace("## Decisões de implementação", nova + "\n\n## Decisões de implementação"))
        gh.recursos["issues/5/dependencies/blocked_by"] = []
        gh.confirmar()
        exportar = dict(PLANO[0], titulo="exportar o histórico", entrega="Exportar", historias=[3], depende=[2])
        gh.dividir([*PLANO, exportar])
        terceira = gh.recursos["issues/5"]
        self.assertIn("exportar o histórico", terceira["title"])
        self.assertNotIn("responder no celular", terceira["body"])
        with patch.object(divisao, "prova_da_pr", return_value=True):
            self.assertTrue(divisao.livre(gh, terceira["body"], 5, [{"number": 4}]))
            self.assertFalse(divisao.livre(gh, terceira["body"], 5, [{"number": 3}]))

    def test_nao_retoma_sem_plano_ou_com_buraco(self):
        gh = criar(2)
        with self.assertRaises(Recusa):
            divisao.retomar(gh, 2, PLANO, None)
        item = gh.recursos["issues/3"]
        item["body"] = item["body"].replace(":1 -->", ":2 -->")
        with self.assertRaises(Recusa):
            divisao.retomar(gh, 2, PLANO, PLANO)

    def test_indice_zero_nao_e_a_ultima_filha(self):
        gh = criar(7)
        self.assertTrue(divisao.livre(gh, gh.recursos["issues/3"]["body"], 3))
        texto = gh.recursos["issues/4"]["body"].replace(":2 -->", ":0 -->")
        with patch.object(divisao, "tarefa", wraps=divisao.tarefa) as tarefa:
            self.assertFalse(divisao.livre(gh, texto, 4))
        self.assertEqual([chamada.args[1] for chamada in tarefa.call_args_list], [1, 2])

    def test_fila_exige_achado_pronto(self):
        gh = GitHub()
        gh.recursos["issues/4"] = {"title": "Avulsa"}
        pedido = fila.Pedido(4, "", frozenset(), "corpo")
        with patch.object(fila.achado, "na_fila", return_value=("suspenso", None)):
            self.assertFalse(fila.livres(gh, [pedido], 1))
