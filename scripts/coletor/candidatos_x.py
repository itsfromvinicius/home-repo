import re
import unicodedata
from datetime import timedelta

from scripts.coletor import guarda

JANELA_DOS_DELE = timedelta(days=30)
CURTAS = frozenset(["ai", "ia", "llm", "mcp", "gpu", "api", "seo"])
COMUNS = frozenset(
    ["that", "this", "with", "from", "your", "have", "just", "will", "what", "when", "they", "them", "their", "about", "more", "than", "been", "were", "into", "only", "over", "like", "some", "would", "could", "should", "there", "here", "make", "made", "much", "many", "very", "also", "even", "because", "while", "every", "still", "need", "want", "know", "think", "going", "thing", "things", "time", "people", "best", "most", "first", "last", "next", "back", "good", "great", "really", "actually", "https", "post", "today", "week", "year", "years", "being", "does", "doing", "done", "using", "used", "uses", "para", "como", "mais", "isso", "esse", "essa", "esta", "este", "está", "estão", "voce", "você", "uma", "por", "que", "nao", "não", "com", "sem", "dos", "das", "pelo", "pela", "muito", "muita", "também", "porque", "quando", "onde", "quem", "qual", "tudo", "todo", "toda", "cada", "ainda", "agora", "hoje", "aqui", "ali", "então", "entre", "sobre", "depois", "antes", "fazer", "feito", "vai", "vou", "tem", "têm", "ser", "estar", "foi", "era", "são", "meu", "minha", "seu", "sua", "nosso", "nossa", "eles", "elas", "dele", "dela", "mesmo", "mesma", "coisa", "coisas", "gente"]
)


def termos(texto):
    limpo = re.sub(r"https?://\S+|@\w+", " ", texto.lower())
    achados = re.findall(r"[^\W\d_][\w-]+", unicodedata.normalize("NFC", limpo))
    return {t for t in achados if t in CURTAS or (len(t) >= 4 and t not in COMUNS)}


def _dentro(registro, agora, janela):
    return bool(registro.get("data")) and guarda.momento(registro["data"]) + janela >= agora


def interesses(persona, agora):
    dele = guarda.ler(persona / "robo-coleta/meus-posts.jsonl") + guarda.ler(persona / "bruto/github.jsonl")
    salvos = [r for r in guarda.ler(persona / "bruto/x-robo.jsonl") if r["secao"] == "bookmarks"]
    return set().union(*(termos(r["texto"]) for r in [*dele, *salvos] if _dentro(r, agora, JANELA_DOS_DELE)))
