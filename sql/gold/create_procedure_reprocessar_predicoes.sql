-- ============================================================================
-- Gold - predicoes do streaming integradas ao resultado real do voo
-- Origem  : tb_anac_stream_voos_predicoes (streaming, gravada pelo Dataflow)
--           tb_anac_gold_features_atraso   (Gold do T1, com o atraso real)
-- Destino : tb_anac_gold_predicoes_voos
-- Executa : CALL sp_anac_reprocessar_predicoes(7) — pelo workflow TF-03 do n8n
-- ----------------------------------------------------------------------------
-- O streaming grava por streaming inserts, que podem repetir um evento quando
-- o Dataflow reenvia um lote. A procedure:
--   1. deduplica por event_id (fica a primeira gravacao);
--   2. junta o atraso real da Gold pela chave original do voo, a que o
--      simulador preservou antes de deslocar a data;
--   3. faz MERGE: evento novo entra, evento existente so atualiza o real.
-- Idempotente: rodar de novo sobre a mesma janela nao duplica linha.
--
-- O atraso real entra aqui so para medir o modelo em producao. Ele nunca volta
-- para o evento, para a API ou para o treino como feature.
-- ============================================================================

CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.tf_anac.tb_anac_gold_predicoes_voos`
(
  event_id                     STRING    NOT NULL,
  simulation_run_id            STRING,
  event_ts                     TIMESTAMP NOT NULL,
  publish_ts                   TIMESTAMP,
  predito_em                   TIMESTAMP OPTIONS (description = "Instante da predicao, carimbado pela API"),
  nr_voo                       STRING,
  sg_empresa_icao              STRING,
  sg_icao_origem               STRING,
  sg_icao_destino              STRING,
  hora_partida_prevista        INT64,
  dt_partida_prevista          DATETIME  OPTIONS (description = "Partida prevista no dia da simulacao"),
  dt_referencia_original       DATE      OPTIONS (description = "Chave do voo na Gold do T1"),
  dt_partida_prevista_original DATETIME  OPTIONS (description = "Chave do voo na Gold do T1"),
  clima_fenomenos              STRING,
  prob_atraso                  FLOAT64   NOT NULL,
  nivel_risco                  STRING,
  modelo                       STRING,
  latencia_api_ms              FLOAT64,
  tentativas_api               INT64,
  lag_publicacao_predicao_s    FLOAT64   OPTIONS (description = "Do Pub/Sub ate a resposta da API, em segundos"),
  atrasou_real                 INT64     OPTIONS (description = "1 se o voo partiu > 15 min apos o previsto; NULL se ainda sem resultado"),
  atraso_real_min              INT64     OPTIONS (description = "Atraso real de partida, em minutos"),
  reprocessado_em              TIMESTAMP NOT NULL
)
PARTITION BY DATE(event_ts)
CLUSTER BY sg_empresa_icao, sg_icao_origem
OPTIONS (
  description = "GOLD - predicoes feitas em tempo real, deduplicadas e reconciliadas com o atraso real. Base da acuracia em producao.",
  labels = [("camada", "gold"), ("dominio", "vra"), ("uso", "monitoramento-modelo")]
);

CREATE OR REPLACE PROCEDURE `${PROJECT_ID}.tf_anac.sp_anac_reprocessar_predicoes`(p_dias INT64)
OPTIONS (description = "Deduplica as predicoes do streaming dos ultimos p_dias dias, junta o atraso real e faz MERGE na Gold de predicoes.")
BEGIN
  -- datas dos voos na janela: limitam a leitura da Gold do T1 as particoes certas
  DECLARE datas_voo ARRAY<DATE> DEFAULT (
    SELECT ARRAY_AGG(DISTINCT dt_referencia_original IGNORE NULLS)
    FROM `${PROJECT_ID}.tf_anac.tb_anac_stream_voos_predicoes`
    WHERE DATE(event_ts) >= DATE_SUB(CURRENT_DATE(), INTERVAL p_dias DAY)
  );

  MERGE `${PROJECT_ID}.tf_anac.tb_anac_gold_predicoes_voos` AS t
  USING (
    WITH stream AS (
      SELECT
        event_id, simulation_run_id, event_ts, publish_ts, predito_em, ingest_ts,
        nr_voo, sg_empresa_icao, sg_icao_origem, sg_icao_destino, hora_partida_prevista,
        dt_partida_prevista, dt_referencia_original, dt_partida_prevista_original,
        clima_fenomenos, prob_atraso, nivel_risco, modelo, latencia_api_ms, tentativas_api
      FROM `${PROJECT_ID}.tf_anac.tb_anac_stream_voos_predicoes`
      WHERE DATE(event_ts) >= DATE_SUB(CURRENT_DATE(), INTERVAL p_dias DAY)
      QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY ingest_ts) = 1
    ),
    real AS (
      SELECT sg_empresa_icao, nr_voo, dt_referencia, dt_partida_prevista, atrasou, atraso_partida_minutos
      FROM `${PROJECT_ID}.tf_anac.tb_anac_gold_features_atraso`
      WHERE dt_referencia IN UNNEST(datas_voo)
      -- o VRA pode repetir a mesma chave; uma linha por voo evita multiplicar a predicao
      QUALIFY ROW_NUMBER() OVER (
        PARTITION BY sg_empresa_icao, nr_voo, dt_referencia, dt_partida_prevista
        ORDER BY atraso_partida_minutos
      ) = 1
    )
    SELECT
      s.event_id, s.simulation_run_id, s.event_ts, s.publish_ts, s.predito_em,
      s.nr_voo, s.sg_empresa_icao, s.sg_icao_origem, s.sg_icao_destino, s.hora_partida_prevista,
      s.dt_partida_prevista, s.dt_referencia_original, s.dt_partida_prevista_original,
      s.clima_fenomenos, s.prob_atraso, s.nivel_risco, s.modelo, s.latencia_api_ms, s.tentativas_api,
      ROUND(TIMESTAMP_DIFF(s.predito_em, s.publish_ts, MILLISECOND) / 1000, 3) AS lag_publicacao_predicao_s,
      r.atrasou                AS atrasou_real,
      r.atraso_partida_minutos AS atraso_real_min
    FROM stream AS s
    LEFT JOIN real AS r
      ON r.sg_empresa_icao = s.sg_empresa_icao
      AND CAST(r.nr_voo AS STRING) = s.nr_voo
      AND r.dt_referencia = s.dt_referencia_original
      AND r.dt_partida_prevista = s.dt_partida_prevista_original
  ) AS s
  ON t.event_id = s.event_id
    AND DATE(t.event_ts) >= DATE_SUB(CURRENT_DATE(), INTERVAL p_dias DAY)
  WHEN MATCHED THEN UPDATE SET
    atrasou_real    = s.atrasou_real,
    atraso_real_min = s.atraso_real_min,
    reprocessado_em = CURRENT_TIMESTAMP()
  WHEN NOT MATCHED THEN INSERT (
    event_id, simulation_run_id, event_ts, publish_ts, predito_em,
    nr_voo, sg_empresa_icao, sg_icao_origem, sg_icao_destino, hora_partida_prevista,
    dt_partida_prevista, dt_referencia_original, dt_partida_prevista_original,
    clima_fenomenos, prob_atraso, nivel_risco, modelo, latencia_api_ms, tentativas_api,
    lag_publicacao_predicao_s, atrasou_real, atraso_real_min, reprocessado_em
  ) VALUES (
    s.event_id, s.simulation_run_id, s.event_ts, s.publish_ts, s.predito_em,
    s.nr_voo, s.sg_empresa_icao, s.sg_icao_origem, s.sg_icao_destino, s.hora_partida_prevista,
    s.dt_partida_prevista, s.dt_referencia_original, s.dt_partida_prevista_original,
    s.clima_fenomenos, s.prob_atraso, s.nivel_risco, s.modelo, s.latencia_api_ms, s.tentativas_api,
    s.lag_publicacao_predicao_s, s.atrasou_real, s.atraso_real_min, CURRENT_TIMESTAMP()
  );
END;
