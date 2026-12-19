#!/usr/bin/env node

/**
 * @file version.mjs
 * @description Zero-dependency version tracking and update checker utility for the Rainbow LLM Wiki.
 * Reads the installed version from ${RAINBOW_WIKI_PATH}/.version and workspace version.json,
 * and checks upstream GitHub (against update_channel, default "main") unless --offline/--no-check is passed.
 */

import fs from 'fs';
import path from 'path';
import https from 'https';
import { getWikiDir, getWorkspaceRoot, isMainModule } from './resolve-brain.mjs';

/**
 * Parses a Semantic Versioning (SemVer) string into { major, minor, patch, preRelease, valid }.
 * @param {string} versionStr - e.g. "1.1.0", "v1.2.0-beta.1"
 * @returns {{ major: number, minor: number, patch: number, preRelease: string, valid: boolean }}
 */
export function parseSemver(versionStr) {
  try {
    if (!versionStr || typeof versionStr !== 'string') {
      return { major: 0, minor: 0, patch: 0, preRelease: '', valid: false };
    }
    const cleanStr = versionStr.trim().replace(/^v/, '').split('+')[0];
    const dashIdx = cleanStr.indexOf('-');
    const core = dashIdx >= 0 ? cleanStr.slice(0, dashIdx) : cleanStr;
    const preRelease = dashIdx >= 0 ? cleanStr.slice(dashIdx + 1) : '';
    const parts = core.split('.').map(p => parseInt(p, 10));

    if (parts.length < 1 || isNaN(parts[0])) {
      return { major: 0, minor: 0, patch: 0, preRelease: '', valid: false };
    }

    return {
      major: parts[0] || 0,
      minor: parts[1] || 0,
      patch: parts[2] || 0,
      preRelease,
      valid: true
    };
  } catch {
    return { major: 0, minor: 0, patch: 0, preRelease: '', valid: false };
  }
}

/**
 * Compares two SemVer 2.0.0 version strings (including numeric pre-release identifiers).
 * @param {string} v1 - First version (e.g. upstream version)
 * @param {string} v2 - Second version (e.g. installed version)
 * @returns {number} 1 if v1 > v2, -1 if v1 < v2, 0 if v1 === v2
 */
export function compareSemver(v1, v2) {
  const p1 = parseSemver(v1);
  const p2 = parseSemver(v2);

  if (p1.major !== p2.major) return p1.major > p2.major ? 1 : -1;
  if (p1.minor !== p2.minor) return p1.minor > p2.minor ? 1 : -1;
  if (p1.patch !== p2.patch) return p1.patch > p2.patch ? 1 : -1;

  // Absence of pre-release has higher precedence than a pre-release
  if (p1.preRelease === '' && p2.preRelease !== '') return 1;
  if (p1.preRelease !== '' && p2.preRelease === '') return -1;
  if (p1.preRelease === p2.preRelease) return 0;

  // SemVer 2.0.0 §11.4 dot-separated pre-release comparison
  const ids1 = p1.preRelease.split('.');
  const ids2 = p2.preRelease.split('.');
  const maxLen = Math.max(ids1.length, ids2.length);
  const isNumeric = s => /^\d+$/.test(s);

  for (let i = 0; i < maxLen; i++) {
    if (i >= ids1.length) return -1;
    if (i >= ids2.length) return 1;
    const a = ids1[i];
    const b = ids2[i];
    if (a === b) continue;

    const aNum = isNumeric(a);
    const bNum = isNumeric(b);
    if (aNum && bNum) {
      return Number(a) > Number(b) ? 1 : -1;
    }
    // Numeric identifiers always have lower precedence than non-numeric identifiers
    if (aNum !== bNum) return aNum ? -1 : 1;
    return a > b ? 1 : -1;
  }

  return 0;
}

/**
 * Reads local installed version information from ${RAINBOW_WIKI_PATH}/.version and workspace version.json.
 * Separates `ref` (pinned install ref) from `updateChannel` (branch/ref queried for upstream updates).
 * @param {string} [explicitWikiDir]
 * @param {string} [explicitWorkspaceRoot]
 * @returns {object} Object containing installed version and metadata
 */
