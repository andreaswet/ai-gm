const sheet = document.querySelector("#character-sheet");
const tabs = Array.from(sheet.querySelectorAll('[role="tab"]'));
const isDrawer = sheet instanceof HTMLDialogElement;

function selectTab(selectedTab) {
  for (const tab of tabs) {
    const active = tab === selectedTab;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    document.getElementById(tab.getAttribute("aria-controls")).hidden = !active;
  }
}

for (const tab of tabs) {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", (event) => {
    const index = tabs.indexOf(tab);
    const nextTab = {
      ArrowLeft: tabs[(index - 1 + tabs.length) % tabs.length],
      ArrowRight: tabs[(index + 1) % tabs.length],
      Home: tabs[0],
      End: tabs[tabs.length - 1],
    }[event.key];

    if (nextTab) {
      event.preventDefault();
      selectTab(nextTab);
      nextTab.focus();
    }
  });
}

for (const shortcut of document.querySelectorAll("[data-sheet-tab]")) {
  shortcut.addEventListener("click", () => {
    const tab = document.getElementById(shortcut.dataset.sheetTab);
    selectTab(tab);
    if (isDrawer && !sheet.open) {
      sheet.showModal();
    }
    tab.focus();
  });
}
