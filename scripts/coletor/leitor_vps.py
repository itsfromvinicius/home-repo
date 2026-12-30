import argparse
import json
import re
import sys
from datetime import timedelta
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.coletor import guarda, refs_x, robo_x_assuntos, vps_chrome
from scripts.coletor import refs_x_campos as campos

PERSONA = Path.home() / "video-dados/persona"
TETOS = {"bookmarks": 20, "seguindo": 40, "marcados": 20}
DELE = "fromvinicius"
AVISO_DE_POST = re.compile(r"New post notifications? for|Novas? notifica\S+ de posts?", re.IGNORECASE)
ENTRE_SECOES = 60
TETO_DOS_MEUS = 20
POUCO_NO_SEGUINDO = 10
FALHAS_NO_DIA = 3
ERRO_DO_X_RECENTE = timedelta(minutes=30)
ABA_DOS_SALVOS = re.compile(r"bookmarks|itens salvos|salvos|marcadores", re.IGNORECASE)
ENDERECO_DA_PARTE = {"marcados": "notifications", "bookmarks": "i/bookmarks"}


def _conhecidos(persona, secao):
    registros = guarda.ler(persona / "bruto/x-robo.jsonl")
    return {r["id"].rsplit(":", 1)[1] for r in registros if r.get("secao") == secao}


def _parciais(persona):
    return _ler_json(persona / "robo-coleta/parciais.json")


def _anotar_parciais(persona, secao, numeros):
    if _parciais(persona).get(secao, []) != numeros:
        _trocar_json(persona / "robo-coleta/parciais.json", _parciais(persona) | {secao: numeros})


def _guardar_secao(sessao, secao):
    achados, teto = {}, TETOS[secao]
    parciais = set(_parciais(sessao.persona).get(secao, []))
    conhecidos, encontrados = _conhecidos(sessao.persona, secao) - parciais, []

    def colhe(brutos):
        novos = 0
        for bruto in brutos:
            item = campos.post(bruto, "", sessao.mundo.agora().isoformat())
            privado = secao == "marcados" and bruto.get("protegido")
            if item and privado:
                encontrados.append(item["id"])
            if not item or bruto["anuncio"] or privado or item["id"] in achados:
                continue
            if secao != "seguindo" and item["id"].split(":")[1] in conhecidos:
                encontrados.append(item["id"])
                return novos, True
            if len(achados) >= teto:
                break
            achados[item["id"]] = item
            novos += 1
        return novos, len(achados) >= teto

    try:
        estado = sessao.rolar(colhe)
    except (vps_chrome.Adiar, vps_chrome.Parar):
        lidos = {r["id"].rsplit(":", 1)[1] for r in _gravar_secao(sessao, secao, achados)}
        _anotar_parciais(sessao.persona, secao, sorted(parciais | lidos))
        raise
    registros = _gravar_secao(sessao, secao, achados)
    _anotar_parciais(sessao.persona, secao, [])
    return len(registros), bool(achados or encontrados or estado["vazio"])


def _gravar_secao(sessao, secao, achados):
    registros = []
    for item in achados.values():
        if item["autor"].lower() == DELE and secao != "bookmarks":
            continue
        numero = item["id"].split(":")[1]
        campos_da_secao = {
            "id": f"x-robo:{secao}:{numero}",
            "fonte": "x-robo",
            "secao": secao,
            "visto_em": item.pop("lido_em"),
        }
        item.pop("perfil"), item.pop("repost")
        registros.append(item | campos_da_secao | {"texto": item["texto"][:2000]})
    guarda.acrescentar(sessao.persona / "bruto/x-robo.jsonl", registros)
    return registros


