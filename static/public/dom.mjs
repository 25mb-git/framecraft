export function element(tag, properties = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, properties);
  node.append(...children);
  return node;
}
export function button(text, action, className = "") {
  return element("button", {
    type: "button",
    textContent: text,
    onclick: action,
    className,
  });
}
export function cropThumbnail(source, region) {
  const canvas = element("canvas", {
    className: "view-thumbnail",
    width: 160,
    height: 120,
  });
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", `Selected view from ${source.filename}`);
  const image = new Image();
  image.onload = () => {
    const xs = region.points.map((point) => point[0]),
      ys = region.points.map((point) => point[1]);
    const left = Math.min(...xs) * image.width,
      top = Math.min(...ys) * image.height;
    const width = (Math.max(...xs) - Math.min(...xs)) * image.width;
    const height = (Math.max(...ys) - Math.min(...ys)) * image.height;
    if (width <= 0 || height <= 0) return;
    const scale = Math.min(canvas.width / width, canvas.height / height);
    const context = canvas.getContext("2d");
    context.fillStyle = "#f5f6fa";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.translate(
      (canvas.width - width * scale) / 2,
      (canvas.height - height * scale) / 2,
    );
    context.scale(scale, scale);
    context.fillStyle = "white";
    context.fillRect(0, 0, width, height);
    if (region.kind === "polygon") {
      context.beginPath();
      region.points.forEach(([x, y], index) =>
        context[index ? "lineTo" : "moveTo"](
          x * image.width - left,
          y * image.height - top,
        ),
      );
      context.closePath();
      context.clip();
    }
    context.drawImage(image, -left, -top);
  };
  image.src = `data:image/png;base64,${source.image}`;
  return canvas;
}
