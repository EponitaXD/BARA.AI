(function () {
  var layout = document.getElementById("agendaLayout");
  var panel = document.getElementById("chatPanel");
  if (!layout || !panel) {
    return;
  }

  var toggle = document.getElementById("chatToggle");
  var closeButton = document.getElementById("chatClose");
  var clearButton = document.getElementById("chatClear");
  var messages = document.getElementById("chatMessages");
  var form = document.getElementById("chatForm");
  var input = document.getElementById("chatInput");
  var sendButton = document.getElementById("chatSend");

  var sendUrl = panel.dataset.sendUrl;
  var clearUrl = panel.dataset.clearUrl;
  var csrfToken = panel.dataset.csrf;
  var greeting = messages.dataset.greeting;
  var wideScreen = window.matchMedia("(min-width: 992px)");
  var busy = false;

  // ---- Open / close -------------------------------------------------------

  function storageKey() {
    return "bara.chatOpen." + (wideScreen.matches ? "wide" : "small");
  }

  function scrollToBottom() {
    messages.scrollTop = messages.scrollHeight;
  }

  function setOpen(open, persist) {
    layout.classList.toggle("chat-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    if (persist) {
      try {
        localStorage.setItem(storageKey(), open ? "1" : "0");
      } catch (e) {
        /* storage unavailable: ignore */
      }
    }
    if (open) {
      scrollToBottom();
    }
  }

  function initialState() {
    try {
      var stored = localStorage.getItem(storageKey());
      if (stored === "1") {
        return true;
      }
      if (stored === "0") {
        return false;
      }
    } catch (e) {
      /* storage unavailable: use default */
    }
    return wideScreen.matches;
  }

  toggle.addEventListener("click", function () {
    setOpen(!layout.classList.contains("chat-open"), true);
  });
  closeButton.addEventListener("click", function () {
    setOpen(false, true);
  });
  setOpen(initialState(), false);

  // ---- Messages -----------------------------------------------------------

  function addMessage(role, text) {
    var bubble = document.createElement("div");
    bubble.className = "bara-msg bara-msg-" + role;
    bubble.textContent = text;
    messages.appendChild(bubble);
    scrollToBottom();
    return bubble;
  }

  function addPending() {
    var bubble = document.createElement("div");
    bubble.className = "bara-msg bara-msg-assistant";

    var spinner = document.createElement("span");
    spinner.className = "spinner-border spinner-border-sm text-primary";
    spinner.setAttribute("role", "status");

    var label = document.createElement("span");
    label.className = "visually-hidden";
    label.textContent = "Ms. B is thinking…";

    spinner.appendChild(label);
    bubble.appendChild(spinner);
    messages.appendChild(bubble);
    scrollToBottom();
    return bubble;
  }

  function showReply(bubble, text) {
    bubble.textContent = text;
    scrollToBottom();
  }

  function showError(bubble, text) {
    bubble.classList.add("bara-msg-error");
    bubble.textContent = text;
    scrollToBottom();
  }

  function setBusy(value) {
    busy = value;
    input.disabled = value;
    sendButton.disabled = value;
    clearButton.disabled = value;
  }

  // ---- Sending ------------------------------------------------------------

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var text = input.value.trim();
    if (!text || busy) {
      return;
    }

    addMessage("user", text);
    input.value = "";
    var pending = addPending();
    setBusy(true);

    fetch(sendUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken
      },
      body: JSON.stringify({ message: text })
    })
      .then(function (response) {
        return response
          .json()
          .catch(function () {
            return {};
          })
          .then(function (data) {
            return { ok: response.ok, data: data };
          });
      })
      .then(function (result) {
        if (result.ok && result.data.reply) {
          showReply(pending, result.data.reply);
          if (result.data.events_changed) {
            // Events were created: reload so the agenda shows them.
            window.location.reload();
          }
        } else {
          showError(
            pending,
            result.data.error || "Something went wrong. Please try again."
          );
        }
      })
      .catch(function () {
        showError(pending, "Could not reach the server. Please try again.");
      })
      .then(function () {
        setBusy(false);
        input.focus();
      });
  });

  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  // ---- Clearing -----------------------------------------------------------

  clearButton.addEventListener("click", function () {
    if (busy) {
      return;
    }
    setBusy(true);
    fetch(clearUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrfToken }
    })
      .then(function (response) {
        if (!response.ok) {
          throw new Error("clear failed");
        }
        messages.textContent = "";
        addMessage("assistant", greeting);
      })
      .catch(function () {
        addMessage("assistant", "Could not clear the chat. Please try again.")
          .classList.add("bara-msg-error");
      })
      .then(function () {
        setBusy(false);
      });
  });
})();
