/**
 * Prescriptions Feature: Customer Upload & Quote Confirmation
 * Handles prescription image selection/drag-drop, upload submission,
 * listing customer prescriptions with medicine quotes, and order confirmation.
 */
import {
  addressText,
  clearMessage,
  formatDate,
  formatPrice,
  readResponse,
  showMessage,
} from "../../shared/utils.js";

const MAX_FILE_BYTES = 5 * 1024 * 1024;
const ALLOWED_MIME_TYPES = new Set(["image/jpeg", "image/png"]);
const ALLOWED_EXTENSIONS = /\.(jpe?g|png)$/i;

const STATUS_META = {
  pending: { label: "Pending Review", badgeClass: "rx-status-pending" },
  awaiting_customer_confirmation: { label: "Confirmation Needed", badgeClass: "rx-status-awaiting" },
  approved: { label: "Approved", badgeClass: "rx-status-approved" },
  rejected: { label: "Rejected", badgeClass: "rx-status-rejected" },
};

let selectedFile = null;
let cachedAddresses = [];

function getApiBaseUrl() {
  if (typeof window !== "undefined" && window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) {
    return window.APP_CONFIG.API_BASE_URL.replace(/\/+$/, "");
  }
  return "/api";
}

function getElements() {
  return {
    dropzone: document.getElementById("rx-dropzone"),
    fileInput: document.getElementById("rx-file-input"),
    fileItem: document.getElementById("rx-file-item"),
    fileName: document.getElementById("rx-file-name"),
    fileDeleteBtn: document.getElementById("rx-file-delete"),
    form: document.getElementById("rx-upload-form"),
    formMessage: document.getElementById("rx-form-message"),
    patientNameInput: document.getElementById("patient-name"),
    contactNumberInput: document.getElementById("contact-number"),
    notesInput: document.getElementById("pharmacist-notes"),
    submitBtn: document.getElementById("rx-submit-btn"),
    listContainer: document.getElementById("my-prescriptions-list"),
    refreshBtn: document.getElementById("rx-refresh-btn"),
  };
}

function validateImageFile(file) {
  if (!file) {
    return "Please select a prescription image (JPG or PNG, max 5 MB).";
  }

  const hasValidMime = ALLOWED_MIME_TYPES.has(file.type);
  const hasValidExt = ALLOWED_EXTENSIONS.test(file.name || "");
  if (!hasValidMime && !hasValidExt) {
    return "Only JPG and PNG images are supported.";
  }

  if (file.size > MAX_FILE_BYTES) {
    return "Image is too large. Maximum allowed size is 5 MB.";
  }

  return "";
}

function setSelectedFile(file) {
  const { fileInput, fileItem, fileName, formMessage } = getElements();

  if (!file) {
    selectedFile = null;
    if (fileInput) {
      fileInput.value = "";
    }
    if (fileName) {
      fileName.textContent = "";
    }
    if (fileItem) {
      fileItem.hidden = true;
    }
    return;
  }

  const validationError = validateImageFile(file);
  if (validationError) {
    selectedFile = null;
    if (fileInput) {
      fileInput.value = "";
    }
    if (fileItem) {
      fileItem.hidden = true;
    }
    showMessage(formMessage, validationError, "error");
    return;
  }

  clearMessage(formMessage);
  selectedFile = file;
  if (fileName) {
    fileName.textContent = file.name;
  }
  if (fileItem) {
    fileItem.hidden = false;
  }
}

function handleFileInputChange(event) {
  const input = event.target;
  const file = input.files && input.files[0] ? input.files[0] : null;
  setSelectedFile(file);
}

function handleDropzoneDragOver(event) {
  event.preventDefault();
  event.currentTarget.classList.add("is-dragover");
}

function handleDropzoneDragLeave(event) {
  event.preventDefault();
  event.currentTarget.classList.remove("is-dragover");
}

function handleDropzoneDrop(event) {
  event.preventDefault();
  event.currentTarget.classList.remove("is-dragover");
  const files = event.dataTransfer ? event.dataTransfer.files : null;
  const file = files && files[0] ? files[0] : null;
  if (file) {
    setSelectedFile(file);
  }
}

function handleDeleteFileClick() {
  setSelectedFile(null);
}

