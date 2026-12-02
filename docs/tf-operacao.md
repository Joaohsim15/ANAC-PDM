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
| Frontend de demonstração (bônus) | por uso | `scripts/tf/frontend_deploy.sh --demo` | `scripts/tf/frontend_deploy.sh` |

Regras:

- O job `anac-stream` substitui o `anac-stream-metar` do T2: os dois leem a
  mesma assinatura de METAR. `dataflow_start.sh` se recusa a subir se o do T2
  estiver ativo.
- Agendamento do n8n só dispara com instância viva. Fora da semana da
  apresentação o n8n escala a zero, e o TF-02 e o TF-03 não rodam sozinhos (é
  o esperado).
- Ao fim de cada sessão: Vertex sem modelo implantado, Dataflow sem job
  `Running`, n8n, API e frontend em `min-instances=0` (o n8n também com
  `--cpu-throttling`) e Cloud SQL parado. Confira com o bloco do §4.4.
- n8n com `min-instances=0` mas CPU sempre alocada é cobrado como se estivesse
  ligado: qualquer aba aberta da UI acorda a instância, e o TF-02 passa a gravar
  alertas a cada 15 min. Para desligar, use os comandos do §4.4, não um ajuste
  só de `min-instances`.
- Com o token do `gcloud` vencido, os scripts de ligar e desligar podem sair sem
  mensagem nenhuma, porque as funções auxiliares descartam o erro do `gcloud`.
  Antes de cada bloco, rode a checagem de autenticação do §4. Depois de
  desligar, rode a conferência.

---

## 4. Roteiro da demonstração (≈ 5 min dos 10)

Divisão do tempo: cerca de 4 min de slides (arquitetura, caminho do evento,
orquestração) e 5 min de demo, com 1 min de folga. Ensaie com cronômetro. Se a
fala passar de 9 min no ensaio, corte o passo 6 da demo.

Antes de cada bloco de comandos, confira a autenticação (token vencido faz os
scripts saírem sem mensagem):

```bash
gcloud auth print-access-token >/dev/null && gcloud auth application-default print-access-token >/dev/null && echo AUTH_OK
# se falhar: gcloud auth login --update-adc
```

### 4.1 Véspera (D-1)

| # | Comando ou ação | Confere |
| --- | --- | --- |
| V1 | `git switch main && git pull && git status --short` | árvore limpa, no commit que vai para a entrega |
| V2 | checagem de autenticação acima | `AUTH_OK` |
| V3 | `./scripts/t2/vertex_deploy.sh` (15 a 35 min; siga com os passos abaixo enquanto isso) | termina com `pronto. VERTEX_ENDPOINT_ID=...` |
| V4 | `./scripts/tf/n8n_sql.sh ligar` | `gcloud sql instances describe anac-n8n-pg --format="value(settings.activationPolicy,state)"` mostra `ALWAYS RUNNABLE` |
| V5 | `./scripts/tf/n8n_deploy.sh --demo` (rebuild com o commit da entrega; cerca de 6 min) | imagem com a tag do commit atual; UI abre em 2 a 3 min |
| V6 | login na UI do n8n **com a conta de quem apresenta** | 4 workflows; TF-00, TF-02 e TF-03 publicados |
| V7 | `./scripts/t2/predict.sh` e `./scripts/t2/predict.sh --invalido` | ≈ 0,6136 com HTTP 200; HTTP 422 |
| V8 | `./scripts/tf/dataflow_start.sh; echo exit=$?` | `exit=0`; job `anac-stream` em *Running* após ~4 min |
| V9 | `./scripts/t2/simulate_metar.sh --limite 20` e, 1 min depois, `sql/streaming/monitor_stream_metar.sql` | o ramo de METAR do `anac-stream` grava (`observacoes_15min` > 0) |
| V10 | **ensaio completo cronometrado** da §4.3, de preferência gravado | TF-02 verde; TF-01 com `120 de 120`; inválido no dead-letter; TF-03 ok |
| V11 | salvar no console do BigQuery as consultas da §4.3, já com o id do projeto (comando abaixo) | as consultas rodam sem editar |
| V12 | `./scripts/tf/dataflow_drain.sh` e limpar o dead-letter de inspeção (comando abaixo) | `gcloud dataflow jobs list --region us-central1 --status=active` vazio após ~2 min |
| V13 | `gcloud run services update anac-n8n --region us-central1 --min-instances 0 --cpu-throttling` (sem rebuild) e fechar as abas da UI | o Vertex e o Cloud SQL ficam ligados até o dia |

Consultas para salvar no console (os arquivos usam `${PROJECT_ID}`, que só o
`scripts/run_sql.sh` substitui; colados crus no console, eles falham):

