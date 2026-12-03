/**
 * Authentication: Forgot Password Controller
 * Handles 3-step password reset: email OTP request, OTP verification,
 * and new password submission via shared utils.
 */
import { clearMessage, getErrorMessage, initPasswordToggles, showMessage } from "../../shared/utils.js";

const forgotEmailForm = document.getElementById("forgot-email-form");
const forgotEmailInput = document.getElementById("forgot-email");
const forgotEmailMessage = document.getElementById("forgot-email-message");
const sendResetOtpButton = document.getElementById("send-reset-otp-btn");

const forgotOtpForm = document.getElementById("forgot-otp-form");
const forgotOtpEmailDisplay = document.getElementById("forgot-otp-email-display");
const forgotOtpCodeInput = document.getElementById("forgot-otp-code");
const forgotOtpTimerText = document.getElementById("forgot-otp-timer-text");
const forgotResendButton = document.getElementById("forgot-resend-btn");
const forgotChangeEmailButton = document.getElementById("forgot-change-email-btn");
const forgotOtpMessage = document.getElementById("forgot-otp-message");
const verifyResetOtpButton = document.getElementById("verify-reset-otp-btn");

const resetPasswordForm = document.getElementById("reset-password-form");
const newPasswordInput = document.getElementById("new-password");
const confirmNewPasswordInput = document.getElementById("confirm-new-password");
const resetPasswordMessage = document.getElementById("reset-password-message");
const resetPasswordButton = document.getElementById("reset-password-btn");

// Matches exactly 6 ASCII digits for OTP validation (Python equivalent: re.fullmatch(r"\d{6}", otp)).
const SIX_DIGIT_OTP_PATTERN = /^\d{6}$/;

let pendingResetEmail = "";
let verifiedResetToken = "";
let resendCooldownTimerId = null;
let resendSecondsRemaining = 0;

/**
 * Sends a JSON POST request with credentials included and parses the response body safely.
 * Returns `{ ok, status, body }` so callers can inspect status and error details uniformly.
 */
async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    credentials: "include",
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
 * Validates that the new password and confirmation fields match.
 */
