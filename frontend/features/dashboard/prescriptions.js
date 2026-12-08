/**
 * Dashboard Feature: Prescriptions Review Controller
 * Handles listing customer prescriptions, filtering by status, searching medicines,
 * building medicine quotes, and submitting pharmacist review decisions.
 */
import {
  clearMessage,
  formatDate,
  formatPrice,
  readResponse,
  renderTableMessage,
  showMessage,
  showToast,
} from "../../shared/utils.js";
import { DASHBOARD_CONFIG, DASHBOARD_PATHS, request } from "./api.js";

const STATUS_LABELS = {
  pending: "Pending Review",
  awaiting_customer_confirmation: "Confirmation Needed",
  approved: "Approved",
  rejected: "Rejected",
};

const rxState = {
  status: "",
  seq: 0,
  searchTimer: null,
  searchSeq: 0,
  activePrescription: null,
  selectedItems: [],
};

function getApiBaseUrl() {
  if (typeof window !== "undefined" && window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) {
    return window.APP_CONFIG.API_BASE_URL.replace(/\/+$/, "");
  }
  return "/api";
}

function getElements() {
  return {
    statusFilter: document.getElementById("rx-status-filter"),
    refreshBtn: document.getElementById("rx-admin-refresh"),
    tableBody: document.getElementById("rx-table-body"),
    emptyMsg: document.getElementById("rx-empty"),
    dialog: document.getElementById("rx-review-dialog"),
    form: document.getElementById("rx-review-form"),
    dialogTitle: document.getElementById("rx-dialog-title"),
    reviewMessage: document.getElementById("rx-review-message"),
    reviewImage: document.getElementById("rx-review-image"),
    reviewPatient: document.getElementById("rx-review-patient"),
    reviewContact: document.getElementById("rx-review-contact"),
    reviewNotes: document.getElementById("rx-review-notes"),
    medSearch: document.getElementById("rx-med-search"),
    medResults: document.getElementById("rx-med-results"),
    selectedList: document.getElementById("rx-selected-items"),
    reviewTotal: document.getElementById("rx-review-total"),
    reviewStatus: document.getElementById("rx-review-status"),
    pharmacistNoteField: document.getElementById("rx-pharmacist-note-field"),
    pharmacistNoteOpt: document.getElementById("rx-pharmacist-note-opt"),
    pharmacistNoteInput: document.getElementById("rx-pharmacist-note"),
    rejectReasonField: document.getElementById("rx-reject-reason-field"),
    rejectReasonInput: document.getElementById("rx-reject-reason"),
    submitBtn: document.getElementById("rx-review-submit"),
  };
}

function createStatusBadge(statusKey) {
  const normalized = String(statusKey || "pending").toLowerCase();
  const badge = document.createElement("span");
  badge.className = `status status-${normalized}`;
  badge.textContent = STATUS_LABELS[normalized] || normalized.replace(/_/g, " ");
  return badge;
}

function renderPrescriptionRow(prescription) {
  const tr = document.createElement("tr");
  tr.dataset.id = String(prescription.id);

  const idCell = document.createElement("td");
  idCell.textContent = `#${prescription.id}`;

  const patientCell = document.createElement("td");
  patientCell.textContent = prescription.patient_name || "Unknown";

  const contactCell = document.createElement("td");
  contactCell.textContent = prescription.contact_number || "-";

  const dateCell = document.createElement("td");
  dateCell.textContent = formatDate(prescription.created_at) || "-";

  const statusCell = document.createElement("td");
  statusCell.append(createStatusBadge(prescription.status));

  const actionCell = document.createElement("td");
  const reviewBtn = document.createElement("button");
  reviewBtn.type = "button";
  reviewBtn.className = "btn btn-ghost btn-sm";
  reviewBtn.textContent = "Review";
  reviewBtn.addEventListener("click", function handleOpenReview() {
    openReviewDialog(prescription);
  });
  actionCell.append(reviewBtn);

  tr.append(idCell, patientCell, contactCell, dateCell, statusCell, actionCell);
  return tr;
}

