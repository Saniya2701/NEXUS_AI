export function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[character]
  ));
}

function formatText(text) {
  return escapeHtml(text)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*\w])\*([^*\n]+)\*(?!\w)/g, "$1<em>$2</em>");
}

function inline(text) {
  const tokenPattern = /(`[^`]+`|\[[^\]]+\]\(https?:\/\/(?:[^\s()]|\([^\s()]*\))+\)|https?:\/\/[^\s<>()]+[^\s<>().,;:!?])/g;
  return text.split(tokenPattern).map((part, index) => {
    if (index % 2 === 0) {
      return formatText(part);
    }
    if (part.startsWith("`")) {
      return `<code>${escapeHtml(part.slice(1, -1))}</code>`;
    }
    const link = part.match(/^\[([^\]]+)\]\((.+)\)$/);
    const label = link ? link[1] : part;
    const url = link ? link[2] : part;
    return `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${formatText(label)}</a>`;
  }).join("");
}

function tableRow(line, tag) {
  const cells = line.trim().replace(/^\||\|$/g, "").split("|");
  return `<tr>${cells.map((cell) => `<${tag}>${inline(cell.trim())}</${tag}>`).join("")}</tr>`;
}

export function renderMarkdown(source) {
  const lines = String(source ?? "").replace(/\r/g, "").split("\n");
  const output = [];
  let index = 0;
  const takeWhile = (pattern) => {
    const taken = [];
    while (index < lines.length && pattern.test(lines[index])) {
      taken.push(lines[index]);
      index += 1;
    }
    return taken;
  };
  while (index < lines.length) {
    const line = lines[index];
    if (line.startsWith("```")) {
      index += 1;
      const code = takeWhile(/^(?!```)/);
      index += 1;
      output.push(`<pre><code>${escapeHtml(code.join("\n"))}</code></pre>`);
    } else if (/^#{1,6}\s/.test(line)) {
      output.push(`<h4>${inline(line.replace(/^#+\s*/, ""))}</h4>`);
      index += 1;
    } else if (/^\s*\|.*\|\s*$/.test(line)) {
      const rows = takeWhile(/^\s*\|.*\|\s*$/).filter((row) => !/^[\s|:-]+$/.test(row));
      const body = rows.slice(1).map((row) => tableRow(row, "td")).join("");
      output.push(`<div class="table-scroll"><table>${tableRow(rows[0] || "", "th")}${body}</table></div>`);
    } else if (/^\s*([-*+]|\d+\.)\s+/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items = [];
      while (index < lines.length && /^(\s*([-*+]|\d+\.)\s+|\s{2,}\S)/.test(lines[index])) {
        const current = lines[index];
        if (/^\s*([-*+]|\d+\.)\s+/.test(current)) {
          items.push(inline(current.replace(/^\s*([-*+]|\d+\.)\s+/, "")));
        } else {
          items[items.length - 1] += `<br>${inline(current.trim())}`;
        }
        index += 1;
      }
      const tag = ordered ? "ol" : "ul";
      const start = ordered ? ` start="${parseInt(line, 10)}"` : "";
      output.push(`<${tag}${start}>${items.map((item) => `<li>${item}</li>`).join("")}</${tag}>`);
    } else if (line.startsWith(">")) {
      const quoted = takeWhile(/^>/).map((row) => inline(row.replace(/^>\s?/, "")));
      output.push(`<blockquote>${quoted.join("<br>")}</blockquote>`);
    } else if (!line.trim()) {
      index += 1;
    } else {
      const paragraph = [line];
      index += 1;
      paragraph.push(...takeWhile(/^(?!\s*$|#{1,6}\s|```|>|\s*([-*+]|\d+\.)\s|\s*\|)/));
      output.push(`<p>${paragraph.map(inline).join("<br>")}</p>`);
    }
  }
  return output.join("");
}
