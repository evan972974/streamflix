const ACCESS_CODE = "Selpb972!";

const state = {
  tab: "home",
  staticMode: location.hostname.endsWith("github.io") || location.protocol === "file:",
  allMovies: [],
  movies: [],
  animes: [],
  animeKindFilter: "",
  trending: [],
  newToday: [],
  categories: [],
  years: [],
  statusData: null,
  favorites: JSON.parse(localStorage.getItem("streamflix_favs") || "[]"),
  history: JSON.parse(localStorage.getItem("streamflix_history") || "[]"),
  customSources: JSON.parse(localStorage.getItem("streamflix_sources") || "[]"),
  readNotifs: JSON.parse(localStorage.getItem("streamflix_read_notifs") || "[]"),
  currentHero: null,
  currentPlayerMovie: null,
  searchQuery: "",
  selectedCategory: "",
  selectedYear: "",
  sortBy: "recent",
  lastUnreadCount: 0,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function showToast(msg, duration = 3500) {
  const toast = $("#toast");
  toast.textContent = msg;
  toast.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => toast.classList.add("hidden"), duration);
}

function isFav(id) {
  return state.favorites.includes(String(id));
}

function toggleFav(id) {
  const sid = String(id);
  if (isFav(sid)) {
    state.favorites = state.favorites.filter((x) => x !== sid);
  } else {
    state.favorites.push(sid);
  }
  localStorage.setItem("streamflix_favs", JSON.stringify(state.favorites));
  renderCurrentView();
  if (state.currentHero && String(state.currentHero.id) === sid) {
    $("#hero-list-btn").textContent = isFav(sid) ? "✓ Dans Ma Liste" : "+ Ma Liste";
  }
  if (state.currentPlayerMovie && String(state.currentPlayerMovie.id) === sid) {
    $("#player-fav-btn").textContent = isFav(sid) ? "✓ Dans Ma Liste" : "+ Ma Liste";
  }
}

function formatDate(iso) {
  if (!iso) return "Jamais";
  try {
    return new Date(iso).toLocaleString("fr-FR");
  } catch {
    return iso;
  }
}

