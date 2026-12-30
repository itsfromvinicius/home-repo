import base64
import hashlib
import json
import threading
import urllib.error
import urllib.request
from datetime import timedelta
from unittest.mock import patch

from scripts.posts_x import app, dono, fila, ideias, marcar, marcas_do_robo, publicar, rascunho_ideia, revisar, robo_pc
from scripts.posts_x.test_app import Morreu, PNG
from scripts.posts_x.test_caminhos_e_checks import DoApp


class ComIdeia(DoApp):
    def setUp(self):
        super().setUp()
        self.ident = ideias.anotar(self.pasta, "Synthetic idea")
        ideias.decidir(self.pasta, {"acao": "aprovar", "id": self.ident})
        with patch.object(rascunho_ideia, "_pedir", return_value="First draft"):
            rascunho_ideia.preparar(self.pasta, self.ident)
        self.servidor = app.servidor(self.pasta, 0, self.pasta, None)
        self.servidor.real = True
        self.servidor.caminhos = self.caminhos()
        threading.Thread(target=self.servidor.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.x.agora = marcar.agora_no_fuso(self.pasta)
        self.horario = {"dia": f"{self.hora:%Y-%m-%d}", "hora": f"{self.hora:%H:%M}"}

    def revisar_texto(self):
        dados = revisar.ler(self.pasta)
        revisar._achar(dados, self.ident)["versoes"][-1]["checado"] = True
        revisar.gravar(self.pasta, dados)
        return self.visto()

    def visto(self):
        tela = self.dados(self.ident)
        return {k: tela[k] for k in ("id", "versao", "selo")} | {"ciente": True, "caminho": "api"}

    def tocar_app(self, acao, pedido, esperado=200, local=False):
        url = f"http://127.0.0.1:{self.servidor.server_port}/app/{acao}"
        cabecalhos = {"X-Na-Mao": "1", "Tailscale-User-Login": "eu", "X-Forwarded-For": "celular"}
        req = urllib.request.Request(url, json.dumps(pedido).encode(), cabecalhos)
        with (
            patch.object(dono, "quem_abriu", return_value=1000 if local else 0),
            patch.object(dono, "ler_rede", return_value=("eu", {"celular": "iOS"})),
        ):
            try:
                resposta = urllib.request.urlopen(req, timeout=5)
            except urllib.error.HTTPError as erro:
                resposta = erro
            with resposta:
                corpo = json.load(resposta)
                self.assertEqual(resposta.status, esperado, corpo)
                return corpo

    def entrada(self):
        return marcar.da_revisao(fila.ler(self.pasta), self.ident)

    def marcar(self):
        pedido = self.revisar_texto() | self.horario
        self.tocar_app("agendar", pedido)
        return pedido


class EnvioDaIdeia(ComIdeia):
    def test_ideia_nao_aprova_texto_nem_checagem_autoriza_envio(self):
        self.assertEqual(self.dados(self.ident)["estado"], "para revisar")
        self.tocar_app("agora", self.visto(), 409)
        visto = self.revisar_texto()
        for acao in ("agendar", "agora", "aprovar"):
            pedido = visto | self.horario
            self.tocar_app(acao, pedido, 403, local=True)
            with self.assertRaises(revisar.Recusa):
                app.agir(self.pasta, acao, pedido, self.caminhos())
            for selo in (None, "", self.dados()["selo"]):
                sem_sim = {k: v for k, v in pedido.items() if k != "selo"}
                self.tocar_app(acao, sem_sim if selo is None else sem_sim | {"selo": selo}, 409)
        self.assertEqual(self.dados(self.ident)["estado"], "para revisar")
        self.assertIsNone(self.entrada())
        self.assertEqual(self.x.pedidos, [])

    def test_sem_selo_nao_usa_o_caminho_antigo_para_marcar(self):
        pedido = self.revisar_texto() | self.horario
        del pedido["selo"]
        aviso = self.tocar_app("agendar", pedido, 409)
        self.assertIn("confira de novo", aviso["erro"])
        self.assertIsNone(self.entrada())

    def test_imediato_registra_origem_versao_e_selo_exatos(self):
        pedido = self.revisar_texto()
        self.assertTrue(self.tocar_app("agora", pedido)["publicado"])
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), ["First draft"])
        entrada = self.entrada()
        registro = fila.ler(self.pasta)["registro"][-1]
        for passo in (entrada, registro):
            self.assertEqual((passo["ideia_id"], passo["revisao"]), (self.ident, self.ident))
            self.assertEqual((passo["versao"], passo["selo"]), (1, pedido["selo"]))
        self.assertEqual(registro["id"], entrada["enviados"][0])

    def test_editar_exige_nova_revisao_e_novo_sim(self):
        antigo = self.marcar()
        self.tocar_app("editar", antigo | {"texto": "Final version"})
        self.assertEqual(self.dados(self.ident)["estado"], "para revisar")
        self.tocar_app("agora", self.visto(), 409)
        atual = self.revisar_texto()
        self.tocar_app("agendar", antigo | {"versao": 2}, 409)
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), [])
        self.tocar_app("agendar", atual | self.horario)
        self.relogio(self.hora - timedelta(minutes=1))
        self.assertEqual(self.no_ar(), [])
        self.relogio(self.hora)
        self.relogio(self.hora + timedelta(minutes=1))
        self.assertEqual(self.no_ar(), ["Final version"])
        self.assertEqual(self.entrada()["versao"], 2)

    def test_troca_de_anexo_invalida_o_sim_mesmo_com_texto_igual(self):
        antigo = self.marcar()
        self.tocar_app("editar", antigo | {"imagem_nova": base64.b64encode(PNG).decode()})
        self.tocar_app("agora", antigo | {"versao": 2}, 409)
        self.relogio(self.hora)
        self.assertEqual(self.x.pedidos, [])
        self.tocar_app("agendar", self.visto() | self.horario)
        self.relogio(self.hora)
        self.assertEqual(self.x.imagens, [hashlib.sha256(PNG).hexdigest()])
        self.assertEqual(self.no_ar(), ["First draft"])

    def test_comentario_anula_ate_o_sim_na_mesma_versao(self):
        antigo = self.marcar()
        self.tocar_app("comentar", antigo | {"comentario": "muda"})
        for acao in ("agora", "aprovar", "agendar"):
            self.tocar_app(acao, antigo, 409)
        self.relogio(self.hora)
        self.assertEqual(self.no_ar(), [])

    def test_mudanca_sem_incrementar_versao_tambem_bloqueia(self):
        self.marcar()
        dados = revisar.ler(self.pasta)
        revisar._achar(dados, self.ident)["versoes"][-1]["texto"] = "Changed"
        revisar.gravar(self.pasta, dados)
        self.assertIn("depois do seu sim", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def test_aparelho_nao_autoriza_um_script_depois_da_requisicao(self):
        pedido = self.revisar_texto()

        def cair():
            self.assertTrue(dono.pelo_aparelho())
            raise Morreu

        pagina = app.Pedido.__new__(app.Pedido)
        pagina.server = self.servidor
        with patch.object(dono, "e_o_dono", return_value=True), self.assertRaises(Morreu):
            dono.atender(pagina, True, cair)
        with self.assertRaises(revisar.Recusa):
            revisar.agir(self.pasta, "aprovar", pedido)

    def test_mudanca_durante_a_copia_do_anexo_nao_recebe_selo_novo(self):
        self.tocar_app("editar", self.visto() | {"imagem_nova": base64.b64encode(PNG).decode()})
        pedido = self.revisar_texto() | self.horario
        guardar = fila._guardar_anexo

        def trocar(arquivo, pasta):
            arquivo.write_bytes(PNG + b"outra")
            return guardar(arquivo, pasta)

        with patch.object(fila, "_guardar_anexo", trocar):
            aviso = self.tocar_app("agendar", pedido, 409)
        self.assertIn("entrar na fila", aviso["erro"])
        self.assertIsNone(self.entrada())

    def test_troca_dos_bytes_na_revisao_depois_de_marcar_bloqueia(self):
        self.tocar_app("editar", self.visto() | {"imagem_nova": base64.b64encode(PNG).decode()})
        pedido = self.marcar()
        post = revisar._achar(revisar.ler(self.pasta), self.ident)
        arquivo = self.pasta / "revisar/img" / post["versoes"][-1]["imagem"]
        arquivo.write_bytes(PNG + b"outra")
        self.tocar_app("agendar", pedido, 409)
        self.assertIn("depois do seu sim", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def test_robo_simulado_tambem_conserva_origem_e_confere_antes_de_sair(self):
        pedido = self.revisar_texto() | self.horario | {"caminho": "site"}
        with patch.object(robo_pc, "_selo_do_robo", return_value="simulado"):
            self.tocar_app("agendar", pedido)
        ficha = marcas_do_robo.ler(self.pasta)[self.ident]
        self.assertEqual((ficha["ideia_id"], ficha["versao"], ficha["selo"]), (self.ident, 1, pedido["selo"]))
        self.assertEqual(robo_pc._impedido(self.pasta, self.ident, ficha), "")
        dados = revisar.ler(self.pasta)
        post = revisar._achar(dados, self.ident)
        post["estado"] = "para revisar"
        revisar.gravar(self.pasta, dados)
        self.assertIn("aprovação", robo_pc._impedido(self.pasta, self.ident, ficha))
        post.update(estado="aprovado", ideia_id="outra")
        revisar.gravar(self.pasta, dados)
        self.assertIn("mudou", robo_pc._impedido(self.pasta, self.ident, ficha))

    def test_origem_na_fila_faz_parte_do_selo(self):
        self.marcar()
        estado = fila.ler(self.pasta)
        entrada = marcar.da_revisao(estado, self.ident)
        entrada["ideia_id"] = "outra"
        fila.gravar(estado, self.pasta)
        self.assertIn("não é o que foi aprovado", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])
        self.assertIn("dono", fila.aprovar(entrada, entrada["partes"], self.pasta, self.hora))

    def test_servidor_de_copia_com_destino_falso_nao_confere_autoria(self):
        self.servidor.real = False
        pedido = self.revisar_texto()
        for acao in ("aprovar", "agendar", "agora"):
            aviso = self.tocar_app(acao, pedido | self.horario, 409)
            self.assertIn("só o dono", aviso["erro"])
        self.assertIsNone(self.entrada())
        self.assertEqual(self.x.pedidos, [])

    def test_copia_sem_destino_permite_editar_mas_nao_publicar(self):
        self.servidor.real = False
        self.servidor.caminhos = None
        pedido = self.revisar_texto()
        self.tocar_app("agora", pedido, 403)
        self.tocar_app("editar", pedido | {"texto": "Only a draft"})
        self.assertEqual(self.visto()["versao"], 2)
        self.assertIsNone(self.entrada())

    def test_nota_da_barra_invalida_a_tela_e_o_horario_existentes(self):
        pedido = self.marcar()
        notas = self.pasta / "notas.jsonl"
        nota = {"tipo": "nota", "evento": "um", "texto": "mudar", "ponto": {"versao": self.ident + "@1"}}
        notas.write_text(json.dumps(nota) + "\n", encoding="utf-8")
        (self.pasta / "barra.json").write_text(json.dumps({"notas": str(notas)}), encoding="utf-8")
        self.assertNotEqual(self.visto()["selo"], pedido["selo"])
        self.tocar_app("aprovar", pedido, 409)
        self.assertIn("depois do seu sim", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def test_sim_aceita_mudar_horario_mas_nao_aceita_selo_maior_nem_menor(self):
        pedido = self.marcar()
        for falso in ("0" * 64, "f" * 64):
            self.tocar_app("aprovar", pedido | {"selo": falso}, 409)
        self.tocar_app("agendar", pedido | {"dia": "2099-01-01", "hora": "12:15"})
        self.assertIn("2099-01-01T12:15", self.entrada()["quando"])
        self.relogio(self.hora)
        self.assertEqual(self.x.pedidos, [])

    def test_ao_sair_o_cartao_ainda_precisa_estar_aprovado_e_checado(self):
        self.marcar()
        entrada = self.entrada()
        dados = revisar.ler(self.pasta)
        post = revisar._achar(dados, self.ident)
        self.assertTrue(revisar.ainda_aprovado(self.pasta, entrada))
        self.assertFalse(revisar.ainda_aprovado(self.pasta, entrada | {"versao": 2}))
        self.assertFalse(revisar.ainda_aprovado(self.pasta, entrada | {"versao": 0}))
        for estado in ("mudando", "recusado", "para revisar"):
            revisar.gravar(self.pasta, {"posts": [post | {"estado": estado}]})
            self.assertFalse(revisar.ainda_aprovado(self.pasta, entrada), estado)
        post["versoes"][-1].pop("checado")
        revisar.gravar(self.pasta, dados)
        self.assertIn("depois do seu sim", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def test_ideia_desvinculada_ou_cartao_ausente_nao_vira_post_antigo(self):
        self.marcar()
        dados = revisar.ler(self.pasta)
        post = revisar._achar(dados, self.ident)
        del post["ideia_id"]
        revisar.gravar(self.pasta, dados)
        self.assertFalse(revisar.ainda_aprovado(self.pasta, self.entrada()))
        dados["posts"].remove(post)
        revisar.gravar(self.pasta, dados)
        self.assertIn("depois do seu sim", self.relogio(self.hora)[0])
        self.assertEqual(self.x.pedidos, [])

    def test_selo_distingue_cartao_de_ideia_e_inclui_a_resposta(self):
        dados = revisar.ler(self.pasta)
        post = revisar._achar(dados, self.ident)
        post.update(ideia_id="fonte", marca=fila.MARCA)
        imagem = revisar.guardar_imagem(self.pasta, PNG)
        resposta = {"texto": "Second part", "imagem": imagem}
        post["versoes"][-1]["resposta"] = resposta
        revisar.gravar(self.pasta, dados)
        pedido = self.marcar()
        entrada = self.entrada()
        self.assertEqual((entrada["ideia_id"], entrada["revisao"]), ("fonte", self.ident))
        self.assertEqual(entrada["origem"], fila.PRIVADA)
        self.assertEqual(entrada["selo"], pedido["selo"])
        for campo in ("ideia_id", "revisao", "barra", "origem"):
            trocado = entrada | {campo: "outro"}
            self.assertNotEqual(fila.selo_do_post(trocado, entrada["partes"], self.pasta), pedido["selo"], campo)
        resposta["texto"] = "Different reply"
        post["versoes"][-1]["checado"] = True
        revisar.gravar(self.pasta, dados)
        self.tocar_app("agora", pedido, 409)
        self.relogio(self.hora)
        self.assertEqual(self.x.pedidos, [])

    def test_arquivo_ausente_nao_tem_o_selo_de_um_post_sem_imagem(self):
        pedido = self.revisar_texto()
        dados = revisar.ler(self.pasta)
        post = revisar._achar(dados, self.ident)
        post["versoes"][-1]["imagem"] = "ausente.png"
        revisar.gravar(self.pasta, dados)
        self.assertNotEqual(self.visto()["selo"], pedido["selo"])
        self.tocar_app("agendar", pedido | self.horario, 409)
        self.assertIsNone(self.entrada())

    def test_resposta_perdida_avisa_e_para_toda_a_fila(self):
        pedido = self.revisar_texto()
        self.tocar_app("agendar", self.visto() | self.horario | {"id": "a", "selo": self.dados()["selo"]})
        self.x.falhas["post"] = ["cai_depois"]
        resposta = self.tocar_app("agora", pedido)
        self.assertIn("NÃO SEI", resposta["aviso"])
        self.tocar_app("agora", pedido, 409)
        self.relogio(self.hora)
        self.assertEqual(self.entrada()["estado"], "duvida")
        self.assertEqual(self.no_ar(), ["First draft"])
        self.assertEqual(len(self.enviados()), 1)

    def test_queda_antes_de_contatar_destino_para_em_duvida(self):
        self.marcar()
        with patch.object(publicar.api.Api, "publicar", side_effect=Morreu), self.assertRaises(Morreu):
            self.relogio(self.hora)
        self.assertIn("caiu", self.relogio(self.hora)[0])
        self.relogio(self.hora)
        self.assertEqual((self.entrada()["estado"], self.enviados()), ("duvida", []))

    def test_queda_apos_receber_o_id_antes_de_gravar_nao_repete(self):
        self.marcar()
        gravar = fila.gravar

        def cair(estado, pasta):
            if marcar.da_revisao(estado, self.ident)["enviados"]:
                raise Morreu
            gravar(estado, pasta)

        with patch.object(fila, "gravar", cair), self.assertRaises(Morreu):
            self.relogio(self.hora)
        self.assertIn("caiu", self.relogio(self.hora)[0])
        self.relogio(self.hora)
        self.assertEqual(self.entrada()["estado"], "duvida")
        self.assertEqual(len(self.enviados()), 1)
