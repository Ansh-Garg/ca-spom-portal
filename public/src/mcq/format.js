/**
 * Shared Academic MCQ Content Formatter & 5-State Question Palette Model.
 * Pure, XSS-safe, zero-dependency module bundled into dist/app.js and unit-tested by scripts/smoke-check.mjs.
 */

const LATEX_MAP = [
  [/\\\\implies|\\implies/g, '⟹'],
  [/\\\\Delta|\\Delta/g, 'Δ'],
  [/\\\\times|\\times/g, '×'],
  [/\\\\div|\\div/g, '÷'],
  [/\\\\sigma|\\sigma/g, 'σ'],
  [/\\\\alpha|\\alpha/g, 'α'],
  [/\\\\beta|\\beta/g, 'β'],
  [/\\\\mu|\\mu/g, 'μ'],
  [/\\\\pm|\\pm/g, '±'],
  [/\\\\ge|\\geq|\\ge/g, '≥'],
  [/\\\\le|\\leq|\\le/g, '≤'],
  [/\\\\ne|\\neq|\\ne/g, '≠'],
  [/\\\\approx|\\approx/g, '≈'],
  [/\\\\%|\\%/g, '%'],
];

export function escapeHtml(raw) {
  return String(raw ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function convertSymbols(escaped) {
  let s = escaped.replace(/\$([^$]+)\$/g, (_, inner) => {
    let r = inner;
    for (const [re, rep] of LATEX_MAP) r = r.replace(re, rep);
    r = r.replace(/\\\\text\{([^}]*)\}|\\text\{([^}]*)\}/g, (__, a, b) => (a !== undefined ? a : b));
    r = r.replace(/\\\\frac\{([^}]*)\}\{([^}]*)\}|\\frac\{([^}]*)\}\{([^}]*)\}/g, (__, a, b, c, d) => `(${a ?? c})/(${b ?? d})`);
    r = r.replace(/\^2/g, '²').replace(/\^3/g, '³').replace(/\^\{([^}]*)\}/g, '$1');
    r = r.replace(/_\{([^}]*)\}/g, '$1');
    r = r.replace(/\\\\([a-zA-Z]+)/g, '$1').replace(/\\([a-zA-Z]+)/g, '$1');
    return r;
  });
  // Safe inline markdown emphasis after HTML escaping (never runs on unescaped input)
  s = s.replace(/\*\*([^*\n]{1,120})\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(?<![\w*])\*([^*\n\s][^*\n]{0,80}?)(?<!\s)\*(?![\w*])/g, '<em>$1</em>');
  return s.replace(/-&gt;/g, '→').replace(/&lt;-/g, '←');
}

export function stripLeadingLabel(text, patterns) {
  let s = String(text ?? '').trim();
  for (const pat of patterns) {
    s = s.replace(pat, '').trim();
  }
  return s;
}

/** Format inline academic text (options, summary lines, table cells) preserving symbols and line breaks. */
export function formatMCQInline(raw) {
  if (!raw) return '';
  let s = escapeHtml(raw).replace(/\\n/g, '\n');
  s = convertSymbols(s);
  return s.replace(/\n+/g, '<br>').trim();
}

function isPipeTableRow(line) {
  const t = line.trim();
  return t.startsWith('|') && t.endsWith('|') && t.split('|').length >= 3;
}

function isSeparatorRow(line) {
  return /^\|[\s:|-]+\|$/.test(line.trim());
}

function renderPipeTable(rows) {
  const clean = rows.filter((r) => !isSeparatorRow(r));
  if (!clean.length) return '';
  const parseCells = (row) => row.trim().slice(1, -1).split('|').map((c) => convertSymbols(escapeHtml(c.trim())));
  const head = parseCells(clean[0]);
  const body = clean.slice(1).map(parseCells);
  const ths = head.map((c) => `<th>${c}</th>`).join('');
  const trs = body.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('');
  return `<div class="mcq-table-wrap"><table class="mcq-table"><thead><tr>${ths}</tr></thead>${trs ? `<tbody>${trs}</tbody>` : ''}</table></div>`;
}

