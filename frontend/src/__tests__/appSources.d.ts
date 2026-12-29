/** The app's sources as one module (vitest.config.ts, `appSources`): path
 * under src/ → the file's text. Read through ./sourceText.ts. */
declare module "virtual:mf-app-sources" {
  const sources: Record<string, string>;
  export default sources;
}