def ler_marcados(sessao):
    sessao.abrir("notifications")
    avisos = sessao.aba.locator(
        'article[data-testid="notification"], article:not([role]):not([data-testid]):not(article article)'
    )
    aviso = avisos.filter(has_text=AVISO_DE_POST)
    if not aviso.count():
        if not avisos.count():
            raise vps_chrome.Parar("tela")
        return {"posts": 0, "nota": "sem aviso de post novo na página de notificações"}
    aviso.first.get_by_text(AVISO_DE_POST).first.click(timeout=10_000)
    sessao.esperar_tela()
    quantos, visto = _guardar_secao(sessao, "marcados")
    if not visto:
        raise vps_chrome.Parar("tela")
    return {"posts": quantos}


def ler_bookmarks(sessao):
    estado = sessao.abrir("i/bookmarks")
    if "/i/history" in sessao.aba.url and not ABA_DOS_SALVOS.search(estado.get("aba", "")):
        raise vps_chrome.Parar("tela")
    quantos, visto = _guardar_secao(sessao, "bookmarks")
    if not visto:
        raise vps_chrome.Parar("tela")
    return {"posts": quantos}


def _clicar(sessao, papel, nome):
    alvo = sessao.aba.get_by_role(papel, name=re.compile(nome))
    if not alvo.count():
        return False
    alvo.first.click(timeout=10_000)
    sessao.mundo.dormir(vps_chrome.ENTRE_ROLAGENS)
    sessao.conferir()
    return True


def _fechar_o_menu(sessao):
    nomes = [" ".join(nome.split())[:40] for nome in sessao.aba.get_by_role("menuitem").all_inner_texts()[:8]]
    sessao.aba.keyboard.press("Escape")
    sessao.mundo.dormir(vps_chrome.ENTRE_ROLAGENS)
    if sessao.aba.locator('[role="menu"]').count():
        raise vps_chrome.Parar("tela")
    return nomes


def ler_seguindo(sessao):
    sessao.abrir("home")
    aba_seguindo = ("tab", r"^(Following|Seguindo)$")
    if not _clicar(sessao, *aba_seguindo):
        raise vps_chrome.Parar("tela")
    _clicar(sessao, *aba_seguindo)
    recente = _clicar(sessao, "menuitem", r"^(Recent|Recentes)$")
    menu = {} if recente else {"menu": _fechar_o_menu(sessao)}
    quantos, visto = _guardar_secao(sessao, "seguindo")
    if not visto:
        raise vps_chrome.Parar("tela")
    return {"posts": quantos, "ordem": "recente" if recente else "como estava"} | menu


def ler_meus(sessao):
    estado = refs_x.abrir_perfil(sessao, DELE)
    vistos = refs_x.rolar_posts(sessao, (None, DELE))
    lido_em = sessao.mundo.agora().isoformat()
    meus = [item for item in vistos.values() if not item["repost"]][: TETO_DOS_MEUS * 2]
    seguidores = campos.numero(estado["seguidores"])
    registros = [
        item | {"id": f"{item['id']}:{lido_em[:13]}", "fonte": "x-meu", "seguidores": seguidores} for item in meus
    ]
    guarda.acrescentar(sessao.persona / "robo-coleta/meus-posts.jsonl", registros)
    return {"posts": len(registros), "seguidores": seguidores}


SECOES = {"marcados": ler_marcados, "bookmarks": ler_bookmarks, "seguindo": ler_seguindo, "meus": ler_meus}


def _passos(persona):
    fichas = _ler_json(persona / "referencias-x/perfis.json")
    perfis = [p for p in refs_x.perfis(persona) if p not in fichas]
    return [*SECOES, *(f"perfil:{p}" for p in perfis)]


def _ler_json(caminho):
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _trocar_json(caminho, dados):
    guarda.trocar(caminho, json.dumps(dados, ensure_ascii=False, indent=1))


def ler_passo(passo, persona, mundo, espera=vps_chrome.ESPERA_DA_VEZ):
    with vps_chrome.vez(persona, mundo, ENDERECO_DA_PARTE.get(passo, ""), espera) as sessao:
        if not passo.startswith("perfil:"):
            return SECOES[passo](sessao) | {"navegador_ms": getattr(sessao.posse, "navegador_ms", None)}
        perfil = passo.partition(":")[2]
        pasta = guarda.pasta_privada(persona / "referencias-x")
        ficha = refs_x.ler_perfil(sessao, pasta, perfil)
    _trocar_json(pasta / "perfis.json", _ler_json(pasta / "perfis.json") | {perfil: ficha})
    return ficha


