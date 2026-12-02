# ANAC-PDM — Predição de Atraso de Voos

Plataforma de dados e MLOps na Google Cloud que prediz, **antes da decolagem**, a
probabilidade de um voo comercial brasileiro partir com mais de 15 minutos de
atraso. Usa o histórico de voos do **VRA (Voo Regular Ativo)** da ANAC e
observações meteorológicas **METAR** dos aeroportos.

> Projeto da disciplina **PDM_BIA — Processamento de Dados Massivos** · INF/UFG · 2026.

| | |
| --- | --- |
| Guia do Trabalho Final | [`docs/tf-operacao.md`](docs/tf-operacao.md): ligar, desligar e demonstrar |
| API no Cloud Run | <https://anac-api-945558234213.us-central1.run.app> — **privada**, ver [Chamar a API](#chamar-a-api) |
| Workflows do n8n | [`orchestration/n8n/workflows/`](orchestration/n8n/workflows/) (JSON exportável) |
| Frontend de demonstração (bônus) | React + BFF no Cloud Run, público — ver `docs/tf-operacao.md` §7 (`frontend/`), fora do escopo contratado |
| Versões entregues | tags [`v1-medallion`](https://github.com/Joaohsim15/ANAC-PDM/tree/v1-medallion), [`v2-streaming`](https://github.com/Joaohsim15/ANAC-PDM/tree/v2-streaming), `v3-final` |

---

## Pergunta de negócio

> *Este voo vai atrasar mais de 15 minutos na partida?*

Saída do modelo: **probabilidade**, não a classe. O limiar de 15 minutos é o
padrão internacional de pontualidade (OTP15), e não o corte da própria ANAC, que
considera pontual todo voo com até 30 minutos de atraso.

## As três entregas

O projeto é **um único sistema** construído em três incrementos.

| Entrega | Data | Incremento | Tag |
| --- | --- | --- | --- |
| [Trabalho 1](docs/enunciados/trabalho-1.md) | 11/09/2026 | Arquitetura Medallion no BigQuery + modelo em BigQuery ML | `v1-medallion` |
| [Trabalho 2](docs/enunciados/trabalho-2.md) | 23/10/2026 | Arquitetura híbrida: METAR em streaming (Pub/Sub + Dataflow); modelo no Vertex AI; API REST no Cloud Run | `v2-streaming` |
| [Trabalho Final](docs/enunciados/trabalho-final.md) | 04/12/2026 | Dataflow chama a API em tempo real e enriquece o evento; Gold de predições; orquestração com n8n | `v3-final` |

## Arquitetura (Trabalho Final)

Batch, streaming, serviço do modelo e orquestração formam um único sistema:

```mermaid
flowchart LR
    subgraph batch["Batch · histórico 2016–2024"]
        CSV[("CSV VRA + METAR")] --> GCS[("Cloud Storage")]
        GCS --> BR["Bronze"] --> SV["Silver"] --> GD["Gold<br/>features + clima"]
        GD --> BQML["BigQuery ML<br/>M1 boosted tree"]
    end

    subgraph serving["Serviço do modelo"]
        BQML -->|registro direto| EP["Vertex AI<br/>Endpoint"]
        API["Cloud Run · anac-api<br/>/predict · /predict/lote · /explain"] --> EP
    end

    subgraph stream["Streaming com inferência"]
        SIM["Cloud Run Job<br/>simulador de voos"] --> PSV[("Pub/Sub<br/>anac-voos")]
        PSM[("Pub/Sub<br/>anac-metar")] --> DF
        PSV --> DF["Dataflow anac-stream<br/>valida · BatchElements"]
        DF -->|"HTTP POST em lote<br/>retry + backoff"| API
        DF --> SP[("tb_anac_stream_voos_predicoes<br/>tb_anac_stream_metar")]
        DF -->|falhas| DLQ[("dead-letter<br/>anac-voos-dlq · anac-metar-dlq")]
    end

    subgraph analytics["Integração analítica"]
        SP --> GP[("Gold · tb_anac_gold_predicoes_voos<br/>predição × atraso real")]
        GD --> GP
    end

    subgraph orch["Orquestração · n8n no Cloud Run + Cloud SQL"]
        N1["TF-01 dispara o simulador<br/>e confere o resultado"]
        N2["TF-02 saúde a cada 15 min"]
        N3["TF-03 reprocessamento diário"]
        N0["TF-00 erros → log"]
    end

    GD -.-> SIM
    N1 -.-> SIM
    N2 -.-> API & EP & DF & SP
    N3 -.->|MERGE| GP
```

- **Batch** organiza 9 anos de voos e clima em camadas Medallion, junta a
  observação METAR mais recente antes de cada partida e treina o modelo.
- **Streaming com inferência**: o simulador relê os voos programados de um dia
  histórico e os publica em `anac-voos`. O Dataflow valida cada evento contra
  o contrato, agrupa os eventos em lotes e chama a API do Cloud Run uma vez por
  lote. Cada evento ganha a probabilidade de atraso, o nível de risco e o
  instante da predição, e vai para o BigQuery. Falha transitória da API é
  repetida com backoff exponencial. O que não se resolve vai para o
  dead-letter, com o motivo, sem derrubar o pipeline. O METAR continua
  chegando em streaming pelo mesmo job.
- **Serviço**: a API valida o pedido, imputa as médias de treino nos nulos e
  consulta o endpoint do Vertex. O modelo vem direto do BigQuery ML para o
  Vertex, sem arquivo exportado.
- **Integração analítica**: uma procedure deduplica as predições, junta o
  atraso real da Gold e grava a Gold de predições. Dali sai a acurácia **em
  produção**, não só a da avaliação offline.
- **Orquestração**: quatro workflows n8n disparam o gerador, checam a saúde de
  Cloud Run, Vertex, Dataflow e BigQuery, reprocessam a Gold todo dia e
  registram tudo em `tb_anac_orquestracao_log`.
- **Frontend de demonstração (bônus, fora do diagrama acima e do escopo
  contratado)**: React + um BFF FastAPI no mesmo Cloud Run (`frontend/`), com
  um formulário dos 19 campos do contrato que chama `/predict` e `/explain` e
  mostra a probabilidade, o risco e a explicação por feature. A `anac-api`
  continua privada — o BFF repassa a chamada com o token de identidade da
  conta padrão do Compute, sem expor a API nem precisar de CORS. Detalhe em
  `docs/tf-operacao.md` §7.

[`schemas/features.json`](schemas/features.json) é o contrato único de features,
usado pela Gold, pelo `CREATE MODEL`, pela API, pelo Dataflow e pelos dois
simuladores: 10 variáveis do voo e 9 de clima.

### Particionamento

| Tabela | Partição | Cluster | Por quê |
| --- | --- | --- | --- |
| Bronze (VRA, METAR) | data de ingestão (pasta no GCS) | — | cada lote é reprocessável isoladamente |
| Silver e Gold de voos | dia do voo | companhia, aeroporto de origem | consultas e corte de treino filtram por período |
| Silver de METAR | dia da observação | aeroporto | o cruzamento com voos busca um aeroporto numa janela de horas |
| `tb_anac_stream_metar` | dia do evento | aeroporto | o monitoramento lê só o dia corrente |
| `tb_anac_stream_voos_predicoes` | dia do evento | companhia, aeroporto de origem | o monitoramento lê o dia corrente; a Gold de predições lê a última semana |
| `tb_anac_gold_predicoes_voos` | dia do evento | companhia, aeroporto de origem | o `MERGE` diário e as métricas olham 7 dias |
| `tb_anac_orquestracao_log` | dia da execução (expira em 90 dias) | workflow, status | alertas do dia filtram por status |

## Estrutura do repositório

```text
api/                  # API FastAPI + Dockerfile + cloudbuild.yaml (Cloud Run)
frontend/             # bonus, fora do escopo contratado: React + BFF (Cloud Run)
  bff/                # backend-for-frontend FastAPI: repassa /predict e /explain
  app/                # React + Vite + TypeScript
streaming/
  producer/           # simuladores de voos (Cloud Run Job) e de METAR -> Pub/Sub
  dataflow/           # pipeline Beam: validacao, chamada a API em lote, BigQuery + dead-letter
orchestration/n8n/    # Dockerfile, entrypoint e workflows n8n exportados (JSON)
schemas/features.json # contrato de features (fonte unica)
sql/
  bronze/ silver/ gold/ ml/ streaming/   # uma pasta por camada
  orquestracao/       # log dos workflows e view de saude lida pelo n8n
scripts/              # ingestao batch: download, validacao de contagem, upload ao GCS
  t2/                 # endpoint do Vertex, API e streaming de METAR
  tf/                 # Trabalho Final: tabelas, simulador, Dataflow integrado, n8n
notebooks/            # criacao da Bronze e da Silver de voos (T1)
terraform/            # dataset, Pub/Sub, Artifact Registry, buckets
docs/                 # PRD, enunciados, guia de operacao, apresentacoes
```

## Como executar

Pré-requisitos: `gcloud` autenticado (`gcloud auth login --update-adc`),
[`uv`](https://docs.astral.sh/uv/) e `terraform` ≥ 1.9. Copie `.env.example` para
`.env` e preencha `PROJECT_ID`.

### Pipeline batch

```bash
uv run python scripts/baixar_dados.py               # CSVs mensais do VRA
uv run python scripts/ingest_bronze_vra_to_gcs.py   # upload com validacao de contagem
uv run python scripts/baixar_metar.py               # historico METAR da IEM
uv run python scripts/ingest_bronze_metar_to_gcs.py
```

Depois, os SQL na ordem das camadas: `sql/bronze` → `sql/silver` → `sql/gold` →
`sql/ml`, cada um com `./scripts/run_sql.sh <arquivo.sql>`. O SQL não fixa o
projeto: usa `${PROJECT_ID}` e `${GCS_BUCKET}`, trocados pelos valores do `.env`
(o bucket da Bronze tem padrão `<PROJECT_ID>-anac-dados`). O dataset `tf_anac` e
os buckets são criados pelo Terraform.

### Infraestrutura, streaming e API

```bash
cd terraform && terraform init -backend-config="bucket=<PROJECT_ID>-anac-tfstate" && terraform apply && cd ..
./scripts/t2/metar_table.sh            # tabela de destino do streaming
./scripts/t2/vertex_register.sh        # registra o modelo no Vertex Model Registry

./scripts/t2/vertex_deploy.sh          # implanta o modelo no endpoint (cobrado por hora)
./scripts/t2/api_deploy.sh             # build da imagem e deploy no Cloud Run
./scripts/t2/dataflow_start_metar.sh   # liga o pipeline de streaming (cobrado por hora)
./scripts/t2/simulate_metar.sh         # gerador: publica observacoes no Pub/Sub
```

Desligar ao terminar: `dataflow_drain_metar.sh` e `vertex_undeploy.sh`. Guia
completo, com custos e roteiro da demo: [`docs/t2-operacao.md`](docs/t2-operacao.md).

### Trabalho Final: inferência em streaming e orquestração

```bash
./scripts/tf/tables.sh              # tabelas, views e procedure do TF
./scripts/tf/simulador_deploy.sh    # Cloud Run Job do simulador de voos
./scripts/tf/n8n_setup.sh           # Cloud SQL Postgres + segredos (uma vez)
./scripts/tf/n8n_deploy.sh --demo   # n8n com os workflows do repositorio
./scripts/tf/dataflow_start.sh      # job com os ramos de METAR e de voos
```

Na UI do n8n, *TF-01 · Fluxo em tempo real* dispara o simulador e confere as
predições no BigQuery. Guia completo, custos e roteiro da demo:
[`docs/tf-operacao.md`](docs/tf-operacao.md).

### Frontend de demonstração (bônus)

```bash
./scripts/tf/frontend_deploy.sh --demo   # build (React + BFF) e deploy publico no Cloud Run
```

Fora do escopo contratado — um formulário para testar o modelo sem montar o
JSON a mão. Detalhe, custo e isolamento do resto da demo:
[`docs/tf-operacao.md`](docs/tf-operacao.md) §7.

### Testes

```bash
(cd api && uv run --group dev pytest -q)
(cd streaming/dataflow && uv run --no-project --with-requirements requirements.txt --with pytest python -m pytest -q tests)
(cd streaming/producer && uv run --no-project --with "apache-beam[gcp]==2.77.0" --with-requirements requirements.txt --with pytest python -m pytest -q tests)
(cd frontend/bff && uv run --group dev pytest -q)
```

## Chamar a API

A API no Cloud Run é **privada**: não aceita chamada anônima e responde 403 sem
token. O motivo é custo e segurança: o repositório é público e o endpoint do
Vertex AI é cobrado por uso. Quem tem acesso ao projeto chama com o token de
identidade do `gcloud`:

```bash
curl -H "Authorization: Bearer $(gcloud auth print-identity-token)" \
     -H "Content-Type: application/json" \
     -d '{"sg_empresa_icao":"GLO","sg_icao_origem":"SBGO","sg_icao_destino":"SBGR",
          "cd_tipo_linha":"N","sg_equipamento_icao":"B738","dia_semana":"2","mes":"12",
          "nr_assentos_ofertados":186,"hora_partida_prevista":13,"duracao_prevista_min":75,
          "clima_temperatura_c":25.0,"clima_umidade_relativa_pct":73.8,
          "clima_velocidade_vento_kmh":18.5,"clima_rajada_vento_kmh":40.7,
          "clima_visibilidade_m":9994.0,"clima_pressao_hpa":1015.9,
          "clima_cobertura_nuvens":"FEW","clima_altura_nuvens_m":762.0,
          "clima_fenomenos":"-TSRA"}' \
     https://anac-api-945558234213.us-central1.run.app/predict
```

Resposta: `{"prob_atraso": 0.61, "modelo": "vertex:...", "latencia_ms": ..., ...}`.
A documentação interativa, com exemplos prontos, fica em `/docs`. Rotas:
`GET /health`, `POST /predict`, `POST /predict/lote` (até 100 voos numa chamada,
usada pelo Dataflow) e `POST /explain` (peso de cada variável na previsão).

## Os dados

| | Voos (VRA/ANAC) | Meteorologia (METAR) |
| --- | --- | --- |
| Fonte | CSVs mensais em `siros.anac.gov.br` | Iowa Environmental Mesonet, rede `BR__ASOS` |
| Frequência | um arquivo por mês | uma observação por hora por aeroporto |
| Recorte | 2016–2024: 6,19 milhões de voos na Gold | 2016–2024: 6,47 milhões de observações, 127 estações |
| Autenticação | nenhuma | nenhuma |

Ressalvas que moldaram o projeto:

- **O schema do CSV do VRA não é fixo**: 20 ou 21 colunas conforme o mês e
  `dt_referencia` em dois formatos. Tratado na Bronze e na Silver
  ([`docs/bronze_silver.md`](docs/bronze_silver.md)).
- **HTTP 200 não prova dado completo.** Toda ingestão valida contagem e tamanho
  antes de persistir.
- **O VRA está em horário de Brasília** para todos os aeroportos; a conversão
  para UTC, necessária para cruzar com o METAR, é um deslocamento fixo de 3 h.
- **Sem vazamento de alvo.** Só entram no modelo atributos conhecidos antes da
  decolagem; horário real e situação do voo são proibidos como entrada.

## Documentação

| Documento | Conteúdo |
| --- | --- |
| [`docs/tf-operacao.md`](docs/tf-operacao.md) | Como ligar, desligar e demonstrar o Trabalho Final |
| [`docs/t2-operacao.md`](docs/t2-operacao.md) | Como ligar, desligar e demonstrar o T2 |
| [`docs/PRD.md`](docs/PRD.md) | Requisitos, métricas, modelo de dados e decisões |
| [`docs/bronze_silver.md`](docs/bronze_silver.md) | Tratamento do schema instável do VRA |
| [`docs/enunciados/`](docs/enunciados/) | Transcrição dos três enunciados |

## Equipe

- Igor Reis Braziel
- João Henrique F. Simielli
- Bruno Moreira Lavalli Calura
- João Pedro de Castro Gomes Fernandes

## Segurança

Nenhuma credencial, chave de serviço ou token é versionado; a configuração local
fica em `.env` e `terraform/terraform.tfvars`, fora do Git. A senha do banco e a
chave de criptografia do n8n são geradas direto no Secret Manager, e os
workflows obtêm token pelo servidor de metadados do Cloud Run, sem credencial
guardada no n8n. O id do projeto GCP
aparece no código e na documentação, o que não dá acesso a nada sem credencial.