export function getInstalledVersion(explicitWikiDir, explicitWorkspaceRoot) {
  const wikiDir = getWikiDir(explicitWikiDir);
  const workspaceRoot = explicitWorkspaceRoot || getWorkspaceRoot(wikiDir);

  const result = {
    version: '0.0.0',
    isLegacy: false,
    installedAt: null,
    upstream: 'rainbowbreeze/rainbow-harness',
    ref: 'main',
    updateChannel: 'main',
    source: 'unknown'
  };

  try {
    const versionFilePath = path.join(wikiDir, '.version');
    if (fs.existsSync(versionFilePath)) {
      const rawContent = fs.readFileSync(versionFilePath, 'utf-8');
      const parsed = JSON.parse(rawContent);
      if (parsed.version) {
        result.version = parsed.version;
        result.installedAt = parsed.installed_at || null;
        result.upstream = parsed.upstream || result.upstream;
        result.ref = parsed.ref || result.ref;
        result.updateChannel = parsed.update_channel || 'main';
        result.source = '.version';
        return result;
      }
    }
  } catch (err) {
    console.warn(`⚠️ Warning reading ${path.join(wikiDir, '.version')}:`, err.message);
  }

  try {
    const versionJsonPath = path.join(workspaceRoot, 'version.json');
    if (fs.existsSync(versionJsonPath)) {
      const rawContent = fs.readFileSync(versionJsonPath, 'utf-8');
      const parsed = JSON.parse(rawContent);
      if (parsed.version) {
        result.version = parsed.version;
        result.source = 'version.json';
        result.isLegacy = true;
        return result;
      }
    }
  } catch (err) {
    console.warn(`⚠️ Warning reading ${path.join(workspaceRoot, 'version.json')}:`, err.message);
  }

  result.isLegacy = true;
  return result;
}

/**
 * Resolves which upstream git ref should be checked for updates.
 * Precedence: explicit --ref arg > WIKI_UPSTREAM_REF env var > installed.updateChannel ("main").
 * Never compares a pinned install tag against itself by default.
 */
export function resolveCheckRef(installed, explicitRef) {
  if (explicitRef && String(explicitRef).trim() !== '') {
    return String(explicitRef).trim();
  }
  if (process.env.WIKI_UPSTREAM_REF && process.env.WIKI_UPSTREAM_REF.trim() !== '') {
    return process.env.WIKI_UPSTREAM_REF.trim();
  }
  return installed.updateChannel || 'main';
}

/**
 * Fetches remote version metadata from GitHub raw URL without external dependencies.
 * @param {string} upstream - "owner/repo" (default: "rainbowbreeze/rainbow-harness")
 * @param {string} ref - branch/tag/SHA to check (default: "main")
 * @returns {Promise<object>}
 */
export function fetchUpstreamVersion(upstream = 'rainbowbreeze/rainbow-harness', ref = 'main') {
  return new Promise((resolve) => {
    const url = `https://raw.githubusercontent.com/${upstream}/${ref}/rainbow-llm-wiki/version.json`;

    const request = https.get(url, { headers: { 'User-Agent': 'Rainbow-LLM-Wiki-Agent' } }, (res) => {
      if (res.statusCode < 200 || res.statusCode >= 300) {
        resolve({
          success: false,
          error: `HTTP ${res.statusCode}: ${res.statusMessage}`,
          version: null
        });
        return;
      }

      let data = '';
      res.on('data', (chunk) => { data += chunk; });
      res.on('end', () => {
        try {
          const parsed = JSON.parse(data);
          resolve({
            success: true,
            version: parsed.version || '0.0.0',
            error: null
          });
        } catch (err) {
          resolve({
            success: false,
            error: `Failed to parse upstream response JSON: ${err.message}`,
            version: null
          });
        }
      });
    });

    request.on('error', (err) => {
      resolve({
        success: false,
        error: `Network error querying upstream: ${err.message}`,
        version: null
      });
    });

    request.setTimeout(5000, () => {
      request.destroy();
      resolve({
        success: false,
        error: 'Connection timeout connecting to GitHub',
        version: null
      });
    });
  });
}

