# Orquestração com n8n

n8n no Cloud Run (`anac-n8n`), com estado em Cloud SQL Postgres (`anac-n8n-pg`).
Os workflows ficam versionados aqui, em JSON. A imagem os carrega, e a cada
inicialização o [`entrypoint.sh`](entrypoint.sh) os importa e publica.

| Workflow | Gatilho | Papel no pipeline |
| --- | --- | --- |
| [`00-tratamento-erros.json`](workflows/00-tratamento-erros.json) | erro em qualquer outro workflow | grava `status = erro` em `tb_anac_orquestracao_log` (o canal de alerta) |
| [`01-fluxo-tempo-real.json`](workflows/01-fluxo-tempo-real.json) | manual (demo) | confere API e Dataflow, dispara o Cloud Run Job do simulador, espera e confere as predições no BigQuery |
| [`02-monitoramento-saude.json`](workflows/02-monitoramento-saude.json) | a cada 15 min e manual | checa Cloud Run (`/health`), Vertex (modelo implantado), Dataflow (`RUNNING`) e BigQuery (frescor e lag) |
| [`03-reprocessamento-batch.json`](workflows/03-reprocessamento-batch.json) | diário às 03:00 e manual | `CALL sp_anac_reprocessar_predicoes(7)`: streaming → Gold de predições, com o atraso real |

## Como os workflows falam com o GCP

Nenhum nó usa credencial salva no n8n. O primeiro nó HTTP de cada workflow pede
um token ao servidor de metadados do Cloud Run:

```text
GET http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token
Metadata-Flavor: Google
```

O token pertence à conta de serviço do próprio serviço `anac-n8n`. Os nós
seguintes chamam as APIs REST com ele:

| Chamada | API |
| --- | --- |
| executar o simulador | Cloud Run Admin `jobs/{job}:run`, com `containerOverrides.args` |
| estado do job | Dataflow `projects.locations.jobs.list?filter=ACTIVE` |
| modelo implantado | Vertex AI `endpoints.list` |
| consultas e `INSERT` no log | BigQuery `jobs.query`, sempre com parâmetros nomeados |
| `/health` da API privada | token de identidade (`.../identity?audience=<URL>`) |

Projeto, região, URL da API e nomes dos recursos chegam por variável de
ambiente (`$env.ANAC_*`, definidas em `scripts/tf/n8n_deploy.sh`). O JSON não
fixa nenhum deles.

## Tratamento de erros

- Nós HTTP repetem 3 vezes, com 2 s de intervalo, antes de falhar.
- No TF-02 cada checagem segue mesmo se a anterior falhar
  (`continueRegularOutput`), para que um serviço fora do ar não esconda o
  estado dos outros.
- Verificação reprovada lança erro de propósito: a execução fica vermelha na
  UI e o TF-00 registra o alerta.
- O n8n só aciona o *error workflow* em execuções automáticas (agendamento).
  Uma execução manual que falha fica vermelha na UI, mas não passa pelo TF-00.
  Por isso o alerta é demonstrado pelo TF-02 agendado: com o Dataflow
  drenando, ele grava `falha` (a própria checagem) e o TF-00 grava `erro`.
- O TF-01 não dispara o simulador se a API ou o Dataflow não estiverem de pé:
  os eventos ficariam parados no Pub/Sub.

## Editar um workflow

O Git é a fonte da verdade. Edite na UI, exporte (*Download*) e substitua o
arquivo em `workflows/`, mantendo o `id`. O próximo `scripts/tf/n8n_deploy.sh`
reimporta. Uma edição feita só na UI some no próximo deploy.