def pouco(passo, ficha):
    return passo == "seguindo" and ficha["posts"] < POUCO_NO_SEGUINDO


def _resumo(feitas):
    perfis = [ficha for passo, ficha in feitas.items() if passo.startswith("perfil:")]
    secoes = ", ".join(
        f"{passo} {feitas[passo]['posts']}{' (pouco)' if pouco(passo, feitas[passo]) else ''}"
        for passo in SECOES
        if passo in feitas
    )
    return f"{secoes}; perfis {len(perfis)} ({sum(f.get('posts', 0) for f in perfis)} posts)"


class Falhas:
    def __init__(self, persona, mundo, dia):
        self.caminho = persona / "robo-coleta/falhas.json"
        self.mundo, self.dia = mundo, dia
        self.tentadas, self.falharam, self.erro_do_x = 0, {}, False

    def __enter__(self):
        return self

    def __exit__(self, tipo, *_):
        if tipo is None or issubclass(tipo, vps_chrome.Adiar):
            self._avisar(tipo is None and self.tentadas > 1 and len(self.falharam) == self.tentadas)

    def _vezes(self, parte):
        ficha = _ler_json(self.caminho).get(parte, {})
        return ficha["vezes"] if ficha.get("dia") == self.dia else 0

    def descansa(self, parte):
        return self._vezes(parte) >= FALHAS_NO_DIA

    def _outra_quebrou(self, parte):
        marca = _ler_json(self.caminho).get("erro_do_x")
        return (
            bool(marca)
            and marca["parte"] != parte
            and self.mundo.agora() - guarda.momento(marca["quando"]) < ERRO_DO_X_RECENTE
        )

    def tentar(self, parte, ler):
        self.tentadas += 1
        try:
            return ler()
        except vps_chrome.Adiar:
            self.tentadas -= 1
            raise
        except Exception as erro:
            codigo = str(erro) if isinstance(erro, vps_chrome.Parar) else "erro"
            if codigo not in ("tela", "erro"):
                raise
            if isinstance(erro, vps_chrome.QuebrouNoX):
                if self.erro_do_x or self._outra_quebrou(parte):
                    raise vps_chrome.Parar("alerta") from erro
                self.erro_do_x = True
                marca = {"parte": parte, "quando": self.mundo.agora().isoformat()}
                _trocar_json(self.caminho, _ler_json(self.caminho) | {"erro_do_x": marca})
            self._anotar(parte, f"{codigo} ({type(erro).__name__})")
            return None

    def _anotar(self, parte, motivo):
        vezes = self._vezes(parte) + 1
        ficha = {"dia": self.dia, "vezes": vezes, "motivo": motivo, "quando": self.mundo.agora().isoformat()}
        _trocar_json(self.caminho, _ler_json(self.caminho) | {parte: ficha})
        self.falharam[parte] = (vezes, motivo)

    def _avisar(self, todas):
        if todas:
            partes = "; ".join(
                f"{parte} {motivo}, {vezes}ª vez hoje" for parte, (vezes, motivo) in self.falharam.items()
            )
            self.mundo.avisar(
                f"coletor-audio: a leitura do X pela VPS falhou em todas as partes desta visita: {partes}."
            )
            return
        for parte, (vezes, motivo) in self.falharam.items():
            if vezes == FALHAS_NO_DIA:
                self.mundo.avisar(
                    f"coletor-audio: a parte {parte} da leitura do X pela VPS falhou {vezes} vezes hoje e descansa até amanhã: {motivo}."
                )


