const MAX_CHARS = Number(document.querySelector(".app-grid").dataset.maxChars);

const editor = document.getElementById("editor");
const countText = document.getElementById("count");
const checkBtn = document.getElementById("checkBtn");
const clearBtn = document.getElementById("clearBtn");
const uploadBtn = document.getElementById("uploadBtn");
const fileInput = document.getElementById("fileInput");
const errorBox = document.getElementById("errorBox");

const recentList = document.getElementById("recentList");
const recentEmpty = document.getElementById("recentEmpty");
const clearHistoryBtn = document.getElementById("clearHistory");
const usageBar = document.getElementById("usageBar");
const usageText = document.getElementById("usageText");

const emptyState = document.getElementById("emptyState");
const resultsBox = document.getElementById("results");
const scoreTop = document.getElementById("scoreTop");
const scoreTopNum = document.getElementById("scoreTopNum");
const scoreNum = document.getElementById("scoreNum");
const scoreBar = document.getElementById("scoreBar");
const issueCount = document.getElementById("issueCount");
const issuesBox = document.getElementById("issues");
const correctedText = document.getElementById("corrected");
const copyBtn = document.getElementById("copyBtn");
const vocabCard = document.getElementById("vocabCard");
const vocabBox = document.getElementById("vocab");

const starButtons = document.querySelectorAll("#stars .star");
const commentInput = document.getElementById("comment");
const sendFeedbackBtn = document.getElementById("sendFeedback");
const feedbackMsg = document.getElementById("feedbackMsg");

const helpBtn = document.getElementById("helpBtn");
const helpPopover = document.getElementById("helpPopover");

// ---------------------------------------------------------------- variables we change later
let rating = 0;       // the stars the user chose in the feedback box (0 = none yet)


// ---------------------------------------------------------------- small helper functions
// Makes a new HTML element, for example makeElement("p", "issue-why", "some text")
function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) {
    element.className = className;
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function showError(message) {
  if (message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  } else {
    errorBox.textContent = "";
    errorBox.hidden = true;
  }
}

// Sends data to the server as JSON. "async" and "await" mean: wait here for the answer.
async function sendJson(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    // the server did not send JSON, so we keep the empty data
  }

  if (response.status === 401) {
    window.location.href = "/login";      // not signed in (any more)
  }
  return { ok: response.ok, data: data };
}


