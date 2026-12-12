import { defineConfig } from "astro/config";
import sitemap from "@astrojs/sitemap";

// Placeholder domain: change `site` (and public/robots.txt) at deploy.
// "file" format + trailingSlash "never" gives /desktop.html, served as /desktop by vercel.json cleanUrls.
export default defineConfig({
  site: "https://transmute-pi.vercel.app",
  trailingSlash: "never",
  build: { format: "file" },
  integrations: [sitemap()],
});
