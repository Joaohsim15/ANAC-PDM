import { enumOptionLabel, fieldHint, fieldLabel } from "../labels";
import type { FeatureSpec } from "../types";

interface Props {
  spec: FeatureSpec;
  value: string | number | null;
  onChange: (value: string | number | null) => void;
}

export default function FieldInput({ spec, value, onChange }: Props) {
  const hint = fieldHint(spec);

  const controle = (() => {
    if (spec.enum) {
      return (
        <select value={value ?? ""} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}>
          <option value="" disabled={!spec.nullable}>
            {spec.nullable ? "(sem dado)" : "selecione"}
          </option>
          {spec.enum.map((opcao) => (
            <option key={opcao} value={opcao}>
              {enumOptionLabel(spec.name, opcao)}
            </option>
          ))}
        </select>
      );
    }

    if (spec.type === "INT64" || spec.type === "FLOAT64") {
      return (
        <input
          type="number"
          value={value ?? ""}
          min={spec.minimum}
          max={spec.maximum}
          step={spec.type === "FLOAT64" ? "any" : 1}
          placeholder={spec.nullable ? "sem dado" : undefined}
          onChange={(e) => {
            const bruto = e.target.value;
            if (bruto === "") return onChange(null);
            onChange(spec.type === "INT64" ? parseInt(bruto, 10) : parseFloat(bruto));
          }}
        />
      );
    }

    return (
      <input
        type="text"
        value={value ?? ""}
        pattern={spec.pattern}
        placeholder={spec.nullable ? "sem dado" : undefined}
        onChange={(e) => onChange(e.target.value === "" ? null : e.target.value.toUpperCase())}
      />
    );
  })();

  return (
    <label className="campo">
      <span className="rotulo">{fieldLabel(spec)}</span>
      {controle}
      {hint && <span className="dica">{hint}</span>}
    </label>
  );
}
