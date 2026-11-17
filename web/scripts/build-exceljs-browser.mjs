import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "package.json"));
const entry = require.resolve("exceljs/lib/exceljs.bare.js");
const excelRequire = createRequire(entry);
const uuidManifestPath = excelRequire.resolve("uuid/package.json");
const uuidRoot = path.dirname(uuidManifestPath);
const uuidManifest = JSON.parse(await fs.readFile(uuidManifestPath, "utf8"));
const excelManifest = JSON.parse(await fs.readFile(require.resolve("exceljs/package.json"), "utf8"));
if (uuidManifest.version !== "11.1.1") {
  throw new Error("El bundle de ExcelJS requiere UUID 11.1.1 fijado en el lockfile.");
}

const outputDir = path.join(root, ".vite");
await fs.mkdir(outputDir, { recursive: true });
const globalsPath = path.join(outputDir, "exceljs-globals.mjs");
await fs.writeFile(globalsPath,
  'export { Buffer } from "buffer";\nexport { default as process } from "process/browser.js";\n', "utf8");

// Sólo se exponen las operaciones XLSX en memoria utilizadas por NEXORA. Las rutas de
// disco, protección con contraseña y CSV propios de ExcelJS no forman parte del adaptador.
const unavailable = (feature) => `
const unavailable = () => { throw new Error(${JSON.stringify(feature + " no está disponible en el navegador de NEXORA.")}); };
module.exports = new Proxy({}, { get: () => unavailable });
`;
const built = await build({
  absWorkingDir: root,
  entryPoints: [entry],
  outfile: path.join(outputDir, "exceljs-browser.mjs"),
  bundle: true,
  platform: "browser",
  format: "esm",
  target: "es2022",
  conditions: ["browser"],
  inject: [globalsPath],
  define: { global: "globalThis" },
  metafile: true,
  write: false,
  legalComments: "eof",
  plugins: [{
    name: "exceljs-en-memoria",
    setup(context) {
      context.onResolve({ filter: /^events$/ }, () => ({ path: require.resolve("events/") }));
      context.onResolve({ filter: /^stream$/ }, () => ({ path: require.resolve("readable-stream/readable-browser.js") }));
      context.onResolve({ filter: /^(fs|crypto)$/ }, (args) => ({ path: args.path, namespace: "exceljs-unavailable" }));
      context.onLoad({ filter: /.*/, namespace: "exceljs-unavailable" }, (args) => ({
        contents: unavailable(args.path === "fs" ? "El acceso al sistema de archivos" : "La protección criptográfica de hojas"),
        loader: "js",
      }));
      context.onResolve({ filter: /^\.\.\/csv\/csv$/ }, (args) => {
        if (args.importer.replaceAll("\\", "/").endsWith("/exceljs/lib/doc/workbook.js")) {
          return { path: "csv", namespace: "exceljs-csv" };
        }
        return null;
      });
      context.onLoad({ filter: /.*/, namespace: "exceljs-csv" }, () => ({
        contents: 'module.exports = class CSV { constructor() { throw new Error("La lectura de CSV se realiza con Papa Parse en NEXORA."); } };',
        loader: "js",
      }));
    },
  }],
});

const inputPaths = Object.keys(built.metafile.inputs);
if (inputPaths.some((input) => /exceljs[\\/]dist[\\/]/.test(input))) {
  throw new Error("El bundle incluyó una distribución precompilada de ExcelJS.");
}
const uuidInputs = inputPaths.filter((input) => /(?:^|[\\/])uuid[\\/]/.test(input));
if (!uuidInputs.length || uuidInputs.some((input) => {
  const absolute = path.resolve(root, input);
  return !absolute.startsWith(uuidRoot + path.sep) || !/dist[\\/](?:cjs|esm)-browser[\\/]/.test(input);
})) {
  throw new Error("No se pudo verificar el origen de UUID corregido para el navegador.");
}
const sources = {};
for (const input of [...uuidInputs].sort()) {
  sources[input.replaceAll("\\", "/")] = createHash("sha256").update(await fs.readFile(path.resolve(root, input))).digest("hex");
}
const output = built.outputFiles.find((file) => file.path.endsWith("exceljs-browser.mjs"));
if (!output) throw new Error("No se generó el bundle de ExcelJS para el navegador.");
await fs.writeFile(output.path, output.contents);
await fs.writeFile(path.join(outputDir, "exceljs-browser.meta.json"), JSON.stringify({
  exceljs: excelManifest.version,
  uuid: uuidManifest.version,
  entry: path.relative(root, entry).replaceAll("\\", "/"),
  sha256: createHash("sha256").update(output.contents).digest("hex"),
  sources,
  inputs: inputPaths.filter((input) => !input.includes(":")).sort().map((input) => input.replaceAll("\\", "/")),
}, null, 2) + "\n", "utf8");
process.stdout.write(`ExcelJS ${excelManifest.version}: bundle de navegador con UUID ${uuidManifest.version} verificado.\n`);
