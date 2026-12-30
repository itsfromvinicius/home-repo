---
name: verify-home
description: "Verificar no WebKit as telas do home-repo: Posts, Responder, Decisões do dono e aprovação do primeiro envio ao YouTube. Use para provar anotações, aprovação, horário, resposta ao agente e pulo sem voto, com dados sintéticos, sem publicar."
---

# Verify home

Leia o guia da superfície e rode só o comando correspondente na raiz do checkout a provar. Requer Linux com glibc, GCC, Playwright e WebKit.

[App dos posts](features/posts.md):

```bash
~/video-venv/bin/python -I .agents/skills/verify-home/scripts/test_posts.py
```

[Decisões do dono](features/decisoes.md):

```bash
~/video-venv/bin/python -I .agents/skills/verify-home/scripts/test_decisoes.py
```

[Primeiro envio ao YouTube](features/youtube.md) (também requer FFmpeg com libx264):

```bash
~/video-venv/bin/python -I .agents/skills/verify-home/scripts/test_youtube.py
```

Nunca use o link do dono, conta conectada ou servidor existente. O comando abre cópias locais, confere a abertura no navegador e fecha tudo, inclusive na falha. Leia o registro e os prints na pasta indicada por `Provas:`. Informe comando, resultado, pasta e limites; caso pulado não é prova.

Ao mudar a jornada, atualize o teste e o guia juntos. Depois do commit, `python -m scripts.guias --base origin/main` aponta os guias a reler. Vídeo tem [skill própria](../verify-video/SKILL.md).