async function apiJson(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function filterLocalMovies() {
  let list = [...state.allMovies];
  if (state.searchQuery) {
    const q = state.searchQuery.toLowerCase();
    list = list.filter(
      (m) =>
        (m.title || "").toLowerCase().includes(q) ||
        (m.synopsis || "").toLowerCase().includes(q) ||
        (m.category || "").toLowerCase().includes(q)
    );
  }
  if (state.selectedCategory && state.tab === "movies") {
    list = list.filter((m) => m.category === state.selectedCategory);
  }
  if (state.selectedYear && state.tab === "movies") {
    list = list.filter((m) => String(m.year) === String(state.selectedYear));
  }
  if (state.tab === "movies") {
    if (state.sortBy === "az") {
      list.sort((a, b) => (a.title || "").localeCompare(b.title || "", "fr"));
    } else if (state.sortBy === "za") {
      list.sort((a, b) => (b.title || "").localeCompare(a.title || "", "fr"));
    } else if (state.sortBy === "trending") {
      list.sort((a, b) => (b.is_trending || 0) - (a.is_trending || 0));
    }
  }
  state.movies = list;
  state.trending = list.filter((m) => m.is_trending);
}

async function loadCatalog() {
  if (!state.staticMode) {
    try {
      const params = new URLSearchParams();
      if (state.searchQuery) params.set("search", state.searchQuery);
      if (state.selectedCategory && state.tab === "movies") {
        params.set("category", state.selectedCategory);
      }
      const data = await apiJson(`/api/catalog?${params.toString()}`);
      state.movies = data.movies || [];
      if (!state.searchQuery && !state.selectedCategory) {
        state.allMovies = state.movies;
      }
      state.trending = data.trending || [];
      state.newToday = data.new_today || [];
      state.categories = data.categories || [];
    } catch {
      state.staticMode = true;
    }
  }

  if (state.staticMode) {
    if (!state.allMovies.length) {
      const data = await apiJson("./data/catalog.json");
      state.allMovies = data.movies || [];
      state.newToday = data.new_today || [];
      state.categories = data.categories || [];
    }
    filterLocalMovies();
  } else if (state.tab === "movies") {
    filterLocalMovies();
  }

  const select = $("#category-select");
  const currentVal = select.value;
  select.innerHTML = `<option value="">Tous les genres</option>`;
  state.categories.forEach((cat) => {
    const opt = document.createElement("option");
    opt.value = cat;
    opt.textContent = cat;
    select.appendChild(opt);
  });
  select.value = currentVal;

  const years = [...new Set((state.allMovies.length ? state.allMovies : state.movies).map((m) => m.year).filter(Boolean))].sort((a, b) => b.localeCompare(a));
  const yearSelect = $("#year-select");
  const currentYear = yearSelect.value;
  yearSelect.innerHTML = `<option value="">Toutes les années</option>`;
  years.forEach((y) => {
    const opt = document.createElement("option");
    opt.value = y;
    opt.textContent = y;
    yearSelect.appendChild(opt);
  });
  yearSelect.value = currentYear;

  updateHero();
  renderCurrentView();
}

function updateHero() {
  const pool = state.trending.length ? state.trending : state.movies;
  if (!pool.length) return;
  if (!state.currentHero || !pool.some((m) => m.id === state.currentHero.id)) {
    state.currentHero = pool[0];
  }
  const m = state.currentHero;
  $("#hero-backdrop").style.backgroundImage = `url('${m.backdrop_url || m.poster_url}')`;
  $("#hero-title").textContent = m.title;
  $("#hero-meta").textContent = [m.year, m.category].filter(Boolean).join(" • ");
  $("#hero-synopsis").textContent =
    m.synopsis || "Cliquez sur Lecture pour lancer la vidéo dans le lecteur intégré.";
  $("#hero-list-btn").textContent = isFav(m.id) ? "✓ Dans Ma Liste" : "+ Ma Liste";
}

function surpriseMe() {
  const source = state.allMovies.length ? state.allMovies : state.movies;
  if (!source.length) {
    showToast("Catalogue en cours de chargement...");
    return;
  }
  let candidates = source.filter((m) => m.iframe_url);
  if (!candidates.length) candidates = source;
  if (state.currentPlayerMovie && candidates.length > 1) {
    candidates = candidates.filter((m) => String(m.id) !== String(state.currentPlayerMovie.id));
  }
  const pick = candidates[Math.floor(Math.random() * candidates.length)];
  showToast(`🎲 Surprenez-moi : ${pick.title}`);
  openPlayer(pick.id);
}

function createMovieCard(m) {
  const card = document.createElement("div");
  card.className = "movie-card";
  card.innerHTML = `
    <img src="${m.poster_url || ""}" alt="${m.title}" loading="lazy" decoding="async" />
    <button class="card-fav-btn ${isFav(m.id) ? "active" : ""}" title="Ajouter à Ma Liste">
      ${isFav(m.id) ? "✓" : "+"}
    </button>
    <div class="movie-card-overlay">
      <div class="movie-card-meta">${[m.year, m.category].filter(Boolean).join(" · ")}</div>
      <div class="movie-card-title">${m.title}</div>
    </div>
  `;
  card.querySelector(".card-fav-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    toggleFav(m.id);
  });
  card.addEventListener("click", () => openPlayer(m.id));
  return card;
}

function renderRow(title, items) {
  if (!items.length) return null;
  const row = document.createElement("div");
  row.className = "category-row";
  row.innerHTML = `
    <h3 class="row-title">${title}</h3>
    <div class="row-carousel">
      <div class="row-track"></div>
    </div>
  `;
  const track = row.querySelector(".row-track");
  items.forEach((m) => track.appendChild(createMovieCard(m)));
  return row;
}