def visitas(pasta):
    try:
        return json.loads((pasta / "visitas.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def anotar_visita(pasta, visita):
    outras = [v for v in visitas(pasta) if v["dia"] != visita["dia"]]
    guarda.trocar(pasta / "visitas.json", json.dumps([*outras, visita][-90:], ensure_ascii=False, indent=1))


def _visitar(persona, mundo, dia):
    pasta = persona / "robo-coleta"
    estado = _ler_json(pasta / "leitura-vps.json")
    if estado.get("dia") != dia:
        if any(v["dia"] == dia for v in visitas(pasta)):
            return "já houve visita hoje", {}
        estado = {"dia": dia, "feitas": {}, "fim": False}
        _trocar_json(pasta / "leitura-vps.json", estado)
    if estado["fim"]:
        return "já houve visita hoje", {}
    anotar_visita(pasta, {"dia": dia, "resultado": "começou na VPS"})
    passos = _passos(persona)
    with Falhas(persona, mundo, dia) as falhas:
        for passo in passos:
            if passo in estado["feitas"] or falhas.descansa(passo):
                continue
            ficha = falhas.tentar(passo, partial(ler_passo, passo, persona, mundo))
            if ficha is not None:
                estado["feitas"][passo] = ficha
                _trocar_json(pasta / "leitura-vps.json", estado)
            mundo.dormir(ENTRE_SECOES)
    if any(passo not in estado["feitas"] and not falhas.descansa(passo) for passo in passos):
        return "com falha", estado["feitas"]
    _trocar_json(pasta / "leitura-vps.json", estado | {"fim": True})
    anotar_visita(pasta, {"dia": dia, "resultado": "ok", "motivo": "VPS"})
    return "ok", estado["feitas"]


def _fechar_visita(persona, mundo, feitas):
    try:
        ganchos = robo_x_assuntos.montar(persona, mundo.agora())
    except Exception as erro:  # noqa: BLE001
        ganchos = f"falharam ({type(erro).__name__})"
    mundo.avisar(f"coletor-audio: leitura do X pela VPS terminou: {_resumo(feitas)}; ganchos {ganchos}.")


def parar(persona, mundo, dia, erro):
    codigo = str(erro) if isinstance(erro, vps_chrome.Parar) else "erro"
    motivo = vps_chrome.PAREI[codigo]
    if codigo == "erro":
        motivo += f" ({type(erro).__name__})"
    guarda.trocar(persona / "robo-coleta/PARADO", f"{dia}: {motivo}\n")
    mundo.avisar(f"coletor-audio: a leitura do X pela VPS parou e não tenta de novo: {motivo}.")


def dia_dele(persona, agora):
    fuso = ZoneInfo((persona / "fuso.txt").read_text(encoding="utf-8").strip())
    return agora.astimezone(fuso)


def ler(persona, mundo):
    pasta = guarda.pasta_privada(persona / "robo-coleta")
    if (pasta / "PARADO").exists():
        return "parado até alguém olhar"
    dia = dia_dele(persona, mundo.agora()).date().isoformat()
    try:
        with guarda.tranca(pasta):
            resultado, feitas = _visitar(persona, mundo, dia)
    except vps_chrome.Adiar as motivo:
        mundo.avisar(f"coletor-audio: a leitura do X pela VPS não terminou e pode ser retomada: {motivo}.")
        return "adiado"
    except Exception as erro:  # noqa: BLE001
        parar(persona, mundo, dia, erro)
        return "parou"
    if resultado == "ok":
        _fechar_visita(persona, mundo, feitas)
    return resultado


def main(lista=None):
    analisador = argparse.ArgumentParser(prog="python -m scripts.coletor.leitor_vps")
    analisador.add_argument("acao", choices=("ler", "liberar"))
    analisador.add_argument("--pasta", type=Path, default=PERSONA)
    opcoes = analisador.parse_args(lista)
    if opcoes.acao == "liberar":
        (opcoes.pasta / "robo-coleta/PARADO").unlink(missing_ok=True)
        return 0
    resultado = ler(opcoes.pasta, vps_chrome.Mundo())
    print(resultado)
    return int(resultado == "parou")


if __name__ == "__main__":
    sys.exit(main())
