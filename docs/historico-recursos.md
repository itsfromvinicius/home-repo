# Histórico de recursos em cópia privada

O coletor roda na VPS, onde já chegam os retratos de Windows, macOS e Linux. Não instala nada, não chama SSH e não agenda coleta. Use uma cópia privada dos três `_recursos-{pc,mac,vps}.json` e a mesma chave binária de 32 bytes do produtor de tentativas. A chave fica fora do repositório, com modo 0600. Não misture ensaio e produção.

```sh
python -m scripts.historico_recursos "$COPIA" "$HISTORICO" "$CHAVE"
python -m scripts.historico_recursos "$COPIA" "$HISTORICO" "$CHAVE" --tentativas "$TENTATIVAS"
```

A primeira chamada importa um retrato por máquina. Repita depois de cada atualização da cópia, no máximo uma vez por minuto. A lista `historico` da fonte traz até três leituras sem horários individuais: só a leitura atual entra. O instante da fonte identifica a amostra, não a hora de execução do comando. Falta de arquivo, erro e dado com mais de 180 segundos têm estados distintos. O registro de atraso usa o início do minuto UTC ou o primeiro milissegundo vencido (180.001 ms), o que vier depois. Assim, a idade corresponde ao instante registrado e repetir a chamada no minuto não duplica o aviso. Um valor nulo não é zero. Uma lacuna sem coleta não gera linhas artificiais.

No contrato v1, cada ID tem 24 dígitos hexadecimais derivados por HMAC.
O horário UTC tem seis casas decimais. A versão identifica o importador.
O Windows mede CPU em percentual e comprimento da fila. Falha de medição não comprova falha de conexão.
Mac e VPS informam carga em cinco minutos. Só a VPS mede pressão de CPU.
No Mac, a estimativa de memória livre parte de uma porcentagem.
O pico amostrado é o maior valor de RAM total menos disponível. Nada se sabe sobre o pico entre leituras.
I/O e consumo individual da tarefa ficam nulos.

As duas chamadas fazem a rotação antes de ler o histórico. A segunda chamada reconstrói `intervalos.jsonl` com tentativas fechadas de `metricas` no contrato v1. O fim é `utc` na entrada; o início é o fim menos `total_ms`. A saída registra início e duração. Sem máquina, tentativa ou duração confirmada não há cruzamento. Para cada intervalo fechado à esquerda e aberto à direita, a concorrência conta as tentativas conhecidas simultâneas na mesma máquina, inclusive a própria. Não mede atividade entre turnos. A RAM da máquina não é atribuída à tarefa. O cruzamento é parcial mesmo com amostras e ausente sem elas. A versão no intervalo é a da tentativa, se conhecida.

## Ciclo opcional da VPS

O vigia já executa `crew.py recursos`. Na VPS, esse mesmo processo pode guardar uma amostra depois da leitura normal.
Não há agendador novo. O histórico usa o horário de origem e não cria uma segunda conexão.
Para o PC só vale o arquivo privado cujo horário coincide com a medição do último pacote aceito.
Se o pacote não trouxer medição, não use a anterior. Uma medição vencida aparece como atraso.
O retrato da Fila na raiz não serve de alternativa para o PC.

A opção nasce desligada. Ative apenas após revisão e autorização.
Na pasta de estado, prepare `_observabilidade` com modo 0700 e a chave privada comum em `chave` (32 bytes, modo 0600).
Não troque a chave de uma série existente. O marcador vazio `recursos.ativo` (0600) nessa pasta habilita a próxima rodada.
Confira os arquivos em `_observabilidade/recursos`, sem chamar a coleta de novo.
Para voltar, remova apenas o marcador e deixe a rodada atual terminar.
A volta não apaga os dados. Enquanto estiver desligado, não há rotação automática.
Uma falha de arquivo no histórico retorna `historico: erro` sem mudar o resultado de Folga.

## Retenção e volta

Use uma pasta exclusiva, modo 0700. Arquivos 0600, um escritor por vez. Guarde a chave separadamente. Ao trocar de chave, use outra pasta. Os JSONL de máquina têm limite de 6 MiB por dia UTC, por sete dias incluindo hoje. Na rotação, o resumo diário guarda contagem por estado, mínimo, máximo, soma e número de valores por medida, além do pico de RAM. Só apaga o bruto depois de salvar o resumo. Limite de 16 KiB por dia por até 1095 dias. A exportação de até 6 MiB é temporária. A próxima chamada a remove quando completa sete dias ou quando sai um dia de dados brutos, o que ocorrer primeiro. Use a segunda chamada para gerar outra. Os dados retidos somam menos de 66 MiB, sem contar temporários e metadados do sistema de arquivos.

Para desligar, não chame mais o comando. Ao voltar, ele descarta só a última linha incompleta do dia em gravação, ignora repetições idênticas e recusa conflito no mesmo ID. Se bater no teto, conserva o arquivo anterior. A retomada não recupera leituras que o produtor já substituiu. Refaça a exportação depois de atualizar as tentativas; ela não é uma nova fonte de amostras.
