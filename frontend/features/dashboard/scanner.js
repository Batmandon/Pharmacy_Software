/**
 * Dashboard Feature: QR & Barcode Scanner
 * Lazy-loads @zxing/browser from jsDelivr ESM CDN for camera and image-file scanning,
 * and parses Indian medicine QR codes (Fields #2-#7) as well as JSON, GS1, URL, and text formats.
 */

const ZXING_ESM_URL = "https://cdn.jsdelivr.net/npm/@zxing/browser@0.1.5/+esm";

let zxingModule = null;
let zxingModulePromise = null;
let activeControls = null;
let activeVideoElement = null;
let scanSessionId = 0;

/**
 * Lazy-load @zxing/browser ESM module once and cache it.
 */
async function loadZxing() {
  if (zxingModule) {
    return zxingModule;
  }
  if (!zxingModulePromise) {
    zxingModulePromise = import(ZXING_ESM_URL);
  }
  try {
    zxingModule = await zxingModulePromise;
    return zxingModule;
  } catch (error) {
    zxingModulePromise = null;
    const detail = error && error.message ? error.message : "";
    throw new Error(`Could not load barcode scanner library. ${detail}`.trim());
  }
}

/**
 * Check whether an error is ZXing's normal "no barcode found in frame" exception.
 */
function isNotFoundError(error) {
  if (!error) return false;
  const name = String(error.name || "");
  const message = String(error.message || "");
  return name === "NotFoundException" || name === "NotFoundException2" || message.includes("No MultiFormat Readers were able to detect the code");
}

/**
 * Convert camera/permission errors into clear inline messages for admins.
 */
function formatCameraError(error) {
  if (!error) {
    return "Could not access the camera.";
  }
  const name = String(error.name || "");
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Camera permission was denied. Allow camera access in your browser settings or upload an image instead.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No camera was found on this device. You can upload a QR/barcode image instead.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "The camera is currently in use by another app. Close it and try again, or upload an image.";
  }
  if (name === "OverconstrainedError") {
    return "The selected camera is not available. Try another camera or upload an image.";
  }
  return error.message || "Could not start the camera.";
}

/**
 * Pick a preferred rear/environment camera from a list of video input devices.
 */
function pickPreferredDeviceId(devices) {
  if (!Array.isArray(devices) || devices.length === 0) {
    return undefined;
  }
  for (let i = 0; i < devices.length; i += 1) {
    const label = String(devices[i].label || "").toLowerCase();
    if (label.includes("back") || label.includes("rear") || label.includes("environment")) {
      return devices[i].deviceId;
    }
  }
  return devices[0].deviceId;
}

/**
 * Stop any active camera stream and release all media tracks.
 */
export function stopCameraScan(videoElement = null) {
  scanSessionId += 1;

  if (activeControls && typeof activeControls.stop === "function") {
    try {
      activeControls.stop();
    } catch {
      // Ignore cleanup errors if stream was already stopped
    }
  }
  activeControls = null;

  const targetVideo = videoElement || activeVideoElement;
  if (targetVideo && targetVideo.srcObject) {
    const stream = targetVideo.srcObject;
    if (typeof stream.getTracks === "function") {
      const tracks = stream.getTracks();
      for (let i = 0; i < tracks.length; i += 1) {
        tracks[i].stop();
      }
    }
    targetVideo.srcObject = null;
  }
  activeVideoElement = null;
}

/**
 * Process a single video frame decode callback from ZXing.
 */
function handleDecodedFrame(scanState, result, error, frameControls) {
  if (scanState.sessionId !== scanSessionId || scanState.hasResolved) {
    return;
  }
  if (result) {
    scanState.hasResolved = true;
    if (frameControls && typeof frameControls.stop === "function") {
      frameControls.stop();
    }
    stopCameraScan(scanState.videoElement);
    if (scanState.onResult) {
      scanState.onResult(result.getText());
    }
    return;
  }
  if (error && !isNotFoundError(error)) {
    // Non-fatal frame decode errors are ignored while streaming
  }
}

/**
 * Start live camera scanning on the given <video> element.
 */
