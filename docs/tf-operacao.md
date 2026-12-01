# Trabalho Final — como rodar, ligar, desligar e demonstrar

Guia operacional da integração do TF: o Dataflow chama a API de predição a cada
voo programado, e o n8n orquestra o ciclo. Os comandos rodam a partir da raiz do
repositório e leem o `.env` (modelo em `.env.example`). Os scripts do T2
(`scripts/t2/`) continuam valendo para o endpoint do Vertex e para a API.

---

## 1. Arquitetura integrada

```mermaid
flowchart LR
    subgraph orq["Orquestração · n8n no Cloud Run + Cloud SQL Postgres"]
        W1["TF-01 Fluxo em tempo real"]
        W2["TF-02 Monitoramento de saúde<br/>a cada 15 min"]
        W3["TF-03 Reprocessamento batch<br/>diário 03:00"]
        W0["TF-00 Tratamento de erros"]
    end

    W1 -->|"jobs.run"| SIM["Cloud Run Job<br/>anac-simulador-voos"]
    GOLD[("Gold com clima<br/>dia histórico")] --> SIM
    SIM --> VOOS[("Pub/Sub<br/>anac-voos")]
    VOOS --> DF["Dataflow anac-stream<br/>valida → BatchElements"]
    DF -->|"POST /predict/lote<br/>retry + backoff"| API["Cloud Run<br/>anac-api"]
    API --> EP["Vertex AI Endpoint<br/>M1 do BigQuery ML"]
    API -.->|probabilidade| DF
    DF --> PRED[("tb_anac_stream_voos_predicoes")]
    DF -->|"fora do contrato<br/>ou API indisponível"| DLQ[("anac-voos-dlq")]

    METAR[("Pub/Sub anac-metar")] --> DF
    DF --> SMETAR[("tb_anac_stream_metar")]

    W3 -->|"CALL sp_anac_reprocessar_predicoes"| GPRED[("Gold<br/>tb_anac_gold_predicoes_voos")]
    PRED --> GPRED
    GOLDT1[("Gold do T1<br/>atraso real")] --> GPRED

    W2 -.->|"/health"| API
    W2 -.->|"modelo implantado?"| EP
    W2 -.->|"job RUNNING?"| DF
    W2 -.->|"frescor e lag"| PRED
    W0 --> LOG[("tb_anac_orquestracao_log")]
    W1 --> LOG
    W2 --> LOG
    W3 --> LOG
```

| Peça | Código | Criada por |
| --- | --- | --- |
| Rota em lote da API | `api/app/main.py` (`POST /predict/lote`) | `scripts/t2/api_deploy.sh` |
| Cliente HTTP com retry | `streaming/dataflow/pipeline/inference.py` | — |
| Pipeline com os dois ramos | `streaming/dataflow/pipeline/run.py` | `scripts/tf/dataflow_start.sh` |
| Simulador de voos | `streaming/producer/simulator_voos.py` + `Dockerfile` | `scripts/tf/simulador_deploy.sh` |
| Tabelas, views e procedure | `sql/streaming`, `sql/gold`, `sql/orquestracao` | `scripts/tf/tables.sh` |
| Cloud SQL e segredos do n8n | — | `scripts/tf/n8n_setup.sh` (uma vez) |
| n8n com os workflows | `orchestration/n8n/` | `scripts/tf/n8n_deploy.sh` |

---

## 2. Instalação (uma vez)

```bash
./scripts/tf/tables.sh              # tabelas, views e procedure no BigQuery
./scripts/t2/api_deploy.sh          # API com a rota /predict/lote
./scripts/tf/simulador_deploy.sh    # Cloud Run Job do simulador
./scripts/tf/n8n_setup.sh           # Cloud SQL Postgres + segredos (~10 min)
./scripts/tf/n8n_deploy.sh          # n8n no Cloud Run, com os workflows
```

A conta de serviço que roda o Dataflow e o n8n precisa de `roles/run.invoker`
na API privada:

```bash
gcloud run services add-iam-policy-binding anac-api --region us-central1 \
  --member "serviceAccount:<NUMERO>-compute@developer.gserviceaccount.com" --role roles/run.invoker
```

No primeiro acesso, o n8n pede para criar o usuário dono. Esse login fica no
Cloud SQL e sobrevive a novos deploys e ao scale-to-zero.

