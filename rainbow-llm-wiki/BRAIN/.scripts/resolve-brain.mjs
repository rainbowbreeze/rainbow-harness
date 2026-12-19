import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

/**
 * Resolves the Data Plane wiki directory.
 * Precedence:
 *   1. Explicit wikiDir argument (for programmatic callers and tests)
 *   2. Explicit RAINBOW_WIKI_PATH environment variable (full path to the wiki root)
 *   3. Parent directory when executing from inside <wiki>/.scripts
 *
 * Throws an Error if the directory cannot be resolved or does not exist.
 */
export function getWikiDir(explicitDir) {
  let wikiDir;

  if (explicitDir && String(explicitDir).trim() !== '') {
    wikiDir = path.resolve(String(explicitDir).trim());
  } else if (process.env.RAINBOW_WIKI_PATH && process.env.RAINBOW_WIKI_PATH.trim() !== '') {
    wikiDir = path.resolve(process.env.RAINBOW_WIKI_PATH.trim());
  } else if (path.basename(__dirname) === '.scripts') {
    wikiDir = path.resolve(__dirname, '..');
  } else {
    throw new Error(
      'RAINBOW_WIKI_PATH environment variable is not set. Set RAINBOW_WIKI_PATH to the dedicated wiki directory.'
    );
  }

  if (!fs.existsSync(wikiDir)) {
    throw new Error(`Wiki directory does not exist at: ${wikiDir}`);
  }

  return wikiDir;
}

/**
 * Resolves the Execution Plane workspace root (which may differ from wikiDir's parent).
 */
export function getWorkspaceRoot(wikiDir) {
  const resolvedWikiDir = wikiDir ? path.resolve(wikiDir) : getWikiDir();
  const candidates = [];

  if (process.env.WORKSPACE_ROOT && process.env.WORKSPACE_ROOT.trim() !== '') {
    candidates.push(path.resolve(process.env.WORKSPACE_ROOT.trim()));
  }
  if (process.env.HERMES_HOME && process.env.HERMES_HOME.trim() !== '') {
    candidates.push(path.resolve(process.env.HERMES_HOME.trim()));
  }
  candidates.push(process.cwd());
  candidates.push(path.resolve(resolvedWikiDir, '..'));

  for (const dir of candidates) {
    if (
      fs.existsSync(path.join(dir, 'version.json')) ||
      fs.existsSync(path.join(dir, 'AGENTS.md'))
    ) {
      return dir;
    }
  }

  return path.resolve(resolvedWikiDir, '..');
}

/**
 * Returns true only when the calling ESM module was executed directly via CLI.
 * Accepts `import.meta` (preferred) or `import.meta.url`.
 */
export function isMainModule(metaOrUrl) {
  if (metaOrUrl && typeof metaOrUrl === 'object') {
    if (typeof metaOrUrl.main === 'boolean') return metaOrUrl.main;
    metaOrUrl = metaOrUrl.url;
  }
  if (
    Array.isArray(process.execArgv) &&
    (process.execArgv.includes('-e') || process.execArgv.includes('--eval'))
  ) {
    return false;
  }
  if (!process.argv[1] || !metaOrUrl) return false;
  return path.resolve(process.argv[1]) === path.resolve(fileURLToPath(metaOrUrl));
}