/** Split dense single-paragraph academic prose into readable clause lines without changing words or meaning. */
function segmentInlineClauses(text) {
  let s = String(text || '').trim();
  if (!s) return [];

  // Break before Statement I/II, Assertion/Reason, Case N:, Option N:, Scheme X:
  s = s.replace(/(?<!^)\s+((?:Statement|Assertion|Reason|Scenario|Alternative|Option|Scheme|Case)\s+(?:[IVX\d]+|[A-Z])(?:\s*\([^)]+\))?\s*[:\-–—])/g, '\n$1');

  // Break before numbered clauses (1)/(2)/(3)... or roman (i)/(ii)/(iii)... when 2+ appear inline
  const numHits = s.match(/(?:^|\s)\(([1-9])\)\s+/g) || [];
  if (numHits.length >= 2) {
    s = s.replace(/\s+(\([1-9]\)\s+)/g, '\n$1');
  }
  const romHits = s.match(/(?:^|\s)\((i|ii|iii|iv|v|vi)\)\s+/gi) || [];
  if (romHits.length >= 2) {
    s = s.replace(/\s+(\((?:i|ii|iii|iv|v|vi)\)\s+)/gi, '\n$1');
  }

  // Break semi-colon enumerations when 3+ clauses exist
  if ((s.match(/;/g) || []).length >= 3 && s.indexOf('\n') === -1) {
    s = s.replace(/;\s+/g, ';\n');
  }

  return s.split(/\n+/).map((p) => p.trim()).filter(Boolean);
}

const REQ_START_RE = /^(?:Which\s+(?:of\s+the\s+following|statement|treatment|option|combined|rule|principle|doctrine|taxability|action|product|cost|calculation|form|is\b)|What\s+(?:is|are|was|will|would|must|should|happens|tax|rate|amount)|Calculate\b|Compute\b|Determine\b|Evaluate\b|Identify\b|Compare\b|State\b|Select\b|Choose\b|Assess\b|Apply\b|Explain\b|Required\s*:|By\s+what\s+|How\s+(?:is|are|does|do|should|many|much|will|can)|Can\s+|Does\s+|Is\s+the\b|Are\s+|Will\s+|Correctly\s+(?:distinguish|map|identify))/i;

function splitRequirementSentence(block) {
  if (block.length < 180) return { body: block, req: '' };
  // Split at last sentence boundary before the trailing requirement sentence
  const sentences = block.split(/(?<=[.?!])\s+(?=[A-Z])/);
  if (sentences.length < 2) return { body: block, req: '' };
  const last = sentences[sentences.length - 1].trim();
  if (REQ_START_RE.test(last) && last.length >= 16) {
    const rest = sentences.slice(0, -1).join(' ').trim();
    if (rest.length >= 40) return { body: rest, req: last };
  }
  return { body: block, req: '' };
}

/**
 * Format academic MCQ stems, case studies, and explanations into semantic HTML blocks.
 * Modes: 'block' (default, stems/case/explanations), 'question' (also highlights final requirement), 'inline' / 'option'.
 */
