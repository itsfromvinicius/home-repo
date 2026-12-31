import json
from datetime import timedelta

from scripts.coletor import rascunhos_x
from scripts.coletor.test_leitor_vps import AGORA, Base
from scripts.video.escrita import neon

FONTE = "https://x.com/fromvinicius/status/90"
ESCRITA = {"n": 0, "tipo": "reply", "fonte": FONTE, "motivo": "Medi no meu teste", "texto": "I kept the old count"}
RESPOSTAS = {
    "escritor": json.dumps({"sugestoes": [ESCRITA]}),
    "revisor": json.dumps({"pareceres": [{"chave": 0, "texto": True, "voz": True, "contribuicao": True}]}),
}


def responder(papel, _pedido):
    return RESPOSTAS[papel]


def sem_cota(*_):
    raise neon.SemCotaAgora("teto")


def revisor_vira(outro):
    return lambda papel, pedido: outro() if papel == "revisor" else RESPOSTAS[papel]


class ComPost(Base):
    def setUp(self):
        super().setUp()
        self.agora = AGORA.replace(hour=13)
        self.reservar(AGORA + timedelta(days=2))
        self.coleta = self.persona / "robo-coleta"
        self.coleta.mkdir(exist_ok=True)
        dele = {"id": "90", "fonte": "x-meu", "link": FONTE, "data": AGORA.isoformat(), "texto": "Prova de cache"}
        (self.coleta / "meus-posts.jsonl").write_text(json.dumps(dele) + "\n", encoding="utf-8")
        alheio = {"id": "x-robo:marcados:1", "secao": "marcados", "fonte": "x-robo", "autor": "perfil_teste"}
        alheio |= {"link": "https://x.com/perfil_teste/status/1", "texto": "cache medido"}
        alheio |= {"data": AGORA.isoformat(), "visto_em": AGORA.isoformat()}
        (self.persona / "bruto").mkdir(exist_ok=True)
        (self.persona / "bruto/x-robo.jsonl").write_text(json.dumps(alheio) + "\n", encoding="utf-8")

    def cartoes(self):
        arquivos = sorted((self.coleta / "rascunhos").glob("*.json"))
        return [i["reply"] for a in arquivos for i in json.loads(a.read_text(encoding="utf-8"))["sininho"]]

    def tentados(self):
        arquivos = sorted((self.coleta / "rascunhos").glob("*.json"))
        return [n for a in arquivos for n in json.loads(a.read_text(encoding="utf-8"))["tentados"]]


class Lote(ComPost):
    def visitas(self, resposta, vezes=12):
        chamadas, self.erros = [], []

        def chamar(papel, pedido):
            chamadas.append(papel)
            return resposta(papel, pedido)

        for _ in range(vezes):
            try:
                rascunhos_x.rascunhar(self.persona, AGORA, chamar)
            except Exception as erro:
                self.erros.append(type(erro).__name__)
        return chamadas

    def test_escritor_malformado_gasta_uma_chamada_so(self):
        self.assertEqual(self.visitas(lambda *_: "sem json"), ["escritor"])
        self.assertEqual((self.erros, self.tentados(), self.cartoes()), (["ValueError"], ["1"], []))

    def test_revisor_malformado_tem_so_mais_uma_chance_e_nao_refaz_a_escrita(self):
        self.assertEqual(self.visitas(revisor_vira(lambda: "sem json")), ["escritor", "revisor", "revisor"])
        self.assertEqual((self.erros, self.tentados()), (["RevisaoAdiada", "ValueError"], ["1"]))
        self.assertEqual(self.cartoes(), [])

    def test_revisor_que_volta_na_segunda_aproveita_o_que_ja_estava_escrito(self):
        respostas = [RESPOSTAS["revisor"], "sem json"]
        self.assertEqual(self.visitas(revisor_vira(respostas.pop)), ["escritor", "revisor", "revisor"])
        self.assertEqual((self.cartoes(), self.tentados()), (["I kept the old count"], ["1"]))

    def test_falta_de_cota_nao_marca_tentativa_nem_perde_a_escrita(self):
        self.assertEqual(self.visitas(sem_cota, 3), ["escritor"] * 3)
        self.assertEqual(self.visitas(revisor_vira(sem_cota), 3), ["escritor"] + ["revisor"] * 3)
        self.assertFalse((self.coleta / "rascunhos").exists())
        self.assertEqual(self.visitas(responder), ["revisor"])
        self.assertEqual(self.cartoes(), ["I kept the old count"])

    def test_escrita_guardada_de_post_vencido_ou_ja_tentado_nao_volta(self):
        self.visitas(revisor_vira(sem_cota), 1)
        lote = self.coleta / "lote-do-neon.json"
        guardado = lote.read_text(encoding="utf-8")
        depois = AGORA + timedelta(hours=24, minutes=1)
        self.assertEqual(rascunhos_x.rascunhar(self.persona, depois, self.fail), 0)
        self.assertEqual(self.visitas(responder), ["revisor"])
        self.assertFalse(lote.exists())
        lote.write_text(guardado, encoding="utf-8")
        self.assertEqual((self.visitas(self.fail), self.erros), ([], []))

    def test_resposta_valida_vazia_marca(self):
        self.assertEqual(self.visitas(lambda *_: '{"sugestoes":[]}'), ["escritor"])
        self.assertEqual((self.erros, self.tentados()), ([], ["1"]))