function renderCurrentView() {
  const hero = $("#hero-section");
  const filterBar = $("#filter-bar");
  const rows = $("#rows-container");
  const seriesSec = $("#series-section");
  const animesSec = $("#animes-section");

  rows.innerHTML = "";
  rows.classList.remove("with-top-pad");

  if (state.tab === "animes") {
    hero.classList.add("hidden");
    filterBar.classList.add("hidden");
    rows.classList.add("hidden");
    seriesSec.classList.add("hidden");
    animesSec.classList.remove("hidden");
    renderAnimes();
    return;
  }

  animesSec.classList.add("hidden");

  if (state.tab === "series") {
    hero.classList.add("hidden");
    filterBar.classList.add("hidden");
    rows.classList.add("hidden");
    seriesSec.classList.remove("hidden");
    return;
  }

  seriesSec.classList.add("hidden");
  rows.classList.remove("hidden");

  if (state.searchQuery) {
    hero.classList.add("hidden");
    filterBar.classList.add("hidden");
    rows.classList.add("with-top-pad");
    const heading = document.createElement("h2");
    heading.textContent = `Résultats pour "${state.searchQuery}" (${state.movies.length})`;
    rows.appendChild(heading);
    const grid = document.createElement("div");
    grid.className = "movies-grid";
    state.movies.forEach((m) => grid.appendChild(createMovieCard(m)));
    rows.appendChild(grid);
    return;
  }

  if (state.tab === "mylist") {
    hero.classList.add("hidden");
    filterBar.classList.add("hidden");
    rows.classList.add("with-top-pad");
    const source = state.allMovies.length ? state.allMovies : state.movies;
    const favMovies = source.filter((m) => isFav(m.id));
    const headerBar = document.createElement("div");
    headerBar.className = "mylist-header-bar";
    headerBar.innerHTML = `
      <h2>Ma Liste (${favMovies.length})</h2>
      <div class="mylist-actions">
        <button class="btn-small" id="export-favs-btn">Exporter</button>
        <button class="btn-small" id="import-favs-btn">Importer</button>
      </div>
    `;
    rows.appendChild(headerBar);

    headerBar.querySelector("#export-favs-btn").addEventListener("click", async () => {
      const code = btoa(JSON.stringify(state.favorites));
      try {
        await navigator.clipboard.writeText(code);
        showToast("Code de Ma Liste copié !");
      } catch {
        prompt("Copiez ce code :", code);
      }
    });

    headerBar.querySelector("#import-favs-btn").addEventListener("click", () => {
      const code = prompt("Collez le code exporté depuis votre autre appareil :");
      if (!code) return;
      try {
        const parsed = JSON.parse(atob(code.trim()));
        if (Array.isArray(parsed)) {
          state.favorites = [...new Set([...state.favorites, ...parsed.map(String)])];
          localStorage.setItem("streamflix_favs", JSON.stringify(state.favorites));
          renderCurrentView();
          showToast("Ma Liste importée !");
        }
      } catch {
        showToast("Code invalide.");
      }
    });

    if (!favMovies.length) {
      const empty = document.createElement("p");
      empty.style.color = "#b3b3b3";
      empty.style.marginTop = "16px";
      empty.textContent = "Ajoutez des films avec le bouton + pour les retrouver ici.";
      rows.appendChild(empty);
      return;
    }
    const grid = document.createElement("div");
    grid.className = "movies-grid";
    favMovies.forEach((m) => grid.appendChild(createMovieCard(m)));
    rows.appendChild(grid);
    return;
  }

  if (state.tab === "movies") {
    hero.classList.add("hidden");
    filterBar.classList.remove("hidden");
    const grid = document.createElement("div");
    grid.className = "movies-grid";
    state.movies.forEach((m) => grid.appendChild(createMovieCard(m)));
    rows.appendChild(grid);
    return;
  }

  hero.classList.remove("hidden");
  filterBar.classList.add("hidden");

  if (!state.movies.length) {
    const empty = document.createElement("p");
    empty.style.color = "#b3b3b3";
    empty.style.paddingTop = "40px";
    empty.textContent = "Synchronisation du catalogue en cours... Actualisez dans quelques secondes.";
    rows.appendChild(empty);
    return;
  }

  const allPool = state.allMovies.length ? state.allMovies : state.movies;
  if (state.history.length) {
    const historyMovies = state.history
      .map((id) => allPool.find((m) => String(m.id) === String(id)))
      .filter(Boolean);
    if (historyMovies.length) {
      const histRow = renderRow("Reprendre la lecture", historyMovies.slice(0, 12));
      if (histRow) {
        const titleEl = histRow.querySelector(".row-title");
        const wrap = document.createElement("div");
        wrap.className = "row-header-flex";
        titleEl.replaceWith(wrap);
        wrap.appendChild(titleEl);
        const clearBtn = document.createElement("button");
        clearBtn.className = "text-btn";
        clearBtn.textContent = "Effacer";
        clearBtn.addEventListener("click", () => {
          state.history = [];
          localStorage.setItem("streamflix_history", "[]");
          renderCurrentView();
        });
        wrap.appendChild(clearBtn);
        rows.appendChild(histRow);
      }
    }
  }

  if (state.newToday && state.newToday.length) {
    const newMovies = state.newToday
      .map((id) => allPool.find((m) => String(m.id) === String(id)))
      .filter(Boolean);
    const newRow = renderRow("Nouveautés du jour", newMovies.slice(0, 12));
    if (newRow) rows.appendChild(newRow);
  }

  const trendRow = renderRow("Tendances actuelles", state.trending.slice(0, 12));
  if (trendRow) rows.appendChild(trendRow);

  const byCat = {};
  state.movies.forEach((m) => {
    const cat = m.category || "Autres";
    if (!byCat[cat]) byCat[cat] = [];
    byCat[cat].push(m);
  });

  Object.entries(byCat)
    .sort((a, b) => b[1].length - a[1].length)
    .forEach(([cat, items]) => {
      const r = renderRow(cat, items.slice(0, 12));
      if (r) rows.appendChild(r);
    });
}

