import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // host: true faz o Vite escutar em 0.0.0.0 em vez de só localhost.
    // Necessário para funcionar dentro de um container Docker — sem
    // isso, o mapeamento de porta do Docker não alcança o servidor.
    host: true,
  },
  test: {
    environment: "jsdom",
    globals: true,
  },
});
