(() => {
  if (window.__bdevComments) return;
  window.__bdevComments = true;
  import("/_work/ui/main.js").catch((e) => console.error("comments.js:", e));
})();
