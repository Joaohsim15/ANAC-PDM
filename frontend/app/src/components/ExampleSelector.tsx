import type { Examples } from "../types";

interface Props {
  examples: Examples;
  onSelect: (key: string) => void;
}

export default function ExampleSelector({ examples, onSelect }: Props) {
  return (
    <div className="cartao exemplos">
      <span className="exemplos-titulo">Preencher com um voo de exemplo</span>
      <div className="exemplos-lista">
        {Object.entries(examples).map(([key, exemplo]) => (
          <button key={key} type="button" className="chip" onClick={() => onSelect(key)}>
            {exemplo.titulo}
          </button>
        ))}
      </div>
    </div>
  );
}
