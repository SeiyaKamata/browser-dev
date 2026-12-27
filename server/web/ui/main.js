import { mountBreadcrumb } from "./breadcrumb.js";
import { listenLeader } from "./leader.js";
import { pageContext } from "./page.js";
import { createSelection } from "./selection.js";
import { keepLinksInFrame, rewriteLegacyUrls } from "./shell.js";
import { restoreScroll, watchDocument } from "./stale.js";
import { createStore } from "./store.js";
import { reportSwipeBack } from "./swipe-report.js";

const ctx = pageContext();
if (window.parent !== window) {
  reportSwipeBack();
  // 画面と成果物は別の origin で、親からは枠の中の URL を読めない
  const tellUrl = () => window.parent.postMessage({ type: "bdev-location", url: location.href }, "*");
  tellUrl();
  window.addEventListener("pageshow", tellUrl);
  window.addEventListener("hashchange", tellUrl);
  listenLeader((key) => {
    // 別タブは、キーを打ったこの枠から開かないと、ブラウザに止められることがある
    if (key === "o") window.open(location.href, `work-${ctx.work}`);
    else window.parent.postMessage({ type: "bdev-leader", key }, "*");
  });
}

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
