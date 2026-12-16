import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// What the built app may load: its own files, pictures (business logos; blob: for the profile photo, loaded with
// the sign-in token), CountWell One's API, and files received from it shown in the app (blob: PDFs in a frame).
// Only in the build: `npm run dev` needs inline scripts for its live reload.
const CSP =
  "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; " +
  "font-src 'self' data:; connect-src 'self' blob: https: http://localhost:5000 http://127.0.0.1:5000; " +
  "frame-src 'self' blob:; " +
  "object-src 'none'; base-uri 'self'; form-action 'none'";

function contentSecurityPolicy(): Plugin {
  return {
    name: "countwell-csp",
    apply: "build",
    transformIndexHtml: (html) =>
      html.replace("<head>", `<head>\n    <meta http-equiv="Content-Security-Policy" content="${CSP}" />`),
  };
}

// The app is served by the Windows host from its own folder (https://countwell.desktop/), so every file
// address is relative ("./assets/…").
export default defineConfig({
  base: "./",
  plugins: [react(), contentSecurityPolicy()],
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false },
  server: { port: 5173, strictPort: true },
});
