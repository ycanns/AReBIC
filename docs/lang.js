"use strict";

// Locale selection works on GitHub Pages and from a local file, with no
// external service, browser storage, or transfer of locally opened JSON.
(() => {
  const en = new URLSearchParams(location.search).get("lang") === "en";
  const t = (ko, english) => en ? english : ko;
  document.documentElement.lang = t("ko", "en");
  if (en) {
    for (const node of document.querySelectorAll("[data-en]")) node.textContent = node.dataset.en;
    // Only template markup authored in the page may contain formatted links.
    for (const node of document.querySelectorAll("[data-en-html]")) node.innerHTML = node.dataset.enHtml;
    for (const attr of ["title", "aria-label", "placeholder", "alt"]) {
      for (const node of document.querySelectorAll("[data-en-" + attr + "]")) {
        node.setAttribute(attr, node.getAttribute("data-en-" + attr));
      }
    }
    for (const node of document.querySelectorAll("a[href]")) {
      if (!/^(?:index|fourway)\.html(?:[?#]|$)/.test(node.getAttribute("href"))) continue;
      const url = new URL(node.href);
      url.searchParams.set("lang", "en");
      node.href = url.href;
    }
  }
  function bullets(element, lines) {
    const list = document.createElement("ul");
    list.className = "notes";
    for (const line of lines) {
      if (!line) continue;
      const item = document.createElement("li");
      item.textContent = line;
      list.append(item);
    }
    element.replaceChildren(list);
  }
  const link = document.getElementById("languageSwitch");
  link.textContent = t("English", "한국어");
  link.lang = link.hreflang = t("en", "ko");
  link.setAttribute("aria-label", t("Switch to English", "한국어로 전환"));
  let context;
  function refresh() {
    const dest = new URL(location.href);
    if (context) context(dest.searchParams);
    dest.searchParams.set("lang", link.lang);
    link.href = dest.href;
  }
  for (const event of ["focus", "pointerdown", "contextmenu", "click"]) link.addEventListener(event, refresh);
  refresh();
  window.AREBIC_LANG = {en, t, bullets, setContext(fn) { context = fn; refresh(); }};
})();
