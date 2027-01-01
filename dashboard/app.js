(function () {
  "use strict";

  const PALETTE = [
    "#58a6ff",
    "#3fb950",
    "#d29922",
    "#bc8cff",
    "#f78166",
    "#39c5cf",
    "#8b949e",
  ];

  let allRepos = [];
  let sortMode = "stars";

  function escapeText(value) {
    const div = document.createElement("div");
    div.textContent = value == null ? "" : String(value);
    return div.textContent;
  }

  function formatDate(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "—";
    return d.toISOString().slice(0, 10);
  }

  function renderLanguages(languages) {
    const container = document.getElementById("languages-list");
    container.textContent = "";
    if (!languages || !languages.length) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No language data available yet.";
      container.appendChild(p);
      return;
    }

    languages.slice(0, 8).forEach((item, idx) => {
      const row = document.createElement("div");
      row.className = "lang-row";

      const top = document.createElement("div");
      top.className = "lang-top";

      const name = document.createElement("span");
      name.textContent = escapeText(item.name);

      const stat = document.createElement("span");
      stat.className = "muted";
      stat.textContent = `${item.count} repos (${item.pct}%)`;

      top.appendChild(name);
      top.appendChild(stat);

      const bar = document.createElement("div");
      bar.className = "lang-bar";

      const fill = document.createElement("div");
      fill.className = "lang-fill";
      fill.style.width = `${Math.max(item.pct, 2)}%`;
      fill.style.backgroundColor = PALETTE[idx % PALETTE.length];

      bar.appendChild(fill);
      row.appendChild(top);
      row.appendChild(bar);
      container.appendChild(row);
    });
  }

  function renderCommits(commits) {
    const list = document.getElementById("commits-list");
    list.textContent = "";
    if (!commits || !commits.length) {
      const li = document.createElement("li");
      li.className = "muted";
      li.textContent = "No commits in the last 30 days.";
      list.appendChild(li);
      return;
    }

    commits.slice(0, 10).forEach((c) => {
      const li = document.createElement("li");
      li.className = "commit-item";

      const msg = document.createElement("a");
      msg.className = "commit-msg";
      msg.href = c.url || "#";
      msg.target = "_blank";
      msg.rel = "noopener noreferrer";
      msg.textContent = escapeText(c.message || "(no message)");

      const meta = document.createElement("span");
      meta.className = "commit-meta";
      meta.textContent = `${escapeText(c.repo)} · ${escapeText(c.sha)} · ${formatDate(c.date)}`;

      li.appendChild(msg);
      li.appendChild(meta);
      list.appendChild(li);
    });
  }

  function renderRepos() {
    const tbody = document.getElementById("repos-tbody");
    tbody.textContent = "";

    const sorted = [...allRepos].sort((a, b) => {
      if (sortMode === "updated") {
        return (b.updated_at || "").localeCompare(a.updated_at || "");
      }
      return (b.stars || 0) - (a.stars || 0) || (b.updated_at || "").localeCompare(a.updated_at || "");
    });

    if (!sorted.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5;
      td.className = "muted";
      td.textContent = "No public repositories found.";
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    sorted.forEach((repo) => {
      const tr = document.createElement("tr");

      const tdName = document.createElement("td");
      const link = document.createElement("a");
      link.href = repo.url || "#";
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = escapeText(repo.name);
      tdName.appendChild(link);

      const tdDesc = document.createElement("td");
      tdDesc.className = repo.description ? "" : "muted";
      tdDesc.textContent = repo.description ? escapeText(repo.description) : "—";

      const tdLang = document.createElement("td");
      tdLang.textContent = escapeText(repo.language || "—");

      const tdStars = document.createElement("td");
      tdStars.className = "num";
      tdStars.textContent = String(repo.stars || 0);

      const tdUpdated = document.createElement("td");
      tdUpdated.className = "num muted";
      tdUpdated.textContent = formatDate(repo.updated_at);

      tr.appendChild(tdName);
      tr.appendChild(tdDesc);
      tr.appendChild(tdLang);
      tr.appendChild(tdStars);
      tr.appendChild(tdUpdated);
      tbody.appendChild(tr);
    });
  }

  document.querySelectorAll(".sort-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      sortMode = btn.getAttribute("data-sort") || "stars";
      document.querySelectorAll(".sort-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderRepos();
    });
  });

  fetch("data/stats.json", { cache: "no-store" })
    .then((res) => {
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    })
    .then((data) => {
      const owner = data.owner || "SamiaaZahid";
      document.getElementById("owner-title").textContent = owner;
      document.getElementById("profile-link").href = `https://github.com/${encodeURIComponent(owner)}`;
      document.getElementById("updated-at").textContent = `Updated ${formatDate(data.generated_at)} UTC`;

      const totals = data.totals || {};
      document.getElementById("kpi-repos").textContent = String(totals.repos ?? 0);
      document.getElementById("kpi-stars").textContent = String(totals.stars ?? 0);
      document.getElementById("kpi-commits").textContent = String(totals.commits_30d ?? 0);
      document.getElementById("kpi-languages").textContent = String(totals.languages ?? 0);

      allRepos = Array.isArray(data.repos) ? data.repos : [];
      renderLanguages(data.languages);
      renderCommits(data.recent_commits);
      renderRepos();
    })
    .catch(() => {
      document.getElementById("updated-at").textContent = "stats.json not generated yet";
    });
})();
