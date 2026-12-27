import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// Конфиг исполняется в Node; типы @types/node не подключены, поэтому process
// объявлен локально — нужен только для чтения переменной окружения.
declare const process: { env: Record<string, string | undefined> };

export default defineConfig(({ mode }) => {
  // loadEnv читает .env-файлы и НЕ видит process.env, а compose передаёт
  // VITE_API_TARGET именно через окружение — поэтому оба источника.
  const fileEnv = loadEnv(mode, ".", "VITE_");
  const target =
    process.env.VITE_API_TARGET || fileEnv.VITE_API_TARGET || "http://localhost:8000";
  const proxy = {
    "/api": { target, changeOrigin: true },
  };

  return {
    plugins: [react()],
    // Запросы UI идут на тот же origin: прокси убирает CORS из уравнения.
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
  };
});
