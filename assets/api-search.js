// Search the merged scoop doc index, keeping large result sets out of the DOM.
(function () {
  "use strict";
  const input = document.getElementById("search-input");
  const status = document.getElementById("search-status");
  const results = document.getElementById("search-results");
  const more = document.getElementById("more-results");
  if (!window.SCOOP_DOC_SEARCH) {
    status.textContent = "搜索索引加载失败，请刷新页面或返回库目录。";
    return;
  }
  const normalize = text => text.normalize("NFKC").toLowerCase();
  const entries = window.SCOOP_DOC_SEARCH.map(entry => ({
    entry,
    name: normalize(entry.name),
    aliases: entry.aliases.map(normalize),
    text: normalize([entry.name, entry.kind, entry.scope, entry.summary, ...entry.aliases].join(" ")),
  }));
  const batchSize = 50;
  let matches = [];

  function showBatch() {
    const start = results.childElementCount;
    const fragment = document.createDocumentFragment();
    for (const entry of matches.slice(start, start + batchSize)) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = entry.url;
      link.textContent = entry.name;
      const scope = document.createElement("small");
      scope.textContent = [entry.kind, entry.scope].filter(Boolean).join(" · ");
      item.append(link, scope);
      if (entry.summary) {
        const summary = document.createElement("p");
        summary.textContent = entry.summary;
        item.append(summary);
      }
      fragment.append(item);
    }
    results.append(fragment);
    more.hidden = results.childElementCount >= matches.length;
  }

  function search() {
    const raw = input.value.trim();
    const query = normalize(raw);
    const terms = query.split(/\s+/);
    results.replaceChildren();
    more.hidden = true;
    if (!query) {
      status.textContent = "";
      return;
    }
    // Preserve the compiler's ordering within each group of equally good hits.
    const groups = [[], [], [], [], []];
    for (const { entry, name, aliases, text } of entries) {
      if (!terms.every(term => text.includes(term))) continue;
      const rank = entry.name === raw ? 0 : name === query ? 1
        : aliases.includes(query) ? 2 : name.startsWith(query) ? 3 : 4;
      groups[rank].push(entry);
    }
    matches = groups.flat();
    status.textContent = matches.length ? "找到 " + matches.length + " 个结果"
      : "没有匹配的声明，试试更短的关键词。";
    showBatch();
  }

  input.value ||= new URLSearchParams(location.search).get("q") || "";
  input.addEventListener("input", search);
  input.form.addEventListener("submit", event => {
    if (location.protocol === "file:") return;
    event.preventDefault();
    const url = new URL(location.href);
    url.searchParams.set("q", input.value);
    history.replaceState(null, "", url);
    search();
  });
  more.addEventListener("click", showBatch);
  search();
})();
