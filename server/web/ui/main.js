import { mountBreadcrumb } from "./breadcrumb.js";
import { pageContext } from "./page.js";
import { createSelection } from "./selection.js";
import { keepLinksInFrame, rewriteLegacyUrls } from "./shell.js";
import { restoreScroll, watchDocument } from "./stale.js";
import { createStore } from "./store.js";
import { reportSwipeBack } from "./swipe-report.js";

const ctx = pageContext();
if (window.parent !== window) reportSwipeBack();

function addStyles() {
  for (const name of ["thread.css", "comments.css", "neo/comments.css"]) {
    document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: new URL(`./${name}`, import.meta.url).href }));
  }
}

if (ctx.rest.length) {
  addStyles();
  rewriteLegacyUrls();
  mountBreadcrumb(ctx);
  keepLinksInFrame();
  restoreScroll(ctx);

  const store = createStore(ctx);
  const selection = createSelection(ctx, store);
  store.subscribe(() => {
    selection.drawAll();
  });
  window.commentsRefresh = () => selection.refreshItems();
  await store.start();
  selection.mount();
  watchDocument(ctx, selection.hasInput);
}