// ---------------------------------------------------------------- times (shown in the user's own time zone)
function formatTime(isoText) {
  const date = new Date(isoText);
  if (isNaN(date.getTime())) {
    return "";
  }
  if (date.toDateString() === new Date().toDateString()) {
    // today: show the time, like 2:46 PM
    return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }
  // another day: show the date, like Nov 26
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

function showLocalTimes() {
  const times = document.querySelectorAll("time[data-utc]");
  for (let i = 0; i < times.length; i++) {
    const text = formatTime(times[i].dataset.utc);
    if (text !== "") {
      times[i].textContent = text;
    }
  }
}


// ---------------------------------------------------------------- character and word count
function updateCount() {
  const text = editor.value;
  const trimmed = text.trim();

  let words = 0;
  if (trimmed !== "") {
    words = trimmed.split(/\s+/).length;       // split on spaces and new lines
  }

  let characterLabel = " characters";
  if (text.length === 1) {
    characterLabel = " character";
  }
  let wordLabel = " words";
  if (words === 1) {
    wordLabel = " word";
  }
  countText.textContent = text.length + characterLabel + " · " + words + wordLabel;
}


// ---------------------------------------------------------------- the results panel (right side)
function showEmptyState() {
  emptyState.hidden = false;
  resultsBox.hidden = true;
  scoreTop.hidden = true;
}

function showResult(result) {
  emptyState.hidden = true;
  resultsBox.hidden = false;
  scoreTop.hidden = false;

  // the score
  scoreTopNum.textContent = result.score + "/100";
  scoreNum.textContent = result.score;
  scoreBar.style.width = result.score + "%";

  // "2 issues found"
  const total = result.errors.length;
  if (total === 0) {
    issueCount.textContent = "No issues found";
  } else if (total === 1) {
    issueCount.textContent = "1 issue found";
  } else {
    issueCount.textContent = total + " issues found";
  }

  // one card for each error
  issuesBox.innerHTML = "";                    // remove the old cards first
  for (let i = 0; i < result.errors.length; i++) {
    const error = result.errors[i];

    const card = makeElement("div", "card issue");
    card.appendChild(makeElement("span", "issue-icon", "!"));

    const body = makeElement("div", "issue-body");
    const line = makeElement("div", "issue-line");
    line.appendChild(makeElement("del", "", error.original));
    line.appendChild(makeElement("span", "issue-arrow", "→"));
    line.appendChild(makeElement("strong", "", error.correction));
    body.appendChild(line);
    body.appendChild(makeElement("span", "pill", error.category));
    body.appendChild(makeElement("p", "issue-why", error.explanation));

    card.appendChild(body);
    issuesBox.appendChild(card);
  }

  // the corrected text
  correctedText.textContent = result.corrected_text;

  // the vocabulary suggestions
  vocabBox.innerHTML = "";
  for (let i = 0; i < result.vocabulary.length; i++) {
    const suggestion = result.vocabulary[i];

    const item = makeElement("div", "vocab-item");
    const line = makeElement("div", "vocab-line");
    line.appendChild(makeElement("span", "vocab-word", suggestion.word));
    line.appendChild(makeElement("span", "issue-arrow", "→"));
    line.appendChild(makeElement("strong", "", suggestion.suggestion));
    item.appendChild(line);
    item.appendChild(makeElement("p", "issue-why", suggestion.reason));
    vocabBox.appendChild(item);
  }
  vocabCard.hidden = (result.vocabulary.length === 0);      // hide the card if there is nothing to show
}


// ---------------------------------------------------------------- the history list (left side)
// Highlights the history item with this id (and removes the highlight from the others)
function highlightItem(id) {
  const buttons = recentList.querySelectorAll(".recent-item");
  for (let i = 0; i < buttons.length; i++) {
    if (Number(buttons[i].dataset.id) === id) {
      buttons[i].classList.add("active");
    } else {
      buttons[i].classList.remove("active");
    }
  }
}

// Opens an old check: puts its text back in the text box and shows its results
async function openHistoryItem(id) {
  showError("");
  try {
    const response = await fetch("/api/history/" + id);
    if (response.status === 401) {
      window.location.href = "/login";
      return;
    }
    const data = await response.json();
    if (response.ok === false) {
      showError(data.error || "Could not open that check.");
      return;
    }
    editor.value = data.original_text;
    updateCount();
    showResult(data.result);
    highlightItem(id);
  } catch (error) {
    showError("Could not reach the server. Check your connection.");
  }
}

// Makes a history button do something when it is clicked
function connectHistoryButton(button) {
  button.addEventListener("click", function () {
    openHistoryItem(Number(button.dataset.id));
  });
}

// Adds a new item at the top of the history list
function addHistoryItem(id, text, isoTime) {
  const listItem = makeElement("li");
  const button = makeElement("button", "recent-item");
  button.type = "button";
  button.dataset.id = String(id);
  button.appendChild(makeElement("span", "recent-text", text));

  const time = makeElement("time", "recent-time", formatTime(isoTime));
  time.dataset.utc = isoTime;
  button.appendChild(time);

  listItem.appendChild(button);
  recentList.insertBefore(listItem, recentList.firstChild);     // put it first
  connectHistoryButton(button);
  recentEmpty.hidden = true;
}

function updateUsage(used, limit) {
  usageText.textContent = used + " / " + limit + " checks used";
  let percent = (used / limit) * 100;
  if (percent > 100) {
    percent = 100;
  }
  usageBar.style.width = percent + "%";
}

// the "Clear" link above the history list
clearHistoryBtn.addEventListener("click", async function () {
  const sure = window.confirm("Clear all of your recent checks?");
  if (sure === false) {
    return;
  }
  const reply = await sendJson("/api/history/clear", {});
  if (reply.ok === false) {
    showError("Could not clear your history.");
    return;
  }
  recentList.innerHTML = "";
  recentEmpty.hidden = false;
});


// ---------------------------------------------------------------- run a grammar check
async function runCheck() {
  showError("");

  const text = editor.value.trim();
  if (text === "") {
    showError("Please enter some text.");
    return;
  }

  // lock the button while we wait for the AI
  checkBtn.disabled = true;
  checkBtn.textContent = "Checking…";

  try {
    const reply = await sendJson("/api/check", { text: text });

    if (reply.ok === false) {
      showError(reply.data.error || "Something went wrong. Please try again.");
    } else {
      showResult(reply.data);
      addHistoryItem(reply.data.history_id, text, reply.data.created_at);
      highlightItem(reply.data.history_id);
      updateUsage(reply.data.used, reply.data.limit);
    }
  } catch (error) {
    showError("Could not reach the server. Check your connection.");
  }

  // unlock the button again
  checkBtn.disabled = false;
  checkBtn.textContent = "Check grammar →";
}

checkBtn.addEventListener("click", runCheck);

// update the count every time the user types
editor.addEventListener("input", updateCount);

// Ctrl + Enter (or Cmd + Enter on a Mac) also runs the check
editor.addEventListener("keydown", function (event) {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    runCheck();
  }
});