```bash
for f in sql/streaming/monitor_stream_voos.sql sql/orquestracao/consultas_orquestracao.sql; do
  PROJECT_ID=$(grep ^PROJECT_ID .env | cut -d= -f2) envsubst '${PROJECT_ID}' < "$f"
done
```

Limpar o dead-letter de inspeção, para que a demo só mostre a mensagem do dia:

```bash
gcloud pubsub subscriptions seek anac-voos-dlq-inspecao --time="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
```

### 4.2 No dia, antes da aula (T = início da apresentação)

As imagens **não** são reconstruídas no dia. `api_deploy.sh --demo` faz um
build novo, e a imagem da API instala dependências sem versão fixa: o que
subiria seria o PyPI daquele dia, e não a revisão ensaiada. Para escalar a
revisão que já está no ar, use `gcloud run services update`.

| Quando | Comando ou ação | Confere |
| --- | --- | --- |
| T-90 | checagem de autenticação | `AUTH_OK` |
| T-85 | `gcloud ai endpoints list --region us-central1 --format="value(displayName,deployedModels[].id)"` | o endpoint lista um id de modelo |
| T-80 | `./scripts/t2/predict.sh` | ≈ 0,6136, HTTP 200 |
| T-78 | `./scripts/tf/dataflow_start.sh; echo exit=$?` (antes do n8n: um TF-02 agendado com o job ainda subindo grava alerta no log) | `exit=0`; job em *Running* após ~4 min |
| T-72 | `gcloud run services update anac-api --region us-central1 --min-instances 1` | sem build; revisão nova com a mesma imagem |
| T-72 | `gcloud run services update anac-n8n --region us-central1 --min-instances 1 --no-cpu-throttling` (com o job já em *Running*) | o n8n leva de 1,5 a 3 min para subir |
| T-60 | login no n8n; abrir as abas da §4.3 | todas as abas carregadas e logadas |
| T-55 | TF-02 → *Execute workflow* | as quatro checagens verdes |
| T-50 | TF-01 → *Execute workflow* (aquece o pipeline) | `120 de 120 voos com predicao` |
| T-45 | limpar o dead-letter de inspeção (comando da §4.1) | a assinatura fica vazia |

Abas abertas antes de entrar na sala, nesta ordem:

1. n8n, lista de workflows.
2. Dataflow, job `anac-stream`, aba do grafo.
3. Pub/Sub, tópico `anac-voos`, *Mensagens* → *Publicar mensagem*, com o JSON do
   inválido já colado.
4. Pub/Sub, assinatura `anac-voos-dlq-inspecao`, *Mensagens*.
5. BigQuery, com as consultas salvas.
6. Terminal no repositório, com o Plano B digitado e não executado.

### 4.3 Ao vivo (≈ 5 min)

| # | Tempo | Onde | Ação | O que mostrar e dizer |
| --- | --- | --- | --- | --- |
| 1 | 0:00 | n8n | abrir o TF-02 e clicar em *Execute workflow* | 4 workflows versionados no Git; TF-02 confere API, Vertex, Dataflow e BigQuery: tudo verde |
| 2 | 0:40 | n8n | abrir o TF-01 e clicar em *Execute workflow* | pré-condições → disparo do simulador (Cloud Run Job) → espera |
| 3 | 0:50 | Dataflow | durante a espera do TF-01 | etapa `ChamarApiPredicao`, métricas `voos_preditos` e `api_tamanho_lote`: um POST por lote de até 50 voos, com retry |
| 4 | 1:30 | Pub/Sub | ainda durante a espera, publicar o evento inválido | campo pós-partida: o pipeline recusa |
| 5 | 2:00 | n8n | fim do TF-01, nó *Resumo da execucao* | `120 de 120`, latência p95 da API (~200 ms), publicação até predição p95 (~3 s) |
| 6 | 2:30 | BigQuery | consulta 2 do `monitor_stream_voos.sql` | voo enriquecido: features + `prob_atraso` + `nivel_risco` + latência |
| 7 | 3:10 | Pub/Sub | `anac-voos-dlq-inspecao` → *Pull* | a mensagem recusada, com `etapa = validacao` e o motivo |
| 8 | 3:40 | n8n | TF-03 → *Execute workflow* | `MERGE` na Gold: cada predição conferida com o atraso real, sem duplicar ao rodar de novo |
| 9 | 4:20 | BigQuery | consulta 3 do `consultas_orquestracao.sql` | o log das execuções desta sessão: a orquestração deixa rastro consultável |

