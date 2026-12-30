const $ = id => document.getElementById(id);
const COLORS = {diseased:"#e97773",healthy:"#69c99b",chili_unripe:"#20b7c8",chili_turning:"#d1db45",chili_ripe:"#d54343",chili_flower:"#4d9fe6"};
const LABELS = {diseased:"Lá bệnh",healthy:"Lá khỏe",chili_unripe:"Trái xanh",chili_turning:"Trái chuyển màu",chili_ripe:"Trái chín",chili_flower:"Hoa ớt"};

async function request(path, body){
  const options=body===undefined ? {cache:"no-store"} :
    {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)};
  const response=await fetch(path, options);
  const data=await response.json().catch(()=>{throw new Error(`Máy chủ trả HTTP ${response.status}`);});
  if(!response.ok)throw new Error(data.error||`HTTP ${response.status}`);
  return data;
}

/* Navigation changes visibility only; live device and review state stay mounted. */
(() => {
  const notify = () => requestAnimationFrame(() => window.dispatchEvent(new Event("workspace:change")));
  for (const list of document.querySelectorAll('[role="tablist"]')) {
    const tabs = [...list.querySelectorAll('[role="tab"]')];
    function activate(tab, focus = false) {
      for (const item of tabs) {
        const active = item === tab;
        item.setAttribute("aria-selected", String(active));
        item.tabIndex = active ? 0 : -1;
        document.getElementById(item.dataset.tab).hidden = !active;
      }
      if (focus) tab.focus();
      notify();
    }
    for (const tab of tabs) {
      tab.addEventListener("click", () => activate(tab));
      tab.addEventListener("keydown", event => {
        const index = tabs.indexOf(tab);
        const next = {ArrowRight: (index + 1) % tabs.length,
          ArrowLeft: (index + tabs.length - 1) % tabs.length,
          Home: 0, End: tabs.length - 1}[event.key];
        if (next !== undefined) { event.preventDefault(); activate(tabs[next], true); }
      });
    }
  }
  const workspace = document.querySelector(".learning-workspace");
  if (!workspace) return;
  window.showReviewPane = pane => {
    workspace.dataset.activePane = pane;
    for (const button of document.querySelectorAll("[data-show-pane]"))
      button.setAttribute("aria-pressed", String(button.dataset.showPane === pane));
    notify();
  };
  for (const button of document.querySelectorAll("[data-show-pane]"))
    button.addEventListener("click", () => window.showReviewPane(button.dataset.showPane));
})();
