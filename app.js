/* X Scraper Viewer - loads JSONL/JSON from /data and renders a table with search, filter, sort, pagination. */

const fileSelect = document.getElementById("fileSelect");
const reloadBtn = document.getElementById("reloadBtn");
const downloadBtn = document.getElementById("downloadBtn");

const searchInput = document.getElementById("searchInput");
const sourceFilter = document.getElementById("sourceFilter");
const sortBy = document.getElementById("sortBy");

const tbody = document.getElementById("tbody");
const stats = document.getElementById("stats");

const prevBtn = document.getElementById("prevBtn");
const nextBtn = document.getElementById("nextBtn");
const pageInfo = document.getElementById("pageInfo");

const PAGE_SIZE = 25;

let rawRows = [];
let viewRows = [];
let page = 1;

// ✅ Edit this list to match your output files
// Put your JSONL/JSON files inside /data/
const DATA_FILES = [
  "elonmusk_tweets.jsonl",
  "selenagomez_tweets.jsonl",
  "yashana345_mentions.jsonl",
  "search_yashana345-isretweet.jsonl",
];

function safeStr(v) {
  if (v === null || v === undefined) return "";
  return String(v);
}

function parseJsonl(text) {
  const lines = text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const out = [];
  for (const line of lines) {
    try {
      out.push(JSON.parse(line));
    } catch {
      /* skip bad line */
    }
  }
  return out;
}

// Try to infer a "source_type" for filtering if not present
function inferSourceType(row) {
  if (row.source_type) return row.source_type;
  // Heuristics based on file naming or fields:
  // If it has conversation_id and is a reply search, tag "reply"
  if (row.in_reply_to_tweet_id || (row.text && row.text.startsWith("@")))
    return "reply";
  return "search";
}

function getMetric(row, key) {
  const m = row.metrics || row.public_metrics || {};
  return Number(m[key] ?? 0);
}

function normalizeRow(row) {
  const metrics = row.metrics || row.public_metrics || {};
  return {
    created_at: row.created_at || row.createdAt || "",
    author_username:
      row.author_username || row.author?.username || row.username || "",
    author_id: row.author_id || row.author?.id || "",
    text: row.text || "",
    like_count: Number(metrics.like_count ?? row.like_count ?? 0),
    reply_count: Number(metrics.reply_count ?? row.reply_count ?? 0),
    retweet_count: Number(metrics.retweet_count ?? row.retweet_count ?? 0),
    quote_count: Number(metrics.quote_count ?? row.quote_count ?? 0),
    tweet_id: row.tweet_id || row.id || "",
    source_type: inferSourceType(row),
    _raw: row,
  };
}

async function loadFile(filename) {
  const res = await fetch(`./data/${filename}`, { cache: "no-store" });
  if (!res.ok)
    throw new Error(`Failed to load ./data/${filename} (HTTP ${res.status})`);
  const text = await res.text();

  let rows = [];
  if (filename.endsWith(".jsonl")) rows = parseJsonl(text);
  else rows = JSON.parse(text);

  rawRows = rows.map(normalizeRow);
  page = 1;
  applyView();
}

function applyView() {
  const q = searchInput.value.trim().toLowerCase();
  const src = sourceFilter.value;
  const sort = sortBy.value;

  viewRows = rawRows.filter((r) => {
    if (src !== "ALL" && r.source_type !== src) return false;
    if (!q) return true;

    const hay = [
      r.text,
      r.author_username,
      r.author_id,
      r.tweet_id,
      r.created_at,
    ]
      .join(" ")
      .toLowerCase();

    return hay.includes(q);
  });

  // sorting
  viewRows.sort((a, b) => {
    if (sort === "created_at_desc")
      return safeStr(b.created_at).localeCompare(safeStr(a.created_at));
    if (sort === "created_at_asc")
      return safeStr(a.created_at).localeCompare(safeStr(b.created_at));
    if (sort === "likes_desc") return b.like_count - a.like_count;
    if (sort === "replies_desc") return b.reply_count - a.reply_count;
    return 0;
  });

  render();
}