async function loadAnimes() {
  try {
    const data = await apiJson("./data/animes.json");
    state.animes = data.items || [];
    $("#animes-count-badge").textContent = state.animes.length;
    if (state.tab === "animes") renderAnimes();
  } catch {
    state.animes = [];
  }
}

function renderAnimes() {
  const grid = $("#animes-grid");
  if (!grid) return;
  grid.innerHTML = "";
  let list = [...state.animes];
  if (state.searchQuery) {
    const q = state.searchQuery.toLowerCase();
    list = list.filter((a) => (a.title || "").toLowerCase().includes(q));
  }
  if (state.animeKindFilter) {
    list = list.filter((a) => (a.kind || "").includes(state.animeKindFilter));
  }
  $("#animes-count-badge").textContent = list.length;

  list.slice(0, 120).forEach((a) => {
    const card = document.createElement("a");
    card.className = "movie-card";
    card.href = a.url;
    card.target = "_blank";
    card.rel = "noopener";
    card.style.textDecoration = "none";
    card.style.color = "#fff";
    card.innerHTML = `
      <img src="${a.poster_url || ""}" alt="${a.title}" loading="lazy" decoding="async" />
      <div class="movie-card-overlay">
        <div class="movie-card-meta">${a.kind}${(a.langs || []).length ? " · " + a.langs.join("/") : ""}</div>
        <div class="movie-card-title">${a.title}</div>
      </div>
    `;
    grid.appendChild(card);
  });
}

function setActivePlayerUrl(url, activeIdx = 0) {
  const iframe = $("#player-iframe");
  const loading = $("#player-loading");
  const extLink = $("#player-external-link");
  loading.classList.remove("hidden");
  iframe.src = url;
  iframe.onload = () => loading.classList.add("hidden");
  setTimeout(() => loading.classList.add("hidden"), 2500);
  extLink.href = url;
  extLink.classList.remove("hidden");
  $("#player-iphone-btn").href = url;
  $("#player-iphone-btn").classList.remove("hidden");
  $$(".player-switch-btn").forEach((b, i) => b.classList.toggle("active", i === activeIdx));
}

