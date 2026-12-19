/**
 * @file lib.mjs
 * @description Shared zero-dependency utilities for Rainbow LLM Wiki scripts:
 * MECE & custom domain discovery, markdown scanning, YAML frontmatter parsing,
 * code-aware link extraction, relation target resolution, lookup key normalization,
 * and unified knowledge graph construction.
 */

import fs from 'fs';
import path from 'path';

export const MECE_DIRS = [
  { dir: 'people', title: 'People (`people/`)' },
  { dir: 'companies', title: 'Companies (`companies/`)' },
  { dir: 'schools', title: 'Schools (`schools/`)' },
  { dir: 'projects', title: 'Projects (`projects/`)' },
  { dir: 'concepts', title: 'Concepts (`concepts/`)' },
  { dir: 'ideas', title: 'Ideas (`ideas/`)' },
  { dir: 'meetings', title: 'Meetings (`meetings/`)' },
  { dir: 'events', title: 'Events (`events/`)' },
  { dir: 'deals', title: 'Deals (`deals/`)' },
  { dir: 'writing', title: 'Writing (`writing/`)' },
  { dir: 'sources', title: 'Sources (`sources/`)' },
  { dir: 'inbox', title: 'Inbox (`inbox/`)' },
  { dir: 'archive', title: 'Archive (`archive/`)' }
];

export const CANONICAL_DIR_TYPES = Object.freeze({
  people: 'person',
  companies: 'company',
  schools: 'school',
  projects: 'project',
  concepts: 'concept',
  ideas: 'idea',
  meetings: 'meeting',
  events: 'event',
  deals: 'deal',
  writing: 'writing',
  sources: 'source'
});

export const YEAR_PARTITIONED_DIRS = new Set(['meetings', 'events']);

/**
 * Domain-specific frontmatter fields that carry canonical entity slug references.
 * Automatically extracted into the knowledge graph and validated by lint.mjs so
 * relations never need to be duplicated inside `relations:`.
 */
export const DOMAIN_RELATION_FIELDS = Object.freeze([
  { field: 'owner', relType: 'owner' },
  { field: 'principal', relType: 'principal' },
  { field: 'digital_animator', relType: 'digital-animator' },
  { field: 'contacts', relType: 'contact' },
  { field: 'participants', relType: 'participant' },
  { field: 'company', relType: 'company', requireSlashPath: true },
  { field: 'lead_investor', relType: 'lead-investor' }
]);

export const UNIVERSAL_BASE_FIELDS = Object.freeze([
  'type',
  'id',
  'title',
  'aliases',
  'status',
  'tags',
  'relations',
  'updated_at'
]);

export const VALID_STATUSES = new Set([
  'active',
  'draft',
  'in-progress',
  'on-hold',
  'closed',
  'archived'
]);

export const IGNORED_DIRS = new Set(['.raw', '.scripts', '.custom', '.git', 'node_modules']);

export const ALLOWED_ROOT_MD_FILES = new Set([
  'RESOLVER.md',
  'schema.md',
  'index.md',
  'log.md',
  'graph.md',
  'README.md'
]);

/**
 * Reads optional user-owned custom domain metadata from ${wikiDir}/.custom/domains.json.
 * Supported JSON shapes:
 *   - [{ "dir": "hiring", "title": "Hiring (`hiring/`)" }]
 *   - { "domains": [{ "dir": "hiring", "title": "Hiring (`hiring/`)" }] }
 */
export function loadCustomDomainsConfig(wikiDir) {
  const configPath = path.join(wikiDir, '.custom', 'domains.json');
  if (!fs.existsSync(configPath)) return [];

  try {
    const parsed = JSON.parse(fs.readFileSync(configPath, 'utf-8'));
    const list = Array.isArray(parsed)
      ? parsed
      : Array.isArray(parsed?.domains)
        ? parsed.domains
        : [];
    return list
      .filter(entry => entry && typeof entry.dir === 'string' && entry.dir.trim() !== '')
      .map(entry => {
        const dir = entry.dir.trim();
        const label = dir.charAt(0).toUpperCase() + dir.slice(1);
        const title =
          typeof entry.title === 'string' && entry.title.trim() !== ''
            ? entry.title.trim()
            : `${label} (\`${dir}/\`)`;
        return { dir, title };
      });
  } catch {
    return [];
  }
}

/**
 * Returns canonical MECE directories plus any custom non-hidden domain directories
 * present inside wikiDir (respecting optional order/titles from .custom/domains.json,
 * with remaining custom domains auto-discovered in alphabetical order).
 */
export function getEntityDirs(wikiDir, { includeArchive = true } = {}) {
  const known = new Set(MECE_DIRS.map(d => d.dir));
  const result = MECE_DIRS.filter(d => includeArchive || d.dir !== 'archive');

  if (!fs.existsSync(wikiDir)) return result;

  const discoveredDirs = new Set(
    fs
      .readdirSync(wikiDir, { withFileTypes: true })
      .filter(
        entry =>
          entry.isDirectory() &&
          !entry.name.startsWith('.') &&
          !IGNORED_DIRS.has(entry.name) &&
          !known.has(entry.name)
      )
      .map(entry => entry.name)
  );

  const customConfig = loadCustomDomainsConfig(wikiDir);
  const configuredExtras = [];
  const configuredSet = new Set();

  for (const cfg of customConfig) {
    if (!known.has(cfg.dir) && discoveredDirs.has(cfg.dir) && !configuredSet.has(cfg.dir)) {
      configuredExtras.push(cfg);
      configuredSet.add(cfg.dir);
    }
  }

  const remainingExtras = Array.from(discoveredDirs)
    .filter(dir => !configuredSet.has(dir))
    .sort((a, b) => a.localeCompare(b))
    .map(dir => {
      const label = dir.charAt(0).toUpperCase() + dir.slice(1);
      return { dir, title: `${label} (\`${dir}/\`)` };
    });

  return [...result, ...configuredExtras, ...remainingExtras];
}

