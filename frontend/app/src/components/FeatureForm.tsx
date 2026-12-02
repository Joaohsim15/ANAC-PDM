import type { Contract, FlightPayload } from "../types";
import FieldInput from "./FieldInput";

interface Props {
  contract: Contract;
  values: FlightPayload;
  onChange: (name: string, value: string | number | null) => void;
}

export default function FeatureForm({ contract, values, onChange }: Props) {
  const obrigatorios = contract.features.filter((f) => !f.nullable);
  const clima = contract.features.filter((f) => f.nullable);

  return (
    <>
      <fieldset className="cartao formulario">
        <legend>Dados do voo</legend>
        <div className="grade">
          {obrigatorios.map((spec) => (
            <FieldInput
              key={spec.name}
              spec={spec}
              value={values[spec.name] ?? null}
              onChange={(v) => onChange(spec.name, v)}
            />
          ))}
        </div>
      </fieldset>

      <details className="cartao clima">
        <summary>Meteorologia na origem <span className="opcional">opcional — METAR/IEM</span></summary>
        <div className="grade">
          {clima.map((spec) => (
            <FieldInput
              key={spec.name}
              spec={spec}
              value={values[spec.name] ?? null}
              onChange={(v) => onChange(spec.name, v)}
            />
          ))}
        </div>
      </details>
    </>
  );
}
