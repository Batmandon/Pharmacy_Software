/**
 * Authentication: Register Controller
 * Handles 2-step user registration with email OTP verification,
 * form validation, password confirmation, and feedback via shared utils.
 */
import { clearMessage, getErrorMessage, initPasswordToggles, showMessage } from "../../shared/utils.js";

const registerForm = document.getElementById("register-form");
const registerMessage = document.getElementById("register-message");
const passwordInput = document.getElementById("password");
const confirmPasswordInput = document.getElementById("confirm");
const registerSubmitButton = registerForm ? registerForm.querySelector('button[type="submit"]') : null;

const otpForm = document.getElementById("otp-form");
const otpEmailDisplay = document.getElementById("otp-email-display");
const otpCodeInput = document.getElementById("otp-code");
const otpTimerText = document.getElementById("otp-timer-text");
const resendOtpButton = document.getElementById("resend-otp-btn");
const editDetailsButton = document.getElementById("edit-details-btn");
const otpMessage = document.getElementById("otp-message");
const verifyOtpButton = document.getElementById("verify-otp-btn");

// Matches exactly 6 ASCII digits for OTP validation (Python equivalent: re.fullmatch(r"\d{6}", otp)).
const SIX_DIGIT_OTP_PATTERN = /^\d{6}$/;

let pendingRegistrationPayload = null;
let resendCooldownTimerId = null;
let resendSecondsRemaining = 0;

/**
 * Validates that password and confirmation fields match.
 */
function validatePasswordConfirmation() {
  if (!confirmPasswordInput || !passwordInput) {
    return;
  }
  if (confirmPasswordInput.value === passwordInput.value) {
    confirmPasswordInput.setCustomValidity("");
  } else {
    confirmPasswordInput.setCustomValidity("Passwords do not match.");
  }
}

/**
 * Trims whitespace from Step 1 text inputs in place.
 */
function trimRegistrationTextInputs() {
  if (!registerForm) {
    return;
  }
  const textInputs = registerForm.querySelectorAll(
    'input[name="first_name"], input[name="last_name"], input[name="email"], input[name="phone"]'
  );
  for (const input of textInputs) {
    input.value = input.value.trim();
  }
}

/**
 * Sends a JSON POST request and parses the response body safely.
 * Returns `{ ok, status, body }` so callers can inspect status and error details uniformly.
 */
async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  const responseText = await response.text();
  let body = {};
  if (responseText) {
    try {
      body = JSON.parse(responseText);
    } catch {
      body = { detail: responseText };
    }
  }

  return { ok: response.ok, status: response.status, body };
}

/**
 * Clears the active resend cooldown interval if one is running.
 */
function clearResendTimer() {
  if (resendCooldownTimerId !== null) {
    window.clearInterval(resendCooldownTimerId);
    resendCooldownTimerId = null;
  }
}

/**
 * Updates the resend countdown label and button disabled state.
 */
function updateResendTimerUi() {
  if (resendSecondsRemaining > 0) {
    if (otpTimerText) {
      otpTimerText.textContent = `Resend available in ${resendSecondsRemaining}s`;
    }
    if (resendOtpButton) {
      resendOtpButton.disabled = true;
    }
    return;
  }

  if (otpTimerText) {
    otpTimerText.textContent = "Didn't receive the code?";
  }
  if (resendOtpButton) {
    resendOtpButton.disabled = false;
  }
}

/**
 * Decrements the resend cooldown every second until it reaches zero.
 */
function tickResendTimer() {
  resendSecondsRemaining = Math.max(0, resendSecondsRemaining - 1);
  if (resendSecondsRemaining <= 0) {
    clearResendTimer();
  }
  updateResendTimerUi();
}

/**
 * Starts or restarts the OTP resend cooldown countdown.
 */
function startResendTimer(seconds = 60) {
  clearResendTimer();
  const parsedSeconds = Number(seconds);
  resendSecondsRemaining = Number.isFinite(parsedSeconds) && parsedSeconds > 0 ? Math.floor(parsedSeconds) : 0;
  updateResendTimerUi();

  if (resendSecondsRemaining > 0) {
    resendCooldownTimerId = window.setInterval(tickResendTimer, 1000);
  }
}

/**
 * Redirects the browser to the login page after successful verification.
 */
function redirectToLogin() {
  window.location.assign("login.html");
}

/**
 * Step 1: Validates registration details and requests an email OTP.
 */
async function handleRegisterSubmit(event) {
  event.preventDefault();

  trimRegistrationTextInputs();
  validatePasswordConfirmation();

  if (!registerForm || !registerForm.reportValidity()) {
    return;
  }

  const apiBaseUrl = window.APP_CONFIG?.API_BASE_URL;
  if (!apiBaseUrl) {
    showMessage(registerMessage, "API configuration is missing.", "error");
    return;
  }

  const formData = new FormData(registerForm);
  const payload = {
    first_name: formData.get("first_name") ? formData.get("first_name").trim() : "",
    last_name: formData.get("last_name") ? formData.get("last_name").trim() : "",
    email: formData.get("email") ? formData.get("email").trim() : "",
    phone: formData.get("phone") ? formData.get("phone").trim() : "",
    password: formData.get("password") || "",
  };

  if (registerSubmitButton) {
    registerSubmitButton.disabled = true;
  }
  showMessage(registerMessage, "Sending verification code…", "success");

  try {
    const result = await postJson(`${apiBaseUrl}/auth_routes/register/send-otp`, payload);
    if (!result.ok) {
      showMessage(registerMessage, getErrorMessage(result.body, result.status), "error");
      return;
    }

    pendingRegistrationPayload = payload;
    clearMessage(registerMessage);
    clearMessage(otpMessage);

    registerForm.hidden = true;
    if (otpForm) {
      otpForm.hidden = false;
    }
    if (otpEmailDisplay) {
      otpEmailDisplay.textContent = payload.email;
    }

    startResendTimer(result.body.resend_cooldown ?? 60);

    if (otpCodeInput) {
      otpCodeInput.value = "";
      otpCodeInput.focus();
    }
  } catch (error) {
    console.error("Send OTP request failed:", error);
    showMessage(
      registerMessage,
      "Could not reach the server. Check that the API is running and try again.",
      "error"
    );
  } finally {
    if (registerSubmitButton) {
      registerSubmitButton.disabled = false;
    }
  }
}