export function formatAcademicContent(raw, opts = {}) {
  const mode = opts.mode || 'block';
  if (!raw) return '';
  if (mode === 'inline' || mode === 'option') return formatMCQInline(raw);

  const normalized = String(raw).replace(/\r\n/g, '\n').replace(/\\n/g, '\n').trim();
  if (!normalized) return '';

  const rawLines = normalized.split('\n');
  const out = [];
  let tableBuf = [];
  let listBuf = [];
  let listTag = '';

  const flushTable = () => {
    if (tableBuf.length) {
      out.push(renderPipeTable(tableBuf));
      tableBuf = [];
    }
  };
  const flushList = () => {
    if (listBuf.length) {
      out.push(`<${listTag} class="mcq-clauses">${listBuf.map((li) => `<li>${li}</li>`).join('')}</${listTag}>`);
      listBuf = [];
      listTag = '';
    }
  };

  const renderProseLine = (line, isLastOverall) => {
    const clean = line.trim();
    if (!clean) return;

    // Split a single long question paragraph into body + Requirement sentence
    if (mode === 'question' && isLastOverall && !rawLines.some((l, i) => i > 0 && l.trim()) && clean.length >= 180) {
      const { body, req } = splitRequirementSentence(clean);
      if (req) {
        const segs = segmentInlineClauses(body);
        segs.forEach((sg) => renderClauseOrPara(sg));
        out.push(`<p class="mcq-req">${convertSymbols(escapeHtml(req))}</p>`);
        return;
      }
    }

    const segs = segmentInlineClauses(clean);
    if (segs.length === 1) {
      renderClauseOrPara(segs[0], mode === 'question' && isLastOverall && REQ_START_RE.test(segs[0]));
      return;
    }

    // Multiple logical segments inside one paragraph
    segs.forEach((sg, i) => {
      const isLast = isLastOverall && i === segs.length - 1;
      const isClause = /^(?:\(\d+\)|\([ivx]+\)|Statement\s+[IVX\d]+|Assertion\s*\(|Reason\s*\()/i.test(sg);
      if (isClause) {
        if (listTag && listTag !== 'ul') flushList();
        listTag = 'ul';
        listBuf.push(convertSymbols(escapeHtml(sg)));
      } else {
        flushList();
        renderClauseOrPara(sg, mode === 'question' && isLast && REQ_START_RE.test(sg));
      }
    });
    flushList();
  };

  const renderClauseOrPara = (text, isReq = false) => {
    if (mode === 'question' && isReq) {
      out.push(`<p class="mcq-req">${convertSymbols(escapeHtml(text))}</p>`);
      return;
    }
    if (mode === 'question' && text.length >= 180 && !/^(?:\(\d+\)|\([ivx]+\))/i.test(text)) {
      const { body, req } = splitRequirementSentence(text);
      if (req) {
        out.push(`<p class="mcq-para">${convertSymbols(escapeHtml(body))}</p>`);
        out.push(`<p class="mcq-req">${convertSymbols(escapeHtml(req))}</p>`);
        return;
      }
    }
    out.push(`<p class="mcq-para">${convertSymbols(escapeHtml(text))}</p>`);
  };

  const nonEmptyLastIdx = (() => {
    for (let i = rawLines.length - 1; i >= 0; i -= 1) {
      if (rawLines[i].trim()) return i;
    }
    return -1;
  })();

  for (let i = 0; i < rawLines.length; i += 1) {
    const line = rawLines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      flushTable();
      flushList();
      continue;
    }
    if (isPipeTableRow(trimmed)) {
      flushList();
      tableBuf.push(trimmed);
      continue;
    }
    flushTable();

    const bulletMatch = trimmed.match(/^(?:[-*•]\s+)(.+)$/);
    const numMatch = trimmed.match(/^(?:\d+[.)]\s+)(.+)$/);
    if (bulletMatch) {
      if (listTag && listTag !== 'ul') flushList();
      listTag = 'ul';
      listBuf.push(convertSymbols(escapeHtml(bulletMatch[1])));
      continue;
    }
    if (numMatch) {
      if (listTag && listTag !== 'ol') flushList();
      listTag = 'ol';
      listBuf.push(convertSymbols(escapeHtml(numMatch[1])));
      continue;
    }
    flushList();
    renderProseLine(trimmed, i === nonEmptyLastIdx);
  }

  flushTable();
  flushList();
  return out.join('');
}

/* =========================================================================
   5-STATE CBT & PRACTICE QUESTION PALETTE MODEL (Single Source of Truth)
   ========================================================================= */
const CBT_STATUS_LABELS = {
  answered: 'Answered',
  'not-answered': 'Visited, not answered',
  'marked-review': 'Marked for review',
  'answered-marked': 'Answered and marked for review',
  'not-visited': 'Not visited',
  correct: 'Correct',
  incorrect: 'Incorrect',
  unseen: 'Unseen',
};

export function normalizePaletteStatus(raw) {
  return CBT_STATUS_LABELS[raw] ? raw : 'not-visited';
}

export function getPaletteAriaLabel(num, rawStatus, isCurrent = false) {
  const status = normalizePaletteStatus(rawStatus);
  const label = CBT_STATUS_LABELS[status];
  return `Question ${num}: ${label}${isCurrent ? ', current question' : ''}`;
}

export function summarizePalette(statuses = []) {
  const counts = {
    answered: 0,
    notAnswered: 0,
    markedReview: 0,
    answeredMarked: 0,
    notVisited: 0,
    total: statuses.length,
    answeredTotal: 0,
  };
  for (const s of statuses) {
    const st = normalizePaletteStatus(s);
    if (st === 'answered') counts.answered += 1;
    else if (st === 'not-answered') counts.notAnswered += 1;
    else if (st === 'marked-review') counts.markedReview += 1;
    else if (st === 'answered-marked') counts.answeredMarked += 1;
    else counts.notVisited += 1;
  }
  counts.answeredTotal = counts.answered + counts.answeredMarked;
  return counts;
}

export function renderPaletteButtonHtml(idx, rawStatus, isCurrent, onclickExpr) {
  const status = normalizePaletteStatus(rawStatus);
  const aria = escapeHtml(getPaletteAriaLabel(idx + 1, status, isCurrent));
  const curAttr = isCurrent ? ' aria-current="step"' : '';
  return `<button type="button" data-q-idx="${idx}" class="palette-btn ${status}${isCurrent ? ' current-active' : ''}" aria-label="${aria}"${curAttr} onclick="${onclickExpr}">${idx + 1}</button>`;
}
