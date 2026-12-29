// npm run pack: the app for Windows, as a folder to zip and hand out. It can be made on any
// computer. `npm run pack linux` makes one that the tests can run (AIGM_PACKED_APP).
import path from "node:path";
import { flipFuses, FuseV1Options, FuseVersion } from "@electron/fuses";
import { packager } from "@electron/packager";

const platform = process.argv[2] ?? "win32";
const here = import.meta.dirname;
const NEEDED = /^(\/(main\.mjs|preload\.cjs|package\.json|built(\/.*)?))?$/;

const [folder] = await packager({
  dir: here,
  out: path.join(here, "out"),
  overwrite: true,
  platform,
  arch: "x64",
  asar: true,
  ignore: (file) => !NEEDED.test(file.replaceAll("\\", "/")),
  appCopyright: "AI Game Master",
  win32metadata: {
    CompanyName: "AI Game Master",
    ProductName: "AI Game Master",
    FileDescription: "AI Game Master",
  },
});
// Closes Electron's own ways of running other code through the app.
await flipFuses(path.join(folder, `AI Game Master${platform === "win32" ? ".exe" : ""}`), {
  version: FuseVersion.V1,
  [FuseV1Options.RunAsNode]: false,
  [FuseV1Options.EnableNodeOptionsEnvironmentVariable]: false,
  [FuseV1Options.EnableNodeCliInspectArguments]: false,
  [FuseV1Options.EnableEmbeddedAsarIntegrityValidation]: true,
  [FuseV1Options.OnlyLoadAppFromAsar]: true,
  [FuseV1Options.EnableCookieEncryption]: true,
  [FuseV1Options.GrantFileProtocolExtraPrivileges]: false,
});
console.log(folder);