async function handleUploadSubmit(event) {
  event.preventDefault();
  const {
    form,
    formMessage,
    patientNameInput,
    contactNumberInput,
    notesInput,
    submitBtn,
  } = getElements();

  clearMessage(formMessage);

  if (!selectedFile) {
    showMessage(formMessage, "Please attach a JPG or PNG image of your prescription.", "error");
    return;
  }

  const patientName = patientNameInput ? patientNameInput.value.trim() : "";
  const contactNumber = contactNumberInput ? contactNumberInput.value.trim() : "";
  const notes = notesInput ? notesInput.value.trim() : "";

  if (!patientName) {
    showMessage(formMessage, "Please enter the patient's full name.", "error");
    if (patientNameInput) {
      patientNameInput.focus();
    }
    return;
  }

  if (!contactNumber) {
    showMessage(formMessage, "Please enter a contact number.", "error");
    if (contactNumberInput) {
      contactNumberInput.focus();
    }
    return;
  }

  const formData = new FormData();
  formData.append("image", selectedFile);
  formData.append("patient_name", patientName);
  formData.append("contact_number", contactNumber);
  if (notes) {
    formData.append("notes", notes);
  }

  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.textContent = "Submitting...";
  }

  try {
    const response = await fetch(`${getApiBaseUrl()}/prescriptions`, {
      method: "POST",
      credentials: "include",
      body: formData,
    });
    await readResponse(response);

    if (form) {
      form.reset();
    }
    setSelectedFile(null);
    showMessage(formMessage, "Prescription submitted! Our pharmacist will review it shortly.", "success");
    await loadMyPrescriptions();
  } catch (error) {
    showMessage(formMessage, error.message || "Could not submit prescription.", "error");
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.textContent = "Submit Prescription";
    }
  }
}

async function fetchCustomerAddresses() {
  try {
    const response = await fetch(`${getApiBaseUrl()}/addresses`, {
      method: "GET",
      credentials: "include",
      allowUnauthorizedResponse: true,
    });
    if (!response.ok) {
      cachedAddresses = [];
      return;
    }
    const data = await readResponse(response);
    if (Array.isArray(data)) {
      cachedAddresses = data;
    } else if (Array.isArray(data.items)) {
      cachedAddresses = data.items;
    } else if (Array.isArray(data.addresses)) {
      cachedAddresses = data.addresses;
    } else {
      cachedAddresses = [];
    }
  } catch (error) {
    console.error("Failed to load addresses:", error);
    cachedAddresses = [];
  }
}

function createEmptyState(messageText, includeLoginLink) {
  const box = document.createElement("div");
  box.className = "rx-empty-state";

  const p = document.createElement("p");
  p.textContent = messageText;
  if (includeLoginLink) {
    p.append(" ");
    const link = document.createElement("a");
    link.href = "login.html";
    link.textContent = "Log in";
    p.append(link);
    p.append(" to view or submit prescriptions.");
  }

  box.append(p);
  return box;
}

function buildItemsTable(items, totalAmount) {
  const wrapper = document.createElement("div");

  const tableWrap = document.createElement("div");
  tableWrap.className = "rx-items-wrap";

  const table = document.createElement("table");
  table.className = "rx-items-table";

  const thead = document.createElement("thead");
  const headRow = document.createElement("tr");
  const headers = [
    { text: "Medicine", className: "" },
    { text: "Qty", className: "num" },
    { text: "Unit Price", className: "num" },
    { text: "Line Total", className: "num" },
  ];
  for (const header of headers) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = header.text;
    if (header.className) {
      th.className = header.className;
    }
    headRow.append(th);
  }
  thead.append(headRow);
  table.append(thead);

  const tbody = document.createElement("tbody");
  let computedTotal = 0;

  for (const item of items) {
    const tr = document.createElement("tr");
    const qty = Number(item.quantity ?? item.qty ?? 1);
    const unitPrice = Number(item.unit_price ?? item.price ?? 0);
    const lineTotal = item.line_total !== undefined && item.line_total !== null
      ? Number(item.line_total)
      : qty * unitPrice;
    computedTotal += Number.isFinite(lineTotal) ? lineTotal : 0;

    const nameCell = document.createElement("td");
    nameCell.textContent = item.product_name || item.name || `Product #${item.product_id || ""}`;

    const qtyCell = document.createElement("td");
    qtyCell.className = "num";
    qtyCell.textContent = String(qty);

    const priceCell = document.createElement("td");
    priceCell.className = "num";
    priceCell.textContent = formatPrice(unitPrice) || "-";

    const totalCell = document.createElement("td");
    totalCell.className = "num";
    totalCell.textContent = formatPrice(lineTotal) || "-";

    tr.append(nameCell, qtyCell, priceCell, totalCell);
    tbody.append(tr);
  }

  table.append(tbody);
  tableWrap.append(table);
  wrapper.append(tableWrap);

  const displayTotal = totalAmount !== undefined && totalAmount !== null
    ? Number(totalAmount)
    : computedTotal;

  const totalRow = document.createElement("div");
  totalRow.className = "rx-quote-total";
  const totalLabel = document.createElement("span");
  totalLabel.textContent = "Estimated Total:";
  const totalValue = document.createElement("span");
  totalValue.textContent = formatPrice(displayTotal) || "Rs. 0.00";
  totalRow.append(totalLabel, totalValue);
  wrapper.append(totalRow);

  return wrapper;
}

