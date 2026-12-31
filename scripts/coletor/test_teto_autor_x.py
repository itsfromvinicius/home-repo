import json
from datetime import timedelta

from scripts.coletor import rascunhos_x, test_leitor_vps


class TetoAutor(test_leitor_vps.Base):
    def escrever(self, *posts):
        pasta = self.persona / "bruto"
        pasta.mkdir(exist_ok=True)
        bruto = [
            {
                "id": f"x-robo:marcados:{n}",
                "secao": "marcados",
                "fonte": "x-robo",
                "visto_em": test_leitor_vps.AGORA.isoformat(),
                "autor": autor,
                "texto": f"agentes exemplo {n}",
                "data": (test_leitor_vps.AGORA - timedelta(minutes=n)).isoformat(),
            }
            for n, autor in posts
        ]
        bruto.append(
            {
                "id": "x-robo:bookmarks:99",
                "secao": "bookmarks",
                "fonte": "x-robo",
                "texto": "agentes exemplo",
                "data": test_leitor_vps.AGORA.isoformat(),
            }
        )
        (pasta / "x-robo.jsonl").write_text("".join(json.dumps(post) + "\n" for post in bruto), encoding="utf-8")

    def receber(self, _papel, pedido):
        self.enviados = [int(p["texto"].split()[-1]) for p in json.loads(pedido[pedido.index('{"voz"') :])["posts"]]
        return '{"sugestoes": []}'

    def test_intercala_por_autor_antes_de_enviar_e_conserva_a_ordem_em_cada_autor(self):
        self.escrever((1, "Ana"), (2, "ana"), (3, "ANA"), (4, "bia"), (5, "bia"), (6, "caio"))
        rascunhos_x.rascunhar(self.persona, test_leitor_vps.AGORA, self.receber)
        self.assertEqual(self.enviados, [1, 4, 6, 2, 5])

    def test_nao_serve_tira_autor_mesmo_com_arroba_e_maiusculas_nas_notas(self):
        self.escrever((1, "Ana"), (2, "@BIA"), (3, "caio"))
        pasta = self.persona / "robo-coleta"
        pasta.mkdir(exist_ok=True)
        toques = [{"autor": a, "o_que": "nao_serve"} for a in ("@ANA", "@ana", "Ana", "Bia", "@bia", "BIA")]
        (pasta / "retorno.jsonl").write_text("".join(json.dumps(t) + "\n" for t in toques), encoding="utf-8")
        rascunhos_x.rascunhar(self.persona, test_leitor_vps.AGORA, self.receber)
        self.assertEqual(self.enviados, [3])

    def dar_notas(self, **toques):
        pasta = self.persona / "robo-coleta"
        pasta.mkdir(exist_ok=True)
        linhas = [json.dumps({"autor": a, "o_que": o}) + "\n" for a, lista in toques.items() for o in lista]
        (pasta / "retorno.jsonl").write_text("".join(linhas), encoding="utf-8")

    def test_nota_no_limite_ou_abaixo_dele_tira_o_autor(self):
        self.escrever((1, "p1"), (2, "p2"), (3, "p3"))
        self.dar_notas(p1=["nao_serve"] * 4, p2=["nao_serve"] * 3, p3=["nao_serve"] * 2)
        rascunhos_x.rascunhar(self.persona, test_leitor_vps.AGORA, self.receber)
        self.assertEqual(self.enviados, [3])

    def test_autor_sem_nota_fica_entre_o_usado_e_o_recusado(self):
        self.escrever((1, "p1"), (2, "p2"), (3, "p3"))
        self.dar_notas(p1=["nao_serve"], p3=["usei"])
        rascunhos_x.rascunhar(self.persona, test_leitor_vps.AGORA, self.receber)
        self.assertEqual(self.enviados, [3, 2, 1])

    def test_post_vale_ate_completar_24_horas(self):
        self.escrever((24 * 60, "p1"))
        agora = test_leitor_vps.AGORA
        self.assertEqual(rascunhos_x.rascunhar(self.persona, agora + timedelta(microseconds=1), self.fail), 0)
        rascunhos_x.rascunhar(self.persona, agora, self.receber)
        self.assertEqual(self.enviados, [24 * 60])

    def test_tentativas_sem_rascunho_contam_no_dia_e_lote_sem_vaga_nao_chama_modelo(self):
        agora = test_leitor_vps.AGORA
        self.escrever((1, "ana"))
        rascunhos_x.rascunhar(self.persona, agora, self.receber)
        self.escrever((1, "ana"), (2, "Ana"), (3, "ana"), (4, "bia"))
        rascunhos_x.rascunhar(self.persona, agora, self.receber)
        self.assertEqual(self.enviados, [4, 2])
        self.assertEqual(rascunhos_x.rascunhar(self.persona, agora, self.fail), 0)
        dia = self.persona / "robo-coleta/rascunhos/2026-12-27.json"
        self.assertEqual(json.loads(dia.read_text())["tentados"], ["1", "4", "2"])

    def test_excedente_da_vaga_do_dia_nao_vai_ao_modelo_nem_fica_tentado(self):
        self.escrever(*[(n, f"p{n}") for n in range(1, 12)])
        rascunhos_x.rascunhar(self.persona, test_leitor_vps.AGORA, self.receber)
        self.assertEqual(self.enviados, list(range(1, 11)))
        rascunhos_x.rascunhar(self.persona, test_leitor_vps.AGORA, self.receber)
        self.assertEqual(self.enviados, [11])

    def test_tentativas_de_ontem_nao_gastam_a_vez_do_autor_hoje(self):
        pasta = self.persona / "robo-coleta/rascunhos"
        pasta.mkdir(parents=True)
        ontem = {"sininho": [], "tentados": ["1", "2"]}
        (pasta / "2026-12-26.json").write_text(json.dumps(ontem), encoding="utf-8")
        self.escrever(*[(n, "ana") for n in range(1, 6)])
        rascunhos_x.rascunhar(self.persona, test_leitor_vps.AGORA, self.receber)
        self.assertEqual(self.enviados, [3, 4])