function validatePasswordConfirmation() {
  if (!confirmNewPasswordInput || !newPasswordInput) {
    return;
  }
  if (confirmNewPasswordInput.value === newPasswordInput.value) {
    confirmNewPasswordInput.setCustomValidity("");
  } else {
    confirmNewPasswordInput.setCustomValidity("Passwords do not match.");
  }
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
    if (forgotOtpTimerText) {
      forgotOtpTimerText.textContent = `Resend available in ${resendSecondsRemaining}s`;
    }
    if (forgotResendButton) {
      forgotResendButton.disabled = true;
    }
    return;
  }

  if (forgotOtpTimerText) {
    forgotOtpTimerText.textContent = "Didn't receive the code?";
  }
  if (forgotResendButton) {
    forgotResendButton.disabled = false;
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
 * Redirects the browser to the login page after a successful password reset.
 */
function redirectToLogin() {
  window.location.assign("login.html");
}

/**
 * Step 1: Validates email and requests a password-reset OTP.
 */
async function handleEmailSubmit(event) {
  event.preventDefault();

  if (forgotEmailInput) {
    forgotEmailInput.value = forgotEmailInput.value.trim();
  }

  if (!forgotEmailForm || !forgotEmailForm.reportValidity()) {
    return;
  }

  const email = forgotEmailInput ? forgotEmailInput.value : "";
  const apiBaseUrl = window.APP_CONFIG?.API_BASE_URL;
  if (!apiBaseUrl) {
    showMessage(forgotEmailMessage, "API configuration is missing.", "error");
    return;
  }

  if (sendResetOtpButton) {
    sendResetOtpButton.disabled = true;
  }
  showMessage(forgotEmailMessage, "Sending verification code…", "success");

  try {
    const result = await postJson(`${apiBaseUrl}/auth_routes/forgot-password/send-otp`, { email });
    if (!result.ok) {
      showMessage(forgotEmailMessage, getErrorMessage(result.body, result.status), "error");
      return;
    }

    pendingResetEmail = email;
    verifiedResetToken = "";
    clearMessage(forgotEmailMessage);
    clearMessage(forgotOtpMessage);

    forgotEmailForm.hidden = true;
    if (resetPasswordForm) {
      resetPasswordForm.hidden = true;
    }
    if (forgotOtpForm) {
      forgotOtpForm.hidden = false;
    }
    if (forgotOtpEmailDisplay) {
      forgotOtpEmailDisplay.textContent = email;
    }

    startResendTimer(result.body.resend_cooldown ?? 60);

    if (forgotOtpCodeInput) {
      forgotOtpCodeInput.value = "";
      forgotOtpCodeInput.focus();
    }
  } catch (error) {
    console.error("Send reset OTP request failed:", error);
    showMessage(
      forgotEmailMessage,
      "Could not reach the server. Check that the API is running and try again.",
      "error"
    );
  } finally {
    if (sendResetOtpButton) {
      sendResetOtpButton.disabled = false;
    }
  }
}

/**
 * Step 2: Validates the 6-digit OTP and obtains a short-lived reset token.
 */
async function handleOtpSubmit(event) {
  event.preventDefault();

  if (!pendingResetEmail) {
    showMessage(forgotOtpMessage, "Email is missing. Please go back and enter your email.", "error");
    return;
  }

  const otp = forgotOtpCodeInput ? forgotOtpCodeInput.value.trim() : "";
  if (forgotOtpCodeInput) {
    forgotOtpCodeInput.value = otp;
  }

  if (!SIX_DIGIT_OTP_PATTERN.test(otp)) {
    showMessage(forgotOtpMessage, "Please enter a valid 6-digit verification code.", "error");
    if (forgotOtpCodeInput) {
      forgotOtpCodeInput.focus();
    }
    return;
  }

  const apiBaseUrl = window.APP_CONFIG?.API_BASE_URL;
  if (!apiBaseUrl) {
    showMessage(forgotOtpMessage, "API configuration is missing.", "error");
    return;
  }

  if (verifyResetOtpButton) {
    verifyResetOtpButton.disabled = true;
  }
  showMessage(forgotOtpMessage, "Verifying code…", "success");

  try {
    const result = await postJson(`${apiBaseUrl}/auth_routes/forgot-password/verify-otp`, {
      email: pendingResetEmail,
      otp,
    });

    if (!result.ok) {
      showMessage(forgotOtpMessage, getErrorMessage(result.body, result.status), "error");
      return;
    }

    if (!result.body.reset_token) {
      showMessage(forgotOtpMessage, "Verification succeeded, but no reset token was returned.", "error");
      return;
    }

    verifiedResetToken = result.body.reset_token;
    clearResendTimer();
    clearMessage(forgotOtpMessage);
    clearMessage(resetPasswordMessage);

    if (forgotOtpForm) {
      forgotOtpForm.hidden = true;
    }
    if (resetPasswordForm) {
      resetPasswordForm.hidden = false;
    }

    if (newPasswordInput) {
      newPasswordInput.value = "";
      newPasswordInput.focus();
    }
    if (confirmNewPasswordInput) {
      confirmNewPasswordInput.value = "";
      confirmNewPasswordInput.setCustomValidity("");
    }
  } catch (error) {
    console.error("Verify reset OTP request failed:", error);
    showMessage(
      forgotOtpMessage,
      "Could not reach the server. Check that the API is running and try again.",
      "error"
    );
  } finally {
    if (verifyResetOtpButton) {
      verifyResetOtpButton.disabled = false;
    }
  }
}

/**
 * Resends the password-reset OTP to the pending email address.
 */
async function handleResendOtp() {
  if (!pendingResetEmail) {
    showMessage(forgotOtpMessage, "Email is missing. Please go back and enter your email.", "error");
    return;
  }

  const apiBaseUrl = window.APP_CONFIG?.API_BASE_URL;
  if (!apiBaseUrl) {
    showMessage(forgotOtpMessage, "API configuration is missing.", "error");
    return;
  }

  if (forgotResendButton) {
    forgotResendButton.disabled = true;
  }
  showMessage(forgotOtpMessage, "Resending verification code…", "success");

  try {
    const result = await postJson(`${apiBaseUrl}/auth_routes/forgot-password/send-otp`, {
      email: pendingResetEmail,
    });

    if (!result.ok) {
      showMessage(forgotOtpMessage, getErrorMessage(result.body, result.status), "error");
      if (resendSecondsRemaining <= 0 && forgotResendButton) {
        forgotResendButton.disabled = false;
      }
      return;
    }

    showMessage(
      forgotOtpMessage,
      result.body.Message || result.body.message || "A new verification code has been sent.",
      "success"
    );
    startResendTimer(result.body.resend_cooldown ?? 60);
  } catch (error) {
    console.error("Resend reset OTP request failed:", error);
    showMessage(
      forgotOtpMessage,
      "Could not reach the server. Check that the API is running and try again.",
      "error"
    );
    if (resendSecondsRemaining <= 0 && forgotResendButton) {
      forgotResendButton.disabled = false;
    }
  }
}

/**
 * Returns from Step 2 to Step 1 so the user can change their email address.
 */
function handleChangeEmail() {
  clearResendTimer();
  pendingResetEmail = "";
  verifiedResetToken = "";

  if (forgotOtpForm) {
    forgotOtpForm.hidden = true;
  }
  if (forgotOtpCodeInput) {
    forgotOtpCodeInput.value = "";
  }
  clearMessage(forgotOtpMessage);

  if (forgotEmailForm) {
    forgotEmailForm.hidden = false;
  }
  if (forgotEmailInput) {
    forgotEmailInput.focus();
  }
}

/**
 * Step 3: Validates matching passwords and submits the password reset request.
 */
async function handlePasswordResetSubmit(event) {
  event.preventDefault();

  if (!verifiedResetToken) {
    showMessage(resetPasswordMessage, "Your verification session is missing. Please start again.", "error");
    return;
  }

  validatePasswordConfirmation();

  if (!resetPasswordForm || !resetPasswordForm.reportValidity()) {
    return;
  }

  const apiBaseUrl = window.APP_CONFIG?.API_BASE_URL;
  if (!apiBaseUrl) {
    showMessage(resetPasswordMessage, "API configuration is missing.", "error");
    return;
  }

  if (resetPasswordButton) {
    resetPasswordButton.disabled = true;
  }
  let redirecting = false;
  showMessage(resetPasswordMessage, "Updating password…", "success");

  try {
    const result = await postJson(`${apiBaseUrl}/auth_routes/forgot-password/reset`, {
      reset_token: verifiedResetToken,
      new_password: newPasswordInput ? newPasswordInput.value : "",
    });

    if (!result.ok) {
      showMessage(resetPasswordMessage, getErrorMessage(result.body, result.status), "error");
      return;
    }

    verifiedResetToken = "";
    pendingResetEmail = "";
    showMessage(
      resetPasswordMessage,
      result.body.Message || result.body.message || "Password updated successfully. Redirecting to login…",
      "success"
    );
    redirecting = true;
    window.setTimeout(redirectToLogin, 2000);
  } catch (error) {
    console.error("Reset password request failed:", error);
    showMessage(
      resetPasswordMessage,
      "Could not reach the server. Check that the API is running and try again.",
      "error"
    );
  } finally {
    if (!redirecting && resetPasswordButton) {
      resetPasswordButton.disabled = false;
    }
  }
}

// Attach event listeners
initPasswordToggles();
if (newPasswordInput && confirmNewPasswordInput) {
  newPasswordInput.addEventListener("input", validatePasswordConfirmation);
  confirmNewPasswordInput.addEventListener("input", validatePasswordConfirmation);
}

if (forgotEmailForm) {
  forgotEmailForm.addEventListener("submit", handleEmailSubmit);
}

if (forgotOtpForm) {
  forgotOtpForm.addEventListener("submit", handleOtpSubmit);
}

if (forgotResendButton) {
  forgotResendButton.addEventListener("click", handleResendOtp);
}

if (forgotChangeEmailButton) {
  forgotChangeEmailButton.addEventListener("click", handleChangeEmail);
}

if (resetPasswordForm) {
  resetPasswordForm.addEventListener("submit", handlePasswordResetSubmit);
}
