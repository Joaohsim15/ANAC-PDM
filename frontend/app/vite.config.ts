import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// em dev, o Vite repassa /api para o BFF local (uvicorn na :8080); em
// produção o BFF e o frontend sao o mesmo serviço Cloud Run, same-origin.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8080",
    },
  },
});
