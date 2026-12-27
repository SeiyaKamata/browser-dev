(function () {
  "use strict";

  var ANSI = ["#000000", "#cd3131", "#0dbc79", "#e5e510", "#2472c8", "#bc3fbc", "#11a8cd", "#e5e5e5",
    "#666666", "#f14c4c", "#23d18b", "#f5f543", "#3b8eea", "#d670d6", "#29b8db", "#ffffff"];
  var FG = "#d4d4d4";
  var BG = "#000000";
  var SCROLLBACK = 2000;
  var DEFAULT_STYLE = { fg: null, bg: null, bold: false, dim: false, ul: false, inv: false, css: "" };

  function color256(n) {
    if (n < 16) return ANSI[n];
    if (n < 232) {
      n -= 16;
      var f = function (v) { return v ? 55 + v * 40 : 0; };
      return "rgb(" + f(Math.floor(n / 36)) + "," + f(Math.floor(n % 36 / 6)) + "," + f(n % 6) + ")";
    }
    var l = 8 + (n - 232) * 10;
    return "rgb(" + l + "," + l + "," + l + ")";
  }

  function isWide(cp) {
    return (cp >= 0x1100 && cp <= 0x115f) || (cp >= 0x2e80 && cp <= 0xa4cf) || (cp >= 0xac00 && cp <= 0xd7a3) ||
      (cp >= 0xf900 && cp <= 0xfaff) || (cp >= 0xfe30 && cp <= 0xfe6f) || (cp >= 0xff00 && cp <= 0xff60) ||
      (cp >= 0xffe0 && cp <= 0xffe6) || (cp >= 0x20000 && cp <= 0x3fffd);
  }

  function styleCss(st) {
    if (st.css === "" && st !== DEFAULT_STYLE) {
      var fg = st.fg, bg = st.bg;
      if (st.inv) { var t = fg; fg = bg || BG; bg = t || FG; }
      var parts = [];
      if (fg) parts.push("color:" + fg);
      if (bg) parts.push("background:" + bg);
      if (st.bold) parts.push("font-weight:bold");
      if (st.dim) parts.push("opacity:.6");
      if (st.ul) parts.push("text-decoration:underline");
      st.css = parts.join(";");
    }
    return st.css;
  }

  function MiniTerm(host) {
    this.host = host;
    this.cols = 80;
    this.rows = 24;
    this._onData = function () {};
    this._onResize = function () {};
    this.decoder = new TextDecoder("utf-8");
    this.dead = false;
    this.pendingSb = [];
    this.sbCount = 0;
    this.sbText = [];
    this.style = DEFAULT_STYLE;
    this.cursorVisible = true;
    this.appCursor = false;
    this.bracketed = false;
    this.st = 0;
    this.csi = "";
    this.saved = { x: 0, y: 0, style: DEFAULT_STYLE };
    this.wrapNext = false;
    this.x = 0;
    this.y = 0;
    this.top = 0;
    this.bot = 0;
    this.alt = null;
    this.frame = null;

    host.textContent = "";
    var view = document.createElement("div");
    view.style.cssText = "height:100%;overflow-y:auto;overflow-x:hidden;background:" + BG + ";color:" + FG +
      ";font:13px/1.25 Menlo,ui-monospace,SFMono-Regular,Consolas,monospace;position:relative;cursor:text";
    this.sbEl = document.createElement("div");
    this.gridEl = document.createElement("div");
    view.appendChild(this.sbEl);
    view.appendChild(this.gridEl);
    this.input = document.createElement("textarea");
    this.input.setAttribute("autocapitalize", "off");
    this.input.setAttribute("autocomplete", "off");
    this.input.setAttribute("spellcheck", "false");
    this.input.setAttribute("aria-label", "端末の入力");
    this.input.style.cssText = "position:absolute;left:0;top:0;width:1px;height:1px;opacity:0;border:0;padding:0;resize:none;font-size:16px";
    view.appendChild(this.input);
    host.appendChild(view);
    this.view = view;

    var self = this;
    this.pinned = true;
    view.addEventListener("scroll", function () { self.pinned = view.scrollTop + view.clientHeight >= view.scrollHeight - 4; });
    view.addEventListener("mouseup", function () {
      var sel = window.getSelection();
      if (!sel || sel.isCollapsed) self.focus();
    });
    view.addEventListener("copy", function (e) {
      var sel = window.getSelection();
      if (!sel || sel.isCollapsed || !sel.rangeCount || !view.contains(sel.anchorNode) || !view.contains(sel.focusNode)) return;
      e.clipboardData.setData("text/plain", self._selectedText(sel.getRangeAt(0)));
      e.preventDefault();
    });
    this.input.addEventListener("keydown", function (e) { self._keydown(e); });
    this.input.addEventListener("input", function (e) {
      if (e.isComposing) return;
      if (self.input.value) self._typed(self.input.value);
      self.input.value = "";
    });
    this.input.addEventListener("compositionend", function (e) {
      if (e.data) self._typed(e.data);
      self.input.value = "";
    });
    this.input.addEventListener("paste", function (e) {
      var text = (e.clipboardData || window.clipboardData).getData("text");
      e.preventDefault();
      if (!text) return;
      self._send(self.bracketed ? "\x1b[200~" + text + "\x1b[201~" : text);
    });
    this._measure();
    this._resetGrid(this.cols, this.rows);
    this.fit();
    this._render();
  }

  // Ctrl のないキーボード向け。次に打った英字 1 文字を、Ctrl との組み合わせとして送る
  MiniTerm.prototype.setCtrl = function (on) {
    if (this.ctrl === on) return;
    this.ctrl = on;
    if (this._onCtrl) this._onCtrl(on);
  };
  MiniTerm.prototype.onCtrl = function (cb) { this._onCtrl = cb; };
  MiniTerm.prototype.press = function (key) {
    this.setCtrl(false);
    this._keydown({ key: key, preventDefault: function () {} });
  };
  MiniTerm.prototype._typed = function (text) {
    var code = text.toLowerCase().charCodeAt(0);
    if (this.ctrl && text.length === 1 && code >= 97 && code <= 122) text = String.fromCharCode(code - 96);
    this.setCtrl(false);
    this._send(text);
  };

  MiniTerm.prototype.onData = function (cb) { this._onData = cb; };
  MiniTerm.prototype.onResize = function (cb) { this._onResize = cb; };
  MiniTerm.prototype.focus = function () { this.input.focus({ preventScroll: true }); };
  MiniTerm.prototype.dispose = function () {
    this.dead = true;
    if (this.frame) cancelAnimationFrame(this.frame);
    this.host.textContent = "";
  };

  // つなぎ直しで過去の出力を流す間は、問い合わせに答えない。答えが入力としてシェルに入るため
  MiniTerm.prototype._reply = function (s) {
    if (!this.dead && !this.quiet) this._onData(s);
  };

  MiniTerm.prototype._send = function (s) {
    if (this.dead) return;
    this.pinned = true;
    this.view.scrollTop = this.view.scrollHeight;
    this._onData(s);
  };

  MiniTerm.prototype._measure = function () {
    var probe = document.createElement("div");
    probe.style.cssText = "position:absolute;visibility:hidden;white-space:pre;font:inherit;line-height:inherit";
    probe.textContent = "MMMMMMMMMM";
    this.view.appendChild(probe);
    var r = probe.getBoundingClientRect();
    this.view.removeChild(probe);
    this.cw = r.width / 10 || 8;
    this.rh = r.height || 16;
  };

  MiniTerm.prototype.fit = function () {
    var cols = Math.max(20, Math.floor(this.view.clientWidth / this.cw));
    var rows = Math.max(5, Math.floor(this.view.clientHeight / this.rh));
    if (cols === this.cols && rows === this.rows) return;
    this._resizeGrid(cols, rows);
    this._schedule();
    this._onResize({ cols: cols, rows: rows });
  };

  MiniTerm.prototype._rowBlank = function (row) {
    return row.every(function (c) { return c.c === " " && c.s === DEFAULT_STYLE; });
  };

  MiniTerm.prototype._blank = function () { return { c: " ", s: DEFAULT_STYLE, w: 1 }; };

  MiniTerm.prototype._newRow = function () {
    var row = [];
    for (var i = 0; i < this.cols; i++) row.push(this._blank());
    return row;
  };

  MiniTerm.prototype._resetGrid = function (cols, rows) {
    this.cols = cols;
    this.rows = rows;
    this.top = 0;
    this.bot = rows - 1;
    this.grid = [];
    for (var i = 0; i < rows; i++) this.grid.push(this._newRow());
  };

  MiniTerm.prototype._resizeGrid = function (cols, rows) {
    var i;
    for (i = 0; i < this.grid.length; i++) {
      var row = this.grid[i];
      while (row.length < cols) row.push(this._blank());
      row.length = cols;
    }
    this.cols = cols;
    while (this.grid.length > rows) {
      if (this.alt || (this.grid.length - 1 > this.y && this._rowBlank(this.grid[this.grid.length - 1]))) this.grid.pop();
      else {
        this._pushScrollback(this.grid.shift());
        this.y = Math.max(0, this.y - 1);
      }
    }
    while (this.grid.length < rows) this.grid.push(this._newRow());
    this.rows = rows;
    this.top = 0;
    this.bot = rows - 1;
    if (this.alt) this._fitSavedGrid(cols, rows);
    this.x = Math.min(this.x, cols - 1);
    this.y = Math.min(this.y, rows - 1);
    this.wrapNext = false;
  };

  MiniTerm.prototype._pushScrollback = function (row) {
    this.pendingSb.push(this._rowEl(row, -1, true));
    this.sbText.push(this._rowText(row));
    if (this.sbText.length > SCROLLBACK) this.sbText.shift();
  };

  MiniTerm.prototype._fitSavedGrid = function (cols, rows) {
    var g = this.alt.grid;
    for (var i = 0; i < g.length; i++) {
      while (g[i].length < cols) g[i].push(this._blank());
      g[i].length = cols;
    }
    while (g.length > rows) g.pop();
    while (g.length < rows) g.push(this._newRow());
    this.alt.x = Math.min(this.alt.x, cols - 1);
    this.alt.y = Math.min(this.alt.y, rows - 1);
  };

  MiniTerm.prototype._scrollUp = function () {
    if (!this.alt && this.top === 0 && this.bot === this.rows - 1) {
      this._pushScrollback(this.grid.shift());
      this.grid.push(this._newRow());
    } else {
      this.grid.splice(this.top, 1);
      this.grid.splice(this.bot, 0, this._newRow());
    }
  };

  MiniTerm.prototype._scrollDown = function () {
    this.grid.splice(this.bot, 1);
    this.grid.splice(this.top, 0, this._newRow());
  };

  MiniTerm.prototype._lineFeed = function () {
    if (this.y === this.bot) this._scrollUp();
    else if (this.y < this.rows - 1) this.y++;
  };

  MiniTerm.prototype._enterAlt = function (saveCursor) {
    if (this.alt) return;
    this.alt = { grid: this.grid, x: this.x, y: this.y, style: this.style, top: this.top, bot: this.bot, saveCursor: saveCursor };
    this.grid = [];
    for (var i = 0; i < this.rows; i++) this.grid.push(this._newRow());
    this.top = 0;
    this.bot = this.rows - 1;
    this.sbEl.style.display = "none";
  };

  MiniTerm.prototype._leaveAlt = function () {
    var a = this.alt;
    if (!a) return;
    this.alt = null;
    this.grid = a.grid;
    this.top = 0;
    this.bot = this.rows - 1;
    if (a.saveCursor) {
      this.x = Math.min(a.x, this.cols - 1);
      this.y = Math.min(a.y, this.rows - 1);
      this.style = a.style;
    }
    this.sbEl.style.display = "";
    this.wrapNext = false;
  };

  MiniTerm.prototype._put = function (ch) {
    var w = isWide(ch.codePointAt(0)) ? 2 : 1;
    if (this.wrapNext) {
      this.grid[this.y].wrapped = true;
      this.x = 0;
      this._lineFeed();
      this.wrapNext = false;
    }
    if (w === 2 && this.x === this.cols - 1) {
      this.grid[this.y][this.x] = this._blank();
      this.x = 0;
      this._lineFeed();
    }
    var row = this.grid[this.y];
    if (this.x === 0) row.wrapped = false;
    row[this.x] = { c: ch, s: this.style, w: w };
    if (w === 2) row[this.x + 1] = { c: "", s: this.style, w: 0 };
    this.x += w;
    if (this.x >= this.cols) {
      this.x = this.cols - 1;
      this.wrapNext = true;
    }
  };

  MiniTerm.prototype.write = function (data) {
    if (this.dead) return;
    var s = typeof data === "string" ? data : this.decoder.decode(data, { stream: true });
    for (var ch of s) this._feed(ch);
    this._schedule();
  };

  MiniTerm.prototype._feed = function (ch) {
    var c = ch.codePointAt(0);
    switch (this.st) {
      case 0:
        if (c === 0x1b) this.st = 1;
        else if (c < 0x20) this._control(c);
        else if (c !== 0x7f) this._put(ch);
        break;
      case 1:
        this._escape(ch);
        break;
      case 2:
        if (c >= 0x30 && c <= 0x3f) this.csi += ch;
        else if (c >= 0x20 && c <= 0x2f) { /* 中間文字は使わない */ }
        else if (c >= 0x40 && c <= 0x7e) { this.st = 0; this._csi(ch); }
        else if (c === 0x1b) this.st = 1;
        else if (c < 0x20) this._control(c);
        break;
      case 3:
        if (c === 7) this.st = 0;
        else if (c === 0x1b) this.st = 5;
        break;
      default:
        this.st = 0;
    }
  };

  MiniTerm.prototype._control = function (c) {
    if (c === 10 || c === 11 || c === 12) { this._lineFeed(); this.wrapNext = false; }
    else if (c === 13) { this.x = 0; this.wrapNext = false; }
    else if (c === 8) { this.x = Math.max(0, this.x - 1); this.wrapNext = false; }
    else if (c === 9) { this.x = Math.min(this.cols - 1, (Math.floor(this.x / 8) + 1) * 8); }
  };

  MiniTerm.prototype._escape = function (ch) {
    this.st = 0;
    if (ch === "[") { this.st = 2; this.csi = ""; }
    else if (ch === "]") this.st = 3;
    else if (ch === "(" || ch === ")" || ch === "*" || ch === "+") this.st = 4;
    else if (ch === "7") this.saved = { x: this.x, y: this.y, style: this.style };
    else if (ch === "8") { this.x = this.saved.x; this.y = Math.min(this.saved.y, this.rows - 1); this.style = this.saved.style; }
    else if (ch === "M") {
      if (this.y === this.top) this._scrollDown();
      else if (this.y > 0) this.y--;
    }
    else if (ch === "D") this._lineFeed();
    else if (ch === "E") { this.x = 0; this._lineFeed(); }
    else if (ch === "c") {
      this.style = DEFAULT_STYLE;
      this._resetGrid(this.cols, this.rows);
      this.x = 0;
      this.y = 0;
    }
  };

  MiniTerm.prototype._clamp = function (v, max) { return Math.max(0, Math.min(max, v)); };

  MiniTerm.prototype._eraseCells = function (row, from, to) {
    for (var i = from; i < to && i < this.cols; i++) row[i] = this._blank();
  };

  MiniTerm.prototype._csi = function (final) {
    var raw = this.csi;
    var priv = raw.charAt(0) === "?" || raw.charAt(0) === ">" ? raw.charAt(0) : "";
    var nums = raw.slice(priv.length).split(";").map(function (v) {
      var n = parseInt(v, 10);
      return isNaN(n) ? null : n;
    });
    var arg = function (i, d) { return nums[i] == null ? d : nums[i]; };
    var n = Math.max(1, arg(0, 1));
    var row = this.grid[this.y];
    var i;
    if (final !== "m" && final !== "h" && final !== "l" && final !== "n" && final !== "c") this.wrapNext = false;
    switch (final) {
      case "A": this.y = this._clamp(this.y - n, this.rows - 1); break;
      case "B": this.y = this._clamp(this.y + n, this.rows - 1); break;
      case "C": this.x = this._clamp(this.x + n, this.cols - 1); break;
      case "D": this.x = this._clamp(this.x - n, this.cols - 1); break;
      case "E": this.y = this._clamp(this.y + n, this.rows - 1); this.x = 0; break;
      case "F": this.y = this._clamp(this.y - n, this.rows - 1); this.x = 0; break;
      case "G": this.x = this._clamp(arg(0, 1) - 1, this.cols - 1); break;
      case "d": this.y = this._clamp(arg(0, 1) - 1, this.rows - 1); break;
      case "H":
      case "f":
        this.y = this._clamp(arg(0, 1) - 1, this.rows - 1);
        this.x = this._clamp(arg(1, 1) - 1, this.cols - 1);
        break;
      case "J": {
        var mode = arg(0, 0);
        if (mode === 0) {
          this._eraseCells(row, this.x, this.cols);
          for (i = this.y + 1; i < this.rows; i++) this.grid[i] = this._newRow();
        } else if (mode === 1) {
          for (i = 0; i < this.y; i++) this.grid[i] = this._newRow();
          this._eraseCells(row, 0, this.x + 1);
        } else if (mode === 2) {
          for (i = 0; i < this.rows; i++) this.grid[i] = this._newRow();
        } else if (mode === 3) {
          this.sbEl.textContent = "";
          this.sbCount = 0;
          this.sbText = [];
          this.pendingSb = [];
        }
        break;
      }
      case "K": {
        var km = arg(0, 0);
        if (km === 0) this._eraseCells(row, this.x, this.cols);
        else if (km === 1) this._eraseCells(row, 0, this.x + 1);
        else this._eraseCells(row, 0, this.cols);
        break;
      }
      case "L":
        if (this.y < this.top || this.y > this.bot) break;
        for (i = 0; i < n && this.y + i <= this.bot; i++) { this.grid.splice(this.bot, 1); this.grid.splice(this.y, 0, this._newRow()); }
        this.x = 0;
        break;
      case "M":
        if (this.y < this.top || this.y > this.bot) break;
        for (i = 0; i < n && this.y + i <= this.bot; i++) { this.grid.splice(this.y, 1); this.grid.splice(this.bot, 0, this._newRow()); }
        this.x = 0;
        break;
      case "P":
        row.splice(this.x, Math.min(n, this.cols - this.x));
        while (row.length < this.cols) row.push(this._blank());
        break;
      case "@":
        for (i = 0; i < n; i++) row.splice(this.x, 0, this._blank());
        row.length = this.cols;
        break;
      case "X": this._eraseCells(row, this.x, this.x + n); break;
      case "S": for (i = 0; i < n; i++) this._scrollUp(); break;
      case "T": for (i = 0; i < n; i++) this._scrollDown(); break;
      case "r": {
        var t = arg(0, 1) - 1;
        var b = arg(1, this.rows) - 1;
        if (!priv && t >= 0 && b < this.rows && t < b) { this.top = t; this.bot = b; }
        else if (!priv) { this.top = 0; this.bot = this.rows - 1; }
        if (!priv) { this.x = 0; this.y = 0; }
        break;
      }
      case "m": if (!priv) this._sgr(nums); break;
      case "s": this.saved = { x: this.x, y: this.y, style: this.style }; break;
      case "u": this.x = this.saved.x; this.y = Math.min(this.saved.y, this.rows - 1); this.style = this.saved.style; break;
      case "h":
      case "l":
        if (priv === "?") {
          var on = final === "h";
          for (i = 0; i < nums.length; i++) {
            if (nums[i] === 25) this.cursorVisible = on;
            else if (nums[i] === 1) this.appCursor = on;
            else if (nums[i] === 2004) this.bracketed = on;
            else if (nums[i] === 1049 || nums[i] === 1047 || nums[i] === 47) {
              if (on) this._enterAlt(nums[i] === 1049);
              else this._leaveAlt();
            }
          }
        }
        break;
      case "n":
        if (arg(0, 0) === 6) this._reply("\x1b[" + (this.y + 1) + ";" + (this.x + 1) + "R");
        else if (arg(0, 0) === 5) this._reply("\x1b[0n");
        break;
      case "c":
        if (!priv) this._reply("\x1b[?1;2c");
        break;
      default:
    }
  };

  MiniTerm.prototype._sgr = function (nums) {
    var st = Object.assign({}, this.style, { css: "" });
    if (!nums.length) nums = [0];
    for (var i = 0; i < nums.length; i++) {
      var n = nums[i] == null ? 0 : nums[i];
      if (n === 0) st = Object.assign({}, DEFAULT_STYLE, { css: "" });
      else if (n === 1) st.bold = true;
      else if (n === 2) st.dim = true;
      else if (n === 4) st.ul = true;
      else if (n === 7) st.inv = true;
      else if (n === 22) { st.bold = false; st.dim = false; }
      else if (n === 24) st.ul = false;
      else if (n === 27) st.inv = false;
      else if (n >= 30 && n <= 37) st.fg = ANSI[n - 30];
      else if (n >= 90 && n <= 97) st.fg = ANSI[n - 90 + 8];
      else if (n >= 40 && n <= 47) st.bg = ANSI[n - 40];
      else if (n >= 100 && n <= 107) st.bg = ANSI[n - 100 + 8];
      else if (n === 39) st.fg = null;
      else if (n === 49) st.bg = null;
      else if (n === 38 || n === 48) {
        var target = n === 38 ? "fg" : "bg";
        if (nums[i + 1] === 5) { st[target] = color256(nums[i + 2] || 0); i += 2; }
        else if (nums[i + 1] === 2) { st[target] = "rgb(" + (nums[i + 2] || 0) + "," + (nums[i + 3] || 0) + "," + (nums[i + 4] || 0) + ")"; i += 4; }
      }
    }
    this.style = st;
  };

  MiniTerm.prototype._rowText = function (row) {
    var s = "";
    for (var i = 0; i < row.length; i++) if (row[i].w !== 0) s += row[i].c;
    return s.replace(/\s+$/, "");
  };

  MiniTerm.prototype._selectedText = function (range) {
    var frag = range.cloneContents();
    var rows = frag.querySelectorAll(".mt-row");
    if (!rows.length) return frag.textContent;
    var out = "";
    for (var i = 0; i < rows.length; i++) {
      var t = rows[i].textContent;
      if (rows[i].dataset.wrap === "1" && i < rows.length - 1) out += t;
      else out += t.replace(/\s+$/, "") + (i < rows.length - 1 ? "\n" : "");
    }
    return out;
  };

  MiniTerm.prototype._rowEl = function (row, cursorX, trim) {
    var last = row.length - 1;
    if (trim) while (last >= 0 && row[last].c === " " && row[last].s === DEFAULT_STYLE) last--;
    if (cursorX > last) last = cursorX;
    var div = document.createElement("div");
    div.style.height = this.rh + "px";
    div.style.whiteSpace = "pre";
    div.className = "mt-row";
    if (row.wrapped) div.dataset.wrap = "1";
    var run = "";
    var runStyle = null;
    var add = function (text, css, extra) {
      var span = document.createElement("span");
      span.textContent = text;
      if (css) span.style.cssText = css;
      if (extra) span.style.cssText += ";" + extra;
      div.appendChild(span);
    };
    var flush = function () {
      if (run === "") return;
      var css = runStyle ? styleCss(runStyle) : "";
      if (css) add(run, css);
      else div.appendChild(document.createTextNode(run));
      run = "";
    };
    for (var i = 0; i <= last; i++) {
      var cell = row[i];
      if (cell.w === 0) continue;
      if (i === cursorX) {
        flush();
        runStyle = null;
        add(cell.c, "background:" + FG + ";color:" + BG, cell.w === 2 ? "display:inline-block;width:2ch" : "");
        continue;
      }
      if (cell.w === 2) {
        flush();
        runStyle = null;
        add(cell.c, styleCss(cell.s), "display:inline-block;width:2ch");
        continue;
      }
      if (cell.s !== runStyle) { flush(); runStyle = cell.s; }
      run += cell.c;
    }
    flush();
    if (!div.firstChild) div.textContent = " ";
    return div;
  };

  MiniTerm.prototype._schedule = function () {
    if (this.frame || this.dead) return;
    var self = this;
    this.frame = requestAnimationFrame(function () { self.frame = null; self._render(); });
  };

  MiniTerm.prototype._render = function () {
    var v = this.view;
    var stick = this.pinned;
    if (this.pendingSb.length) {
      this.sbEl.append.apply(this.sbEl, this.pendingSb);
      this.sbCount += this.pendingSb.length;
      this.pendingSb = [];
      while (this.sbCount > SCROLLBACK) { this.sbEl.removeChild(this.sbEl.firstChild); this.sbCount--; }
    }
    var rows = [];
    for (var y = 0; y < this.rows; y++) rows.push(this._rowEl(this.grid[y], y === this.y && this.cursorVisible ? this.x : -1, false));
    this.gridEl.replaceChildren.apply(this.gridEl, rows);
    // ブラウザは入力欄が見える所まで送るので、カーソルの行に置かないと先頭へ戻される
    this.input.style.top = (this.gridEl.offsetTop + this.y * this.rh) + "px";
    if (stick) v.scrollTop = v.scrollHeight;
  };

  MiniTerm.prototype.text = function () {
    var lines = this.sbText.slice();
    for (var i = 0; i < this.rows; i++) lines.push(this._rowText(this.grid[i]));
    while (lines.length && lines[lines.length - 1] === "") lines.pop();
    return lines.join("\n");
  };

  var KEYS = {
    Enter: "\r", Backspace: "\x7f", Tab: "\t", Escape: "\x1b",
    Delete: "\x1b[3~", Insert: "\x1b[2~", Home: "\x1b[H", End: "\x1b[F", PageUp: "\x1b[5~", PageDown: "\x1b[6~"
  };
  var ARROWS = { ArrowUp: "A", ArrowDown: "B", ArrowRight: "C", ArrowLeft: "D" };

  MiniTerm.prototype._keydown = function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.metaKey) return;
    var seq = null;
    var key = e.key;
    if (ARROWS[key]) seq = (this.appCursor ? "\x1bO" : "\x1b[") + ARROWS[key];
    else if (key === "Tab" && e.shiftKey) seq = "\x1b[Z";
    else if (KEYS[key] !== undefined) seq = KEYS[key];
    else if (e.ctrlKey && key.length === 1) {
      var code = key.toLowerCase().charCodeAt(0);
      if (code >= 97 && code <= 122) seq = String.fromCharCode(code - 96);
      else if (key === "[") seq = "\x1b";
      else if (key === "\\") seq = "\x1c";
      else if (key === "]") seq = "\x1d";
      else if (key === " ") seq = "\x00";
    } else if (e.altKey && key.length === 1) seq = "\x1b" + key;
    if (seq === null) return;
    e.preventDefault();
    this._send(seq);
  };

  window.MiniTerm = MiniTerm;
})();
