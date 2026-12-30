"use strict";
const $ = (id) => document.getElementById(id);
const icons = {
  inbox: "M3 13 6 5h12l3 8v6H3zM3 13h5l2 3h4l2-3h5",
  mail: "M3 5h18v14H3zM3 6l9 7 9-7",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6",
  clip: "M8 13l8-8a3 3 0 0 1 4 4L10 19a5 5 0 0 1-7-7l10-10M16 9l-7 7a1.4 1.4 0 0 1-2-2l7-7",
  alert: "M12 3 22 20H2zM12 9v4m0 3v.4",
  refresh: "M20 9a8 8 0 1 0 0 6M20 4v5h-5",
  menu: "M3 5h18M3 12h18M3 19h18",
  gear: "M10 3h4l1 2 2 1 2-.5 2 3-1.5 2v3l1.5 2-2 3-2-.5-2 1-1 2h-4l-1-2-2-1-2 .5-2-3 1.5-2v-3L3 8.5l2-3L7 6l2-1zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
  moon: "M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11Z",
  sun: "M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  sort: "M4 6h11M4 11h8M4 16h5M18 5v14m-3-3 3 3 3-3",
  copy: "M9 8h11v13H9zM5 16H4V3h11v2",
  folder: "M3 5h7l2 3h9v11H3z",
  shield: "M12 2 3 6v5q0 7 9 11 9-4 9-11V6ZM8 12l3 3 5-6",
  calendar: "M3 6h18v15H3zM7 3v5m10-5v5M3 11h18",
  close: "M6 6l12 12M18 6 6 18",
  down: "M6 9l6 6 6-6",
  up: "M6 15l6-6 6 6",
  right: "M9 6l6 6-6 6",
  left: "M15 6l-6 6 6 6",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", icons[name]);
  svg.append(path);
  return svg;
}
document
  .querySelectorAll("[data-icon]")
  .forEach((n) => n.prepend(icon(n.dataset.icon)));

// Values from Lark are always rendered as text, including subjects and decoded HTML.
function el(tag, cls = "", text = "") {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  n.textContent = text;
  return n;
}
function text(id, value) {
  $(id).textContent = value;
}
function wrap(cls, ...children) {
  const n = el("div", cls);
  n.append(...children);
  return n;
}
function empty(name, title, note) {
  const i = el("i");
  i.append(icon(name));
  return wrap("empty", i, el("strong", "", title), el("span", "", note));
}
function avatar(name, index) {
  return el(
    "span",
    "avatar v" + (index % 6),
    Array.from(name || "?")[0].toUpperCase(),
  );
}
function formatDate(ms, full = false) {
  if (!ms) return "时间未知";
  const d = new Date(ms),
    pad = (n) => String(n).padStart(2, "0");
  const time = pad(d.getHours()) + ":" + pad(d.getMinutes());
  if (!full && d.toDateString() === new Date().toDateString()) return time;
  return (
    (full ? d.getFullYear() + "-" : "") +
    pad(d.getMonth() + 1) +
    "-" +
    pad(d.getDate()) +
    " " +
    time
  );
}
function sender(s) {
  return (s || "发件人未知").split(" <")[0];
}
function fileSize(n) {
  if (n == null || !Number.isFinite(+n)) return "大小未知";
  if (n < 1024) return n + " B";
  return n < 1048576
    ? Math.ceil(n / 1024) + " KB"
    : (n / 1048576).toFixed(1) + " MB";
}
const labels = {
  all: "全部收件箱",
  unread: "未读邮件",
  files: "带附件的邮件",
  issues: "异常邮箱",
};
let state = { info: {}, rows: [], members: [], detail: {} },
  shown = [],
  category = "all",
  expanded = "",
  ascending = false,
  version = 0;