async function openPlayer(movieId) {
  const modal = $("#player-modal");
  const iframe = $("#player-iframe");
  const loading = $("#player-loading");
  const unavailable = $("#player-unavailable");
  const extLink = $("#player-external-link");

  modal.classList.remove("hidden");
  modal.scrollTop = 0;
  document.body.style.overflow = "hidden";
  iframe.src = "about:blank";
  loading.classList.remove("hidden");
  unavailable.classList.add("hidden");

  try {
    let m;
    let similar = [];
    if (state.staticMode) {
      const source = state.allMovies.length ? state.allMovies : state.movies;
      m = source.find((x) => String(x.id) === String(movieId));
      if (!m) throw new Error("Not found");
      similar = source.filter((x) => x.category === m.category && x.id !== m.id).slice(0, 12);
    } else {
      const data = await apiJson(`/api/movies/${movieId}`);
      m = data.movie;
      similar = data.similar || [];
    }

    state.currentPlayerMovie = m;
    state.history = [String(m.id), ...state.history.filter((x) => x !== String(m.id))].slice(0, 15);
    localStorage.setItem("streamflix_history", JSON.stringify(state.history));
    if (state.tab === "home") renderCurrentView();

    $("#player-title").textContent = m.title;
    $("#player-meta").textContent = [m.year, m.category].filter(Boolean).join(" • ");
    $("#player-synopsis").textContent = m.synopsis || "Aucun synopsis disponible.";
    $("#player-poster").src = m.poster_url || "";
    $("#player-poster").alt = m.title;
    $("#player-backdrop-img").style.backgroundImage = `url('${m.backdrop_url || m.poster_url || ""}')`;
    $("#player-fav-btn").textContent = isFav(m.id) ? "✓ Dans Ma Liste" : "+ Ma Liste";

    const players = (m.players && m.players.length)
      ? m.players
      : (m.iframe_url ? [{ name: "Lecteur 1", url: m.iframe_url }] : []);
    const switcher = $("#player-switcher");
    switcher.innerHTML = "";

    if (players.length) {
      switcher.classList.remove("hidden");
      players.forEach((p, idx) => {
        const btn = document.createElement("button");
        btn.className = `player-switch-btn ${idx === 0 ? "active" : ""}`;
        btn.textContent = p.name || `Lecteur ${idx + 1}`;
        btn.addEventListener("click", () => setActivePlayerUrl(p.url, idx));
        switcher.appendChild(btn);
      });
      setActivePlayerUrl(players[0].url, 0);
    } else {
      switcher.classList.add("hidden");
      loading.classList.add("hidden");
      unavailable.classList.remove("hidden");
      extLink.classList.add("hidden");
      $("#player-iphone-btn").classList.add("hidden");
    }

    const simGrid = $("#similar-grid");
    simGrid.innerHTML = "";
    similar.forEach((s) => simGrid.appendChild(createMovieCard(s)));
  } catch {
    loading.classList.add("hidden");
    unavailable.classList.remove("hidden");
    showToast("Erreur lors du chargement de la vidéo.");
  }
}

function closePlayer() {
  $("#player-modal").classList.add("hidden");
  $("#player-iframe").src = "about:blank";
  document.body.style.overflow = "";
}

async function fetchStatusFile() {
  if (!state.statusData) {
    state.statusData = await apiJson("./data/status.json");
  }
  return state.statusData;
}

async function loadNotifications() {
  let notifications = [];
  let unread = 0;

  if (state.staticMode) {
    try {
      const st = await fetchStatusFile();
      notifications = (st.notifications || []).map((n) => ({
        ...n,
        is_read: n.is_read || state.readNotifs.includes(n.id),
      }));
      unread = notifications.filter((n) => !n.is_read).length;
    } catch {
      notifications = [];
    }
  } else {
    const data = await apiJson("/api/notifications");
    notifications = data.notifications || [];
    unread = data.unread || 0;
  }

  const badge = $("#notif-badge");
  const list = $("#notif-list");

  if (unread > 0) {
    badge.textContent = unread;
    badge.classList.remove("hidden");
    const latest = notifications[0];
    if (latest && (latest.type === "link_changed" || latest.type === "domain_error")) {
      $("#alert-banner-text").textContent = `${latest.title} — ${latest.message}`;
      $("#alert-banner").classList.remove("hidden");
    }
    if (
      unread > state.lastUnreadCount &&
      "Notification" in window &&
      Notification.permission === "granted" &&
      latest
    ) {
      new Notification(latest.title, { body: latest.message });
    }
  } else {
    badge.classList.add("hidden");
  }
  state.lastUnreadCount = unread;

  list.innerHTML = "";
  if (!notifications.length) {
    list.innerHTML = `<div class="notif-item"><div class="notif-item-msg">Aucune notification pour le moment.</div></div>`;
    return;
  }

  notifications.forEach((n) => {
    const item = document.createElement("div");
    item.className = `notif-item ${n.is_read ? "" : "unread"}`;
    item.innerHTML = `
      <div class="notif-item-title">
        <span>${n.title}</span>
        <small style="color:#888">${formatDate(n.created_at)}</small>
      </div>
      <div class="notif-item-msg">${n.message}</div>
    `;
    item.addEventListener("click", async () => {
      if (state.staticMode) {
        if (!state.readNotifs.includes(n.id)) state.readNotifs.push(n.id);
        localStorage.setItem("streamflix_read_notifs", JSON.stringify(state.readNotifs));
      } else {
        await apiJson("/api/notifications/read", {
          method: "POST",
          body: JSON.stringify({ id: n.id }),
        });
      }
      loadNotifications();
      if (n.type === "link_changed" || n.type === "domain_error") {
        openSettingsModal();
      }
    });
    list.appendChild(item);
  });
}