/**
 * Recursively collects markdown files inside dir, skipping hidden/ignored directories.
 */
export function getAllMarkdownFiles(dir, { includeReadme = false } = {}) {
  const files = [];
  if (!fs.existsSync(dir)) return files;

  const entries = fs.readdirSync(dir, { withFileTypes: true });
  for (const entry of entries) {
    const fullPath = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (!entry.name.startsWith('.') && !IGNORED_DIRS.has(entry.name)) {
        files.push(...getAllMarkdownFiles(fullPath, { includeReadme }));
      }
    } else if (entry.isFile() && entry.name.endsWith('.md')) {
      if (includeReadme || entry.name !== 'README.md') {
        files.push(fullPath);
      }
    }
  }

  files.sort((a, b) => a.localeCompare(b));
  return files;
}

/**
 * Returns true iff targetPath resolves strictly inside parentDir (prevents path traversal).
 */
export function isInsideDir(parentDir, targetPath) {
  const normParent = path.resolve(parentDir);
  const normTarget = path.resolve(targetPath);
  const rel = path.relative(normParent, normTarget);
  return rel !== '' && !rel.startsWith('..') && !path.isAbsolute(rel);
}

/**
 * Strips YAML inline comments (`# ...`) outside quotes when preceded by whitespace or at col 0.
 */
export function stripInlineYamlComment(raw) {
  let inSingle = false;
  let inDouble = false;

  for (let i = 0; i < raw.length; i++) {
    const ch = raw[i];
    if (ch === '\\' && inDouble) {
      i++;
      continue;
    }
    if (ch === "'" && !inDouble) {
      if (inSingle && raw[i + 1] === "'") {
        i++;
        continue;
      }
      inSingle = !inSingle;
    } else if (ch === '"' && !inSingle) {
      inDouble = !inDouble;
    } else if (ch === '#' && !inSingle && !inDouble) {
      if (i === 0 || /\s/.test(raw[i - 1])) {
        return raw.slice(0, i).trim();
      }
    }
  }

  return raw.trim();
}