let timer;
function notify(msg) {
  text("toast", msg);
  $("toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("toast").hidden = true), 3500);
}
function pane(name) {
  document.body.dataset.pane = name;
}
const root = document.documentElement;
const preference = matchMedia("(prefers-color-scheme: dark)");
function theme(dark) {
  root.classList.toggle("dark", dark);
  $("theme").replaceChildren(icon(dark ? "sun" : "moon"));
}
theme(preference.matches);
preference.addEventListener("change", (e) => theme(e.matches));
$("theme").onclick = () => theme(!root.classList.contains("dark"));

let access =
  location.hash.slice(1) || sessionStorage.getItem("local-access") || "";
if (location.hash) history.replaceState(null, "", location.pathname);
function headers() {
  return { "X-Mail-Hub": "web", "X-Local-Key": access };
}
async function command(...args) {
  try {
    const res = await fetch("/api/command", {
      method: "POST",
      headers: { ...headers(), "Content-Type": "application/json" },
      body: JSON.stringify(args),
      cache: "no-store",
      redirect: "error",
    });
    if (!res.ok) throw new Error();
    return true;
  } catch {
    const note = "操作未完成，请检查服务连接及邮箱权限";
    if ($("prefs").open) text("formStatus", note);
    else notify(note);
    return false;
  }
}
function hideData() {
  state = { info: {}, rows: [], members: [], detail: {} };
  shown = [];
  version = 0;
  expanded = "";
  for (const id of [
    "members",
    "messages",
    "reader",
    "testResults",
    "stats",
    "range",
    "recent",
    "boxTitle",
    "formStatus",
  ])
    $(id).replaceChildren();
  $("address").replaceChildren(new Option("全部邮箱", ""));
  $("config").reset();
  $("prefs").close();
  $("signal").className = "warn";
  for (const id of [
    "prev",
    "next",
    "copy",
    "more",
    "refresh",
    "membersRefresh",
  ])
    $(id).disabled = true;
}
async function watch() {
  while (true) {
    try {
      const r = await fetch("/api/state?since=" + version, {
        headers: headers(),
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(25000),
      });
      if (r.status === 401) {
        hideData();
        text("status", "等待本机验证");
        sessionStorage.removeItem("local-access");
        if (access)
          text("lockError", "链接已失效，请使用当前启动终端中的链接。");
        access = "";
        $("lock").showModal();
        return;
      }
      if (!r.ok) throw new Error();
      const patch = await r.json();
      if (access) sessionStorage.setItem("local-access", access);
      if (patch.version !== version) apply(patch);
      version = patch.version;
    } catch {
      hideData();
      text("status", "本机服务未连接，正在重试…");
      await new Promise((resolve) => setTimeout(resolve, 2500));
    }
  }
}
$("lock").oncancel = (e) => e.preventDefault();
$("unlock").onsubmit = (e) => {
  e.preventDefault();
  const input = $("link").value.trim().split("#").at(-1);
  if (!/^[\w-]{32}$/.test(input)) {
    text("lockError", "请粘贴完整链接。");
    return;
  }
  access = input;
  $("link").value = "";
  $("lock").close();
  watch();
};
function apply(patch) {
  const previous = state.info;
  Object.assign(state, patch);
  const { info, config, demo } = state;
  if (patch.config) {
    $("appId").value = config.app_id;
    $("allow").value = config.allow.join(", ");
    $("cache").checked = config.cache;
    $("interval").value = config.interval;
    $("remember").checked = config.remember;
    $("rememberHint").hidden = !config.remember;
    $("forget").disabled = !config.remember;
  }
  if ("demo" in patch) {
    $("mode").hidden = !demo;
    $("fields").disabled = demo;
    $("notice").textContent = demo
      ? "演示模式使用虚构数据。去掉 --demo 参数重新启动即可连接真实邮箱。"
      : "Lark 国际版 · 仅查看应用授权的企业邮箱";
    $("test").hidden = $("save").hidden = demo;
  }
  if (patch.settingsOpen === true) openSettings();
  if (patch.settingsOpen === false) {
    $("prefs").close();
    $("secret").value = "";
  }
  if (previous.box !== info.box || previous.folder !== info.folder) {
    if (info.box) category = "all";
    clearFilters();
  }
  if (patch.info) {
    const pending = !!info.busy;
    $("refresh").disabled = $("membersRefresh").disabled = !info.connected;
    $("test").disabled = $("save").disabled = pending;
    $("stop").hidden = $("cancelTask").hidden = !info.cancellable;
    $("secret").placeholder = info.connected
      ? "留空沿用当前应用凭证"
      : "输入 App Secret";
    text("formStatus", [info.report, info.status].filter(Boolean).join(" · "));
    text("testResults", (info.test || []).join("\n"));
    text("status", [info.status, info.progress].filter(Boolean).join("  "));
    $("signal").className =
      !info.connected || /异常|失败/.test(info.status) ? "warn" : "";
    text(
      "stats",
      `成员 ${info.people}　可访问 ${info.ok}　异常 ${info.bad}　已加载 ${info.count} 封`,
    );
    text("recent", "最近同步　" + info.last);
  }
  if (patch.members) {
    const old = $("address").value;
    const boxes = state.members
      .filter((m) => m.eligible)
      .map((m) => new Option(m.name + " · " + m.box, m.box));
    $("address").replaceChildren(new Option("全部邮箱", ""), ...boxes);
    if (boxes.some((b) => b.value === old)) $("address").value = old;
  }
  if (
    patch.members ||
    previous.box !== info.box ||
    previous.folder !== info.folder
  )
    renderMembers();
  if (
    patch.rows ||
    patch.members ||
    patch.detail ||
    previous.busy !== info.busy ||
    previous.more !== info.more ||
    previous.box !== info.box ||
    previous.folder !== info.folder
  )
    renderList();
  if (patch.detail) {
    renderDetail();
    if (!patch.detail.mid && document.body.dataset.pane === "read")
      pane("list");
  }
}
function clearFilters() {
  $("query").value = $("address").value = "";
  $("date").value = "0";
  $("messages").scrollTop = 0;
}
async function choose(box = "", folder = "INBOX", tab = "all") {
  if (!state.info.connected) {
    openSettings();
    return;
  }
  if (!(await command("view", box, folder))) return;
  category = tab;
  clearFilters();
  pane("list");
  renderList();
  renderDetail();
}
$("nav")
  .querySelectorAll("button")
  .forEach((b) => (b.onclick = () => choose("", "INBOX", b.dataset.nav)));
$("menu").onclick = () =>
  pane(document.body.dataset.pane === "members" ? "list" : "members");
$("back").onclick = () => pane("list");
$("refresh").onclick = () => command("all");
$("membersRefresh").onclick = () => command("members");
$("single").onclick = () => command("current");
$("stop").onclick = $("cancelTask").onclick = () => command("cancel");
$("more").onclick = () => command("more", $("address").value);
$("sort").onclick = () => {
  ascending = !ascending;
  $("sort").classList.toggle("asc", ascending);
  $("sort").title = ascending ? "最早在前，点击切换" : "最新在前，点击切换";
  $("sort").setAttribute("aria-label", $("sort").title);
  renderList();
  $("messages").scrollTop = 0;
};
function renderMembers() {
  const list = $("members"),
    query = $("findMember").value.trim().toLowerCase();
  const fragment = document.createDocumentFragment();
  const { members, info } = state;
  text("people", members.length);
  members.forEach((m, i) => {
    if (!(m.name + m.box).toLowerCase().includes(query)) return;
    const active = m.box && m.box === info.box;
    const name = avatar(m.name, i);
    name.append(
      el("i", "dot " + (m.bad ? "bad" : m.state === "正常" ? "good" : "")),
    );
    const button = el("button", "member" + (active ? " active" : ""));
    button.disabled = !m.eligible;
    button.title = [m.name, m.box, m.state].filter(Boolean).join(" · ");
    button.append(
      name,
      wrap(
        "person",
        el("span", "", m.name),
        el("small", "", ["正常", "待验证"].includes(m.state) ? m.box : m.state),
      ),
    );
    if (m.unread > 0) button.append(el("b", "count", m.unread));
    button.onclick = () => choose(m.box);
    const row = wrap("memberRow", button);
    const open = m.eligible && expanded === m.box;
    if (m.eligible) {
      const arrow = el("button", "expand square");
      arrow.title = (open ? "收起" : "展开") + "文件夹";
      arrow.setAttribute("aria-label", arrow.title + " " + m.name);
      arrow.setAttribute("aria-expanded", String(open));
      arrow.append(icon(open ? "down" : "right"));
      arrow.onclick = () => {
        expanded = open ? "" : m.box;
        renderMembers();
        if (expanded) command("folders", m.box);
      };
      row.append(arrow);
    }
    fragment.append(row);
    if (open) {
      for (const f of m.folders) {
        const folder = el(
          "button",
          "folder" + (active && info.folder === f.id ? " active" : ""),
        );
        folder.append(
          icon(f.id === "INBOX" ? "inbox" : "folder"),
          el("span", "", f.name),
        );
        if (f.unread > 0) folder.append(el("b", "count", f.unread));
        folder.title =
          (f.kind === 1 ? "系统文件夹" : "自建文件夹") + " · " + f.name;
        folder.onclick = () => choose(m.box, f.id);
        fragment.append(folder);
      }
    }
  });
  list.replaceChildren(fragment);
  if (!list.childElementCount)
    list.append(
      empty(
        "search",
        query ? "没有匹配成员" : "暂无成员",
        info.connected ? "请检查通讯录授权" : "请先连接邮箱",
      ),
    );
}
$("findMember").oninput = renderMembers;
function filterRows(rows, query, days, box, tab, reverse) {
  const since = new Date();
  since.setHours(0, 0, 0, 0);
  since.setDate(since.getDate() + 1 - days);
  const matches = rows.filter(
    (m) =>
      (!box || m.box === box) &&
      (!days || m.date >= +since) &&
      (tab !== "files" || m.files) &&
      (tab !== "unread" || m.unread === true) &&
      [m.sender, m.subject, m.box]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  return reverse ? matches.reverse() : matches;
}
function selected(m) {
  return m.mid === state.detail.mid && m.box === state.detail.box;
}
function openMessage(m) {
  if (!m) return;
  pane("read");
  command("read", m.box, m.mid).then((ok) => {
    if (!ok) pane("list");
  });
}
let rendered = 0;
function appendRows(fragment, count) {
  const limit = Math.min(shown.length, rendered + count);
  for (const m of shown.slice(rendered, limit)) {
    const row = el(
      "button",
      "letter" + (selected(m) ? " selected" : "") + (m.unread ? " unread" : ""),
    );
    const bottom = wrap("boxLine", icon("mail"), el("span", "", m.box));
    if (m.files) {
      const file = icon("clip");
      file.classList.add("clip");
      bottom.append(file);
    }
    row.title = m.subject;
    row.append(
      wrap(
        "row",
        el("span", "from", sender(m.sender)),
        el("time", "time", formatDate(m.date)),
      ),
      el("span", "subject", m.subject),
      bottom,
    );
    row.onclick = () => openMessage(m);
    fragment.append(row);
  }

  rendered = limit;
}
$("messages").onscroll = () => {
  const list = $("messages");
  if (
    rendered < shown.length &&
    list.scrollHeight - list.scrollTop - list.clientHeight < 700
  ) {
    const fragment = document.createDocumentFragment();
    appendRows(fragment, 60);
    list.append(fragment);
  }
};
function renderList() {
  const { info, rows, members } = state;
  const issues = category === "issues";
  const current = members.find((m) => info.box && m.box === info.box);
  const folder = current?.folders.find((f) => f.id === info.folder);
  text("listTitle", info.box ? folder?.name || "收件箱" : labels[category]);
  text("boxTitle", info.box || "");
  $("boxTitle").hidden = $("single").hidden = !info.box;
  $("selectBox").hidden = !!info.box;
  $("filters").hidden = issues;
  $("more").hidden = issues;
  $("nav")
    .querySelectorAll("button")
    .forEach((b) =>
      b.classList.toggle("active", !info.box && category === b.dataset.nav),
    );
  text("badCount", info.bad || "");
  text("allCount", info.box ? "" : rows.length);
  text(
    "unreadCount",
    info.box ? "" : rows.filter((m) => m.unread).length || "",
  );
  const container = $("messages"),
    fragment = document.createDocumentFragment();
  const box = $("address").value;
  if (issues) {
    shown = [];
    const filtered = members.filter(
      (m) =>
        m.bad &&
        (m.name + " " + m.box + " " + m.state)
          .toLowerCase()
          .includes($("query").value.toLowerCase()),
    );
    for (const m of filtered) {
      const issue = wrap(
        "issue",
        el("strong", "", m.name),
        el("div", "ellipsis", m.box || "未分配地址"),
        el("small", "", m.state),
      );
      fragment.append(issue);
    }
    text("listCount", filtered.length);
    text("range", "");
  } else {
    shown = filterRows(
      rows,
      $("query").value,
      Number($("date").value),
      box,
      category,
      ascending,
    );
    text("listCount", shown.length);
    const start = shown[ascending ? 0 : shown.length - 1],
      end = shown[ascending ? shown.length - 1 : 0];
    text(
      "range",
      shown.length
        ? "当前范围　" + formatDate(start.date) + " – " + formatDate(end.date)
        : "",
    );
    rendered = 0;
    appendRows(
      fragment,
      Math.max(60, Math.ceil(container.scrollTop / 80) + 60),
    );
    const more = box ? info.moreBoxes?.includes(box) : info.more;
    $("more").disabled = !more || info.busy;
    $("more").replaceChildren(
      icon("down"),
      document.createTextNode(more ? "加载更多" : "当前没有下一页"),
    );
  }
  container.replaceChildren(fragment);
  if (!container.childElementCount)
    container.append(
      empty(
        issues ? "shield" : "inbox",
        issues ? "未发现匹配的异常" : "没有匹配邮件",
        info.busy ? "正在同步…" : "可调整筛选条件或刷新",
      ),
    );
  const index = shown.findIndex(selected);
  $("prev").disabled = index <= 0;
  $("next").disabled = index < 0 || index + 1 >= shown.length;
}
function adjacent(step) {
  const index = shown.findIndex(selected) + step;
  if (index < 0 || index >= shown.length) return;
  const list = $("messages");
  if (index >= rendered) appendRows(list, 60);
  list.children[index].scrollIntoView({ block: "nearest" });
  openMessage(shown[index]);
}
$("prev").onclick = () => adjacent(-1);
$("next").onclick = () => adjacent(1);
for (const id of ["query", "date", "address"])
  $(id).oninput = () => {
    renderList();
    $("messages").scrollTop = 0;
    pane("list");
  };
function renderDetail() {
  const d = state.detail,
    r = $("reader");
  r.scrollTop = 0;
  $("copy").disabled = !d.ready || category === "issues";
  if (category === "issues") {
    r.replaceChildren(
      empty("shield", "邮箱访问状态", "仅展示明确的访问或成员异常。"),
    );
    return;
  }
  if (!d.mid) {
    r.replaceChildren(
      empty("mail", "选择一封邮件", "点击邮件后加载正文，保持原已读状态。"),
    );
    return;
  }
  const name = sender(d.sender);
  const address = d.sender.includes(" <")
    ? d.sender.split(" <").at(-1).replace(/>$/, "")
    : "";
  const person = wrap("", el("strong", "", name), el("small", "", address));
  const meta = el("dl", "meta");
  for (const [title, value] of [
    ["收件人", d.to || "未返回"],
    ["抄送", d.cc || "—"],
    ["邮箱", d.box],
  ]) {
    meta.append(
      el("dt", "", title),
      el("dd", title === "邮箱" ? "toBox" : "", value),
    );
  }
  const title = el("h2", "", d.subject);
  const identity = wrap(
    "sender",
    avatar(name, 0),
    person,
    el("time", "", formatDate(d.date, true)),
  );
  r.replaceChildren(title, identity, meta, el("div", "bodyText", d.body));
  if (d.files.length) {
    const group = wrap(
      "attachments",
      wrap("row", icon("clip"), el("span", "", "附件 · " + d.files.length)),
    );
    for (const f of d.files) {
      const ext = f.name.split(".").at(-1).toUpperCase();
      const tag = /^[A-Z0-9]{2,4}$/.test(ext) ? ext : "文件";
      const part = wrap(
        "file",
        el("b", ext.startsWith("XLS") ? "sheet" : "", tag),
        wrap("", el("span", "", f.name), el("small", "", fileSize(f.size))),
      );
      part.title = f.name;
      group.append(part);
    }
    r.append(group);
  }
}
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(state.detail.body);
    notify("正文已复制");
  } catch {
    notify("浏览器未允许复制，请选中正文手动复制");
  }
};
function openSettings() {
  if (!$("prefs").open) $("prefs").showModal();
}
$("settings").onclick = $("connect").onclick = openSettings;
$("close").onclick = () => $("prefs").close();
$("prefs").onclose = () => ($("secret").value = "");
$("clear").onclick = () => command("clear");
$("forget").onclick = () => command("forget");
$("remember").onchange = () =>
  ($("rememberHint").hidden = !$("remember").checked);