export async function loadPrescriptions() {
  const { tableBody, emptyMsg } = getElements();
  if (!tableBody) {
    return;
  }

  const requestSeq = ++rxState.seq;
  if (emptyMsg) {
    emptyMsg.hidden = true;
  }
  renderTableMessage(tableBody, 6, "Loading prescriptions...");

  const params = {};
  if (rxState.status) {
    params.status = rxState.status;
  }

  try {
    const data = await request("GET", DASHBOARD_PATHS.adminPrescriptions, {
      params,
      allowArray: true,
    });
    if (requestSeq !== rxState.seq) {
      return;
    }

    const items = Array.isArray(data) ? data : (data.items || data.prescriptions || []);
    if (items.length === 0) {
      tableBody.replaceChildren();
      if (emptyMsg) {
        emptyMsg.hidden = false;
      }
      return;
    }

    const fragment = document.createDocumentFragment();
    for (const prescription of items) {
      fragment.append(renderPrescriptionRow(prescription));
    }
    tableBody.replaceChildren(fragment);
  } catch (error) {
    if (error.redirecting || requestSeq !== rxState.seq) {
      return;
    }
    renderTableMessage(tableBody, 6, error.message || "Could not load prescriptions.");
  }
}

function updateDecisionFieldsVisibility() {
  const {
    reviewStatus,
    pharmacistNoteField,
    pharmacistNoteOpt,
    pharmacistNoteInput,
    rejectReasonField,
  } = getElements();
  if (!reviewStatus) {
    return;
  }
  const statusVal = reviewStatus.value;
  const isRejected = statusVal === "rejected";
  const needsConfirmationNote = statusVal === "awaiting_customer_confirmation";

  if (rejectReasonField) {
    rejectReasonField.hidden = !isRejected;
  }
  if (pharmacistNoteField) {
    pharmacistNoteField.hidden = isRejected;
  }
  if (pharmacistNoteOpt) {
    pharmacistNoteOpt.textContent = needsConfirmationNote ? "(required)" : "(optional)";
  }
  if (pharmacistNoteInput) {
    pharmacistNoteInput.required = needsConfirmationNote;
  }
}

function renderSelectedItems() {
  const { selectedList, reviewTotal } = getElements();
  if (!selectedList) {
    return;
  }

  if (rxState.selectedItems.length === 0) {
    const emptyNote = document.createElement("p");
    emptyNote.className = "rx-selected-empty";
    emptyNote.textContent = "No medicines added yet. Search above to add items.";
    selectedList.replaceChildren(emptyNote);
    if (reviewTotal) {
      reviewTotal.textContent = formatPrice(0) || "Rs. 0.00";
    }
    return;
  }

  const fragment = document.createDocumentFragment();
  let totalAmount = 0;

  for (const item of rxState.selectedItems) {
    const unitPrice = Number(item.unit_price ?? 0);
    const lineTotal = unitPrice * item.quantity;
    totalAmount += Number.isFinite(lineTotal) ? lineTotal : 0;

    const row = document.createElement("div");
    row.className = "rx-selected-row";

    const nameSpan = document.createElement("span");
    nameSpan.className = "rx-selected-name";
    nameSpan.textContent = item.name;
    nameSpan.title = item.name;

    const qtyInput = document.createElement("input");
    qtyInput.type = "number";
    qtyInput.className = "input input-sm";
    qtyInput.min = "1";
    qtyInput.max = "999";
    qtyInput.value = String(item.quantity);
    qtyInput.setAttribute("aria-label", `Quantity for ${item.name}`);
    qtyInput.addEventListener("change", function handleQtyChange() {
      const parsed = Math.max(1, Math.floor(Number(qtyInput.value) || 1));
      item.quantity = parsed;
      qtyInput.value = String(parsed);
      renderSelectedItems();
    });

    const priceSpan = document.createElement("span");
    priceSpan.className = "rx-selected-price";
    priceSpan.textContent = formatPrice(lineTotal) || "-";

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "icon-btn";
    removeBtn.setAttribute("aria-label", `Remove ${item.name}`);
    const removeIcon = document.createElement("i");
    removeIcon.className = "fa-solid fa-trash-can";
    removeIcon.setAttribute("aria-hidden", "true");
    removeBtn.append(removeIcon);
    removeBtn.addEventListener("click", function handleRemoveItem() {
      rxState.selectedItems = rxState.selectedItems.filter(function keepOther(entry) {
        return entry.product_id !== item.product_id;
      });
      renderSelectedItems();
    });

    row.append(nameSpan, qtyInput, priceSpan, removeBtn);
    fragment.append(row);
  }

  selectedList.replaceChildren(fragment);
  if (reviewTotal) {
    reviewTotal.textContent = formatPrice(totalAmount) || "Rs. 0.00";
  }
}

