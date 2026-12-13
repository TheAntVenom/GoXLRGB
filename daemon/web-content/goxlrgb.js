// Adds a GoXLRGB button after Help, on the System tab. It copies Help, so it always matches its style.
(() => {
  const ICON = `<svg viewBox="0 0 48 48" width="1em" height="1em" aria-hidden="true">
    ${[[6, "#ff2d1c", 25], [19.5, "#1ce86a", 12], [33, "#2b50ff", 19]].map(([x, color, cap]) =>
      `<rect x="${x}" y="4" width="9" height="40" rx="2" fill="#55595c"/>
       <rect x="${x}" y="${cap}" width="9" height="${44 - cap}" rx="2" fill="${color}"/>
       <rect x="${x - 2}" y="${cap - 4}" width="13" height="8" rx="2" fill="#fff"/>`).join("")}</svg>`;

  async function open() {
    try {
      const response = await fetch("/api/command", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ Daemon: "OpenLighting" }),
      });
      const reply = await response.json();
      if (reply.Error) throw new Error(reply.Error);
    } catch (error) {
      alert("GoXLRGB couldn't be opened: " + error.message);
    }
  }

  function add() {
    const help = document.getElementById("button_title_help")?.closest("a")?.parentElement;
    if (!help || document.getElementById("button_title_goxlrgb")) return;
    const ours = help.cloneNode(true);
    const button = ours.querySelector("button");
    const title = ours.querySelector("#button_title_help");
    ours.querySelector("a").replaceWith(button); // Help is a link, this isn't
    title.id = "button_title_goxlrgb";
    title.textContent = "GoXLRGB";
    button.setAttribute("aria-labelledby", title.id);
    button.querySelector("svg")?.replaceWith(document.createRange().createContextualFragment(ICON));
    button.addEventListener("click", open);
    help.after(ours);
  }

  // The page draws its tabs as they're needed.
  new MutationObserver(add).observe(document.documentElement, { childList: true, subtree: true });
  add();
})();