$("config").onsubmit = async (e) => {
  e.preventDefault();
  if (state.demo) return;
  const test = e.submitter?.id === "test";
  if (test && !$("target").value) {
    $("target").focus();
    text("formStatus", "请填写测试邮箱。");
    return;
  }
  const form = {
    app_id: $("appId").value,
    secret: $("secret").value,
    allow: $("allow").value,
    interval: $("interval").value,
    cache: $("cache").checked,
    remember: $("remember").checked,
    target: $("target").value,
  };
  if ((await command(test ? "test" : "save", form)) && !test)
    $("secret").value = "";
};
document.addEventListener("keydown", (e) => {
  if ($("prefs").open || $("lock").open) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("query").focus();
  }
  if (e.key === "Escape") pane("list");
});
function split(id, name, min, max, neighbor) {
  const handle = $(id);
  function move(delta) {
    const size = $(neighbor).getBoundingClientRect().width;
    const free =
      innerWidth - $("sidebar").offsetWidth - $("mailbox").offsetWidth - 325;
    root.style.setProperty(
      name,
      Math.max(min, Math.min(max, size + delta, size + free)) + "px",
    );
  }
  handle.onpointerdown = (e) => {
    handle.setPointerCapture(e.pointerId);
    handle.classList.add("drag");
  };
  handle.onpointermove = (e) => {
    if (handle.hasPointerCapture(e.pointerId))
      move(e.clientX - handle.getBoundingClientRect().left);
  };
  handle.onlostpointercapture = () => handle.classList.remove("drag");
  handle.ondblclick = () => root.style.removeProperty(name);
  handle.onkeydown = (e) => {
    if (e.key === "ArrowLeft") move(-15);
    if (e.key === "ArrowRight") move(15);
  };
}
split("leftBar", "--left", 212, 360, "sidebar");
split("rightBar", "--middle", 300, 550, "mailbox");
window.addEventListener("resize", () => {
  if (innerWidth < 1200) {
    root.style.removeProperty("--left");
    root.style.removeProperty("--middle");
  }
});
watch();
