import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// npm run build:demo → 서버 없이 도는 체험판(dist-demo/). 아티팩트·정적 호스팅은 서비스 워커를 막으므로 PWA를 끈다.
export default defineConfig(({ mode }) => ({
  base: mode === "demo" ? "./" : "/",
  build: mode === "demo" ? { outDir: "dist-demo" } : {},
  plugins: [
    react(),
    mode !== "demo" &&
    VitePWA({
      registerType: "autoUpdate",
      injectRegister: false, // src/update.ts에서 등록한다 (새 버전이 나오면 바로 바꾸려고)
      includeAssets: ["icon.svg"],
      manifest: {
        name: "아이디어 정원",
        short_name: "정원",
        description: "떠오른 불편함이 사라지지 않도록, 정원의 신선이 질문해 주는 앱",
        lang: "ko",
        start_url: "/",
        display: "standalone",
        background_color: "#efe9e0",
        theme_color: "#efe9e0",
        icons: [
          { src: "icon-192.png", sizes: "192x192", type: "image/png" },
          { src: "icon-512.png", sizes: "512x512", type: "image/png" },
          { src: "icon-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        skipWaiting: true,
        clientsClaim: true,
        // API 응답은 캐시하지 않는다 (항상 서버 최신 상태)
        navigateFallbackDenylist: [/^\/api\//],
      },
    }),
  ],
  server: {
    // 개발 중에는 /api 요청을 로컬 FastAPI로 넘긴다
    proxy: { "/api": "http://localhost:8000" },
  },
}));
