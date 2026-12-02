// Rotulos de apresentacao (com acentuacao), so para a tela. O contrato em
// schemas/features.json e a fonte unica da verdade e permanece intocado — ele
// e compartilhado com a Gold, o CREATE MODEL, a API e o Dataflow, e as
// descricoes de la sao em ASCII por convencao do projeto. Um campo novo no
// contrato sem entrada aqui cai no fallback (nome/descricao crus), nunca quebra.
import type { FeatureSpec } from "./types";

const FIELD_LABELS: Record<string, string> = {
  sg_empresa_icao: "Companhia aérea",
  sg_icao_origem: "Aeródromo de origem",
  sg_icao_destino: "Aeródromo de destino",
  cd_tipo_linha: "Tipo de linha",
  sg_equipamento_icao: "Modelo da aeronave",
  dia_semana: "Dia da semana",
  mes: "Mês",
  nr_assentos_ofertados: "Assentos ofertados",
  hora_partida_prevista: "Hora da partida prevista",
  duracao_prevista_min: "Duração prevista (min)",
  clima_temperatura_c: "Temperatura (°C)",
  clima_umidade_relativa_pct: "Umidade relativa (%)",
  clima_velocidade_vento_kmh: "Velocidade do vento (km/h)",
  clima_rajada_vento_kmh: "Rajada de vento (km/h)",
  clima_visibilidade_m: "Visibilidade (m)",
  clima_pressao_hpa: "Pressão atmosférica (hPa)",
  clima_cobertura_nuvens: "Cobertura de nuvens",
  clima_altura_nuvens_m: "Altura da base das nuvens (m)",
  clima_fenomenos: "Fenômenos meteorológicos",
};

const FIELD_HINTS: Record<string, string> = {
  sg_empresa_icao: "código ICAO de 3 letras — ex.: GLO, TAM, AZU",
  sg_icao_origem: "código ICAO de 4 letras — ex.: SBGO",
  sg_icao_destino: "código ICAO de 4 letras — ex.: SBGR",
  cd_tipo_linha: "N nacional, I internacional, C cargueiro",
  sg_equipamento_icao: "código ICAO — ex.: B738, A320",
  nr_assentos_ofertados: "definidos na programação do voo",
  hora_partida_prevista: "0 a 23",
  duracao_prevista_min: "chegada prevista − partida prevista",
  clima_fenomenos: "códigos METAR — ex.: RA chuva, TS trovoada, FG neblina",
};

const DIAS_SEMANA: Record<string, string> = {
  "1": "Domingo",
  "2": "Segunda-feira",
  "3": "Terça-feira",
  "4": "Quarta-feira",
  "5": "Quinta-feira",
  "6": "Sexta-feira",
  "7": "Sábado",
};

const MESES: Record<string, string> = {
  "1": "Janeiro",
  "2": "Fevereiro",
  "3": "Março",
  "4": "Abril",
  "5": "Maio",
  "6": "Junho",
  "7": "Julho",
  "8": "Agosto",
  "9": "Setembro",
  "10": "Outubro",
  "11": "Novembro",
  "12": "Dezembro",
};

const NUVENS: Record<string, string> = {
  SKC: "céu limpo (SKC)",
  CLR: "sem nuvens abaixo de 12 mil pés (CLR)",
  FEW: "poucas nuvens (FEW)",
  SCT: "nuvens esparsas (SCT)",
  BKN: "nublado (BKN)",
  OVC: "encoberto (OVC)",
  VV: "visibilidade vertical obstruída (VV)",
};

const ENUM_LABELS: Record<string, Record<string, string>> = {
  dia_semana: DIAS_SEMANA,
  mes: MESES,
  clima_cobertura_nuvens: NUVENS,
};

export function fieldLabel(spec: FeatureSpec): string {
  return FIELD_LABELS[spec.name] ?? spec.name;
}

export function fieldHint(spec: FeatureSpec): string | undefined {
  return FIELD_HINTS[spec.name] ?? spec.description;
}

export function enumOptionLabel(fieldName: string, value: string): string {
  return ENUM_LABELS[fieldName]?.[value] ?? value;
}