---

## 3. Liga e desliga — controle de custo

| Recurso | Cobrança | Liga | Desliga |
| --- | --- | --- | --- |
| Modelo no endpoint do Vertex | por hora (≈ US$ 0,10/h) | `scripts/t2/vertex_deploy.sh` (15 a 35 min) | `scripts/t2/vertex_undeploy.sh` |
| Job Dataflow `anac-stream` | por hora (≈ US$ 0,20/h) | `scripts/tf/dataflow_start.sh` (~4 min) | `scripts/tf/dataflow_drain.sh` |
| Cloud SQL do n8n | por hora (≈ US$ 0,015/h) | `scripts/tf/n8n_sql.sh ligar` | `scripts/tf/n8n_sql.sh parar` |
| n8n no Cloud Run | por uso; com `--demo`, CPU sempre ligada | `scripts/tf/n8n_deploy.sh --demo` | `scripts/tf/n8n_deploy.sh` |
| API no Cloud Run | por uso | `scripts/t2/api_deploy.sh --demo` | `scripts/t2/api_deploy.sh` |
| Simulador (Cloud Run Job) | só enquanto executa | — | — |

Regras:

- O job `anac-stream` substitui o `anac-stream-metar` do T2: os dois leem a
  mesma assinatura de METAR. `dataflow_start.sh` se recusa a subir se o do T2
  estiver ativo.
- Agendamento do n8n só dispara com instância viva. Fora da semana da
  apresentação o n8n escala a zero, e o TF-02 e o TF-03 não rodam sozinhos (é
  o esperado).
- Ao fim de cada sessão: Vertex sem modelo implantado, Dataflow sem job
  `Running`, n8n e API em `min-instances=0`.

---

## 4. Roteiro da demonstração (≈ 6 min dos 10)

**Na véspera, à noite:**

```bash
./scripts/t2/vertex_deploy.sh        # 15 a 35 min
./scripts/tf/n8n_sql.sh ligar        # se estiver parado
```

**No dia, até 30 min antes:**

```bash
./scripts/t2/api_deploy.sh --demo    # API sem cold start
./scripts/tf/n8n_deploy.sh --demo    # n8n sempre ligado: agendamentos rodam
./scripts/tf/dataflow_start.sh       # ~4 min até o worker processar
```

Depois, rode o TF-01 uma vez (aquece o pipeline) e o TF-02 (tem de dar tudo
verde).

**Ao vivo:**

| # | Onde | Ação | O que mostrar |
| --- | --- | --- | --- |
| 1 | n8n | abrir a lista de workflows | os 4 workflows; TF-02 e TF-03 publicados com agendamento |
| 2 | n8n → TF-02 | *Execute workflow* | as quatro checagens verdes: API, Vertex, Dataflow, BigQuery |
| 3 | n8n → TF-01 | *Execute workflow* | pré-condições → disparo do simulador → espera |
| 4 | Dataflow → `anac-stream` | durante a espera | etapa `ChamarApiPredicao`; métricas `voos_preditos` e `api_tamanho_lote` |
| 5 | n8n → TF-01 | fim da execução | nó *Resumo*: voos preditos, latência p95, lag |
| 6 | BigQuery | `sql/streaming/monitor_stream_voos.sql` | voos com `prob_atraso` e `nivel_risco`; os de maior risco com trovoada |
| 7 | Pub/Sub → `anac-voos` → Mensagens | publicar o evento inválido abaixo | — |
| 8 | Pub/Sub → `anac-voos-dlq-inspecao` → Pull | — | a mensagem recusada, com `etapa` e `error` |
| 9 | n8n → TF-03 | *Execute workflow* | MERGE na Gold; acurácia em produção contra o atraso real |
| 10 | BigQuery | `sql/orquestracao/consultas_orquestracao.sql` | o log de todas as execuções |

Evento inválido (campo pós-partida, vai para o dead-letter):

```json
{"event_id":"demo-invalido","event_ts":"2026-12-04T13:00:00Z","nr_voo":"1234","dt_partida_prevista":"2026-12-04T18:00:00","sg_empresa_icao":"GLO","ds_situacao_partida":"Atraso 30-60"}
```