export async function startCameraScan(options) {
  const videoElement = options.videoElement;
  const deviceId = options.deviceId || "";
  const onResult = options.onResult;
  const onError = options.onError;
  const onCamerasReady = options.onCamerasReady;

  if (!videoElement) {
    if (onError) onError("Scanner video element is missing.");
    return;
  }

  if (
    typeof navigator === "undefined" ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.getUserMedia !== "function"
  ) {
    if (onError) {
      onError("Camera access requires a secure (HTTPS or localhost) connection. Use Upload image instead.");
    }
    return;
  }

  stopCameraScan(videoElement);
  const currentSession = scanSessionId;
  activeVideoElement = videoElement;

  try {
    const zxing = await loadZxing();
    if (currentSession !== scanSessionId) return;

    const BrowserMultiFormatReader = zxing.BrowserMultiFormatReader;
    const reader = new BrowserMultiFormatReader();

    let devices = [];
    try {
      devices = await BrowserMultiFormatReader.listVideoInputDevices();
    } catch {
      devices = [];
    }

    if (currentSession !== scanSessionId) return;

    if (onCamerasReady) {
      onCamerasReady(devices);
    }

    const selectedDeviceId = deviceId || pickPreferredDeviceId(devices);
    const scanState = {
      sessionId: currentSession,
      videoElement,
      onResult,
      hasResolved: false,
    };

    const controls = await reader.decodeFromVideoDevice(
      selectedDeviceId,
      videoElement,
      (result, error, frameControls) => {
        handleDecodedFrame(scanState, result, error, frameControls);
      }
    );

    if (currentSession !== scanSessionId) {
      if (controls && typeof controls.stop === "function") {
        controls.stop();
      }
      stopCameraScan(videoElement);
      return;
    }

    activeControls = controls;
  } catch (error) {
    stopCameraScan(videoElement);
    if (onError) {
      onError(formatCameraError(error));
    }
  }
}

/**
 * Decode a QR code or barcode from an uploaded image File.
 */
