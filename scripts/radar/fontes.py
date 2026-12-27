from typing import NamedTuple
from urllib.parse import urlsplit


class Fonte(NamedTuple):
    nome: str
    empresa: str
    tipo: str
    leitor: str
    url: str
    filtro: tuple = ()
    outros_hosts: tuple = ()

    def hosts(self):
        return (urlsplit(self.url).hostname, *self.outros_hosts)


def _github(nome, empresa, repo):
    return Fonte(nome, empresa, "release", "feed", f"https://github.com/{repo}/releases.atom")


def _hf(empresa, autor):
    url = f"https://huggingface.co/api/models?author={autor}&sort=createdAt&direction=-1&limit=20"
    return Fonte(f"hf-{autor}", empresa, "modelo", "hf", url)


def _status(nome, empresa, url):
    return Fonte(nome, empresa, "status", "feed", url)


def _mercado(tema):
    url = f"https://gamma-api.polymarket.com/events?closed=false&tag_slug={tema}&order=volume24hr&ascending=false&limit=100"
    return Fonte(f"polymarket-{tema}", "Polymarket", "mercado", "polymarket", url)


CONTAS_X = {
    "AnthropicAI": "Anthropic",
    "claudeai": "Anthropic",
    "ClaudeDevs": "Anthropic",
    "OpenAI": "OpenAI",
    "OpenAIDevs": "OpenAI",
    "Kimi_Moonshot": "Moonshot",
    "deepseek_ai": "DeepSeek",
    "xai": "xAI",
    "SpaceX": "SpaceX",
    "GoogleDeepMind": "Google",
    "GoogleAIStudio": "Google",
    "Alibaba_Qwen": "Qwen",
    "Zai_org": "Z.ai",
    "cursor_ai": "Cursor",
}

FONTES = (
    Fonte("anthropic-news", "Anthropic", "noticia", "sitemap", "https://www.anthropic.com/sitemap.xml",
          ("/news/", "/engineering/", "/research/")),
    _github("claude-code", "Anthropic", "anthropics/claude-code"),
    _status("status-claude", "Anthropic", "https://status.claude.com/history.atom"),
    Fonte("openai-news", "OpenAI", "noticia", "feed", "https://openai.com/news/rss.xml"),
    Fonte("codex-changelog", "OpenAI", "changelog", "feed", "https://learn.chatgpt.com/docs/changelog/rss.xml",
          outros_hosts=("developers.openai.com",)),
    _github("codex", "OpenAI", "openai/codex"),
    _hf("OpenAI", "openai"),
    _status("status-openai", "OpenAI", "https://status.openai.com/history.atom"),
    _hf("Moonshot", "moonshotai"),
    _github("kimi-cli", "Moonshot", "MoonshotAI/kimi-cli"),
    _hf("DeepSeek", "deepseek-ai"),
    _status("status-deepseek", "DeepSeek", "https://status.deepseek.com/history.atom"),
    Fonte("xai-news", "xAI", "noticia", "sitemap", "https://x.ai/sitemap.xml", ("/news/",)),
    _hf("xAI", "xai-org"),
    _status("status-xai", "xAI", "https://status.x.ai/feed.xml"),
    Fonte("spacex-updates", "SpaceX", "noticia", "spacex", "https://content.spacex.com/api/spacex-website/updates",
          outros_hosts=("www.spacex.com",)),
    Fonte("deepmind", "Google", "noticia", "feed", "https://deepmind.google/blog/rss.xml"),
    Fonte("gemini-blog", "Google", "noticia", "feed", "https://blog.google/products/gemini/rss/"),
    _github("gemini-cli", "Google", "google-gemini/gemini-cli"),
    _hf("Google", "google"),
    _hf("Qwen", "Qwen"),
    _github("qwen-code", "Qwen", "QwenLM/qwen-code"),
    _hf("Z.ai", "zai-org"),
    Fonte("cursor-changelog", "Cursor", "changelog", "feed", "https://cursor.com/changelog/rss.xml"),
    _github("pi", "Pi", "earendil-works/pi"),
    _mercado("ai"),
    _mercado("tech"),
)