/**
 * Step 2: Validates the 6-digit OTP and completes account creation.
 */
async function handleOtpSubmit(event) {
  event.preventDefault();

  if (!pendingRegistrationPayload) {
    showMessage(otpMessage, "Registration details are missing. Please go back and try again.", "error");
    return;
  }

  const otp = otpCodeInput ? otpCodeInput.value.trim() : "";
  if (otpCodeInput) {
    otpCodeInput.value = otp;
  }

  if (!SIX_DIGIT_OTP_PATTERN.test(otp)) {
    showMessage(otpMessage, "Please enter a valid 6-digit verification code.", "error");
    if (otpCodeInput) {
      otpCodeInput.focus();
    }
    return;
  }

  const apiBaseUrl = window.APP_CONFIG?.API_BASE_URL;
  if (!apiBaseUrl) {
    showMessage(otpMessage, "API configuration is missing.", "error");
    return;
  }

  if (verifyOtpButton) {
    verifyOtpButton.disabled = true;
  }
  let redirecting = false;
  showMessage(otpMessage, "Verifying code and creating your account…", "success");

  try {
    const result = await postJson(`${apiBaseUrl}/auth_routes/register/verify-otp`, {
      user: pendingRegistrationPayload,
      otp,
    });

    if (!result.ok) {
      showMessage(otpMessage, getErrorMessage(result.body, result.status), "error");
      return;
    }

    clearResendTimer();
    showMessage(
      otpMessage,
      result.body.Message || result.body.message || "Account successfully created.",
      "success"
    );
    redirecting = true;
    window.setTimeout(redirectToLogin, 2000);
  } catch (error) {
    console.error("OTP verification request failed:", error);
    showMessage(
      otpMessage,
      "Could not reach the server. Check that the API is running and try again.",
      "error"
    );
  } finally {
    if (!redirecting && verifyOtpButton) {
      verifyOtpButton.disabled = false;
    }
  }
}

/**
 * Resends the registration OTP for the pending registration details.
 */
async function handleResendOtp() {
  if (!pendingRegistrationPayload) {
    showMessage(otpMessage, "Registration details are missing. Please go back and try again.", "error");
    return;
  }

  const apiBaseUrl = window.APP_CONFIG?.API_BASE_URL;
  if (!apiBaseUrl) {
    showMessage(otpMessage, "API configuration is missing.", "error");
    return;
  }

  if (resendOtpButton) {
    resendOtpButton.disabled = true;
  }
  showMessage(otpMessage, "Resending verification code…", "success");

  try {
    const result = await postJson(
      `${apiBaseUrl}/auth_routes/register/send-otp`,
      pendingRegistrationPayload
    );

    if (!result.ok) {
      showMessage(otpMessage, getErrorMessage(result.body, result.status), "error");
      if (resendSecondsRemaining <= 0 && resendOtpButton) {
        resendOtpButton.disabled = false;
      }
      return;
    }

    showMessage(
      otpMessage,
      result.body.Message || result.body.message || "A new verification code has been sent.",
      "success"
    );
    startResendTimer(result.body.resend_cooldown ?? 60);
  } catch (error) {
    console.error("Resend OTP request failed:", error);
    showMessage(
      otpMessage,
      "Could not reach the server. Check that the API is running and try again.",
      "error"
    );
    if (resendSecondsRemaining <= 0 && resendOtpButton) {
      resendOtpButton.disabled = false;
    }
  }
}

/**
 * Returns from the OTP step to Step 1 so the user can edit their details.
 */
function handleEditDetails() {
  clearResendTimer();
  if (otpForm) {
    otpForm.hidden = true;
  }
  if (otpCodeInput) {
    otpCodeInput.value = "";
  }
  clearMessage(otpMessage);
  if (registerForm) {
    registerForm.hidden = false;
  }
}

// Attach event listeners
initPasswordToggles();
if (passwordInput && confirmPasswordInput) {
  passwordInput.addEventListener("input", validatePasswordConfirmation);
  confirmPasswordInput.addEventListener("input", validatePasswordConfirmation);
}

if (registerForm) {
  registerForm.addEventListener("submit", handleRegisterSubmit);
}

if (otpForm) {
  otpForm.addEventListener("submit", handleOtpSubmit);
}

if (resendOtpButton) {
  resendOtpButton.addEventListener("click", handleResendOtp);
}

if (editDetailsButton) {
  editDetailsButton.addEventListener("click", handleEditDetails);
}