export async function scanImageFile(file) {
  if (!file) {
    throw new Error("Please select an image file.");
  }
  if (file.type && !file.type.startsWith("image/")) {
    throw new Error("Please select a valid image file (PNG, JPG, WebP, etc.).");
  }

  const zxing = await loadZxing();
  const BrowserMultiFormatReader = zxing.BrowserMultiFormatReader;
  const reader = new BrowserMultiFormatReader();

  const objectUrl = URL.createObjectURL(file);
  try {
    const result = await reader.decodeFromImageUrl(objectUrl);
    if (!result || !result.getText()) {
      throw new Error("No readable QR code or barcode was found in that image.");
    }
    return result.getText();
  } catch (error) {
    if (isNotFoundError(error)) {
      throw new Error("No readable QR code or barcode was found in that image.");
    }
    throw new Error(error.message || "Could not read a QR code or barcode from that image.");
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

// ===================== BARCODE / QR PAYLOAD PARSING =====================

const MONTH_MAP = {
  jan: 1, january: 1,
  feb: 2, february: 2,
  mar: 3, march: 3,
  apr: 4, april: 4,
  may: 5,
  jun: 6, june: 6,
  jul: 7, july: 7,
  aug: 8, august: 8,
  sep: 9, sept: 9, september: 9,
  oct: 10, october: 10,
  nov: 11, november: 11,
  dec: 12, december: 12,
};

function pad2(num) {
  return String(num).padStart(2, "0");
}

function getLastDayOfMonth(year, month) {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function expandTwoDigitYear(twoDigit) {
  const num = Number(twoDigit);
  return num >= 70 ? 1900 + num : 2000 + num;
}

/**
 * Normalize common date formats (YYYY-MM-DD, DD/MM/YYYY, MM/YYYY, MMM YYYY, GS1 YYMMDD) to YYYY-MM-DD.
 */
export function normalizeDateToIso(rawValue, isExpiry = false) {
  if (!rawValue) return "";
  const text = String(rawValue).trim();
  if (!text) return "";

  // YYYY-MM-DD or YYYY/MM/DD
  let match = text.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/);
  if (match) {
    const year = Number(match[1]);
    const month = Number(match[2]);
    const day = Number(match[3]);
    if (month >= 1 && month <= 12 && day >= 1 && day <= 31) {
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  // DD/MM/YYYY or DD-MM-YYYY or DD.MM.YYYY
  match = text.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/);
  if (match) {
    const day = Number(match[1]);
    const month = Number(match[2]);
    const year = Number(match[3]);
    if (month >= 1 && month <= 12 && day >= 1 && day <= 31) {
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  // DD/MM/YY or DD-MM-YY
  match = text.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2})$/);
  if (match) {
    const day = Number(match[1]);
    const month = Number(match[2]);
    const year = expandTwoDigitYear(match[3]);
    if (month >= 1 && month <= 12 && day >= 1 && day <= 31) {
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  // MM/YYYY or MM-YYYY
  match = text.match(/^(\d{1,2})[-/.](\d{4})$/);
  if (match) {
    const month = Number(match[1]);
    const year = Number(match[2]);
    if (month >= 1 && month <= 12) {
      const day = isExpiry ? getLastDayOfMonth(year, month) : 1;
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  // MM/YY or MM-YY
  match = text.match(/^(\d{1,2})[-/.](\d{2})$/);
  if (match) {
    const month = Number(match[1]);
    const year = expandTwoDigitYear(match[2]);
    if (month >= 1 && month <= 12) {
      const day = isExpiry ? getLastDayOfMonth(year, month) : 1;
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  // DD MMM YYYY (e.g. 15 Jan 2025)
  match = text.match(/^(\d{1,2})[\s-]+([A-Za-z]+)[\s-]+(\d{2,4})$/);
  if (match) {
    const day = Number(match[1]);
    const month = MONTH_MAP[match[2].toLowerCase()];
    const year = match[3].length === 2 ? expandTwoDigitYear(match[3]) : Number(match[3]);
    if (month && day >= 1 && day <= 31) {
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  // MMM YYYY or MMM-YY (e.g. Jan 2025, Dec-27)
  match = text.match(/^([A-Za-z]+)[\s-]+(\d{2,4})$/);
  if (match) {
    const month = MONTH_MAP[match[1].toLowerCase()];
    const year = match[2].length === 2 ? expandTwoDigitYear(match[2]) : Number(match[2]);
    if (month) {
      const day = isExpiry ? getLastDayOfMonth(year, month) : 1;
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  // GS1 YYMMDD
  match = text.match(/^(\d{2})(\d{2})(\d{2})$/);
  if (match) {
    const year = expandTwoDigitYear(match[1]);
    const month = Number(match[2]);
    let day = Number(match[3]);
    if (month >= 1 && month <= 12 && day >= 0 && day <= 31) {
      if (day === 0) {
        day = isExpiry ? getLastDayOfMonth(year, month) : 1;
      }
      return `${year}-${pad2(month)}-${pad2(day)}`;
    }
  }

  return "";
}

/**
 * Extract company name from "Manufacturer's Name & Address" (Field #4).
 * Takes the segment before address separators (newline, comma, semicolon).
 */
export function extractManufacturerName(rawValue) {
  if (!rawValue) return "";
  const firstLine = String(rawValue).split(/\r?\n/)[0].trim();
  if (!firstLine) return "";

  const parts = firstLine.split(/[;,]/);
  const company = parts[0].trim();
  return company || firstLine;
}

/**
 * Parse Proper & Generic Name / Composition (Field #2) into [{ name, strength }].
 */
export function parseSaltsText(rawValue) {
  if (!rawValue) return [];

  if (Array.isArray(rawValue)) {
    const results = [];
    for (let i = 0; i < rawValue.length; i += 1) {
      const item = rawValue[i];
      if (typeof item === "string") {
        const parsed = parseSaltsText(item);
        for (let j = 0; j < parsed.length; j += 1) {
          results.push(parsed[j]);
        }
      } else if (item && typeof item === "object") {
        const name = String(item.name || item.salt || item.salt_name || "").trim();
        const strength = String(item.strength || "").trim();
        if (name) {
          results.push({ name, strength });
        }
      }
    }
    return results;
  }

  const text = String(rawValue).trim();
  if (!text) return [];

  // Split by +, &, /, ; outside parentheses
  const segments = [];
  let current = "";
  let depth = 0;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "(") depth += 1;
    else if (ch === ")" && depth > 0) depth -= 1;

    if (depth === 0 && (ch === "+" || ch === "&" || ch === ";")) {
      if (current.trim()) segments.push(current.trim());
      current = "";
    } else {
      current += ch;
    }
  }
  if (current.trim()) segments.push(current.trim());

  const salts = [];
  for (let i = 0; i < segments.length; i += 1) {
    let part = segments[i].trim();
    if (!part) continue;

    let name = part;
    let strength = "";

    // Pattern 1: "Paracetamol (650 mg)"
    const parenMatch = part.match(/^([^(]+)\(([^)]+)\)\s*$/);
    if (parenMatch) {
      name = parenMatch[1].trim();
      strength = parenMatch[2].trim();
    } else {
      // Pattern 2: "Paracetamol IP 650 mg" or "Amoxycillin 500mg"
      const strengthMatch = part.match(/^(.*?)\s+(\d+(?:\.\d+)?\s*(?:mg|mcg|g|gm|ml|l|iu|%|w\/v|w\/w)(?:\s*\/\s*\d+(?:\.\d+)?\s*(?:ml|mg|g))?)$/i);
      if (strengthMatch && strengthMatch[1].trim()) {
        name = strengthMatch[1].trim();
        strength = strengthMatch[2].trim();
      }
    }

    // Remove trailing pharmacopoeia tags (IP, BP, USP) from salt name for cleaner lookup matching
    name = name.replace(/\b(?:I\.?P\.?|B\.?P\.?|U\.?S\.?P\.?)\b\.?$/i, "").trim();

    if (name) {
      salts.push({ name, strength });
    }
  }

  return salts;
}

/**
 * Normalize a key string for case-insensitive matching against Indian pharma QR labels.
 */
function normalizeKey(rawKey) {
  return String(rawKey || "")
    .toLowerCase()
    .replace(/^\d+[\s.):-]+/, "")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

/**
 * Map a normalized key + value onto the result object (Fields #2 to #7 only).
 */
function applyKeyValueField(target, rawKey, rawValue) {
  const key = normalizeKey(rawKey);
  const value = String(rawValue || "").trim();
  if (!key || !value) return;

  // Ignore Field #1 (Unique Product Identification Code), #8 (Mfg Licence No), #9 (Excipients)
  if (
    key.includes("unique product") ||
    key === "gtin" ||
    key === "product code" ||
    key === "upic" ||
    key.includes("licence") ||
    key.includes("license") ||
    key.includes("excipient")
  ) {
    return;
  }

  // Field #2: Proper & Generic Name -> salts
  if (
    key.includes("proper") ||
    key.includes("generic") ||
    key === "composition" ||
    key === "salt" ||
    key === "salts"
  ) {
    const parsedSalts = parseSaltsText(value);
    if (parsedSalts.length > 0) {
      target.salts = parsedSalts;
    }
    return;
  }

  // Field #3: Brand Name -> #p-name
  if (
    key === "brand name" ||
    key === "brand" ||
    key === "product name" ||
    key === "medicine name" ||
    key === "name"
  ) {
    target.name = value;
    return;
  }

  // Field #4: Manufacturer's Name & Address -> #p-brand
  if (
    key.includes("manufacturer") ||
    key === "mfg by" ||
    key === "manufactured by" ||
    key === "marketed by" ||
    key === "company"
  ) {
    target.brand = extractManufacturerName(value);
    return;
  }

  // Field #5: Batch Number -> #b-no
  if (
    key.includes("batch") ||
    key === "lot" ||
    key === "lot no" ||
    key === "lot number"
  ) {
    target.batchNo = value;
    return;
  }

  // Field #6: Date of Manufacturing -> #b-mfg
  if (
    key.includes("manufacturing") ||
    key === "mfg date" ||
    key === "mfg" ||
    key === "dom"
  ) {
    const iso = normalizeDateToIso(value, false);
    if (iso) target.mfgDate = iso;
    return;
  }

  // Field #7: Date of Expiry -> #b-exp
  if (
    key.includes("expiry") ||
    key.includes("expiration") ||
    key === "exp date" ||
    key === "exp" ||
    key === "doe"
  ) {
    const iso = normalizeDateToIso(value, true);
    if (iso) target.expiryDate = iso;
  }
}

/**
 * Parse GS1 DataMatrix / GS1-128 strings (parenthesized or FNC1-delimited).
 */
function parseGs1String(text) {
  let cleaned = text.replace(/^\](?:d2|C1|Q3)/, "").trim();
  const result = {};
  let matched = false;

  // Format A: Parenthesized AIs like (01)...(10)...(11)...(17)...
  if (/\(\d{2,4}\)/.test(cleaned)) {
    const regex = /\((\d{2,4})\)([^(]*)/g;
    let match = regex.exec(cleaned);
    while (match !== null) {
      const ai = match[1];
      const val = match[2].replace(/\u001d/g, "").trim();
      if (ai === "10" && val) {
        result.batchNo = val;
        matched = true;
      } else if (ai === "11" && val) {
        const iso = normalizeDateToIso(val, false);
        if (iso) {
          result.mfgDate = iso;
          matched = true;
        }
      } else if (ai === "17" && val) {
        const iso = normalizeDateToIso(val, true);
        if (iso) {
          result.expiryDate = iso;
          matched = true;
        }
      } else if (ai === "01") {
        matched = true;
      }
      match = regex.exec(cleaned);
    }
    return matched ? result : null;
  }

  // Format B: Unparenthesized GS1 starting with 01 + 14-digit GTIN or containing FNC1 (\u001d)
  if (/^01\d{14}/.test(cleaned) || cleaned.includes("\u001d")) {
    let idx = 0;
    while (idx < cleaned.length) {
      if (cleaned[idx] === "\u001d") {
        idx += 1;
        continue;
      }
      const ai2 = cleaned.slice(idx, idx + 2);
      if (ai2 === "01" && idx + 16 <= cleaned.length) {
        matched = true;
        idx += 16;
      } else if ((ai2 === "11" || ai2 === "17") && idx + 8 <= cleaned.length) {
        const datePart = cleaned.slice(idx + 2, idx + 8);
        const iso = normalizeDateToIso(datePart, ai2 === "17");
        if (iso) {
          if (ai2 === "11") result.mfgDate = iso;
          else result.expiryDate = iso;
          matched = true;
        }
        idx += 8;
      } else if (ai2 === "10") {
        const fncIdx = cleaned.indexOf("\u001d", idx + 2);
        const endIdx = fncIdx === -1 ? cleaned.length : fncIdx;
        const batchVal = cleaned.slice(idx + 2, endIdx).trim();
        if (batchVal) {
          result.batchNo = batchVal;
          matched = true;
        }
        idx = endIdx;
      } else if (ai2 === "21") {
        // Serial number (variable length, terminated by FNC1) - skip
        const fncIdx = cleaned.indexOf("\u001d", idx + 2);
        idx = fncIdx === -1 ? cleaned.length : fncIdx;
      } else {
        break;
      }
    }
    return matched ? result : null;
  }

  return null;
}

/**
 * Parse raw scanned QR/barcode text into structured product & batch fields.
 * Supports: (a) labeled Indian pharma QR text, (b) JSON QR, (c) GS1, (d) URL params, (e) plain text.
 */
export function parseMedicineBarcode(rawText) {
  const text = String(rawText || "").trim();
  const parsed = {
    name: "",
    brand: "",
    salts: [],
    batchNo: "",
    mfgDate: "",
    expiryDate: "",
    rawText: text,
  };

  if (!text) return parsed;

  // (b) JSON QR
  if (text.startsWith("{")) {
    try {
      const obj = JSON.parse(text);
      if (obj && typeof obj === "object" && !Array.isArray(obj)) {
        for (const [k, v] of Object.entries(obj)) {
          if (Array.isArray(v) && normalizeKey(k).includes("salt")) {
            parsed.salts = parseSaltsText(v);
          } else {
            applyKeyValueField(parsed, k, v);
          }
        }
        return parsed;
      }
    } catch {
      // Not valid JSON; continue to other parsers
    }
  }

  // (d) URL query parameters
  if (/^https?:\/\//i.test(text) || (text.includes("?") && text.includes("="))) {
    try {
      const urlObj = new URL(text.startsWith("http") ? text : `https://placeholder.local/${text.replace(/^\/+/, "")}`);
      let hasParams = false;
      for (const [k, v] of urlObj.searchParams.entries()) {
        hasParams = true;
        applyKeyValueField(parsed, k, v);
      }
      if (hasParams) {
        return parsed;
      }
    } catch {
      // Not a valid URL; continue
    }
  }

  // (c) GS1 DataMatrix / GS1-128
  const gs1 = parseGs1String(text);
  if (gs1) {
    if (gs1.batchNo) parsed.batchNo = gs1.batchNo;
    if (gs1.mfgDate) parsed.mfgDate = gs1.mfgDate;
    if (gs1.expiryDate) parsed.expiryDate = gs1.expiryDate;
    return parsed;
  }

  // (a) Labeled multi-line / key-value Indian pharma QR text
  const lines = text.split(/\r?\n/);
  let matchedKeyValues = 0;
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trim();
    if (!line) continue;
    const sepMatch = line.match(/^([^:=]+?)\s*[:=]\s*(.+)$/);
    if (sepMatch) {
      matchedKeyValues += 1;
      applyKeyValueField(parsed, sepMatch[1], sepMatch[2]);
    }
  }

  if (matchedKeyValues > 0) {
    return parsed;
  }

  // (e) Plain text fallback (ignore pure numeric barcodes like EAN-13)
  if (!/^\d+$/.test(text) && text.length <= 100) {
    parsed.name = text;
  }

  return parsed;
}