**Plano B**, se o n8n não responder: `./scripts/tf/simulate_voos.sh --limite 100`
dispara o mesmo job do terminal, e o resto da demo (BigQuery, Dataflow,
dead-letter) não depende do n8n.

**Depois da apresentação, no mesmo dia:**

```bash
./scripts/tf/dataflow_drain.sh
./scripts/t2/vertex_undeploy.sh
./scripts/t2/api_deploy.sh
./scripts/tf/n8n_deploy.sh
./scripts/tf/n8n_sql.sh parar
```

---

## 5. Decisões de implementação

**O evento é o voo programado.** O simulador relê um dia do período de
avaliação do modelo (20/12/2024, que o treino não viu) na Gold com clima e
desloca a partida para hoje. O evento leva as 19 features do contrato e a
chave original do voo. Ele não leva o rótulo nem o atraso real, que só voltam
a se encontrar com a predição na Gold de predições. Assim o modelo é medido em
produção contra o que de fato aconteceu.

**Payload autocontido.** O clima do evento é o METAR mais recente antes da
partida, casado em batch na Gold. A API continua sem consultar tabela alguma,
e o Dataflow não precisa de estado entre os dois fluxos.

**Uma requisição por lote, não por voo.** `BatchElements` (até 50 voos, espera
máxima de 2 s) alimenta `POST /predict/lote`, que faz uma única chamada ao
Vertex. A sessão HTTP é criada uma vez por worker (`setup()`), e o token de
identidade fica em cache por 45 min.

**Retry só no que pode dar certo.** Timeout, conexão recusada, 401 (token
renovado), 408, 429 e 5xx são repetidos com backoff exponencial e jitter
(0,5 s → 1 s → 2 s → 4 s; 5 tentativas). Outro 4xx ou uma resposta com número
errado de predições não são repetidos: vão direto para o dead-letter. HTTP 200
sem uma predição por voo também é falha. Esgotadas as tentativas, o lote vai
para `anac-voos-dlq` com `etapa = inferencia` e o pipeline continua.

**Um job, dois ramos.** METAR e voos rodam no mesmo job Dataflow: o custo é
por worker ligado, e os dois ramos compartilham o contrato.

**Streaming → Gold por MERGE idempotente.** Streaming inserts podem duplicar
um evento quando o Dataflow reenvia um lote. A procedure
`sp_anac_reprocessar_predicoes` deduplica por `event_id`, junta o atraso real
pela chave original e faz `MERGE`. Rodar duas vezes não duplica nada.

**n8n sem credencial guardada.** Os workflows obtêm token do servidor de
metadados do Cloud Run e chamam as APIs REST do GCP (Cloud Run Admin,
Dataflow, Vertex AI, BigQuery) com a conta de serviço do serviço. Nenhuma
chave é criada, exportada ou colada na UI. A configuração (projeto, região,
URL da API) chega por variável de ambiente (`$env.ANAC_*`).

**Git é a fonte da verdade dos workflows.** A imagem do n8n carrega
`orchestration/n8n/workflows/`. A cada inicialização, o entrypoint importa os
workflows e publica TF-00, TF-02 e TF-03. Uma edição feita só na UI some no
próximo deploy: exporte o JSON para o repositório antes.

**Alerta = linha no BigQuery + execução vermelha.** Checagem reprovada faz o
workflow falhar de propósito, o que aciona o TF-00, que grava `status = erro`
em `tb_anac_orquestracao_log`. Sem canal externo, nada a configurar fora do
projeto.

**n8n 2.49.9 fixado.** É a versão coberta pela documentação oficial de Cloud
Run e ainda recebe correções. A linha 3.x tinha duas semanas no fim de
novembro de 2026.

---

## 6. Testes

```bash
(cd api && uv run --group dev pytest -q)
(cd streaming/dataflow && uv run --no-project --with-requirements requirements.txt --with pytest python -m pytest -q tests)
(cd streaming/producer && uv run --no-project --with "apache-beam[gcp]==2.77.0" --with-requirements requirements.txt --with pytest python -m pytest -q tests)
```

Os testes do ramo de voos sobem uma API HTTP local que falha na primeira
chamada e respondem na segunda. Eles conferem que o lote é uma única
requisição, que o retry acontece e que, com a API fora do ar, o lote vai para
o dead-letter sem derrubar o pipeline.