async function loadSettingsAndStatus() {
  let s;
  let sync = { running: false };

  if (state.staticMode) {
    s = await fetchStatusFile();
    $("#static-mode-banner").classList.remove("hidden");
    $("#local-sync-actions").classList.add("hidden");
    $("#save-settings-btn").classList.add("hidden");
  } else {
    const data = await apiJson("/api/settings");
    s = data.settings;
    sync = data.sync_state;
  }

  const pill = $("#link-status-pill");
  pill.classList.toggle("error", s.last_status === "error" || s.last_status === "token_not_found");
  $("#status-token-text").textContent = s.current_token ? `/${s.current_token}` : "hors ligne";

  $("#cfg-active-url").textContent = `${s.source_base_url}/${s.current_token}/home/farwov`;
  $("#cfg-last-check").textContent = formatDate(s.last_checked_at);
  $("#cfg-last-sync").textContent = formatDate(s.last_sync_at);

  $("#input-base-url").value = s.source_base_url || "";
  $("#input-token").value = s.current_token || "";
  $("#input-series-url").value = s.series_source_url || "";
  $("#input-webhook").value = s.webhook_url || "";
  $("#input-interval").value = s.check_interval_hours || "24";

  if (s.series_source_url) {
    $("#quick-series-url").value = s.series_source_url;
    $("#series-status-note").textContent = `Source Séries configurée : ${s.series_source_url}`;
  } else {
    $("#series-status-note").textContent = "Aucune source séries configurée pour l'instant.";
  }

  const prog = $("#sync-progress");
  if (sync.running) {
    prog.classList.remove("hidden");
    prog.textContent = `Synchronisation (${sync.stage}) : ${sync.processed}/${sync.total || "?"}...`;
  } else {
    prog.classList.add("hidden");
  }
}

function renderCustomSources() {
  const list = $("#custom-sources-list");
  if (!list) return;
  list.innerHTML = "";
  if (!state.customSources.length) {
    list.innerHTML = `<div style="color:var(--text-muted);font-size:0.82rem;">Aucun site personnalisé ajouté.</div>`;
    return;
  }
  state.customSources.forEach((src, idx) => {
    const row = document.createElement("div");
    row.className = "custom-source-item";
    row.innerHTML = `
      <div>
        <strong>${src.name}</strong> <span class="badge-soon">${src.type}</span><br/>
        <a href="${src.url}" target="_blank" rel="noopener">${src.url}</a>
      </div>
      <div style="display:flex;gap:6px;">
        <button type="button" class="btn-small cs-edit-btn">Modifier</button>
        <button type="button" class="btn-small cs-del-btn">✕</button>
      </div>
    `;
    row.querySelector(".cs-edit-btn").addEventListener("click", () => {
      const nextUrl = prompt(`Nouvelle adresse pour ${src.name} :`, src.url);
      if (!nextUrl) return;
      state.customSources[idx].url = nextUrl.trim();
      localStorage.setItem("streamflix_sources", JSON.stringify(state.customSources));
      renderCustomSources();
      showToast("Lien mis à jour !");
    });
    row.querySelector(".cs-del-btn").addEventListener("click", () => {
      state.customSources.splice(idx, 1);
      localStorage.setItem("streamflix_sources", JSON.stringify(state.customSources));
      renderCustomSources();
    });
    list.appendChild(row);
  });
}

function openSettingsModal() {
  loadSettingsAndStatus();
  renderCustomSources();
  $("#settings-modal").classList.remove("hidden");
}

function closeSettingsModal() {
  $("#settings-modal").classList.add("hidden");
}

function setActiveTab(tab) {
  state.tab = tab;
  $$(".nav-link").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".mobile-nav-btn[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  renderCurrentView();
}

