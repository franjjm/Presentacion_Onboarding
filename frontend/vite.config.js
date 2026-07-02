import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// En dev (`npm run dev`) proxeamos la API al backend local en :8000.
// En prod el build estático lo sirve nginx, que proxea a app:8000.
export default defineConfig({
    plugins: [react()],
    server: {
        proxy: {
            "/onboardings": "http://localhost:8000",
            "/metrics": { target: "http://localhost:8000", changeOrigin: true },
            "/health": "http://localhost:8000",
        },
    },
});
