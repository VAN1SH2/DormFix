import { icon } from "./views.js";

export function createPhotoGallery(dialog, request) {
  let loading;
  let photos = [];
  let selected = -1;
  const viewer = document.createElement("dialog");
  viewer.className = "photo-viewer";
  viewer.setAttribute("aria-labelledby", "photo-viewer-title");
  viewer.innerHTML = `
    <header class="photo-viewer-head">
      <h2 id="photo-viewer-title">Фото поломки</h2>
      <button class="icon-btn" type="button" aria-label="Закрыть фото" autofocus>${icon("close")}</button>
    </header>
    <div class="photo-viewer-stage"><img alt="" hidden><p role="status" hidden></p></div>
    <footer class="photo-viewer-controls">
      <button class="icon-btn" type="button" aria-label="Предыдущее фото">${icon("left")}</button>
      <span aria-live="polite"></span>
      <button class="icon-btn" type="button" aria-label="Следующее фото">${icon("right")}</button>
    </footer>`;
  document.body.append(viewer);

  const [close, previous, next] = viewer.querySelectorAll("button");
  const fullImage = viewer.querySelector("img");
  const message = viewer.querySelector(".photo-viewer-stage p");
  const controls = viewer.querySelector(".photo-viewer-controls");
  const counter = controls.querySelector("span");

  function show(index) {
    const photo = photos[index];
    if (!photo) return;
    selected = index;
    const ready = Boolean(photo.url && !photo.error);
    fullImage.hidden = !ready;
    message.hidden = ready;
    if (ready) {
      fullImage.alt = `Фото №${index + 1}`;
      if (fullImage.getAttribute("src") !== photo.url) fullImage.src = photo.url;
    } else {
      fullImage.removeAttribute("src");
      message.textContent = photo.error || "Загружаем фото…";
    }
    controls.hidden = photos.length < 2;
    const focused = document.activeElement;
    previous.disabled = index === 0;
    next.disabled = index === photos.length - 1;
    if (focused === previous && previous.disabled) next.focus();
    if (focused === next && next.disabled) previous.focus();
    counter.textContent = `${index + 1} из ${photos.length}`;
  }

  close.addEventListener("click", () => viewer.close());
  previous.addEventListener("click", () => show(selected - 1));
  next.addEventListener("click", () => show(selected + 1));
  viewer.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    show(selected + (event.key === "ArrowLeft" ? -1 : 1));
  });
  viewer.addEventListener("click", (event) => {
    if (event.target === viewer) viewer.close();
  });
  viewer.addEventListener("close", () => {
    if (!viewer.open) fullImage.removeAttribute("src");
  });

  function clear() {
    loading?.abort();
    if (viewer.open) viewer.close();
    fullImage.removeAttribute("src");
    for (const { url } of photos) {
      if (url) URL.revokeObjectURL(url);
    }
    photos = [];
  }

  function render(requestId) {
    clear();
    const signal = (loading = new AbortController()).signal;
    photos = Array.from(dialog.querySelectorAll("[data-photo-id]"), (slot) => ({ slot }));
    photos.forEach((photo, index) => {
      const { slot } = photo;
      function refreshViewer() {
        if (viewer.open && selected === index) show(index);
      }
      function showError(text) {
        photo.error = text;
        slot.textContent = text;
        refreshViewer();
      }
      request(`/requests/${requestId}/photos/${slot.dataset.photoId}`, { blob: true, signal }).then((blob) => {
        if (signal.aborted || !dialog.open || !slot.isConnected) return;
        photo.url = URL.createObjectURL(blob);
        const button = document.createElement("button");
        button.type = "button";
        button.className = "photo-thumb";
        button.setAttribute("aria-label", `Открыть фото №${index + 1}`);
        button.innerHTML = `<span class="photo-thumb-expand" aria-hidden="true">${icon("expand")}</span>`;
        const image = document.createElement("img");
        image.alt = "";
        image.addEventListener("error", () => {
          if (!signal.aborted) showError("Не удалось открыть фото.");
        }, { once: true });
        image.src = photo.url;
        button.addEventListener("click", () => {
          show(index);
          viewer.showModal();
        });
        button.prepend(image);
        slot.replaceChildren(button);
        refreshViewer();
      }).catch(() => {
        if (!signal.aborted) showError("Не удалось загрузить фото.");
      });
    });
  }

  return { clear, render };
}
