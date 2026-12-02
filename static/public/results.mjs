import { element, button } from "./dom.mjs";

export class ResultsPanel {
  constructor(api, onChange, onMessage) {
    Object.assign(this, { api, onChange, onMessage });
    this.tasks = [];
    this.sending = false;
    this.polling = false;
    this.rendered = "";
  }
  get busy() {
    return this.tasks.some((task) =>
      ["queued", "running", "preparing"].includes(task.status),
    );
  }
  async update() {
    if (this.polling) return;
    this.polling = true;
    try {
      this.tasks = await Promise.all(
        this.tasks.map((task) => this.api.json(`/api/tasks/${task.id}`)),
      );
      this.render();
      this.onChange();
    } catch (error) {
      this.onMessage(error.message, true);
    } finally {
      this.polling = false;
    }
  }
  async create(payload) {
    this.sending = true;
    this.onChange();
    try {
      const result = await this.api.json("/api/preview", payload);
      this.tasks.unshift({ id: result.id });
      this.onMessage("Your scene is in the queue.");
      await this.update();
    } catch (error) {
      this.onMessage(error.message, true);
    } finally {
      this.sending = false;
      this.render();
      this.onChange();
    }
  }
  async act(id, action) {
    this.sending = true;
    this.render();
    this.onChange();
    try {
      const result = await this.api.json(`/api/tasks/${id}/${action}`, {});
      if (result.id) this.tasks.unshift({ id: result.id });
      await this.update();
    } catch (error) {
      this.onMessage(error.message, true);
    } finally {
      this.sending = false;
      this.render();
      this.onChange();
    }
  }
  render() {
    const fingerprint = JSON.stringify([this.tasks, this.sending]);
    if (fingerprint === this.rendered) return; // Do not interrupt video playback on unchanged polls.
    this.rendered = fingerprint;
    const host = document.querySelector("#jobs");
    host.replaceChildren();
    if (!this.tasks.length) {
      const frame = element("div", { className: "empty-frame" });
      frame.setAttribute("aria-hidden", "true");
      host.append(
        element(
          "div",
          { className: "empty-state" },
          frame,
          element("h3", { textContent: "Your next scene goes here" }),
          element("p", {
            textContent:
              "Add character photos and a scene idea. Review the image, then turn it into a short film.",
          }),
        ),
      );
      return;
    }
    for (const task of this.tasks) {
      const label =
        task.kind === "film" ? "Three-second video" : "Scene preview";
      const status =
        task.status === "queued"
          ? `Queued · position ${task.queue_position}`
          : task.status === "running"
            ? "Creating your scene on the Mac mini…"
            : task.status === "complete"
              ? "Ready to review"
              : task.status === "failed"
                ? "Could not finish"
                : task.status === "cancelled"
                  ? "Cancelled"
                  : "Preparing…";
      const card = element(
        "article",
        { className: "job" },
        element("h3", { textContent: label }),
        element("p", { className: "status", textContent: status }),
      );
      if (["queued", "running", "preparing"].includes(task.status)) {
        const cancel = button("Cancel my job", () =>
          this.act(task.id, "cancel"),
        );
        cancel.disabled = this.sending;
        card.append(cancel);
      }
      if (task.error)
        card.append(
          element("p", { className: "error", textContent: task.error }),
        );
      if (task.status === "complete") {
        const media = element(task.kind === "film" ? "video" : "img", {
          src: `/api/tasks/${task.id}/media`,
        });
        if (task.kind === "film") {
          media.controls = true;
          media.preload = "metadata";
        } else media.alt = "Your generated scene preview";
        card.append(media);
        if (task.kind === "film")
          card.append(
            element("a", {
              className: "download",
              href: media.src,
              download: "framecraft-scene.mp4",
              textContent: "Download video",
            }),
          );
        else {
          const approve = button(
            "Approve this preview and animate",
            () => this.act(task.id, "animate"),
            "primary",
          );
          approve.disabled = this.busy || this.sending;
          card.append(approve);
        }
      }
      host.append(card);
    }
  }
}