Sobre o número do TF-03: o dia simulado (20/12/2024, a partir das 17 h) tem
cerca de 54% de voos atrasados. Com limiar de 0,5, a acurácia fica igual a essa
taxa, porque o modelo usa pesos de classe, que empurram as probabilidades para
cima. Mostre o TF-03 como prova de que cada predição foi conferida com o
resultado real (100% reconciliado). A qualidade do modelo é a AUC da avaliação
offline (0,654 nos últimos 60 dias). Não venda a acurácia com limiar de 0,5
como resultado.

Evento inválido (campo pós-partida, vai para o dead-letter):

```json
{"event_id":"demo-invalido","event_ts":"2026-12-04T13:00:00Z","nr_voo":"1234","dt_partida_prevista":"2026-12-04T18:00:00","sg_empresa_icao":"GLO","ds_situacao_partida":"Atraso 30-60"}
```

**Plano B**, se o n8n não responder: no terminal,
`./scripts/tf/simulate_voos.sh --limite 120 --hora-inicial 17` dispara o mesmo
job com os mesmos parâmetros do TF-01. O resto da demo (Dataflow, BigQuery,
dead-letter) não depende do n8n. Mostre os workflows pelo JSON em
`orchestration/n8n/workflows/`.

**Plano C**, se o Dataflow ou o Vertex falharem ao vivo: mostre a execução do
TF-01 do aquecimento (T-50) no histórico do n8n e as linhas dela no BigQuery
(consulta 2 do monitor com `INTERVAL 15 MINUTE` trocado por `INTERVAL 2 HOUR`;
deixe essa variante salva também). Não tente religar nada durante a
apresentação.

### 4.4 Depois da apresentação, no mesmo dia

```bash
./scripts/tf/dataflow_drain.sh
./scripts/t2/vertex_undeploy.sh
gcloud run services update anac-api --region us-central1 --min-instances 0
gcloud run services update anac-n8n --region us-central1 --min-instances 0 --cpu-throttling
./scripts/tf/n8n_sql.sh parar
```

Conferência (tudo tem de vir desligado):

```bash
gcloud run services list --region us-central1 \
  --format="table(metadata.name,spec.template.metadata.annotations.'autoscaling.knative.dev/minScale':label=MIN,spec.template.metadata.annotations.'run.googleapis.com/cpu-throttling':label=CPU_THROTTLING)"
gcloud ai endpoints list --region us-central1 --format="table(displayName,deployedModels[].id:label=MODELOS)"
gcloud dataflow jobs list --region us-central1 --status=active
gcloud sql instances describe anac-n8n-pg --format="value(settings.activationPolicy,state)"
```

Esperado: `MIN` vazio nos dois serviços, `CPU_THROTTLING` igual a `true` no
n8n, coluna `MODELOS` vazia, nenhum job ativo e `NEVER STOPPED`.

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
(cd frontend/bff && uv run --group dev pytest -q)
```

Os testes do ramo de voos sobem uma API HTTP local que falha na primeira
chamada e respondem na segunda. Eles conferem que o lote é uma única
requisição, que o retry acontece e que, com a API fora do ar, o lote vai para
o dead-letter sem derrubar o pipeline.

---

## 7. Frontend de demonstração (bônus)

React + um pequeno BFF (backend-for-frontend) FastAPI, no mesmo serviço Cloud
Run, público. É um extra para a apresentação — **não faz parte do escopo
contratado nem do roteiro de avaliação**: uma tela com o formulário dos 19
campos do contrato (com dois voos de exemplo prontos) que chama `/predict` e
`/explain` e mostra a probabilidade, o nível de risco e a contribuição de
cada feature.

A `anac-api` continua privada (decisão já tomada, ver `CLAUDE.md`). O React
nunca fala com ela direto: só fala com o BFF, same-origin, sem CORS. O BFF
repassa a chamada usando o token de identidade da conta padrão do Compute
(servidor de metadados do Cloud Run) — a mesma conta já tem
`roles/run.invoker` na `anac-api` (seção 2 acima), então nenhuma mudança de
IAM é necessária.

```bash
./scripts/tf/frontend_deploy.sh          # min-instances=0
./scripts/tf/frontend_deploy.sh --demo   # min-instances=1, sem cold start na apresentacao
```

O comando imprime a URL pública do serviço. Estrutura do código:
`frontend/bff/` (FastAPI) e `frontend/app/` (React + Vite + TypeScript),
testes em `frontend/bff/tests/`.

**Isolamento.** Se este serviço cair ou não subir no dia, o roteiro principal
da seção 4 (n8n → Dataflow → BigQuery) não depende dele em nenhuma direção —
segue de pé. Plano B: `curl` com `gcloud auth print-identity-token` direto na
`anac-api` (README, seção "Chamar a API"), mesma funcionalidade sem o
frontend.