function addMedicineToQuote(product) {
  const productId = Number(product.id ?? product.product_id);
  if (!Number.isFinite(productId) || productId <= 0) {
    return;
  }

  const existing = rxState.selectedItems.find(function matchProduct(entry) {
    return entry.product_id === productId;
  });

  if (existing) {
    existing.quantity += 1;
  } else {
    const unitPrice = Number(product.selling_price ?? product.mrp ?? product.price ?? 0);
    rxState.selectedItems.push({
      product_id: productId,
      name: product.name || product.product_name || `Product #${productId}`,
      unit_price: Number.isFinite(unitPrice) ? unitPrice : 0,
      quantity: 1,
    });
  }

  renderSelectedItems();
}

function renderMedicineSuggestions(products) {
  const { medResults, medSearch } = getElements();
  if (!medResults) {
    return;
  }

  if (!products || products.length === 0) {
    const empty = document.createElement("div");
    empty.className = "catalog-suggestion-item";
    empty.textContent = "No medicines found.";
    medResults.replaceChildren(empty);
    medResults.hidden = false;
    return;
  }

  const fragment = document.createDocumentFragment();
  for (const product of products) {
    const item = document.createElement("div");
    item.className = "catalog-suggestion-item";
    item.tabIndex = 0;

    const nameRow = document.createElement("div");
    nameRow.className = "catalog-suggestion-name-row";

    const name = document.createElement("span");
    name.className = "catalog-suggestion-name";
    name.textContent = product.name || "Unnamed product";

    const price = document.createElement("span");
    price.className = "catalog-suggestion-badge";
    const selling = Number(product.selling_price ?? product.mrp ?? product.price ?? 0);
    price.textContent = formatPrice(selling) || "Rs. 0.00";

    nameRow.append(name, price);
    item.append(nameRow);

    if (product.brand_name || product.pack_size) {
      const sub = document.createElement("div");
      sub.className = "catalog-suggestion-sub";
      sub.textContent = [product.brand_name, product.pack_size].filter(Boolean).join(" • ");
      item.append(sub);
    }

    item.addEventListener("click", function handleSelectSuggestion() {
      addMedicineToQuote(product);
      medResults.hidden = true;
      if (medSearch) {
        medSearch.value = "";
      }
    });

    fragment.append(item);
  }

  medResults.replaceChildren(fragment);
  medResults.hidden = false;
}

async function searchMedicines(query) {
  const { medResults } = getElements();
  const trimmed = String(query || "").trim();
  if (!trimmed) {
    if (medResults) {
      medResults.hidden = true;
      medResults.replaceChildren();
    }
    return;
  }

  const seq = ++rxState.searchSeq;
  try {
    const url = new URL(`${getApiBaseUrl()}${DASHBOARD_PATHS.productSearch}`, window.location.origin);
    url.searchParams.set("name", trimmed);
    const response = await fetch(url, {
      method: "GET",
      credentials: "include",
    });
    if (seq !== rxState.searchSeq) {
      return;
    }
    if (response.status === 404) {
      renderMedicineSuggestions([]);
      return;
    }
    const data = await readResponse(response);
    const products = Array.isArray(data) ? data : (data.items || data.products || []);
    renderMedicineSuggestions(products);
  } catch (error) {
    if (seq !== rxState.searchSeq) {
      return;
    }
    renderMedicineSuggestions([]);
  }
}

export function openReviewDialog(prescription) {
  const {
    dialog,
    dialogTitle,
    reviewMessage,
    reviewImage,
    reviewPatient,
    reviewContact,
    reviewNotes,
    medSearch,
    medResults,
    reviewStatus,
    pharmacistNoteInput,
    rejectReasonInput,
  } = getElements();

  rxState.activePrescription = prescription;
  rxState.selectedItems = Array.isArray(prescription.items)
    ? prescription.items.map(function mapItem(item) {
        return {
          product_id: Number(item.product_id),
          name: item.product_name || item.name || `Product #${item.product_id}`,
          unit_price: Number(item.unit_price ?? item.price ?? 0),
          quantity: Math.max(1, Number(item.quantity ?? item.qty ?? 1)),
        };
      })
    : [];

  clearMessage(reviewMessage);

  if (dialogTitle) {
    dialogTitle.textContent = `Review Prescription #${prescription.id}`;
  }
  if (reviewImage) {
    reviewImage.src = `${getApiBaseUrl()}${DASHBOARD_PATHS.prescriptions}/${prescription.id}/file`;
  }
  if (reviewPatient) {
    reviewPatient.textContent = prescription.patient_name || "-";
  }
  if (reviewContact) {
    reviewContact.textContent = prescription.contact_number || "-";
  }
  if (reviewNotes) {
    reviewNotes.textContent = prescription.notes || "No special notes provided.";
  }
  if (medSearch) {
    medSearch.value = "";
  }
  if (medResults) {
    medResults.hidden = true;
    medResults.replaceChildren();
  }
  if (reviewStatus) {
    const current = String(prescription.status || "");
    const allowed = ["approved", "awaiting_customer_confirmation", "rejected"];
    reviewStatus.value = allowed.includes(current) ? current : "approved";
  }
  if (pharmacistNoteInput) {
    pharmacistNoteInput.value = prescription.pharmacist_note || "";
  }
  if (rejectReasonInput) {
    rejectReasonInput.value = prescription.reject_reason || "";
  }

  updateDecisionFieldsVisibility();
  renderSelectedItems();

  if (dialog && typeof dialog.showModal === "function") {
    dialog.showModal();
  }
}