function buildConfirmPanel(prescription) {
  const panel = document.createElement("div");
  panel.className = "rx-confirm-panel";

  const heading = document.createElement("h4");
  heading.className = "rx-confirm-heading";
  heading.textContent = "Confirm & Order Medicines";
  panel.append(heading);

  const cardMsg = document.createElement("div");
  cardMsg.className = "rx-card-message";
  cardMsg.setAttribute("role", "status");
  cardMsg.setAttribute("aria-live", "polite");
  cardMsg.hidden = true;

  const grid = document.createElement("div");
  grid.className = "rx-confirm-grid";

  // Delivery preference
  const deliveryField = document.createElement("div");
  deliveryField.className = "rx-confirm-field";
  const deliveryLabel = document.createElement("label");
  const deliveryId = `rx-delivery-${prescription.id}`;
  deliveryLabel.htmlFor = deliveryId;
  deliveryLabel.textContent = "Delivery Preference";
  const deliverySelect = document.createElement("select");
  deliverySelect.id = deliveryId;
  deliverySelect.append(
    new Option("Home Delivery", "home"),
    new Option("Store Pickup", "pickup")
  );
  deliveryField.append(deliveryLabel, deliverySelect);

  // Address selector (shown when "home" is selected)
  const addressField = document.createElement("div");
  addressField.className = "rx-confirm-field";
  const addressLabel = document.createElement("label");
  const addressId = `rx-address-${prescription.id}`;
  addressLabel.htmlFor = addressId;
  addressLabel.textContent = "Delivery Address";
  const addressSelect = document.createElement("select");
  addressSelect.id = addressId;

  if (cachedAddresses.length === 0) {
    const noAddrOpt = new Option("No saved addresses — add one in My Account", "");
    addressSelect.append(noAddrOpt);
  } else {
    for (const addr of cachedAddresses) {
      const label = addressText(addr) || `Address #${addr.id}`;
      addressSelect.append(new Option(label, String(addr.id)));
    }
  }
  addressField.append(addressLabel, addressSelect);

  // Payment method
  const paymentField = document.createElement("div");
  paymentField.className = "rx-confirm-field";
  const paymentLabel = document.createElement("label");
  const paymentId = `rx-payment-${prescription.id}`;
  paymentLabel.htmlFor = paymentId;
  paymentLabel.textContent = "Payment Method";
  const paymentSelect = document.createElement("select");
  paymentSelect.id = paymentId;
  paymentSelect.append(
    new Option("Cash on Delivery (COD)", "cod"),
    new Option("Online Payment", "online")
  );
  paymentField.append(paymentLabel, paymentSelect);

  grid.append(deliveryField, addressField, paymentField);
  panel.append(grid);

  function syncAddressVisibility() {
    addressField.hidden = deliverySelect.value !== "home";
  }
  deliverySelect.addEventListener("change", syncAddressVisibility);
  syncAddressVisibility();

  const actions = document.createElement("div");
  actions.className = "rx-confirm-actions";

  const confirmBtn = document.createElement("button");
  confirmBtn.type = "button";
  confirmBtn.className = "rx-confirm-btn";
  confirmBtn.textContent = "Confirm & Order Medicines";

  confirmBtn.addEventListener("click", async function handleConfirmClick() {
    cardMsg.hidden = true;

    const deliveryPreference = deliverySelect.value;
    const paymentMethod = paymentSelect.value;
    const selectedAddressId = addressSelect.value ? Number(addressSelect.value) : null;

    if (deliveryPreference === "home" && !selectedAddressId) {
      cardMsg.textContent = "Please add a delivery address in My Account before choosing Home Delivery.";
      cardMsg.className = "rx-card-message is-error";
      cardMsg.hidden = false;
      return;
    }

    const payload = {
      delivery_preference: deliveryPreference,
      payment_method: paymentMethod,
    };
    if (deliveryPreference === "home") {
      payload.address_id = selectedAddressId;
    }

    confirmBtn.disabled = true;
    confirmBtn.textContent = "Confirming...";

    try {
      const response = await fetch(`${getApiBaseUrl()}/prescriptions/${prescription.id}/confirm-order`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify(payload),
      });
      await readResponse(response);

      cardMsg.textContent = "Order confirmed! Thank you for ordering with Shama Medical.";
      cardMsg.className = "rx-card-message is-success";
      cardMsg.hidden = false;
      await loadMyPrescriptions();
    } catch (error) {
      cardMsg.textContent = error.message || "Could not confirm order.";
      cardMsg.className = "rx-card-message is-error";
      cardMsg.hidden = false;
      confirmBtn.disabled = false;
      confirmBtn.textContent = "Confirm & Order Medicines";
    }
  });

  actions.append(confirmBtn);
  panel.append(cardMsg, actions);

  return panel;
}

