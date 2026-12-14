import { zoneAt, zoneBounds } from "./delivery-zones.js?v=2026-12-14-4";
import { findAddresses, loadDirectory } from "./delivery-search.js?v=2026-12-14-4";

export function setupPicker(section, map, bounds, zones) {
  const { YMapListener, YMapMarker } = window.ymaps3;
  const form = section.querySelector("[data-map-search]");
  const input = form.querySelector("input");
  const directoryLink = section.querySelector("[data-directory]");
  const answer = form.querySelector("[data-map-answer]");
  const choices = form.querySelector("[data-map-results]");
  let directory;
  let revision = 0;
  let marker;
  let current;

  function clearSelection() {
    // An earlier download must not replace a later click, edit or reset.
    revision++;
    form.removeAttribute("aria-busy");
    answer.replaceChildren();
    choices.replaceChildren();
    choices.hidden = true;
    if (marker) map.removeChild(marker);
    marker = null;
    current?.removeAttribute("aria-current");
    current = null;
    section.removeAttribute("data-selected");
  }

  function select({ coordinates, label, approximate, area }, fromMap = false) {
    clearSelection();
    const zone = area || zoneAt(zones, coordinates);
    section.dataset.selected = zone?.id ?? "outside";
    if (!area) {
      const pin = document.createElement("span");
      pin.className = "delivery-map-pin";
      pin.setAttribute("aria-hidden", "true");
      marker = new YMapMarker({ coordinates }, pin);
      map.addChild(marker);
    }
    input.value = fromMap || area ? "" : label;
    const result = document.createElement("strong");
    if (zone) {
      current = section.querySelector(`[data-zone="${zone.id}"]`);
      current.setAttribute("aria-current", "true");
      const name = current.querySelector("[data-zone-name]").textContent;
      const price = current.querySelector(".delivery-zone-price").textContent;
      result.className = `delivery-zone-${zone.id}`;
      result.textContent = `Зона «${name}» · около ${price}`;
    } else {
      result.textContent = "За пределами зон. Уточните доставку у менеджера.";
    }
    const where = document.createElement("span");
    where.textContent = approximate && zone ? `${label}. Для точности укажите дом или выберите точку на карте.` : label;
    answer.append(where, result);

    if (!fromMap) {
      if (area) {
        map.setLocation({ bounds: zoneBounds([area]) });
      } else if (zone) {
        map.setLocation({ center: coordinates, zoom: approximate ? 12 : 13 });
      } else {
        // Keep the address and the contours in view together outside the zones.
        const [west, south] = bounds[0];
        const [east, north] = bounds[1];
        const [lon, lat] = coordinates;
        // Leave enough room above the pin for the Yandex link on phones.
        const top = Math.max(north, lat);
        const bottom = Math.min(south, lat);
        map.setLocation({ bounds: [
          [Math.min(west, lon), bottom],
          [Math.max(east, lon), top + (top - bottom) * 0.4],
        ] });
      }
      answer.focus({ preventScroll: true });
    }
    const frame = section.querySelector(".delivery-map-frame");
    const below = frame.getBoundingClientRect().bottom > window.innerHeight;
    answer.scrollIntoView({ block: below && !fromMap ? "start" : "nearest" });
  }

  function showChoices(matches) {
    answer.textContent = "Найдено несколько адресов. Выберите нужный.";
    for (const match of matches) {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = match.label;
      button.addEventListener("click", () => select(match));
      row.append(button);
      choices.append(row);
    }
    choices.hidden = false;
    choices.querySelector("button").focus();
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    clearSelection();
    const text = input.value.trim();
    if (text.length < 3) {
      answer.textContent = "Введите улицу и номер дома или название населённого пункта.";
      input.focus();
      return;
    }

    const request = revision;
    answer.textContent = "Ищем адрес…";
    form.setAttribute("aria-busy", "true");
    try {
      directory ??= loadDirectory(directoryLink.href);
      const data = await directory;
      if (request !== revision) return;
      const matches = findAddresses(data, text);
      if (matches.length === 1) select(matches[0]);
      else if (matches.length) showChoices(matches);
      else answer.textContent = "Адрес не найден. Проверьте улицу и номер дома или укажите точку на карте.";
    } catch {
      directory = null;
      if (request === revision) answer.textContent = "Не удалось загрузить адреса. Повторите поиск или выберите точку на карте.";
    } finally {
      if (request === revision) form.removeAttribute("aria-busy");
    }
  });

  input.addEventListener("input", () => {
    if (section.hasAttribute("data-selected")) map.setLocation({ bounds });
    clearSelection();
  });
  form.addEventListener("keydown", event => {
    if (choices.hidden) return;
    if (event.key === "Escape") {
      event.preventDefault();
      clearSelection();
      input.focus();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const buttons = [...choices.querySelectorAll("button")];
      const next = buttons.indexOf(event.target) + (event.key === "ArrowDown" ? 1 : -1);
      (next < 0 ? input : buttons[Math.min(next, buttons.length - 1)]).focus();
    }
  });

  for (const button of section.querySelectorAll("[data-landmark]")) {
    const point = {
      label: button.textContent,
      coordinates: button.dataset.landmark.split(",").map(Number),
      approximate: true,
    };
    button.disabled = false;
    button.addEventListener("click", () => select(point));
  }
  for (const zone of zones) {
    const tag = document.createElement("button");
    tag.type = "button";
    tag.className = `delivery-price-tag delivery-zone-${zone.id}`;
    tag.textContent = `${zone.price} ₽`;
    tag.setAttribute("aria-label", `Показать зону доставки. ${zone.name}, ${tag.textContent}`);
    tag.addEventListener("click", event => {
      event.stopPropagation();
      select({ area: zone, label: "Укажите адрес или выберите точку на карте." });
    });
    map.addChild(new YMapMarker({ coordinates: zone.label }, tag));
  }
  map.addChild(new YMapListener({
    layer: "any",
    onClick: (object, event) => {
      if (object?.type !== "marker") select({ coordinates: event.coordinates, label: "Точка на карте" }, true);
    },
  }));
  section.querySelector("[data-map-reset]").addEventListener("click", () => {
    clearSelection();
    input.value = "";
    map.setLocation({ bounds });
  });
  form.hidden = false;
}