function bindEvents() {
  window.addEventListener("scroll", () => {
    $("#navbar").classList.toggle("scrolled", window.scrollY > 20);
  });

  $$(".nav-link, .mobile-nav-btn[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => setActiveTab(btn.dataset.tab));
  });

  $("#logo-btn").addEventListener("click", (e) => {
    e.preventDefault();
    state.searchQuery = "";
    $("#search-input").value = "";
    setActiveTab("home");
    loadCatalog();
  });

  $("#nav-surprise-btn").addEventListener("click", surpriseMe);
  $("#hero-surprise-btn").addEventListener("click", surpriseMe);
  $("#mobile-surprise-btn").addEventListener("click", surpriseMe);
  $("#player-surprise-btn").addEventListener("click", surpriseMe);

  let searchTimer;
  $("#search-input").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.searchQuery = e.target.value.trim();
      loadCatalog();
    }, 250);
  });

  $("#category-select").addEventListener("change", (e) => {
    state.selectedCategory = e.target.value;
    loadCatalog();
  });

  $("#year-select").addEventListener("change", (e) => {
    state.selectedYear = e.target.value;
    loadCatalog();
  });

  $("#sort-select").addEventListener("change", (e) => {
    state.sortBy = e.target.value;
    loadCatalog();
  });

  $("#anime-kind-select").addEventListener("change", (e) => {
    state.animeKindFilter = e.target.value;
    renderAnimes();
  });

  $("#lock-app-btn").addEventListener("click", () => {
    localStorage.removeItem("streamflix_unlocked");
    $("#lock-code-input").value = "";
    $("#lock-error").classList.add("hidden");
    $("#lock-screen").classList.remove("hidden");
  });

  $("#hero-play-btn").addEventListener("click", () => {
    if (state.currentHero) openPlayer(state.currentHero.id);
  });

  $("#hero-list-btn").addEventListener("click", () => {
    if (state.currentHero) toggleFav(state.currentHero.id);
  });

  $("#player-close-btn").addEventListener("click", closePlayer);
  $("#player-share-btn").addEventListener("click", async () => {
    if (!state.currentPlayerMovie) return;
    const shareUrl = `${location.origin}${location.pathname}?film=${state.currentPlayerMovie.id}`;
    try {
      await navigator.clipboard.writeText(shareUrl);
      showToast("Lien du film copié !");
    } catch {
      prompt("Copiez ce lien :", shareUrl);
    }
  });
  $("#player-fav-btn").addEventListener("click", () => {
    if (state.currentPlayerMovie) toggleFav(state.currentPlayerMovie.id);
  });

  $("#player-fullscreen-btn").addEventListener("click", () => {
    const stage = $("#player-stage");
    if (document.fullscreenElement) {
      document.exitFullscreen();
    } else if (stage.requestFullscreen) {
      stage.requestFullscreen();
    }
  });

  $("#notif-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    $("#notif-dropdown").classList.toggle("hidden");
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".notif-wrapper")) {
      $("#notif-dropdown").classList.add("hidden");
    }
  });

  $("#mark-all-read-btn").addEventListener("click", async () => {
    if (state.staticMode) {
      const st = await fetchStatusFile();
      state.readNotifs = (st.notifications || []).map((n) => n.id);
      localStorage.setItem("streamflix_read_notifs", JSON.stringify(state.readNotifs));
    } else {
      await apiJson("/api/notifications/read", {
        method: "POST",
        body: JSON.stringify({}),
      });
    }
    $("#alert-banner").classList.add("hidden");
    loadNotifications();
  });

  $("#alert-verify-btn").addEventListener("click", openSettingsModal);
  $("#alert-close-btn").addEventListener("click", () => $("#alert-banner").classList.add("hidden"));

  $("#settings-btn").addEventListener("click", openSettingsModal);
  $("#link-status-pill").addEventListener("click", openSettingsModal);
  $("#settings-close-btn").addEventListener("click", closeSettingsModal);

  $("#cs-add-btn").addEventListener("click", () => {
    const name = $("#cs-name").value.trim();
    const url = $("#cs-url").value.trim();
    const type = $("#cs-type").value;
    if (!name || !url) {
      showToast("Entrez un nom et une adresse URL.");
      return;
    }
    state.customSources.push({ name, url, type });
    localStorage.setItem("streamflix_sources", JSON.stringify(state.customSources));
    $("#cs-name").value = "";
    $("#cs-url").value = "";
    renderCustomSources();
    showToast("Site ajouté !");
  });

  $("#check-link-btn").addEventListener("click", async () => {
    showToast("Vérification du lien en cours...");
    const res = await apiJson("/api/sync/check-link", { method: "POST" });
    await loadSettingsAndStatus();
    await loadNotifications();
    if (res.ok) {
      showToast(res.changed ? `Nouveau jeton détecté : ${res.token}` : `Lien valide (/${res.token})`);
    } else {
      showToast(`Erreur : ${res.error}`);
    }
  });

  $("#sync-now-btn").addEventListener("click", async () => {
    const res = await apiJson("/api/sync/run", { method: "POST" });
    showToast(res.message || "Synchronisation lancée.");
    const poll = setInterval(async () => {
      const status = await apiJson("/api/sync/status");
      await loadSettingsAndStatus();
      if (!status.sync_state.running) {
        clearInterval(poll);
        await loadCatalog();
        await loadNotifications();
        showToast("Catalogue mis à jour !");
      }
    }, 2000);
  });

  $("#settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (state.staticMode) return;
    await apiJson("/api/settings", {
      method: "POST",
      body: JSON.stringify({
        source_base_url: $("#input-base-url").value,
        current_token: $("#input-token").value,
        series_source_url: $("#input-series-url").value,
        webhook_url: $("#input-webhook").value,
        check_interval_hours: $("#input-interval").value,
      }),
    });
    await loadSettingsAndStatus();
    showToast("Paramètres enregistrés !");
    closeSettingsModal();
  });

  $("#quick-series-save").addEventListener("click", async () => {
    const url = $("#quick-series-url").value.trim();
    if (state.staticMode) {
      showToast("Sur GitHub Pages, ajoutez ce lien dans config.json sur votre dépôt GitHub.");
      return;
    }
    await apiJson("/api/settings", {
      method: "POST",
      body: JSON.stringify({ series_source_url: url }),
    });
    await loadSettingsAndStatus();
    showToast("Lien Séries enregistré !");
  });

  $("#test-webhook-btn").addEventListener("click", async () => {
    if (state.staticMode) {
      showToast("Ajoutez votre WEBHOOK_URL dans GitHub > Settings > Secrets > Actions.");
      return;
    }
    await apiJson("/api/settings", {
      method: "POST",
      body: JSON.stringify({ webhook_url: $("#input-webhook").value }),
    });
    const res = await apiJson("/api/notifications/test-webhook", { method: "POST" });
    showToast(res.message);
  });

  $("#enable-browser-notif-btn").addEventListener("click", async () => {
    if (!("Notification" in window)) {
      showToast("Notifications bureau non supportées sur ce navigateur.");
      return;
    }
    const perm = await Notification.requestPermission();
    showToast(perm === "granted" ? "Notifications navigateur activées !" : "Permission refusée.");
  });
}

