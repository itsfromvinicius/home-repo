import argparse
import hashlib
import hmac
import json
import math
import os
import re
import stat
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAQUINAS = ("pc", "vps", "mac")
TETO = 6 * 2**20
CAMPOS = {
    "nucleos": ("", "nucleos", 1),
    "ram_livre_bytes": ("memoria", "livre_mb", 2**20),
    "ram_total_bytes": ("memoria", "total_mb", 2**20),
    "disco_livre_bytes": ("disco", "livre_gb", 2**30),
    "disco_total_bytes": ("disco", "total_gb", 2**30),
    "cpu_milipct": ("cpu", "uso_pct", 1000),
    "fila_cpu": ("cpu", "fila", 1),
    "carga_5m_milesimos": ("cpu", "carga_5m", 1000),
    "pressao_cpu_60s_milipct": ("cpu", "pressao_60s", 1000),
}


MEDIDAS = (*CAMPOS, "io_leitura_bytes", "io_escrita_bytes", "idade_ms")
FIXOS = dict(schema=1, origem="recursos", etapa="recursos", papel="maquina", tarefa=None, entrega=None, tentativa=None)
ESTADOS = ("ok", "parcial", "ausente", "desatualizado", "erro")


def privado(p, criar=False):
    acesso = (os.O_CREAT | os.O_RDWR) if criar else os.O_RDONLY
    fd = os.open(p, acesso | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
            raise PermissionError("arquivo não privado")
        return os.fdopen(fd, "rb+" if criar else "rb")
    except BaseException:
        os.close(fd)
        raise


def texto(valor):
    return json.dumps(valor, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def opaco(chave, dominio, *partes):
    return hmac.new(chave, texto([dominio, *partes]).encode(), hashlib.sha256).hexdigest()[:24]


def utc(instante):
    if instante.utcoffset() is None:
        raise ValueError("falta fuso")
    return instante.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def numero(dados, grupo, campo, fator):
    valor = (dados.get(grupo, {}) if grupo else dados).get(campo)
    if valor is None:
        return None
    limite = 100 if campo in ("uso_pct", "pressao_60s") else 2**40
    if type(valor) not in (int, float) or not math.isfinite(valor) or not 0 <= valor <= limite:
        raise ValueError("medida inválida")
    return round(valor * fator)


def ler_fonte(pasta, host, agora):
    minuto = agora.replace(second=0, microsecond=0)
    try:
        dados = (
            pasta(host)
            if callable(pasta)
            else json.loads((pasta / f"_recursos-{host}.json").read_text(encoding="utf-8"))
        )
        at = datetime.fromisoformat(dados["at"])
        idade = (agora - at).total_seconds()
        if dados["host"] != host or idade < 0 or type(dados["alcancavel"]) is not bool:
            raise ValueError("fonte inválida")
        if agora - at >= timedelta(milliseconds=180001):
            referencia = max(minuto, at + timedelta(milliseconds=180001))
            return referencia, "desatualizado", {"idade_ms": round((referencia - at).total_seconds() * 1000)}
        if not dados["alcancavel"]:
            return at, "erro", {}
        medidas = {k: numero(dados, *spec) for k, spec in CAMPOS.items()}
        return at, "ok" if medidas["ram_livre_bytes"] is not None else "parcial", medidas
    except FileNotFoundError:
        return minuto, "ausente", {}
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError):
        return minuto, "erro", {}


def pico(medidas):
    total, livre = medidas["ram_total_bytes"], medidas["ram_livre_bytes"]
    if total is not None and livre is not None and total >= livre:
        return total - livre
    return None


def agregar(eventos):
    saida = {}
    for evento in eventos:
        dados = saida.setdefault(evento["maquina"], dict(ok=0, ram_pico_bytes=None))
        estado = evento["estado"]
        dados[estado] = dados.get(estado, 0) + 1
        medidas = evento["metricas"]
        usados = pico(medidas)
        if usados is not None:
            dados["ram_pico_bytes"] = max(usados, dados["ram_pico_bytes"] or 0)
        for k, v in medidas.items():
            if v is not None:
                soma = dados.setdefault(k, dict(n=0, soma=0, minimo=v, maximo=v))
                soma.update(
                    n=soma["n"] + 1, soma=soma["soma"] + v, minimo=min(v, soma["minimo"]), maximo=max(v, soma["maximo"])
                )
    return saida


def salvar(destino, conteudo):
    if len(conteudo) > TETO:
        raise OverflowError("teto diário")
    with tempfile.NamedTemporaryFile(dir=destino.parent, delete=False) as f:
        try:
            f.write(conteudo)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(f.name, destino)
        finally:
            Path(f.name).unlink(missing_ok=True)


def linhas(p, interno=False):
    with privado(p) if interno else p.open("rb") as f:
        for linha in f:
            if linha.endswith(b"\n"):
                yield json.loads(linha)


def identificador(chave, maquina, instante, estado):
    registro = [maquina, instante, estado if estado in ("ausente", "desatualizado", "erro") else "leitura"]
    return opaco(chave, "evento", "recursos", registro, "recursos")


def conferir_campos(e):
    if not isinstance(e, dict) or set(e) != set(FIXOS) | {"id", "versao", "utc", "maquina", "estado", "metricas"}:
        raise ValueError("campos inválidos")
    if any(e[k] != v for k, v in FIXOS.items()) or type(e["schema"]) is not int:
        raise ValueError("contrato inválido")
    m = e["metricas"]
    if not isinstance(m, dict) or set(m) != set(MEDIDAS):
        raise ValueError("campos de medida inválidos")
    if any(v is not None and (type(v) is not int or v < 0) for v in m.values()):
        raise ValueError("medida inválida")


def conferir(e, chave, maquinas, dia):
    conferir_campos(e)
    if e["maquina"] not in maquinas or e["estado"] not in ESTADOS:
        raise ValueError("origem inválida")
    if not isinstance(e["versao"], str) or not re.fullmatch("[a-f0-9]{24}", e["versao"]):
        raise ValueError("versão inválida")
    instante = e["utc"]
    if not isinstance(instante, str) or instante[:10] != dia or utc(datetime.fromisoformat(instante)) != instante:
        raise ValueError("instante inválido")
    if e["id"] != identificador(chave, e["maquina"], instante, e["estado"]):
        raise ValueError("identificador inválido")


def janelas(eventos):
    unicas = {}
    for e in eventos:
        if e["origem"] != "metricas" or e["etapa"] != "tentativa":
            continue
        ms = e["metricas"].get("total_ms")
        if ms is None or not e.get("tentativa") or not e.get("maquina"):
            continue
        if type(ms) is not int or ms < 0 or e["schema"] != 1:
            raise ValueError("intervalo inválido")
        ids = {k: e.get(k) for k in ("tarefa", "entrega", "tentativa", "maquina", "versao")}
        if any(v is not None and not re.fullmatch("[a-f0-9]{24}", v) for v in ids.values()):
            raise ValueError("id inválido")
        fim = datetime.fromisoformat(e["utc"])
        janela = (utc(fim - timedelta(milliseconds=ms)), utc(fim), ids, ms)
        if unicas.setdefault(ids["tentativa"], janela) != janela:
            raise ValueError("tentativa em conflito")
    return list(unicas.values())


def concorrencia(janela, todas):
    inicio, fim, ids, _ = janela
    mudancas = []
    for a, b, outros, _ in todas:
        if outros["maquina"] == ids["maquina"] and max(a, inicio) < min(b, fim):
            mudancas.extend([(max(a, inicio), 1), (min(b, fim), -1)])
    total = maximo = 0
    for _, delta in sorted(mudancas):
        total += delta
        maximo = max(total, maximo)
    return maximo


class Historico:
    def __init__(self, pasta, chave):
        if len(chave) != 32:
            raise ValueError("chave privada de 32 bytes")
        pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
        if pasta.is_symlink() or pasta.stat().st_mode & 0o077:
            raise PermissionError("use uma pasta privada")
        self.pasta = pasta
        self.chave = chave
        self.maquinas = tuple(opaco(chave, "maquina", host) for host in MAQUINAS)
        self.versao = opaco(chave, "versao", hashlib.sha256(Path(__file__).read_bytes()).hexdigest())

    def amostra(self, fonte, host, agora):
        instante, estado, dados = ler_fonte(fonte, host, agora)
        maquina = opaco(self.chave, "maquina", host)
        instante = utc(instante)
        medidas = dict.fromkeys(MEDIDAS)
        medidas.update(dados)
        return dict(
            **FIXOS,
            id=identificador(self.chave, maquina, instante, estado),
            utc=instante,
            versao=self.versao,
            maquina=maquina,
            estado=estado,
            metricas=medidas,
        )

    def brutos(self, p):
        for evento in linhas(p, interno=True):
            conferir(evento, self.chave, self.maquinas, p.stem[-10:])
            yield evento

    def ler(self):
        for p in sorted(self.pasta.glob("recursos-v1-????-??-??.jsonl")):
            yield from self.brutos(p)

    def intervalos(self, eventos):
        todas = janelas(eventos)
        amostras = list(self.ler())
        for janela in todas:
            inicio, fim, ids, ms = janela
            validas = [
                e
                for e in amostras
                if e["maquina"] == ids["maquina"] and inicio <= e["utc"] < fim and e["estado"] == "ok"
            ]
            picos = [pico(e["metricas"]) for e in validas]
            medidas = dict(
                duracao_ms=ms,
                amostras=len(validas),
                concorrencia_pico=concorrencia(janela, todas),
                ram_pico_bytes=max((p for p in picos if p is not None), default=None),
                cpu_tarefa_ms=None,
                ram_tarefa_bytes=None,
            )
            ident = opaco(self.chave, "evento", "recursos", [ids["tentativa"], inicio, fim], "ativo")
            yield dict(
                schema=1,
                id=ident,
                origem="recursos",
                utc=inicio,
                etapa="ativo",
                papel=None,
                estado="parcial" if validas else "ausente",
                metricas=medidas,
                **ids,
            )

    def girar(self, agora):
        exportacao = self.pasta / "intervalos.jsonl"
        if exportacao.exists() and exportacao.lstat().st_mtime <= (agora - timedelta(days=7)).timestamp():
            exportacao.unlink()
        for p in self.pasta.glob("recursos-v1-????-??-??.json"):
            if p.stem[-10:] < utc(agora - timedelta(days=1094))[:10]:
                p.unlink()
        for p in self.pasta.glob("recursos-v1-????-??-??.jsonl"):
            if p.stem[-10:] < utc(agora - timedelta(days=6))[:10]:
                exportacao.unlink(missing_ok=True)
                resumo = texto(agregar(self.brutos(p))).encode()
                if len(resumo) > 16384:
                    raise OverflowError("agregado excedeu o teto")
                if p.stem[-10:] >= utc(agora - timedelta(days=1094))[:10]:
                    salvar(p.with_suffix(".json"), resumo)
                p.unlink()

    def coletar(self, fonte, agora, tentativas=None):
        import fcntl

        with privado(self.pasta / ".vez", criar=True) as trava:
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
            identidade = opaco(self.chave, "evento", "recursos", "chave", "recursos").encode()
            anterior = trava.read()
            if anterior and anterior != identidade:
                raise ValueError("outra chave no mesmo histórico")
            if not anterior:
                trava.write(identidade)
            self.girar(agora)
            if tentativas is not None:
                saida = self.intervalos(linhas(tentativas))
                destino = self.pasta / "intervalos.jsonl"
                salvar(destino, b"".join((texto(e) + "\n").encode() for e in saida))
                os.utime(destino, (agora.timestamp(), agora.timestamp()), follow_symlinks=False)
                return []
            return self.registrar(fonte, agora)

    def registrar(self, fonte, agora):
        dias = {}
        for host in MAQUINAS:
            evento = self.amostra(fonte, host, agora)
            dias.setdefault(evento["utc"][:10], []).append(evento)
        novos = []
        for dia, lote in dias.items():
            novos.extend(anexar(self.pasta / ("recursos-v1-" + dia + ".jsonl"), lote))
        return novos


def anexar(p, lote):
    if p.is_symlink() or (p.exists() and p.stat().st_mode & 0o077):
        raise PermissionError("arquivo não privado")
    with privado(p, criar=True) as leitura:
        dados = leitura.read()
    completos = dados[: dados.rfind(b"\n") + 1]
    novos = []
    for e in lote:
        linha = texto(e).encode() + b"\n"
        if linha in completos:
            continue
        if e["id"].encode() in completos:
            raise ValueError("conflito de evento")
        novos.append(e)
        completos += linha
    if len(completos) > TETO:
        raise OverflowError("teto diário")
    if dados != completos:
        inicio = dados.rfind(b"\n") + 1
        with privado(p, criar=True) as f:
            f.seek(inicio)
            f.truncate()
            f.write(completos[inicio:])
            f.flush()
            os.fsync(f.fileno())
    return novos


def main():
    parser = argparse.ArgumentParser()
    for campo in ("fonte", "destino", "chave"):
        parser.add_argument(campo, type=Path)
    parser.add_argument("--tentativas", type=Path)
    args = parser.parse_args()
    if args.chave.stat().st_mode & 0o077:
        parser.error("chave deve ser privada")
    banco = Historico(args.destino, args.chave.read_bytes())
    banco.coletar(args.fonte, datetime.now(timezone.utc), args.tentativas)


if __name__ == "__main__":
    main()
