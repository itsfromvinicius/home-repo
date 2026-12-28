# Captura manual: notificações do X

```sh
python -m scripts.posts_x.notificacoes --pasta CAMINHO_DA_PERSONA
```

- Navegação única: `/notifications`, cartões da abertura, sem rolagem, cliques, redirecionamentos ou retentativas.
- Bloqueios: métodos diferentes de GET, service workers e WebSockets. Login, desafio ou conta divergente interrompem a captura.
- Perfil exclusivo: `~/.config/posts-x/notificacoes-leitura`. Sem sessão, nenhuma navegação. Não use perfis do app de postagem ou do sininho; `python -m scripts.posts_x entrar-site` abre o de postagem. O Dono entra uma vez, numa máquina com tela, e fecha a aba ao terminar:

  ```sh
  python -c "from scripts.posts_x import notificacoes, site; site.entrar_a_mao(notificacoes.PERFIL)"
  ```

- Ativação manual, sem timer. O servidor pode marcar avisos como lidos só por servir a página. Na estreia, compare o contador prévio, se já visível, com a marca exibida após a abertura. Se faltar uma observação, o efeito fica indeterminado. Não reabra para conferir.

## `persona/bruto/x-notificacoes.jsonl`

Registro privado fora do Git. Campos obrigatórios:

| Campo | Valor |
| --- | --- |
| `tipo` | `resposta`, `curtida` ou `seguidor` |
| `id` | Para resposta, ID decimal do post, idêntico ao da API. Para os demais, chave opaca baseada no arroba, instante e, se curtida, post-alvo. Mudança de arroba pode mudar a chave. |
| `autor` | Arroba normalizado, sem `@` |
| `link` | Post recebido, post curtido ou perfil, conforme a categoria |
| `data` | ISO 8601 em UTC: horário individual do evento, nunca da captura nem do post-alvo |

Rastreio: filtre `tipo == "seguidor"`; consuma `id` e `data`. Não mostre autor ou link no resumo. Para respostas, junte pelo ID decimal; em caso de duplicata, preserve o contexto da API. Uma recaptura acrescenta somente IDs inéditos. Ausência de arquivo indica ausência de registros gravados, não ausência de eventos.

Cobertura: exclui grupos sem evento individual separável, horários não verificáveis e respostas sem vínculo explícito. Não visita posts para completar lacunas. A coleta não substitui histórico nem mede o total de seguidores.

Prova local: Chromium, página fictícia, três tipos individuais preservados, grupo descartado, POST interceptado. Validação real pendente: disponibilidade e posições dos horários na conta autorizada. O comando divulga somente contagens agregadas.

Volta: suspenda o comando manual; conserve o arquivo privado. Nenhum serviço ou timer foi modificado.
