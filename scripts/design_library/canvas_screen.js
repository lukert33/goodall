// Turns the page open in Chrome into one still screen for the design canvas, and returns its style, its markup and
// its height. capture.mjs runs it in the page, after the picture is taken, because it takes the page apart.
// canvas_files.py (screen_file_text) puts what it returns into a canvas file.
//
// Decisions a reader would otherwise reverse-engineer:
// - The canvas's editor runs no script of ours and reads `{{ }}` as its own syntax, so what a person typed or chose
//   is written into the markup, and a page whose words hold `{{` is refused.
// - Hidden parts are left out: the owner edits what a person sees. Only those. The first version of this also left
//   out everything with the class "note", and with it words a person does see.
// - A long list of steps keeps its first three, every highlighted step, where each highlight's context starts and
//   ends, and the first three steps of that context. Hundreds of made-up
//   steps made a screen too tall to edit beside the others.
// - Line breaks are added between blocks, where a browser ignores them, so git shows a changed sentence as a changed
//   line and not as a changed page.
(() => {
  const all = (selector) => Array.from(document.querySelectorAll(selector));
  const width = window.canvasScreenWidth;

  all("input, textarea, select").forEach((box) => {
    if (box.type === "checkbox" || box.type === "radio") box.toggleAttribute("checked", box.checked);
    else if (box.tagName === "TEXTAREA") box.textContent = box.value;
    else if (box.tagName === "SELECT") {
      Array.from(box.options).forEach((option) => option.toggleAttribute("selected", option.selected));
    } else box.setAttribute("value", box.value);
  });
  all("noscript, script, [hidden], [data-canvas-leave-out]").forEach((element) => element.remove());

  all("ol.steps-list").forEach((list) => {
    const steps = Array.from(list.children);
    const around = steps.filter((step) => step.classList.contains("in-window") && !step.classList.contains("marked"));
    const always = steps.filter((step) => step.matches(".marked, .window-edge"));
    const kept = new Set([...steps.slice(0, 3), ...around.slice(0, 3), ...always]);
    steps.forEach((step) => { if (!kept.has(step)) step.remove(); });
  });

  const comments = document.createNodeIterator(document.body, NodeFilter.SHOW_COMMENT);
  const found = [];
  while (comments.nextNode()) found.push(comments.referenceNode);
  found.forEach((comment) => comment.remove());

  // The canvas shows the light look only, and nothing on it scrolls, so nothing can stick.
  function withoutDarkLook(style) {
    let start = style.search(/@media[^{]*prefers-color-scheme: *dark/);
    while (start >= 0) {
      let end = style.indexOf("{", start);
      let depth = 1;
      while (depth > 0) {
        end += 1;
        if (style[end] === "{") depth += 1;
        if (style[end] === "}") depth -= 1;
      }
      style = style.slice(0, start) + style.slice(end + 1);
      start = style.search(/@media[^{]*prefers-color-scheme: *dark/);
    }
    return style;
  }
  const style = all("style:not([data-capture])").map((element) => withoutDarkLook(element.textContent)
    .replace(/position:\s*sticky/g, "position: static")
    .replace(/\/\*[\s\S]*?\*\//g, "")
    + "\n.steps-list,.steps,[class*=steps]{max-height:none !important}").join("\n")
    // Words goodall fills in from a list (page_agent_apps.js), so whoever edits the copy knows to leave them.
    + (document.querySelector("[data-filled-in]") === null ? ""
      : "\n[data-filled-in]{text-decoration:underline dotted var(--ochre);text-underline-offset:3px}");
  all("style").forEach((element) => element.remove());
  const styleElement = document.createElement("style");
  styleElement.textContent = style;
  document.head.append(styleElement);

  // Read once the style is back, or the height is measured in the browser's own small type.
  const body = getComputedStyle(document.body);
  const look = `width: ${width}px; box-sizing: border-box; background: ${body.backgroundColor}; color: ${body.color}; `
    + `font-family: ${body.fontFamily}; font-size: ${body.fontSize}; line-height: ${body.lineHeight}; `
    + `padding: ${body.padding}`;

  const root = document.createElement("div");
  root.setAttribute("style", look);
  root.append(...document.body.childNodes);
  document.body.append(root);
  document.body.style.cssText = "margin:0;padding:0";

  const isBlock = (node) => node instanceof Element
    && ["block", "flex", "grid", "list-item", "table", "flow-root"].includes(getComputedStyle(node).display);
  function breakLines(element) {
    if (["PRE", "TEXTAREA", "SELECT", "svg"].includes(element.tagName)) return;
    const own = getComputedStyle(element);
    const spacesIgnored = own.whiteSpace === "normal" && (isBlock(element) || own.display === "inline-block");
    const itemsOnly = ["flex", "grid", "inline-flex", "inline-grid"].includes(own.display);
    Array.from(element.childNodes).forEach((child) => {
      if (!(child instanceof Element)) return;
      const before = child.previousSibling;
      const afterBlock = before === null || isBlock(before);
      if (spacesIgnored && (before === null || before instanceof Element)
        && ((isBlock(child) && afterBlock) || (itemsOnly && child.tagName !== "BR"))) {
        child.before("\n");
      }
      breakLines(child);
    });
  }
  const heightBefore = root.getBoundingClientRect().height;
  breakLines(root);
  const height = root.getBoundingClientRect().height;
  if (Math.abs(height - heightBefore) > 0.5) throw new Error("The added line breaks changed how the page looks.");

  if (root.outerHTML.includes("{{")) throw new Error("The page's words hold {{, which the canvas would not show.");
  all("input, select, textarea, button, details, option").forEach((element) => {
    ["checked", "disabled", "open", "selected", "readonly"].forEach((name) => {
      if (element.hasAttribute(name)) element.setAttribute(name, "{{ true }}");
    });
    element.removeAttribute("autofocus");
  });
  return { style, markup: root.innerHTML.trim(), height: Math.ceil(height) };
})()