function renderPrescriptionCard(prescription) {
  const card = document.createElement("article");
  card.className = "rx-card";

  // Header
  const head = document.createElement("div");
  head.className = "rx-card-head";

  const titleWrap = document.createElement("div");
  const title = document.createElement("h3");
  title.className = "rx-card-title";
  title.textContent = `Prescription #${prescription.id} — ${prescription.patient_name || "Patient"}`;

  const meta = document.createElement("p");
  meta.className = "rx-card-meta";
  const createdText = formatDate(prescription.created_at);
  const contactText = prescription.contact_number || "";
  meta.textContent = [contactText, createdText].filter(Boolean).join(" • ");

  titleWrap.append(title, meta);

  const statusKey = String(prescription.status || "pending").toLowerCase();
  const statusInfo = STATUS_META[statusKey] || {
    label: statusKey.replace(/_/g, " "),
    badgeClass: "rx-status-pending",
  };
  const badge = document.createElement("span");
  badge.className = `rx-status-badge ${statusInfo.badgeClass}`;
  badge.textContent = statusInfo.label;

  head.append(titleWrap, badge);
  card.append(head);

  // Reject reason
  if (prescription.reject_reason) {
    const rejectBox = document.createElement("div");
    rejectBox.className = "rx-note-box is-reject";
    const strong = document.createElement("strong");
    strong.textContent = "Rejection Reason: ";
    rejectBox.append(strong, document.createTextNode(prescription.reject_reason));
    card.append(rejectBox);
  }

  // Pharmacist note
  if (prescription.pharmacist_note) {
    const noteBox = document.createElement("div");
    noteBox.className = "rx-note-box is-pharmacist";
    const strong = document.createElement("strong");
    strong.textContent = "Pharmacist Note: ";
    noteBox.append(strong, document.createTextNode(prescription.pharmacist_note));
    card.append(noteBox);
  }

  // Attached items (rejected prescriptions par medicine table kabhi show nahi karte)
  const items = Array.isArray(prescription.items) ? prescription.items : [];
  if (statusKey !== "rejected" && items.length > 0) {
    card.append(buildItemsTable(items, prescription.total_amount ?? prescription.total));
  }

  // Confirmation controls for approved / awaiting_customer_confirmation (when not yet ordered)
  if (!prescription.order_id && (statusKey === "approved" || statusKey === "awaiting_customer_confirmation")) {
    card.append(buildConfirmPanel(prescription));
  }

  return card;
}

export async function loadMyPrescriptions() {
  const { listContainer } = getElements();
  if (!listContainer) {
    return;
  }

  listContainer.replaceChildren(createEmptyState("Loading your prescriptions...", false));

  try {
    const response = await fetch(`${getApiBaseUrl()}/prescriptions`, {
      method: "GET",
      credentials: "include",
      allowUnauthorizedResponse: true,
    });

    if (response.status === 401) {
      listContainer.replaceChildren(createEmptyState("Please log in to see your uploaded prescriptions.", true));
      return;
    }

    const data = await readResponse(response);
    const items = Array.isArray(data) ? data : (data.items || data.prescriptions || []);

    if (items.length === 0) {
      listContainer.replaceChildren(
        createEmptyState("You have not uploaded any prescriptions yet.", false)
      );
      return;
    }

    const hasConfirmable = items.some(function isConfirmable(rx) {
      const s = String(rx.status || "").toLowerCase();
      return !rx.order_id && (s === "approved" || s === "awaiting_customer_confirmation");
    });
    if (hasConfirmable) {
      await fetchCustomerAddresses();
    }

    const fragment = document.createDocumentFragment();
    for (const prescription of items) {
      fragment.append(renderPrescriptionCard(prescription));
    }
    listContainer.replaceChildren(fragment);
  } catch (error) {
    listContainer.replaceChildren(
      createEmptyState(error.message || "Could not load prescriptions.", false)
    );
  }
}

export function initPrescriptionUploadPage() {
  const {
    dropzone,
    fileInput,
    fileDeleteBtn,
    form,
    refreshBtn,
  } = getElements();

  if (fileInput) {
    fileInput.addEventListener("change", handleFileInputChange);
  }
  if (dropzone) {
    dropzone.addEventListener("dragover", handleDropzoneDragOver);
    dropzone.addEventListener("dragleave", handleDropzoneDragLeave);
    dropzone.addEventListener("drop", handleDropzoneDrop);
  }
  if (fileDeleteBtn) {
    fileDeleteBtn.addEventListener("click", handleDeleteFileClick);
  }
  if (form) {
    form.addEventListener("submit", handleUploadSubmit);
  }
  if (refreshBtn) {
    refreshBtn.addEventListener("click", loadMyPrescriptions);
  }

  loadMyPrescriptions();
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initPrescriptionUploadPage);
  } else {
    initPrescriptionUploadPage();
  }
}