function render() {
  const total = viewRows.length;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (page > totalPages) page = totalPages;

  const start = (page - 1) * PAGE_SIZE;
  const end = Math.min(total, start + PAGE_SIZE);
  const slice = viewRows.slice(start, end);

  // stats
  const avgLikes = total
    ? (viewRows.reduce((s, r) => s + r.like_count, 0) / total).toFixed(2)
    : "0";
  const avgReplies = total
    ? (viewRows.reduce((s, r) => s + r.reply_count, 0) / total).toFixed(2)
    : "0";
  stats.innerHTML = `
    <span class="badge">Rows: ${total}</span>
    <span class="badge">Showing: ${start + 1}-${end}</span>
    <span class="badge">Avg Likes: ${avgLikes}</span>
    <span class="badge">Avg Replies: ${avgReplies}</span>
  `;

  // table
  tbody.innerHTML = "";
  for (const r of slice) {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><div class="small">${escapeHtml(
        r.created_at
      )}</div><div class="badge">${escapeHtml(r.source_type)}</div></td>
      <td>
        <div><strong>${escapeHtml(r.author_username || "—")}</strong></div>
        <div class="small">${escapeHtml(r.author_id || "")}</div>
      </td>
      <td class="textCell">${linkify(escapeHtml(r.text || ""))}</td>
      <td>${r.like_count}</td>
      <td>${r.reply_count}</td>
      <td>${r.retweet_count}</td>
      <td>${r.quote_count}</td>
      <td class="small">${escapeHtml(r.tweet_id || "")}</td>
    `;
    tbody.appendChild(tr);
  }

  // pager
  pageInfo.textContent = `Page ${page} / ${totalPages}`;
  prevBtn.disabled = page <= 1;
  nextBtn.disabled = page >= totalPages;
}

function escapeHtml(str) {
  return safeStr(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function linkify(htmlText) {
  // input already escaped; safe to linkify with regex
  const urlRegex = /(https?:\/\/[^\s]+)/g;
  return htmlText.replace(
    urlRegex,
    (url) => `<a href="${url}" target="_blank" rel="noreferrer">${url}</a>`
  );
}

function toCsv(rows) {
  const cols = [
    "created_at",
    "author_username",
    "author_id",
    "source_type",
    "text",
    "like_count",
    "reply_count",
    "retweet_count",
    "quote_count",
    "tweet_id",
  ];
  const header = cols.join(",");
  const lines = rows.map((r) => cols.map((c) => csvEscape(r[c])).join(","));
  return [header, ...lines].join("\n");
}

function csvEscape(v) {
  const s = safeStr(v);
  if (/[,"\n]/.test(s)) return `"${s.replaceAll('"', '""')}"`;
  return s;
}

function downloadText(filename, text) {
  const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function initFiles() {
  fileSelect.innerHTML = "";
  for (const f of DATA_FILES) {
    const opt = document.createElement("option");
    opt.value = f;
    opt.textContent = f;
    fileSelect.appendChild(opt);
  }
}

fileSelect.addEventListener("change", () => loadFile(fileSelect.value));
reloadBtn.addEventListener("click", () => loadFile(fileSelect.value));

searchInput.addEventListener("input", () => {
  page = 1;
  applyView();
});
sourceFilter.addEventListener("change", () => {
  page = 1;
  applyView();
});
sortBy.addEventListener("change", () => {
  page = 1;
  applyView();
});

prevBtn.addEventListener("click", () => {
  page -= 1;
  render();
});
nextBtn.addEventListener("click", () => {
  page += 1;
  render();
});

downloadBtn.addEventListener("click", () => {
  const csv = toCsv(viewRows);
  const base = (fileSelect.value || "export").replace(/\.(jsonl|json)$/i, "");
  downloadText(`${base}_filtered.csv`, csv);
});

// Boot
(async function main() {
  initFiles();
  if (!DATA_FILES.length) {
    alert("Edit app.js and add your files to DATA_FILES.");
    return;
  }
  try {
    await loadFile(DATA_FILES[0]);
  } catch (e) {
    console.error(e);
    alert(
      "Could not load data files.\n\n" +
        "Make sure you run a local server and that ./data/<file>.jsonl exists.\n\n" +
        e.message
    );
  }
})();
