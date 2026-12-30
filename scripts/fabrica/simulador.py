import copy
import re

ROBO = {"login": "github-actions[bot]"}


class Interrompido(BaseException):
    pass


class Simulador:
    def __init__(self, repositorio, recursos):
        self.repositorio = repositorio
        self.recursos = copy.deepcopy(recursos)
        self.efeitos = []
        self._trocas = {}
        self._falha = None
        self._cortar = False

    def trocar_depois(self, rota, mudanca):
        self._trocas[rota] = mudanca

    def interromper_apos_gravar(self):
        self._cortar = True

    def pedir(self, metodo, rota, corpo=None):
        self._falhar()
        if metodo == "GET":
            return self._ler(rota)
        return self._gravar((metodo, rota, corpo), lambda: self._pela_api(metodo, rota, corpo))

    def todas(self, rota):
        self._falhar()
        return self._ler(rota)

    def gh(self, *args):
        self._falhar()
        return self._gravar(args, lambda: self._pelo_gh(*args))

    def _falhar(self):
        falha, self._falha = self._falha, None
        if falha:
            raise falha

    def _ler(self, rota):
        lido = copy.deepcopy(self.recursos[rota])
        mudanca = self._trocas.pop(rota, None)
        if isinstance(mudanca, BaseException):
            self._falha = mudanca
        elif mudanca:
            mudanca(self.recursos)
        return lido

    def _gravar(self, efeito, aplicar):
        resultado = aplicar()
        self.efeitos.append(copy.deepcopy(efeito))
        if self._cortar:
            self._cortar = False
            raise Interrompido
        return resultado

    def _pela_api(self, metodo, rota, corpo):
        if metodo == "POST" and re.fullmatch(r"issues/\d+/comments", rota):
            numero = max((um["id"] for um in self._comentarios()), default=0) + 1
            self.recursos[rota].append({"id": numero, "user": ROBO, **corpo})
        elif metodo == "PATCH" and (editado := re.fullmatch(r"issues/comments/(\d+)", rota)):
            self._comentario(int(editado[1])).update(corpo)
        else:
            raise AssertionError(f"o simulador não conhece {metodo} {rota}")

    def _comentarios(self):
        return [um for rota, lista in self.recursos.items() if rota.endswith("/comments") for um in lista]

    def _comentario(self, numero):
        return next(um for um in self._comentarios() if um["id"] == numero)

    def _pelo_gh(self, *args):
        if args[:2] == ("pr", "merge") and args[3:-1] == ("--auto", "--merge", "--match-head-commit"):
            self._armar(args[2], args[-1])
        elif args[:2] == ("pr", "edit") and args[3:-1] == ("--add-label",):
            self.recursos[f"pulls/{args[2]}"]["labels"].append({"name": args[-1]})
        else:
            raise AssertionError(f"o simulador não conhece gh {' '.join(args)}")

    def _armar(self, numero, head):
        pr = self.recursos[f"pulls/{numero}"]
        if pr["head"]["sha"] != head:
            raise SystemExit("o gh recusou a mescla: o head mudou")
        pr["auto_merge"] = {"merge_method": "merge"}