async function handleReviewSubmit(event) {
  event.preventDefault();
  const {
    dialog,
    reviewMessage,
    reviewStatus,
    pharmacistNoteInput,
    rejectReasonInput,
    submitBtn,
  } = getElements();

  const prescription = rxState.activePrescription;
  if (!prescription) {
    return;
  }

  clearMessage(reviewMessage);

  const statusValue = reviewStatus ? reviewStatus.value : "approved";
  const pharmacistNote = pharmacistNoteInput ? pharmacistNoteInput.value.trim() : "";
  const rejectReason = rejectReasonInput ? rejectReasonInput.value.trim() : "";

  if (statusValue === "rejected" && !rejectReason) {
    showMessage(reviewMessage, "Please provide a rejection reason (e.g., missing doctor details).", "error");
    if (rejectReasonInput) {
      rejectReasonInput.focus();
    }
    return;
  }

  if (statusValue === "awaiting_customer_confirmation" && !pharmacistNote) {
    showMessage(reviewMessage, "Please enter a pharmacist note explaining what the customer needs to confirm.", "error");
    if (pharmacistNoteInput) {
      pharmacistNoteInput.focus();
    }
    return;
  }

  if (statusValue !== "rejected" && rxState.selectedItems.length === 0) {
    showMessage(reviewMessage, "Please add at least one medicine before approving or requesting confirmation.", "error");
    return;
  }

  // Reject status par medicines empty bhejte hain taaki koi medicine customer tak na jaaye.
  const payload = {
    status: statusValue,
    items: statusValue === "rejected"
      ? []
      : rxState.selectedItems.map(function serializeItem(item) {
          return {
            product_id: item.product_id,
            quantity: item.quantity,
          };
        }),
  };

  if (statusValue === "rejected") {
    payload.reject_reason = rejectReason;
  } else if (pharmacistNote) {
    payload.pharmacist_note = pharmacistNote;
  }

  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.textContent = "Saving...";
  }

  try {
    await request("PATCH", `${DASHBOARD_PATHS.adminPrescriptions}/${prescription.id}/review`, {
      body: payload,
    });
    if (dialog && typeof dialog.close === "function") {
      dialog.close();
    }
    showToast(`Prescription #${prescription.id} updated.`);
    await loadPrescriptions();
  } catch (error) {
    if (!error.redirecting) {
      showMessage(reviewMessage, error.message || "Could not submit review.", "error");
    }
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.textContent = "Submit Review";
    }
  }
}

export function initPrescriptions() {
  const {
    statusFilter,
    refreshBtn,
    medSearch,
    medResults,
    reviewStatus,
    form,
  } = getElements();

  if (statusFilter) {
    statusFilter.addEventListener("change", function handleStatusFilterChange() {
      rxState.status = statusFilter.value;
      loadPrescriptions();
    });
  }

  if (refreshBtn) {
    refreshBtn.addEventListener("click", loadPrescriptions);
  }

  if (reviewStatus) {
    reviewStatus.addEventListener("change", updateDecisionFieldsVisibility);
  }

  if (medSearch) {
    medSearch.addEventListener("input", function handleMedSearchInput() {
      clearTimeout(rxState.searchTimer);
      rxState.searchTimer = setTimeout(function runSearch() {
        searchMedicines(medSearch.value);
      }, DASHBOARD_CONFIG.SEARCH_DELAY);
    });
  }

  document.addEventListener("click", function handleOutsideClick(event) {
    if (medResults && !medResults.hidden && !event.target.closest("#rx-med-search, #rx-med-results")) {
      medResults.hidden = true;
    }
  });

  if (form) {
    form.addEventListener("submit", handleReviewSubmit);
  }
}
