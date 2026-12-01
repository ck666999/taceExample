/* E 教千问原型 · 共享脚本
   负责：侧栏 / 顶栏外壳、Toast、通用弹窗、工具函数。
   页面通过 body 的 data-page / data-title / data-search 控制外观。 */

(function () {
  "use strict";

  var NAV = [
    {
      group: "教学",
      items: [
        { key: "dashboard", label: "工作台", href: "index.html", icon: '<path d="M4 10.5 12 4l8 6.5V20a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/>' },
        { key: "questions", label: "题库", href: "questions.html", icon: '<path d="M5 4h14v16H5z"/><path d="M8 9h8M8 13h8M8 17h5"/>' },
        { key: "papers", label: "组卷", href: "papers.html", icon: '<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M10 13h6M10 17h6"/>' },
        { key: "exams", label: "考试", href: "exams.html", icon: '<path d="M4 5h16v14H4z"/><path d="M8 9h8M8 13h5"/>' },
        { key: "grading", label: "阅卷", href: "grading.html", icon: '<path d="m4 13 4 4L20 5"/><path d="M20 13v6H4v-6"/>' },
        { key: "tutor", label: "小E 会话", href: "tutor.html", icon: '<path d="M4 5h16v11H9l-5 4z"/>' }
      ]
    },
    {
      group: "平台",
      items: [
        { key: "tasks", label: "任务中心", href: "tasks.html", icon: '<path d="M4 6h16M4 12h16M4 18h10"/><circle cx="19" cy="18" r="2"/>' },
        { key: "login", label: "登录页", href: "login.html", icon: '<path d="M10 4h9v16h-9"/><path d="M14 12H3m4-4-4 4 4 4"/>' }
      ]
    }
  ];

  function esc(str) {
    return String(str == null ? "" : str).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  /* ---------- Toast ---------- */
  var toastTimer = null;
  function toast(message) {
    var host = $("#ejqToast");
    if (!host) {
      host = document.createElement("div");
      host.id = "ejqToast";
      host.className = "toast";
      host.setAttribute("role", "status");
      host.setAttribute("aria-live", "polite");
      document.body.appendChild(host);
    }
    host.textContent = message;
    host.classList.add("show");
    if (toastTimer) window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { host.classList.remove("show"); }, 2200);
  }

  /* ---------- 通用弹窗 ---------- */
  var modalState = { opener: null, onOk: null };

  function ensureModalHost() {
    var host = $("#ejqModal");
    if (!host) {
      host = document.createElement("div");
      host.id = "ejqModal";
      host.className = "backdrop";
      host.hidden = true;
      host.addEventListener("click", function (event) {
        if (event.target === host) closeModal();
      });
      document.body.appendChild(host);
    }
    return host;
  }

  function openModal(opts) {
    opts = opts || {};
    var host = ensureModalHost();
    modalState.opener = document.activeElement;
    modalState.onOk = opts.onOk || null;

    host.innerHTML =
      '<div class="modal ' + (opts.size === "lg" ? "modal-lg" : "") + '" role="dialog" aria-modal="true" aria-labelledby="ejqModalTitle">' +
        '<div class="modal-head">' +
          '<div><h3 id="ejqModalTitle">' + esc(opts.title || "提示") + "</h3>" +
          (opts.desc ? "<p>" + esc(opts.desc) + "</p>" : "") + "</div>" +
          '<button class="modal-close" type="button" data-ejq-close aria-label="关闭">×</button>' +
        "</div>" +
        '<div class="modal-body">' + (opts.body || "") + "</div>" +
        '<div class="modal-foot">' +
          '<button class="btn" type="button" data-ejq-close>取消</button>' +
          '<button class="btn btn-primary" type="button" data-ejq-ok>' + esc(opts.okText || "确认") + "</button>" +
        "</div>" +
      "</div>";

    host.hidden = false;
    document.body.style.overflow = "hidden";

    $$("[data-ejq-close]", host).forEach(function (btn) {
      btn.addEventListener("click", closeModal);
    });
    var ok = $("[data-ejq-ok]", host);
    if (ok) {
      ok.addEventListener("click", function () {
        if (typeof modalState.onOk === "function") {
          if (modalState.onOk(host) === false) return;
        }
        closeModal();
      });
    }
    var first = $("input,select,textarea,button", $(".modal-body", host));
    if (first) window.setTimeout(function () { first.focus(); }, 30);
    else window.setTimeout(function () { ok && ok.focus(); }, 30);
  }

  function closeModal() {
    var host = $("#ejqModal");
    if (!host || host.hidden) return;
    host.hidden = true;
    host.innerHTML = "";
    document.body.style.overflow = "";
    modalState.onOk = null;
    if (modalState.opener && typeof modalState.opener.focus === "function") modalState.opener.focus();
    modalState.opener = null;
  }

  document.addEventListener("keydown", function (event) {
    var host = $("#ejqModal");
    if (event.key === "Escape" && host && !host.hidden) closeModal();
  });

  /* ---------- 外壳 ---------- */
  function buildSidebar() {
    var host = $("#sidebarHost");
    if (!host) return;
    var page = document.body.getAttribute("data-page") || "";
    var html = '<aside class="sidebar" aria-label="主导航">' +
      '<div class="brand"><div class="brand-mark" aria-hidden="true">E</div>' +
      '<div><div class="brand-name">E 教千问</div><div class="brand-sub">教师端原型</div></div></div>' +
      '<nav class="nav" aria-label="模块导航">';

    NAV.forEach(function (group) {
      html += '<span class="nav-label">' + group.group + "</span>";
      group.items.forEach(function (item) {
        var current = item.key === page ? ' aria-current="page"' : "";
        html += '<a class="nav-item" href="' + item.href + '"' + current + ">" +
          '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">' + item.icon + "</svg>" +
          esc(item.label) + "</a>";
      });
    });

    html += "</nav>" +
      '<div class="sidebar-foot">初中数学 · 七年级<br />2026 学年第一学期</div>' +
      "</aside>";
    host.innerHTML = html;
  }

  function buildTopbar() {
    var host = $("#topbarHost");
    if (!host) return;
    var title = document.body.getAttribute("data-title") || "工作台";
    var search = document.body.getAttribute("data-search") === "1"
      ? '<div class="search"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.2-3.2"/></svg>' +
        '<label class="sr-only" for="ejqSearch">搜索</label>' +
        '<input id="ejqSearch" type="search" placeholder="搜索当前页面" autocomplete="off" /></div>'
      : "";

    host.innerHTML = '<header class="topbar">' +
      '<div class="crumb">教师端 / <strong>' + esc(title) + "</strong></div>" +
      search +
      '<div class="top-actions">' +
        '<a class="btn btn-sm" href="student-exam.html">学生端预览</a>' +
        '<button class="icon-btn" type="button" id="ejqNotify" aria-label="通知"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M6 9a6 6 0 1 1 12 0c0 4 1.5 5.5 1.5 5.5H4.5S6 13 6 9z"/><path d="M10 19a2 2 0 0 0 4 0"/></svg><span class="dot" aria-hidden="true"></span></button>' +
        '<a class="avatar" href="login.html" title="李老师 · 退出登录">李</a>' +
      "</div></header>";

    var notify = $("#ejqNotify");
    if (notify) notify.addEventListener("click", function () { toast("2 条未读通知：期中测验阅卷完成、2 道题待复核"); });

    var searchInput = $("#ejqSearch");
    if (searchInput) {
      searchInput.addEventListener("input", function () {
        var detail = { query: searchInput.value };
        document.dispatchEvent(new CustomEvent("ejq:search", { detail: detail }));
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    buildSidebar();
    buildTopbar();
  });

  window.EJ = {
    esc: esc,
    $: $,
    $$: $$,
    toast: toast,
    openModal: openModal,
    closeModal: closeModal
  };
})();
