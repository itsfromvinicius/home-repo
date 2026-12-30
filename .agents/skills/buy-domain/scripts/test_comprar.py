import json
import subprocess
import sys
import unittest

from falso_vps import AQUI, ComFalsos
from falsos_fornecedores import CONTA, D, NAMESERVERS, Loja, abrir

HOSTINGER, CLOUDFLARE = "/api/domains/v1/portfolio", CONTA + "registrations"


class ComLoja(ComFalsos):
    def ligar(self, **opcoes):
        self.loja = Loja(**opcoes)
        servidor, base = abrir(self.loja)
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        (self.raiz / "h.env").write_text("HOSTINGER_API_TOKEN=falso\n")
        (self.raiz / "cf.env").write_text("CF_API_TOKEN=falso\n")
        self.trava = self.raiz / "hostinger-purchases" / (D + ".json")
        for nome in [n for n in self.env if n.startswith(("CREW_", "TIME_", "HERDR_"))]:
            del self.env[nome]
        self.env.update(
            HOSTINGER_ENV=str(self.raiz / "h.env"),
            HOSTINGER_API_BASE=base,
            CF_ENV=str(self.raiz / "cf.env"),
            CF_API_BASE=base + "/cf",
            CAMBIO_URL=base + "/cambio",
            COMPRAR_ESPERA="0",
            CREW_STATE_DIR=str(self.raiz / "crew"),
        )

    def registros(self):
        return [(r["name"], r["content"], r["proxied"]) for r in self.loja.dns]

    def comprar(self, *args):
        feito = self.rodar("comprar.py", D, *args)
        self.saida = feito.stdout + feito.stderr
        self.assertNotIn("Traceback", self.saida)
        return feito.returncode

    def _formatMessage(self, msg, padrao):
        return "%s\n%s" % (super()._formatMessage(msg, padrao), getattr(self, "saida", ""))

    def perguntas(self):
        caminho = self.raiz / "crew/decisions.jsonl"
        todas = {}
        for linha in caminho.read_text().splitlines() if caminho.exists() else []:
            entrada = json.loads(linha)
            todas.setdefault(entrada["id"], {}).update(entrada)
        return list(todas.values())

    def crew(self, funcao, pedido):
        codigo = (
            "import json, sys; sys.path.insert(0, sys.argv[1]); import crew; crew.module('crew_decisoes').%s(json.loads(sys.argv[2]))"
            % funcao
        )
        subprocess.run(
            [sys.executable, "-I", "-c", codigo, str(AQUI.parents[3] / "scripts"), json.dumps(pedido)],
            env=self.env,
            check=True,
            capture_output=True,
            timeout=60,
        )

    def responder(self, **resposta):
        pergunta = self.perguntas()[-1]
        self.crew(
            "responder",
            dict(
                {"id": pergunta["id"], "versao": pergunta.get("reaberta_at") or pergunta["at"], "confirmado": True},
                **resposta,
            ),
        )
        return pergunta["id"]

    def comprar_com_sim(self, *args):
        codigo = self.comprar(*args)
        if codigo != 5:
            return codigo
        antes = self.saida
        codigo = self.comprar("--decisao", self.responder(opcao=self.perguntas()[-1]["recommend"]), *args)
        self.saida = antes + self.saida
        return codigo

    def confere(self, codigo, compras, *trechos):
        self.assertEqual((self.comprar_com_sim(), self.loja.compras()), (codigo, compras))
        for trecho in trechos:
            self.assertIn(trecho, self.saida)


