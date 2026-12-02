import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

// Builds static files into ./out, which the Python backend serves.
const config = {
  output: "export",
  turbopack: { root: dirname(fileURLToPath(import.meta.url)) },
};

export default config;
