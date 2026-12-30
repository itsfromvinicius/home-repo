---
name: verify-home
description: "Provar o app dos posts do home-repo com cliques no WebKit: ler, anotar, aprovar, marcar hora e usar Responder. Use ao mudar essas telas ou verificar uma regressão, com dados sintéticos, sem publicar."
---

# Verify home

Leia [App dos posts](features/posts.md) antes de rodar. Em Linux com glibc, GCC, Playwright e WebKit, na raiz do checkout a provar:

```bash
~/video-venv/bin/python -I .agents/skills/verify-home/scripts/test_posts.py
```

Nunca use o link do dono, conta conectada ou servidor existente. O comando abre cópias locais, confere a abertura no navegador e fecha tudo, inclusive na falha. Leia o registro e os prints na pasta indicada por `Provas:`. Informe comando, resultado, pasta e limites; caso pulado não é prova.

Ao mudar a jornada, atualize o teste e o guia juntos. Depois do commit, `python -m scripts.guias --base origin/main` aponta os guias a reler. Vídeo tem [skill própria](../verify-video/SKILL.md).