/**
 * Computes version status payload consistently for both CLI text and JSON modes.
 */
export async function inspectVersion({
  wikiDir,
  workspaceRoot,
  offline = false,
  ref,
  fetcher = fetchUpstreamVersion
} = {}) {
  const installed = getInstalledVersion(wikiDir, workspaceRoot);
  const checkRef = resolveCheckRef(installed, ref);
  let upstream = null;
  let comparison = null;
  let statusMessage = 'Current installed version inspected.';

  if (!offline) {
    upstream = await fetcher(installed.upstream, checkRef);
    if (upstream.success && upstream.version) {
      const cmp = compareSemver(upstream.version, installed.version);
      if (cmp > 0) {
        comparison = 'UPDATE_AVAILABLE';
        statusMessage = `Update available: v${installed.version} -> v${upstream.version}`;
      } else if (cmp === 0) {
        comparison = 'UP_TO_DATE';
        statusMessage = `Knowledge base is up to date (v${installed.version}).`;
      } else {
        comparison = 'AHEAD_OF_UPSTREAM';
        statusMessage = `Local version (v${installed.version}) is newer than upstream (v${upstream.version}).`;
      }
    } else {
      statusMessage = `Could not verify upstream version: ${upstream?.error || 'Unknown error'}`;
    }
  }

  return {
    installed: {
      version: installed.version,
      installedAt: installed.installedAt,
      installedRef: installed.ref,
      updateChannel: installed.updateChannel,
      isLegacy: installed.isLegacy,
      source: installed.source
    },
    upstream: upstream
      ? {
          version: upstream.version,
          ref: checkRef,
          repo: installed.upstream,
          success: upstream.success,
          error: upstream.error
        }
      : null,
    comparison,
    statusMessage
  };
}

/**
 * Main CLI entry point.
 * Supported flags:
 *   --json         Output machine-readable JSON (same remote check behavior as text mode)
 *   --offline      Skip upstream GitHub check (alias: --no-check)
 *   --ref <ref>    Override upstream Git ref checked for updates (default: update_channel / "main")
 *   --check / -c   Explicitly enable remote check (already enabled by default unless --offline)
 */
async function main() {
  const args = process.argv.slice(2);
  const jsonOutput = args.includes('--json');
  const offline = args.includes('--offline') || args.includes('--no-check');
  const refIdx = args.indexOf('--ref');
  const explicitRef = refIdx >= 0 && refIdx + 1 < args.length ? args[refIdx + 1] : undefined;

  const report = await inspectVersion({ offline, ref: explicitRef });

  if (jsonOutput) {
    console.log(JSON.stringify(report, null, 2));
    return;
  }

  console.log('📦 Rainbow LLM Wiki Version Inspector\n');
  console.log(`- Installed Version : v${report.installed.version} (${report.installed.source})`);
  if (report.installed.installedAt) {
    console.log(`- Installed At      : ${report.installed.installedAt}`);
  }
  if (report.installed.installedRef) {
    console.log(`- Installed Ref     : ${report.installed.installedRef}`);
  }
  if (report.installed.isLegacy) {
    console.log(`- Status            : Legacy / Unversioned installation`);
  }

  if (report.upstream) {
    if (report.upstream.success) {
      console.log(
        `- Upstream Version  : v${report.upstream.version} (github.com/${report.upstream.repo} @ ${report.upstream.ref})`
      );
      console.log(`\n📋 Status: ${report.statusMessage}`);
    } else {
      console.log(`- Upstream Probe    : ⚠️ ${report.upstream.error}`);
      console.log(`\n📋 Status: ${report.statusMessage}`);
    }
  }
}

if (isMainModule(import.meta)) {
  main().catch(err => {
    console.error('Error executing version script:', err.message || err);
    process.exit(1);
  });
}
