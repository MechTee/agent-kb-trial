import { defineConfig } from "astro/config";

// GitHub Pages project site: https://<owner>.github.io/agent-kb-trial/
export default defineConfig({
  site: process.env.SITE_URL ?? "https://mechtee.github.io",
  base: process.env.BASE_PATH ?? "/agent-kb-trial",
  trailingSlash: "ignore",
});