function setupLockScreen() {
  const lockScreen = $("#lock-screen");
  const lockForm = $("#lock-form");
  const lockInput = $("#lock-code-input");
  const lockError = $("#lock-error");
  const eyeBtn = $("#lock-eye-btn");

  if (localStorage.getItem("streamflix_unlocked") === ACCESS_CODE) {
    lockScreen.classList.add("hidden");
    return;
  }

  eyeBtn.addEventListener("click", () => {
    lockInput.type = lockInput.type === "password" ? "text" : "password";
  });

  lockForm.addEventListener("submit", (e) => {
    e.preventDefault();
    if (lockInput.value.trim() === ACCESS_CODE) {
      localStorage.setItem("streamflix_unlocked", ACCESS_CODE);
      lockError.classList.add("hidden");
      lockScreen.classList.add("hidden");
    } else {
      lockError.classList.remove("hidden");
      lockInput.focus();
      lockInput.select();
    }
  });
}

async function init() {
  setupLockScreen();
  bindEvents();
  await loadCatalog();
  await Promise.all([loadAnimes(), loadNotifications(), loadSettingsAndStatus()]);

  const filmParam = new URLSearchParams(location.search).get("film");
  if (filmParam) {
    openPlayer(filmParam);
  }

  if (!state.staticMode) {
    setInterval(async () => {
      await loadNotifications();
      const status = await apiJson("/api/sync/status");
      if (status.sync_state.running || state.movies.length === 0) {
        await loadCatalog();
        await loadSettingsAndStatus();
      }
    }, 15000);
  }
}

init();
