import importlib.util
import time
from pathlib import Path


class Relogio:
    adiantado = 0

    def time(self):
        return time.time() + self.adiantado

    def sleep(self, segundos):
        self.adiantado += segundos


if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("crew", Path(__file__).with_name("crew.py"))
    crew = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(crew)
    crew.time = crew.remote().time = Relogio()
    crew.main()