class Comprar(ComLoja):
    def test_hostinger_mais_barata_vai_ate_o_site_no_ar(self):
        self.ligar()
        self.confere(0, [HOSTINGER], "pronto: https://%s/ no ar" % D)
        self.assertFalse(self.loja.renova)
        self.assertEqual(self.loja.ssl, "strict")
        self.assertEqual(self.registros(), [(D, "127.0.0.1", True), ("www." + D, "127.0.0.1", True)])
        self.assertEqual(self.loja.servidores, NAMESERVERS)

    def test_estacionamento_sai_do_dominio_novo_e_o_email_fica(self):
        self.ligar(hostinger=5999)
        email = {"id": "e", "type": "MX", "name": D, "content": "mx.invalid"}
        parado = {"id": "p", "type": "CNAME", "name": "www." + D, "content": "parking.invalid"}
        self.loja.dns = [email, parado]
        self.confere(0, [CLOUDFLARE])
        self.assertIn(email, self.loja.dns)
        self.assertNotIn(parado, self.loja.dns)

    def test_dominio_que_ja_era_nosso_nao_perde_registro(self):
        self.ligar()
        self.loja.nossos.add("hostinger")
        self.loja.zona = [{"name": "@", "type": "MX", "records": [{"content": "mx.invalid"}]}]
        self.confere(7, [], "mx.invalid")
        self.assertNotEqual(self.loja.servidores, NAMESERVERS)

    def test_dominio_que_ja_era_nosso_fica_com_a_renovacao_como_estava(self):
        for fornecedor in ("hostinger", "cloudflare"):
            with self.subTest(fornecedor):
                self.ligar(renova_cf=True)
                self.loja.nossos.add(fornecedor)
                self.comprar()
                self.assertTrue(self.loja.renova, self.saida)
                self.assertEqual(
                    [
                        c
                        for c in self.loja.chamadas
                        if c[0] != "GET" and "/portfolio/" in c[1] + "/" and "nameservers" not in c[1]
                    ],
                    [],
                )
                self.assertNotIn("desligue em", self.saida)

    def test_trava_sem_cotacao_nao_troca_dns_de_quem_ja_apontava_para_fora(self):
        self.ligar(hostinger=5999)
        self.loja.nossos.add("cloudflare")
        self.trava.parent.mkdir(exist_ok=True)
        self.trava.write_text("{}")
        fora = {"id": "f", "type": "A", "name": D, "content": "203.0.113.9"}
        self.loja.dns = [fora]
        self.assertEqual(self.comprar(), 7, self.saida)
        self.assertIn(fora, self.loja.dns)

    def test_chave_da_cloudflare_vencida_nao_pergunta_nem_compra(self):
        self.ligar(cf_recusa=True)
        self.confere(8, [], "chave da Cloudflare que funcione")
        self.assertEqual(self.perguntas(), [])

    def test_nameserver_que_nao_pega_para(self):
        self.ligar(nameserver_nao_pega=True)
        self.confere(7, [HOSTINGER], "mostra os nameservers", "é nosso")

    def test_zona_que_nao_ativa_sai_com_3_e_continua_depois(self):
        self.ligar(zona="pending")
        self.confere(3, [HOSTINGER], "ainda não ficou ativa")
        self.loja.opcoes["zona"] = "active"
        self.confere(0, [HOSTINGER])
        self.assertEqual(len(self.loja.dns), 2)

    def test_cloudflare_mais_barata_vai_ate_o_site_no_ar(self):
        self.ligar(hostinger=5999)
        self.confere(0, [CLOUDFLARE], "pronto: https://%s/ no ar" % D)
        pedido = next(c[2] for c in self.loja.chamadas if c[:2] == ("POST", CLOUDFLARE))
        self.assertEqual(pedido, {"domain_name": D, "years": 1, "auto_renew": False})
        self.assertEqual(self.registros(), [(D, "127.0.0.1", True), ("www." + D, "127.0.0.1", True)])

    def test_cloudflare_em_andamento_espera_o_fim(self):
        self.ligar(hostinger=5999, resposta_cf=202)
        self.confere(0, [CLOUDFLARE])

    def rodar_duas_vezes(self, **opcoes):
        self.ligar(**opcoes)
        self.assertEqual([self.comprar_com_sim(), self.comprar_com_sim()], [0, 0])
        self.assertEqual(len(self.loja.compras()), 1)
        self.assertIn("já é nosso", self.saida)

    def test_rodar_de_novo_nao_compra_outra_vez_na_hostinger(self):
        self.rodar_duas_vezes()

    def test_rodar_de_novo_nao_compra_outra_vez_na_cloudflare(self):
        self.rodar_duas_vezes(hostinger=5999)

    def test_dolar_fora_da_faixa_tira_a_cloudflare(self):
        self.ligar(hostinger=6001, dolar="0.50")
        self.confere(0, [HOSTINGER], "cotação do dólar fora do esperado")

    def test_indisponivel_nos_dois(self):
        self.ligar(livre=False)
        self.confere(2, [], "Nada foi perguntado nem comprado")

    def test_hostinger_fora_do_ar_usa_a_cloudflare(self):
        self.ligar(hostinger_fora=True)
        self.confere(0, [CLOUDFLARE], "hostinger: fora")

    def test_sem_chave_da_cloudflare_nao_pergunta_nem_compra(self):
        self.ligar(hostinger=5999)
        (self.raiz / "cf.env").unlink()
        self.confere(8, [], "falta uma chave da Cloudflare que funcione")
        self.assertEqual(self.perguntas(), [])

    def test_compra_incerta_trava_os_dois_fornecedores(self):
        casos = (
            ({"resposta_hostinger": (500, {}), "portfolio_atrasado": True}, HOSTINGER),
            ({"hostinger": 5999, "resposta_cf": 500}, CLOUDFLARE),
            ({"hostinger": 5999, "estado_cf": "action_required"}, CLOUDFLARE),
        )
        for opcoes, caminho in casos:
            with self.subTest(opcoes):
                self.ligar(**opcoes)
                self.trava.unlink(missing_ok=True)
                self.confere(7, [caminho], "NEVER repeat" if caminho == HOSTINGER else "NÃO repita")
                self.loja.nossos.clear()
                self.confere(9, [caminho], "Nada foi enviado agora")

    def test_recusa_certa_da_cloudflare_libera_nova_tentativa(self):
        self.ligar(hostinger=5999, resposta_cf=400)
        self.confere(7, [CLOUDFLARE], "NÃO SAIU", "motivo do fornecedor")
        self.assertFalse(self.trava.exists())

    def test_renovacao_ligada_na_cloudflare_para_e_avisa(self):
        self.ligar(hostinger=5999, renova_cf=True)
        self.confere(7, [CLOUDFLARE], "COMPRA: FEITA")

    def test_resposta_estranha_do_dns_diz_que_esta_comprado_e_continua_depois(self):
        self.ligar(hostinger=5999, dns_estranho=True)
        self.confere(11, [CLOUDFLARE], "DNS: NÃO CONFIRMADO")
        self.loja.opcoes["dns_estranho"] = False
        self.confere(0, [CLOUDFLARE], "pronto")

    def test_duas_ao_mesmo_tempo_compram_uma_vez(self):
        self.ligar(hostinger=5999)
        self.assertEqual(self.comprar(), 5)
        comando = [sys.executable, "-I", str(AQUI / "comprar.py"), D, "--decisao", self.responder(opcao="Comprar")]
        juntas = [
            subprocess.Popen(comando, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(3)
        ]
        for processo in juntas:
            processo.wait(120)
        self.assertEqual(self.loja.compras(), [CLOUDFLARE])

    def test_so_preco_e_erros_de_entrada_nao_compram(self):
        self.ligar()
        self.assertEqual(
            [
                self.comprar("--so-preco"),
                self.comprar("--pasta", "/nao/existe"),
                self.rodar("comprar.py", "nome ruim").returncode,
            ],
            [0, 7, 2],
        )
        self.assertEqual(self.loja.compras(), [])


if __name__ == "__main__":
    unittest.main()