// the "Clear" button under the text box
clearBtn.addEventListener("click", function () {
  editor.value = "";
  updateCount();
  showError("");
  showEmptyState();
  highlightItem(0);           // no history item has the id 0, so none stays highlighted
  editor.focus();
});


// ---------------------------------------------------------------- copy the corrected text
copyBtn.addEventListener("click", async function () {
  try {
    await navigator.clipboard.writeText(correctedText.textContent);
    copyBtn.textContent = "Copied ✓";
  } catch (error) {
    copyBtn.textContent = "Copy failed";
  }
  setTimeout(function () {
    copyBtn.textContent = "Copy corrected text";
  }, 1500);
});


// ---------------------------------------------------------------- upload a .txt or .docx file into the text box
uploadBtn.addEventListener("click", function () {
  fileInput.click();           // opens the "choose a file" window
});

fileInput.addEventListener("change", function () {
  const file = fileInput.files[0];
  fileInput.value = "";        // so the same file can be chosen again later
  if (!file) {
    return;
  }

  showError("");
  const isTxt = /\.txt$/i.test(file.name);
  const isDocx = /\.docx$/i.test(file.name);
  if (!isTxt && !isDocx) {
    showError("Please choose a .txt or .docx file.");
    return;
  }
  if (file.size > 500 * 1024) {
    showError("That file is too big.");
    return;
  }

  // .docx: send it to the server, which pulls the text out and sends it back
  if (isDocx) {
    const form = new FormData();
    form.append("file", file);
    fetch("/api/extract-docx", { method: "POST", body: form })
      .then(function (response) {
        return response.json();
      })
      .then(function (data) {
        if (data.error) {
          showError(data.error);
          return;
        }
        editor.value = data.text;
        updateCount();
      })
      .catch(function () {
        showError("Could not read that file.");
      });
    return;
  }

  // .txt: the browser can read it by itself
  const reader = new FileReader();
  reader.onload = function () {
    const text = String(reader.result);
    if (text.length > MAX_CHARS) {
      showError("That file has " + text.length + " characters. The limit is " + MAX_CHARS + ".");
      return;
    }
    editor.value = text;
    updateCount();
  };
  reader.onerror = function () {
    showError("Could not read that file.");
  };
  reader.readAsText(file);
});

// ---------------------------------------------------------------- feedback stars
// Colours the first "rating" stars
function paintStars() {
  for (let i = 0; i < starButtons.length; i++) {
    if (Number(starButtons[i].dataset.value) <= rating) {
      starButtons[i].classList.add("on");
    } else {
      starButtons[i].classList.remove("on");
    }
  }
}

for (let i = 0; i < starButtons.length; i++) {
  starButtons[i].addEventListener("click", function () {
    rating = Number(starButtons[i].dataset.value);
    paintStars();
  });
}

sendFeedbackBtn.addEventListener("click", async function () {
  feedbackMsg.className = "feedback-msg";

  if (rating === 0) {
    feedbackMsg.textContent = "Please choose a star rating first.";
    feedbackMsg.classList.add("is-error");
    return;
  }

  const reply = await sendJson("/api/feedback", { rating: rating, comment: commentInput.value });
  if (reply.ok === false) {
    feedbackMsg.textContent = reply.data.error || "Could not send your feedback.";
    feedbackMsg.classList.add("is-error");
    return;
  }

  feedbackMsg.textContent = "Thank you for your feedback!";
  feedbackMsg.classList.add("is-ok");
  rating = 0;
  paintStars();
  commentInput.value = "";
});


// ---------------------------------------------------------------- the "?" help button
function setHelpOpen(isOpen) {
  helpPopover.hidden = !isOpen;
  helpBtn.setAttribute("aria-expanded", String(isOpen));
}

document.addEventListener("click", function (event) {
  if (!helpPopover.contains(event.target)) {
    setHelpOpen(false);                   // clicking anywhere else closes it
  }
});

document.addEventListener("keydown", function (event) {
  if (event.key === "Escape") {
    setHelpOpen(false);
  }
});


// ---------------------------------------------------------------- start
// The history buttons that the server already put on the page need a click action too.
const oldButtons = recentList.querySelectorAll(".recent-item");
for (let i = 0; i < oldButtons.length; i++) {
  connectHistoryButton(oldButtons[i]);
}

showLocalTimes();
updateCount();
