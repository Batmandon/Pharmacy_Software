/**
 * Shared Component Loader
 * Dynamically loads shared HTML fragments (navbar, footer) into placeholder divs.
 * Also handles the global navbar search form submission.
 */

const POLICY_CONTENT = {
  privacy: {
    title: "Privacy Policy",
    points: [
      "Your name, contact number, delivery address, and uploaded prescriptions are used only to process orders and pharmacist verification.",
      "Prescriptions are stored securely in private storage and reviewed solely by authorized pharmacy staff.",
      "We never sell or share your personal or medical information with third-party marketers.",
    ],
  },
  terms: {
    title: "Terms of Service",
    points: [
      "Schedule H, H1, and X medicines are dispensed only against a valid doctor's prescription verified by our licensed pharmacist.",
      "Product prices, discounts, and availability depend on current batch stock at the time of order confirmation.",
      "Orders may be cancelled or adjusted if a prescription is unclear, expired, or out of stock.",
    ],
  },
  refund: {
    title: "Return & Refund Policy",
    points: [
      "Unopened, non-refrigerated items in original packaging can be returned within 7 days if damaged, expired, or wrongly delivered.",
      "Opened strips/bottles, prescription-dispensed medicines, and temperature-sensitive items are not eligible for return.",
      "Approved refunds are processed back to your original payment method or adjusted on Cash on Delivery.",
    ],
  },
  shipping: {
    title: "Shipping Information",
    points: [
      "Local orders are typically delivered within 24–48 hours after order and prescription confirmation.",
      "Free store pickup is available at Shama Medical Store once your order is marked ready.",
      "Estimated delivery options and charges are shown clearly at checkout before you confirm.",
    ],
  },
};

function openPolicyDialog(policyKey) {
  // Footer policy link click hone par matching policy title aur points #policy-dialog me bhar kar modal open karta hai.
  const entry = POLICY_CONTENT[policyKey];
  const dialog = document.getElementById("policy-dialog");
  const titleEl = document.getElementById("policy-dialog-title");
  const listEl = document.getElementById("policy-dialog-list");
  if (!entry || !dialog || !titleEl || !listEl) return;

  titleEl.textContent = entry.title;
  const items = entry.points.map(function buildPointItem(text) {
    const li = document.createElement("li");
    li.textContent = text;
    return li;
  });
  listEl.replaceChildren(...items);

  if (typeof dialog.showModal === "function") {
    dialog.showModal();
  }
}

function initPolicyDialog(container) {
  // Footer load hone ke baad policy links, close buttons, aur backdrop click par modal open/close handlers lagata hai.
  const dialog = container.querySelector("#policy-dialog");
  if (!dialog) return;

  container.querySelectorAll("[data-policy]").forEach(function bindPolicyLink(link) {
    link.addEventListener("click", function handlePolicyClick(event) {
      event.preventDefault();
      openPolicyDialog(link.dataset.policy);
    });
  });

  dialog.querySelectorAll("[data-policy-close]").forEach(function bindCloseBtn(btn) {
    btn.addEventListener("click", function handlePolicyClose() {
      dialog.close();
    });
  });

  dialog.addEventListener("click", function handleBackdropClick(event) {
    if (event.target === dialog) {
      dialog.close();
    }
  });
}

async function loadComponent(name, placeholderId) {
  const placeholder = document.getElementById(placeholderId);
  if (!placeholder) {
    return;
  }

  try {
    let response = await fetch(`../shared/${name}.html`);
    if (!response.ok) {
      response = await fetch(`../components/${name}.html`);
    }
    if (!response.ok) {
      throw new Error(`Could not load ${name} component (HTTP ${response.status}).`);
    }

    placeholder.innerHTML = await response.text();
    if (name === "footer") {
      initPolicyDialog(placeholder);
    }
  } catch (error) {
    placeholder.textContent = `The ${name} could not be loaded. Refresh the page or check the web server.`;
    placeholder.setAttribute("role", "alert");
    console.error(`Failed to load the ${name} component:`, error);
  }
}

// Global search submit handler
document.addEventListener("submit", function handleGlobalSearch(event) {
  if (!(event.target instanceof HTMLFormElement) || !event.target.matches(".nav-search")) {
    return;
  }

  event.preventDefault();
  const input = event.target.querySelector(".search-input");
  if (!(input instanceof HTMLInputElement)) {
    return;
  }

  const resultsUrl = new URL("searchproduct.html", window.location.href);
  const name = input.value.trim();
  if (name) {
    resultsUrl.searchParams.set("name", name);
  }
  resultsUrl.searchParams.set("page", "1");
  window.location.assign(resultsUrl);
});

// Auto-load common shared components
loadComponent("navbar", "navbar-placeholder");
loadComponent("footer", "footer-placeholder");
