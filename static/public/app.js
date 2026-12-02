import { ReferenceState } from "./state.mjs";
import { StudioAPI, PhotoUploads } from "./api.mjs";
import { ReferenceCards } from "./references.mjs";
import { PhotoEditor } from "./editor.mjs";
import { ResultsPanel } from "./results.mjs";

const $ = (selector) => document.querySelector(selector);
const state = new ReferenceState();
const api = new StudioAPI();
let cards, editor, results;

function message(text, error = false) {
  $("#message").textContent = text;
  $("#message").className = error ? "error" : "";
}
function updateReady() {
  const reason = !api.csrf
    ? "Connecting to the studio…"
    : results?.sending
      ? "Sending your request…"
      : results?.busy
        ? "Your current scene is still in progress."
        : editor?.finding
          ? "Finding possible characters…"
          : editor?.reviewing
            ? "Use or dismiss the character suggestions."
            : state.blockingReason() ||
              (!$("#description").value.trim()
                ? "Describe the details you want to keep."
                : "") ||
              (!$("#prompt").value.trim()
                ? "Describe the action and setting."
                : "");
  $("#preview").disabled = Boolean(reason);
  $("#preview-help").textContent =
    reason || "You’ll review the image before making a video.";
}
function refresh(renderCards = true) {
  if (renderCards) cards?.render();
  editor?.refresh();
  updateReady();
}
const uploads = new PhotoUploads(state, api, refresh, (text, characterId) =>
  cards.showError(text, characterId),
);
editor = new PhotoEditor(state, api, refresh, message);
cards = new ReferenceCards(state, uploads, editor, refresh, message);
results = new ResultsPanel(api, updateReady, message);

$("#add-character").onclick = () => {
  try {
    state.addCharacter();
    refresh();
  } catch (error) {
    message(error.message, true);
  }
};
$("#setting").onchange = (event) => {
  cards.errors.delete("setting");
  uploads.addSetting(event.target);
};
for (const selector of ["#description", "#prompt"])
  $(selector).oninput = updateReady;
$("#preview").onclick = async () => {
  try {
    await results.create(
      state.payload(
        $("#description").value,
        $("#prompt").value,
        $("#narration").value,
      ),
    );
  } catch (error) {
    message(error.message, true);
  }
};
refresh();
results.render();
try {
  const session = await api.json("/api/session");
  api.csrf = session.csrf;
  results.tasks = session.tasks;
  await results.update();
} catch (error) {
  message(error.message, true);
}
updateReady();
setInterval(() => {
  if (results.busy) results.update();
}, 2000);