function unquoteYamlString(val) {
  if (val.length >= 2 && val.startsWith('"') && val.endsWith('"')) {
    return val.slice(1, -1).replace(/\\(["\\/ntr])/g, (_, c) => {
      if (c === 'n') return '\n';
      if (c === 't') return '\t';
      if (c === 'r') return '\r';
      return c;
    });
  }
  if (val.length >= 2 && val.startsWith("'") && val.endsWith("'")) {
    return val.slice(1, -1).replace(/''/g, "'");
  }
  return val;
}

/**
 * Splits a flow collection body on top-level commas (respecting quotes and nested []/{}).
 */
function splitFlowTopLevel(inner) {
  const parts = [];
  let current = '';
  let inSingle = false;
  let inDouble = false;
  let bracketDepth = 0;
  let braceDepth = 0;

  for (let i = 0; i < inner.length; i++) {
    const ch = inner[i];
    if (ch === '\\' && inDouble && i + 1 < inner.length) {
      current += ch + inner[++i];
      continue;
    }
    if (ch === "'" && !inDouble) {
      if (inSingle && inner[i + 1] === "'") {
        current += "''";
        i++;
        continue;
      }
      inSingle = !inSingle;
      current += ch;
    } else if (ch === '"' && !inSingle) {
      inDouble = !inDouble;
      current += ch;
    } else if (!inSingle && !inDouble) {
      if (ch === '[') {
        bracketDepth++;
        current += ch;
      } else if (ch === ']') {
        bracketDepth = Math.max(0, bracketDepth - 1);
        current += ch;
      } else if (ch === '{') {
        braceDepth++;
        current += ch;
      } else if (ch === '}') {
        braceDepth = Math.max(0, braceDepth - 1);
        current += ch;
      } else if (ch === ',' && bracketDepth === 0 && braceDepth === 0) {
        parts.push(current);
        current = '';
      } else {
        current += ch;
      }
    } else {
      current += ch;
    }
  }

  if (current.trim() !== '') {
    parts.push(current);
  }

  return parts;
}

/**
 * Finds the first top-level colon separating key and value inside a flow object entry.
 */
function findTopLevelColon(entry) {
  let inSingle = false;
  let inDouble = false;
  let bracketDepth = 0;
  let braceDepth = 0;

  for (let i = 0; i < entry.length; i++) {
    const ch = entry[i];
    if (ch === '\\' && inDouble) {
      i++;
      continue;
    }
    if (ch === "'" && !inDouble) {
      if (inSingle && entry[i + 1] === "'") {
        i++;
        continue;
      }
      inSingle = !inSingle;
    } else if (ch === '"' && !inSingle) {
      inDouble = !inDouble;
    } else if (!inSingle && !inDouble) {
      if (ch === '[') bracketDepth++;
      else if (ch === ']') bracketDepth = Math.max(0, bracketDepth - 1);
      else if (ch === '{') braceDepth++;
      else if (ch === '}') braceDepth = Math.max(0, braceDepth - 1);
      else if (ch === ':' && bracketDepth === 0 && braceDepth === 0) {
        const next = entry[i + 1];
        if (next === undefined || /\s/.test(next)) {
          return i;
        }
      }
    }
  }
  return -1;
}

function parseInlineArray(raw) {
  const inner = raw.slice(1, -1).trim();
  if (inner === '') return [];
  return splitFlowTopLevel(inner).map(item => parseYamlScalar(item, { stripComment: false }));
}

function parseInlineObject(raw) {
  const inner = raw.slice(1, -1).trim();
  const obj = {};
  if (inner === '') return obj;

  for (const part of splitFlowTopLevel(inner)) {
    const trimmed = part.trim();
    if (!trimmed) continue;
    const colonIdx = findTopLevelColon(trimmed);
    if (colonIdx === -1) continue;
    const rawKey = trimmed.slice(0, colonIdx).trim();
    const rawVal = trimmed.slice(colonIdx + 1).trim();
    const key = unquoteYamlString(rawKey);
    obj[key] = rawVal === '' ? null : parseYamlScalar(rawVal, { stripComment: false });
  }
  return obj;
}

/**
 * Checks whether a flow value starting with '[' or '{' has unclosed brackets/braces.
 */
function hasUnclosedFlowDelimiter(text) {
  const trimmed = text.trim();
  if (!trimmed.startsWith('[') && !trimmed.startsWith('{')) return false;
  let inSingle = false;
  let inDouble = false;
  let bracketDepth = 0;
  let braceDepth = 0;

  for (let i = 0; i < trimmed.length; i++) {
    const ch = trimmed[i];
    if (ch === '\\' && inDouble) {
      i++;
      continue;
    }
    if (ch === "'" && !inDouble) {
      if (inSingle && trimmed[i + 1] === "'") {
        i++;
        continue;
      }
      inSingle = !inSingle;
    } else if (ch === '"' && !inSingle) {
      inDouble = !inDouble;
    } else if (!inSingle && !inDouble) {
      if (ch === '[') bracketDepth++;
      else if (ch === ']') bracketDepth--;
      else if (ch === '{') braceDepth++;
      else if (ch === '}') braceDepth--;
    }
  }
  return bracketDepth > 0 || braceDepth > 0;
}

/**
 * Parses a YAML scalar or inline flow collection (`[...]` / `{...}`),
 * preserving quotes, apostrophes, nested objects, and commas inside strings.
 */
export function parseYamlScalar(raw, { stripComment = true } = {}) {
  const cleaned = stripComment ? stripInlineYamlComment(raw) : raw.trim();
  if (cleaned === '') return null;
  if (cleaned.startsWith('[') && cleaned.endsWith(']')) {
    return parseInlineArray(cleaned);
  }
  if (cleaned.startsWith('{') && cleaned.endsWith('}')) {
    return parseInlineObject(cleaned);
  }
  if (
    (cleaned.startsWith('"') && cleaned.endsWith('"')) ||
    (cleaned.startsWith("'") && cleaned.endsWith("'"))
  ) {
    return unquoteYamlString(cleaned);
  }
  if (cleaned === 'true') return true;
  if (cleaned === 'false') return false;
  if (cleaned === 'null' || cleaned === '~') return null;
  return cleaned;
}

/**
 * Strips fenced code blocks (``` / ~~~), 4-space indented code blocks,
 * and inline code spans (`...`, including multiline) from Markdown
 * so link, heading, and divider checks never produce false positives inside code.
 */
export function stripMarkdownCode(markdown) {
  const lines = markdown.split(/\r?\n/);
  const pass1 = [];
  let inFence = false;
  let fenceChar = '';
  let fenceLen = 0;
  let prevWasBlank = true;
  let inIndentedCode = false;

  for (const line of lines) {
    if (!inFence) {
      const fenceMatch = line.match(/^[ ]{0,3}(`{3,}|~{3,})/);
      if (fenceMatch) {
        inFence = true;
        fenceChar = fenceMatch[1][0];
        fenceLen = fenceMatch[1].length;
        inIndentedCode = false;
        prevWasBlank = false;
        pass1.push('');
        continue;
      }

      const isBlank = /^[ \t]*$/.test(line);
      if (isBlank) {
        prevWasBlank = true;
        pass1.push('');
        continue;
      }

      const isIndented4 = /^(?: {4}|\t)/.test(line);
      const isIndentedListItem = /^(?: {4}|\t)(?:[-*+]|\d+\.)\s/.test(line);

      if (isIndented4 && (inIndentedCode || (prevWasBlank && !isIndentedListItem))) {
        inIndentedCode = true;
        prevWasBlank = false;
        pass1.push('');
        continue;
      }

      inIndentedCode = false;
      prevWasBlank = false;
      pass1.push(line);
    } else {
      const closeRe = new RegExp(`^[ ]{0,3}${fenceChar}{${fenceLen},}[ \\t]*$`);
      if (closeRe.test(line)) {
        inFence = false;
        fenceChar = '';
        fenceLen = 0;
        prevWasBlank = false;
      }
      pass1.push('');
    }
  }

  // Pass 2: character-by-character inline code span stripper (supports multiline spans)
  const text = pass1.join('\n');
  let out = '';
  let i = 0;
  while (i < text.length) {
    if (text[i] === '`') {
      let tickLen = 0;
      while (i + tickLen < text.length && text[i + tickLen] === '`') {
        tickLen++;
      }
      // Search for matching exact-length closing backtick sequence
      let j = i + tickLen;
      let closedAt = -1;
      while (j < text.length) {
        if (text[j] === '`') {
          let closeLen = 0;
          while (j + closeLen < text.length && text[j + closeLen] === '`') {
            closeLen++;
          }
          if (closeLen === tickLen) {
            closedAt = j + closeLen;
            break;
          }
          j += closeLen;
        } else {
          j++;
        }
      }
      if (closedAt !== -1) {
        // Preserve newlines so line-anchored regexes remain accurate
        for (let k = i; k < closedAt; k++) {
          out += text[k] === '\n' ? '\n' : ' ';
        }
        i = closedAt;
      } else {
        out += text.slice(i, i + tickLen);
        i += tickLen;
      }
    } else {
      out += text[i];
      i++;
    }
  }

  return out;
}

/**
 * Parses a YAML block scalar starting at line index `startIdx` for a key at `parentIndent`.
 */
function consumeBlockScalar(lines, startIdx, parentIndent, style, chomp) {
  const blockLines = [];
  let minIndent = Infinity;
  let i = startIdx;

  while (i < lines.length) {
    const raw = lines[i];
    if (/^[ \t]*$/.test(raw)) {
      blockLines.push('');
      i++;
      continue;
    }
    const indent = raw.length - raw.trimStart().length;
    if (indent <= parentIndent) {
      break;
    }
    minIndent = Math.min(minIndent, indent);
    blockLines.push(raw);
    i++;
  }

  // Trim trailing empty lines for chomp handling
  let trailingEmpty = 0;
  while (blockLines.length > 0 && blockLines[blockLines.length - 1] === '') {
    blockLines.pop();
    trailingEmpty++;
  }

  const dedented = blockLines.map(l => (l === '' ? '' : l.slice(minIndent)));
  let text;
  if (style === '>') {
    // Fold single newlines between non-empty lines into spaces
    const paragraphs = [];
    let buf = [];
    for (const l of dedented) {
      if (l === '') {
        if (buf.length > 0) {
          paragraphs.push(buf.join(' '));
          buf = [];
        }
        paragraphs.push('');
      } else {
        buf.push(l);
      }
    }
    if (buf.length > 0) paragraphs.push(buf.join(' '));
    text = paragraphs.join('\n');
  } else {
    text = dedented.join('\n');
  }

  if (chomp === '-') {
    // strip trailing newline
  } else if (chomp === '+') {
    text += '\n'.repeat(1 + trailingEmpty);
  } else if (text.length > 0) {
    text += '\n';
  }

  return { value: text, nextIdx: i };
}

/**
 * Extracts the executive summary blockquote appearing above the first H2 heading.
 */
function extractExecutiveSummary(body) {
  const bodyNoCode = stripMarkdownCode(body);
  const lines = bodyNoCode.split(/\r?\n/);
  const summaryLines = [];
  let collecting = false;
  let inAlertBlock = false;

  for (const line of lines) {
    // Stop searching once we reach the first H2 section or two-layer divider
    if (!collecting && (/^##\s+/.test(line) || /^\s*---\s*$/.test(line))) {
      break;
    }
    const quoteMatch = line.match(/^>\s?(.*)$/);
    if (quoteMatch) {
      const text = quoteMatch[1].trim();
      // Skip entire GitHub alert blockquote (e.g. > [!NOTE]\n> Alert text)
      if (!collecting && /^\[![A-Z]+\]/.test(text)) {
        inAlertBlock = true;
        continue;
      }
      if (inAlertBlock) {
        continue;
      }
      if (text === '') {
        if (collecting) break;
        continue;
      }
      collecting = true;
      summaryLines.push(text);
    } else {
      inAlertBlock = false;
      if (collecting) break;
    }
  }

  return summaryLines.join(' ').trim();
}

/**
 * Parses YAML frontmatter supporting scalars, inline/multiline flow arrays & objects,
 * block scalar lists (including 0-indented lists under mapping keys), block object lists
 * (e.g. `relations:`), arbitrary nested mappings, block scalars (`|`/`>`), UTF-8 BOM,
 * and inline comments.
 */
export function parseFrontmatter(content) {
  if (typeof content !== 'string') return null;
  const normalized = content.charCodeAt(0) === 0xfeff ? content.slice(1) : content;

  const match = normalized.match(/^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)/);
  if (!match) return null;

  const yamlBlock = match[1];
  const root = {};
  const lines = yamlBlock.split(/\r?\n/);

  // Stack frames: { type: 'map' | 'seq', indent: number, container: object | array }
  const stack = [{ type: 'map', indent: 0, container: root }];
  // Tracks a mapping key whose value was omitted on its line (may be followed by nested map or seq)
  let pendingKey = null;

  for (let i = 0; i < lines.length; i++) {
    const rawLine = lines[i];
    if (/^\s*$/.test(rawLine) || /^\s*#/.test(rawLine)) {
      continue;
    }

    const indent = rawLine.length - rawLine.trimStart().length;
    const trimmed = rawLine.trimStart();
    const isListLine = /^-(?:\s|$)/.test(trimmed);

    // Resolve pendingKey if the current line nests under it (or is a 0-indented seq item at same indent)
    if (pendingKey) {
      if (isListLine && indent >= pendingKey.indent) {
        const arr = [];
        pendingKey.container[pendingKey.key] = arr;
        stack.push({ type: 'seq', indent, container: arr });
        pendingKey = null;
      } else if (!isListLine && indent > pendingKey.indent) {
        const obj = {};
        pendingKey.container[pendingKey.key] = obj;
        stack.push({ type: 'map', indent, container: obj });
        pendingKey = null;
      } else {
        // Sibling or dedented line: key remains null
        pendingKey = null;
      }
    }

    // Pop stack frames deeper than current indent
    while (stack.length > 1) {
      const top = stack[stack.length - 1];
      if (indent < top.indent) {
        stack.pop();
      } else if (indent === top.indent && top.type === 'seq' && !isListLine) {
        // Leaving a 0-indented (or same-indent) sequence back to the parent map
        stack.pop();
      } else if (indent === top.indent && top.type === 'map' && isListLine) {
        // Leaving a map inside a sequence item when the next `-` arrives at the seq's indent
        stack.pop();
      } else {
        break;
      }
    }

    const top = stack[stack.length - 1];

    if (isListLine && top.type === 'seq') {
      const dashPrefixMatch = trimmed.match(/^(-\s*)(.*)$/);
      const dashPrefixLen = dashPrefixMatch[1].length;
      let rest = stripInlineYamlComment(dashPrefixMatch[2]);

      if (rest === '') {
        // Empty `-` followed by nested mapping/value on subsequent lines
        const itemObj = {};
        top.container.push(itemObj);
        stack.push({ type: 'map', indent: indent + 2, container: itemObj });
        continue;
      }

      // Check for multiline flow collection inside list item
      while (hasUnclosedFlowDelimiter(rest) && i + 1 < lines.length) {
        i++;
        const nextPart = stripInlineYamlComment(lines[i]);
        if (nextPart) rest += ' ' + nextPart;
      }

      // Check if list item is an inline key: value mapping entry (e.g. `- target: "companies/acme"`)
      const objKvMatch =
        !rest.startsWith('"') &&
        !rest.startsWith("'") &&
        !rest.startsWith('[') &&
        !rest.startsWith('{')
          ? rest.match(/^([A-Za-z0-9_.-]+)\s*:(?:\s+(.*)|\s*)$/)
          : null;

      if (objKvMatch) {
        const k = objKvMatch[1].trim();
        let vRaw = stripInlineYamlComment(objKvMatch[2] || '');
        const itemObj = {};
        const itemIndent = indent + dashPrefixLen;
        top.container.push(itemObj);
        stack.push({ type: 'map', indent: itemIndent, container: itemObj });

        const blockScalarMatch = vRaw.match(/^([|>])([-+])?$/);
        if (blockScalarMatch) {
          const consumed = consumeBlockScalar(
            lines,
            i + 1,
            itemIndent,
            blockScalarMatch[1],
            blockScalarMatch[2] || ''
          );
          itemObj[k] = consumed.value;
          i = consumed.nextIdx - 1;
        } else if (vRaw === '') {
          itemObj[k] = null;
          pendingKey = { container: itemObj, key: k, indent: itemIndent };
        } else {
          while (hasUnclosedFlowDelimiter(vRaw) && i + 1 < lines.length) {
            i++;
            const nextPart = stripInlineYamlComment(lines[i]);
            if (nextPart) vRaw += ' ' + nextPart;
          }
          itemObj[k] = parseYamlScalar(vRaw, { stripComment: false });
        }
      } else {
        top.container.push(parseYamlScalar(rest, { stripComment: false }));
      }
      continue;
    }

    // Mapping entry
    if (top.type === 'map') {
      const kvMatch = trimmed.match(/^([A-Za-z0-9_.-]+)\s*:(?:\s+(.*)|\s*)$/);
      if (!kvMatch) continue;

      const key = kvMatch[1].trim();
      let rawVal = stripInlineYamlComment(kvMatch[2] || '');

      const blockScalarMatch = rawVal.match(/^([|>])([-+])?$/);
      if (blockScalarMatch) {
        const consumed = consumeBlockScalar(
          lines,
          i + 1,
          indent,
          blockScalarMatch[1],
          blockScalarMatch[2] || ''
        );
        top.container[key] = consumed.value;
        i = consumed.nextIdx - 1;
        continue;
      }

      if (rawVal === '') {
        top.container[key] = null;
        pendingKey = { container: top.container, key, indent };
      } else {
        while (hasUnclosedFlowDelimiter(rawVal) && i + 1 < lines.length) {
          i++;
          const nextPart = stripInlineYamlComment(lines[i]);
          if (nextPart) rawVal += ' ' + nextPart;
        }
        top.container[key] = parseYamlScalar(rawVal, { stripComment: false });
      }
    }
  }

  const body = normalized.slice(match[0].length);
  const summary = extractExecutiveSummary(body);

  return { frontmatter: root, rawYaml: yamlBlock, body, summary };
}

/**
 * Extracts Markdown links & images outside code blocks and inline code spans.
 * Supports balanced brackets in text, balanced parentheses in destinations,
 * URL-encoded local paths, and reference-style Markdown links.
 */
export function extractMarkdownLinks(markdown) {
  const cleaned = stripMarkdownCode(markdown);
  const links = [];

  // 1. Collect reference link definitions: [label]: url "optional title"
  const refDefs = new Map();
  const bodyLines = [];
  for (const line of cleaned.split('\n')) {
    const defMatch = line.match(
      /^[ ]{0,3}\[([^\]]+)\]:[ \t]*(?:<([^>]+)>|(\S+))(?:[ \t]+(?:"[^"]*"|'[^']*'|\([^)]*\)))?[ \t]*$/
    );
    if (defMatch) {
      const label = defMatch[1].trim().replace(/\s+/g, ' ').toLowerCase();
      const dest = (defMatch[2] || defMatch[3] || '').trim();
      if (label && dest && !refDefs.has(label)) {
        refDefs.set(label, dest);
      }
      bodyLines.push('');
    } else {
      bodyLines.push(line);
    }
  }

  const text = bodyLines.join('\n');

  const pushLink = (labelText, rawTarget, isImage) => {
    const trimmedTarget = rawTarget.trim();
    if (!trimmedTarget) return;

    let target = trimmedTarget;
    if (target.startsWith('<') && target.includes('>')) {
      target = target.slice(1, target.indexOf('>'));
    } else {
      target = target.split(/\s+/)[0];
    }

    const isExternal = /^(https?:|mailto:|tel:|data:|javascript:|file:)/i.test(target);
    const isAnchorOnly = target.startsWith('#');
    let cleanPath = target.split('#')[0].split('?')[0];
    if (!isExternal && !isAnchorOnly && cleanPath) {
      try {
        cleanPath = decodeURIComponent(cleanPath);
      } catch {
        // Leave undecodable sequences intact
      }
    }

    links.push({ text: labelText, target, cleanPath, isImage, isExternal, isAnchorOnly });
  };

  // 2. Scan inline and reference links/images with balanced [] and ()
  let i = 0;
  while (i < text.length) {
    const isImage = text[i] === '!' && text[i + 1] === '[';
    if (!isImage && text[i] !== '[') {
      i++;
      continue;
    }
    if (i > 0 && text[i - 1] === '\\') {
      i++;
      continue;
    }

    const openBracket = isImage ? i + 1 : i;
    let depth = 0;
    let j = openBracket;
    while (j < text.length) {
      if (text[j] === '\\') {
        j += 2;
        continue;
      }
      if (text[j] === '[') depth++;
      else if (text[j] === ']') {
        depth--;
        if (depth === 0) break;
      }
      j++;
    }

    if (depth !== 0 || j >= text.length) {
      i++;
      continue;
    }

    const labelText = text.slice(openBracket + 1, j);
    const afterClose = j + 1;

    // Inline destination: (...)
    if (text[afterClose] === '(') {
      let p = afterClose + 1;
      let parenDepth = 1;
      let inAngle = false;
      let inQuote = '';

      while (p < text.length && parenDepth > 0) {
        const ch = text[p];
        if (ch === '\\') {
          p += 2;
          continue;
        }
        if (inQuote) {
          if (ch === inQuote) inQuote = '';
        } else if (inAngle) {
          if (ch === '>') inAngle = false;
        } else {
          if (ch === '<') inAngle = true;
          else if (ch === '"' || ch === "'") inQuote = ch;
          else if (ch === '(') parenDepth++;
          else if (ch === ')') parenDepth--;
        }
        p++;
      }

      if (parenDepth === 0) {
        const dest = text.slice(afterClose + 1, p - 1);
        pushLink(labelText, dest, isImage);
        i = p;
        continue;
      }
    }

    // Reference-style link: [text][ref] or [text][]
    if (text[afterClose] === '[') {
      const refEnd = text.indexOf(']', afterClose + 1);
      if (refEnd !== -1 && !text.slice(afterClose + 1, refEnd).includes('\n')) {
        const refRaw = text.slice(afterClose + 1, refEnd).trim();
        const refKey = (refRaw || labelText).trim().replace(/\s+/g, ' ').toLowerCase();
        if (refDefs.has(refKey)) {
          pushLink(labelText, refDefs.get(refKey), isImage);
          i = refEnd + 1;
          continue;
        }
      }
    }

    i++;
  }

  return links;
}

/**
 * Splits a Markdown body at the first genuine two-layer horizontal rule (`---`)
 * outside fenced code blocks, preserving original formatting in both halves.
 */
export function splitCompiledTruthAndBelow(body) {
  const text = typeof body === 'string' ? body : '';
  const lines = text.split(/\r?\n/);
  const eol = text.includes('\r\n') ? '\r\n' : '\n';
  let inFence = false;
  let fenceChar = '';
  let fenceLen = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (!inFence) {
      const fenceMatch = line.match(/^[ ]{0,3}(`{3,}|~{3,})/);
      if (fenceMatch) {
        inFence = true;
        fenceChar = fenceMatch[1][0];
        fenceLen = fenceMatch[1].length;
        continue;
      }
      if (/^\s*---\s*$/.test(line)) {
        return {
          hasDivider: true,
          compiledTruth: lines.slice(0, i).join(eol).trim(),
          belowDivider: lines.slice(i + 1).join(eol).trim()
        };
      }
    } else {
      const closeRe = new RegExp(`^[ ]{0,3}${fenceChar}{${fenceLen},}[ \\t]*$`);
      if (closeRe.test(line)) {
        inFence = false;
        fenceChar = '';
        fenceLen = 0;
      }
    }
  }

  return { hasDivider: false, compiledTruth: text.trim(), belowDivider: '' };
}

/**
 * Checks whether a Markdown body contains a genuine two-layer horizontal rule (`---`)
 * outside of fenced code blocks.
 */
export function hasTwoLayerSeparator(body) {
  const cleaned = stripMarkdownCode(body);
  return /^\s*---\s*$/m.test(cleaned);
}

/**
 * Extracts the text under `## Timeline` strictly below the two-layer `---` divider
 * (ignoring code blocks). Returns null if no `---` divider or `## Timeline` heading exists.
 */
export function extractTimelineSection(body) {
  const cleaned = stripMarkdownCode(body);
  const sepMatch = cleaned.match(/^\s*---\s*$/m);
  if (!sepMatch) return null;

  const belowDivider = cleaned.slice(sepMatch.index + sepMatch[0].length);
  const headingMatch = belowDivider.match(/^##\s+Timeline\s*$/m);
  if (!headingMatch) return null;

  const afterHeading = belowDivider.slice(headingMatch.index + headingMatch[0].length);
  const nextH2 = afterHeading.match(/^##\s+/m);
  return (nextH2 ? afterHeading.slice(0, nextH2.index) : afterHeading).trim();
}

/**
 * Checks whether a genuine `## Timeline` heading exists below the `---` divider.
 */
export function hasTimelineAfterSeparator(body) {
  return extractTimelineSection(body) !== null;
}

/**
 * Extracts active bullet items under `## Open Threads` (above the `---` divider).
 */
export function extractOpenThreads(body) {
  const cleaned = stripMarkdownCode(body);
  const sepMatch = cleaned.match(/^\s*---\s*$/m);
  const aboveDivider = sepMatch ? cleaned.slice(0, sepMatch.index) : cleaned;

  const headingMatch = aboveDivider.match(/^##\s+Open Threads\s*$/m);
  if (!headingMatch) return [];

  const afterHeading = aboveDivider.slice(headingMatch.index + headingMatch[0].length);
  const nextH2 = afterHeading.match(/^##\s+/m);
  const section = nextH2 ? afterHeading.slice(0, nextH2.index) : afterHeading;

  const items = [];
  for (const line of section.split('\n')) {
    const bullet = line.match(/^\s*[-*]\s+(.*)$/);
    if (bullet && bullet[1].trim() !== '') {
      items.push(bullet[1].trim());
    }
  }
  return items;
}

/**
 * Validates that a string is a real calendar date in YYYY-MM-DD format.
 */
export function isValidIsoDate(val) {
  if (typeof val !== 'string') return false;
  const m = val.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return false;
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return false;
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (
    dt.getUTCFullYear() === year &&
    dt.getUTCMonth() === month - 1 &&
    dt.getUTCDate() === day
  );
}

/**
 * Validates lowercase kebab-case identifier format.
 */
export function isKebabCase(val) {
  return typeof val === 'string' && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(val);
}

/**
 * Returns true if a string looks like a phone number (digits + common formatting symbols).
 */
export function isPhoneLike(val) {
  if (typeof val !== 'string') return false;
  const trimmed = val.trim();
  if (!/^[+\d(][\d\s().-]{6,}$/.test(trimmed)) return false;
  const digits = trimmed.replace(/\D/g, '');
  return digits.length >= 7 && digits.length <= 15;
}

/**
 * Normalizes a phone number by preserving an optional leading '+' and stripping all non-digits.
 * Example: "+1 (555) 019-9900" -> "+15550199900".
 */
export function normalizePhone(raw) {
  if (typeof raw !== 'string') return '';
  const trimmed = raw.trim();
  const hasPlus = trimmed.startsWith('+');
  const digits = trimmed.replace(/\D/g, '');
  if (!digits) return '';
  return hasPlus ? `+${digits}` : digits;
}

/**
 * Collects all normalized lookup keys for an entity (id, title, aliases, emails, phones).
 * Deduplicated within the same entity so lint.mjs, index.mjs, and query.mjs share one canonical rule.
 */
export function collectEntityLookupKeys(frontmatter, fallbackTitle = '') {
  const seen = new Set();
  const entries = [];

  const addKey = (rawVal, source) => {
    if (rawVal === undefined || rawVal === null) return;
    const rawStr = String(rawVal).trim();
    if (!rawStr) return;
    const norm = rawStr.toLowerCase();
    if (!seen.has(norm)) {
      seen.add(norm);
      entries.push({ key: norm, source, raw: rawStr });
    }
    if (source === 'phone' || isPhoneLike(rawStr)) {
      const compactPhone = normalizePhone(rawStr);
      if (compactPhone && !seen.has(compactPhone)) {
        seen.add(compactPhone);
        entries.push({ key: compactPhone, source, raw: rawStr });
      }
    }
  };

  addKey(frontmatter?.title || fallbackTitle, 'title');
  addKey(frontmatter?.id, 'id');
  if (Array.isArray(frontmatter?.aliases)) {
    for (const alias of frontmatter.aliases) addKey(alias, 'alias');
  }
  if (Array.isArray(frontmatter?.emails)) {
    for (const email of frontmatter.emails) addKey(email, 'email');
  }
  if (Array.isArray(frontmatter?.phones)) {
    for (const phone of frontmatter.phones) addKey(phone, 'phone');
  }

  return entries;
}

/**
 * Resolves a frontmatter `relations[].target` slug (e.g. "companies/acme-corp")
 * against wikiDir, verifying path containment.
 */
export function resolveRelationTarget(wikiDir, target) {
  if (!target || typeof target !== 'string') return null;
  const normalized = target.trim().replace(/^\.\//, '');
  if (!normalized) return null;
  const withExt = normalized.endsWith('.md') ? normalized : `${normalized}.md`;
  const absPath = path.resolve(wikiDir, withExt);
  const isInsideWiki = isInsideDir(wikiDir, absPath);
  const relPath = path.relative(wikiDir, absPath);
  return { absPath, relPath, exists: isInsideWiki && fs.existsSync(absPath), isInsideWiki };
}

function fnv1aHex(str) {
  let hash = 0x811c9dc5;
  for (let i = 0; i < str.length; i++) {
    hash ^= str.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, '0');
}

/**
 * Converts a relative entity path into a guaranteed collision-free Mermaid node ID
 * starting with a letter (`n_<readable>_<8-hex-hash>`).
 */
export function toMermaidNodeId(relPath) {
  const withoutExt = relPath.replace(/\.md$/i, '');
  const readable = withoutExt.replace(/[^a-zA-Z0-9]/g, '_');
  return `n_${readable}_${fnv1aHex(relPath)}`;
}

/**
 * Escapes quotes, backslashes, brackets, backticks, HTML tags, and newlines
 * for safe use inside Mermaid quoted node and edge labels.
 */
export function escapeMermaidLabel(label) {
  return String(label)
    .replace(/\\/g, '/')
    .replace(/"/g, "'")
    .replace(/[`<>]/g, '')
    .replace(/\|/g, '/')
    .replace(/\r?\n/g, ' ')
    .trim();
}

/**
 * Extracts all structured relations from an entity's frontmatter (Single Source of Truth):
 * combines domain-specific slug fields (`owner`, `principal`, `digital_animator`, `contacts`,
 * `participants`, `company` [when slug path], `lead_investor`) and explicit `relations:`.
 */
export function extractEntityRelations(frontmatter = {}) {
  const results = [];

  for (const { field, relType, requireSlashPath } of DOMAIN_RELATION_FIELDS) {
    const val = frontmatter?.[field];
    if (val === undefined || val === null) continue;
    const items = Array.isArray(val) ? val : [val];
    for (const raw of items) {
      if (typeof raw !== 'string') continue;
      const target = raw.trim();
      if (!target) continue;
      if (requireSlashPath && !target.includes('/')) continue;
      results.push({ target, type: relType, source: `field:${field}` });
    }
  }

  if (Array.isArray(frontmatter?.relations)) {
    for (const rel of frontmatter.relations) {
      if (!rel || typeof rel !== 'object' || typeof rel.target !== 'string') continue;
      const target = rel.target.trim();
      if (!target) continue;
      const type = typeof rel.type === 'string' && rel.type.trim() !== '' ? rel.type.trim() : null;
      results.push({ target, type, source: 'relations' });
    }
  }

  return results;
}

/**
 * Collects a sorted map of `{ relPath: mtimeMs }` for all active entity Markdown files.
 * Used to validate `graph.json` cache freshness without reading or parsing Markdown bodies.
 */
export function collectActiveFileMtimes(wikiDir) {
  const mtimes = Object.create(null);
  const activeDirs = getEntityDirs(wikiDir, { includeArchive: false });
  const allFiles = [];
  for (const { dir } of activeDirs) {
    allFiles.push(...getAllMarkdownFiles(path.join(wikiDir, dir)));
  }
  allFiles.sort((a, b) => a.localeCompare(b));
  for (const file of allFiles) {
    const relPath = path.relative(wikiDir, file);
    try {
      mtimes[relPath] = Math.trunc(fs.statSync(file).mtimeMs);
    } catch {
      // skip vanished file
    }
  }
  return mtimes;
}

/**
 * Loads `graph.json` as a full graph model if it exists, is valid, and its recorded
 * `fileMtimes` exactly match every active `.md` file currently on disk.
 * Returns null when missing, malformed, or stale so callers fall back to `buildGraphModel`.
 */
export function loadCachedGraphModel(wikiDir) {
  const graphJsonPath = path.join(wikiDir, 'graph.json');
  if (!fs.existsSync(graphJsonPath)) return null;

  let data;
  try {
    data = JSON.parse(fs.readFileSync(graphJsonPath, 'utf-8'));
  } catch {
    return null;
  }

  if (!data || typeof data.nodes !== 'object' || !Array.isArray(data.edges) || !data.fileMtimes) {
    return null;
  }

  const currentMtimes = collectActiveFileMtimes(wikiDir);
  const currentKeys = Object.keys(currentMtimes);
  const cachedKeys = Object.keys(data.fileMtimes);
  if (currentKeys.length !== cachedKeys.length) return null;
  for (const key of currentKeys) {
    if (data.fileMtimes[key] !== currentMtimes[key]) return null;
  }

  const nodes = new Map();
  for (const [relPath, meta] of Object.entries(data.nodes)) {
    nodes.set(relPath, {
      relPath,
      file: path.join(wikiDir, relPath),
      title: meta.title || path.basename(relPath, '.md'),
      type: meta.type || '',
      id: meta.id || path.basename(relPath, '.md'),
      status: meta.status || '',
      tags: Array.isArray(meta.tags) ? meta.tags : [],
      summary: meta.summary || '',
      inDegree: Number(meta.inDegree) || 0,
      outDegree: Number(meta.outDegree) || 0,
      links: new Set(),
      backlinks: new Set()
    });
  }

  const edgeMap = new Map();
  for (const rawEdge of data.edges) {
    if (!nodes.has(rawEdge.source) || !nodes.has(rawEdge.target)) continue;
    const edgeKey = `${rawEdge.source} -> ${rawEdge.target}`;
    const edge = {
      source: rawEdge.source,
      target: rawEdge.target,
      relTypes: new Set(Array.isArray(rawEdge.relTypes) ? rawEdge.relTypes : []),
      sources: new Set(Array.isArray(rawEdge.sources) ? rawEdge.sources : [])
    };
    edgeMap.set(edgeKey, edge);
    nodes.get(rawEdge.source).links.add(rawEdge.target);
    nodes.get(rawEdge.target).backlinks.add(rawEdge.source);
  }

  const edges = Array.from(edgeMap.values());
  const orphans = Array.isArray(data.orphans) ? [...data.orphans] : [];
  const typedEdgeCount = edges.filter(e => e.relTypes.size > 0).length;

  return {
    nodes,
    edges,
    edgeMap,
    orphans,
    typedEdgeCount,
    fileMtimes: currentMtimes,
    parsedCache: null,
    fromCache: true
  };
}

/**
 * Builds the canonical active-entity knowledge graph model shared by graph.mjs,
 * stats.mjs, and query.mjs.
 * - Single Source of Truth: extracts typed edges strictly from frontmatter
 *   (`DOMAIN_RELATION_FIELDS` + explicit `relations:`), leaving Markdown body links
 *   for human navigation only (still validated against broken paths by lint.mjs).
 * - Includes all active entities (excludes archive/).
 * - Excludes self-links and targets escaping wikiDir.
 * - Defines orphans as active entities with 0 incoming AND 0 outgoing links.
 */
export function buildGraphModel(wikiDir) {
  const nodes = new Map();
  const edgeMap = new Map();
  const parsedCache = new Map();
  const fileMtimes = Object.create(null);

  const activeDirs = getEntityDirs(wikiDir, { includeArchive: false });
  const allFiles = [];
  for (const { dir } of activeDirs) {
    allFiles.push(...getAllMarkdownFiles(path.join(wikiDir, dir)));
  }

  for (const file of allFiles) {
    const relPath = path.relative(wikiDir, file);
    fileMtimes[relPath] = Math.trunc(fs.statSync(file).mtimeMs);
    const content = fs.readFileSync(file, 'utf-8');
    const parsed = parseFrontmatter(content);
    const fm = parsed?.frontmatter || {};
    parsedCache.set(relPath, { file, content, parsed });

    const title = fm.title || path.basename(file, '.md');
    nodes.set(relPath, {
      relPath,
      file,
      title,
      type: fm.type || '',
      id: fm.id || path.basename(file, '.md'),
      status: fm.status || '',
      tags: Array.isArray(fm.tags) ? fm.tags : [],
      summary: parsed?.summary || '',
      inDegree: 0,
      outDegree: 0,
      links: new Set(),
      backlinks: new Set()
    });
  }

  const addEdge = (sourceRel, targetRel, relType = null, origin = 'relations') => {
    if (!nodes.has(targetRel) || targetRel === sourceRel) return;
    const edgeKey = `${sourceRel} -> ${targetRel}`;
    if (!edgeMap.has(edgeKey)) {
      edgeMap.set(edgeKey, {
        source: sourceRel,
        target: targetRel,
        relTypes: new Set(),
        sources: new Set()
      });
    }
    const edge = edgeMap.get(edgeKey);
    edge.sources.add(origin);
    if (relType) {
      edge.relTypes.add(String(relType).trim());
    }
    nodes.get(sourceRel).links.add(targetRel);
    nodes.get(targetRel).backlinks.add(sourceRel);
  };

  for (const [sourceRel, { parsed }] of parsedCache.entries()) {
    const structuredRelations = extractEntityRelations(parsed?.frontmatter || {});
    for (const rel of structuredRelations) {
      const resolved = resolveRelationTarget(wikiDir, rel.target);
      if (resolved && resolved.isInsideWiki && nodes.has(resolved.relPath)) {
        addEdge(sourceRel, resolved.relPath, rel.type, rel.source);
      }
    }
  }

  const orphans = [];
  for (const [nodePath, stats] of nodes.entries()) {
    stats.inDegree = stats.backlinks.size;
    stats.outDegree = stats.links.size;
    if (stats.inDegree === 0 && stats.outDegree === 0) {
      orphans.push(nodePath);
    }
  }

  const edges = Array.from(edgeMap.values());
  const typedEdgeCount = edges.filter(e => e.relTypes.size > 0).length;

  return { nodes, edges, edgeMap, orphans, typedEdgeCount, fileMtimes, parsedCache, fromCache: false };
}
