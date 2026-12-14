import { zoneBounds, zoneRings } from "./delivery-zones.js?v=2026-12-14-4";
import { setupPicker } from "./delivery-picker.js?v=2026-12-14-4";

const section = document.querySelector("[data-delivery-map]");
const keyElement = document.getElementById("yandex-maps-api-key");

if (section && keyElement) {
  const canvas = section.querySelector("#delivery-map");
  const fallback = section.querySelector("[data-map-fallback]");
  const status = section.querySelector("[data-map-status]");
  const controls = section.querySelector("[data-map-controls]");
  const zones = JSON.parse(document.getElementById("delivery-zones").textContent);
  const bounds = zoneBounds(zones);
  let map;
  let failed = false;
  let loaded = false;
  let timer;

  function fail() {
    failed = true;
    clearTimeout(timer);
    map?.destroy();
    map = null;
    canvas.hidden = true;
    controls.hidden = true;
    fallback.hidden = false;
    section.setAttribute("aria-busy", "false");
    section.dataset.mapState = "error";
    status.textContent = "Не удалось загрузить карту. Воспользуйтесь ссылкой «Открыть в Картах» или уточните доставку при подтверждении заявки.";
  }

  async function init() {
    section.setAttribute("aria-busy", "true");
    section.dataset.mapState = "loading";
    status.textContent = "Загружаем карту зон доставки…";
    // Bound both API readiness and the first map tiles, including a rejected key.
    timer = setTimeout(fail, 20000);
    const script = document.createElement("script");
    const url = new URL("https://api-maps.yandex.ru/v3/");
    url.searchParams.set("apikey", JSON.parse(keyElement.textContent));
    url.searchParams.set("lang", "ru_RU");
    script.src = url.href;
    script.async = true;
    try {
      await new Promise((resolve, reject) => {
        script.onload = resolve;
        script.onerror = reject;
        document.head.append(script);
      });
      if (failed) return;
      await window.ymaps3.ready;
      if (failed) return;
      const { YMap, YMapDefaultSchemeLayer, YMapDefaultFeaturesLayer, YMapFeature, YMapListener } = window.ymaps3;
      canvas.hidden = false;
      map = new YMap(canvas, {
        location: { bounds },
        // Keep the coastal labels below the map link and Балтийск clear of the left edge.
        margin: [36, 14, 26, 30],
        mode: "raster",
        zoomRounding: "smooth",
        behaviors: ["drag", "pinchZoom", "dblClick"],
        zoomRange: { min: 6, max: 18 },
        // Keep Yandex attribution and links visible, including on small screens.
        copyrights: true,
        distributionPosition: "top left",
      });
      map.addChild(new YMapListener({
        onUpdate: ({ location }) => {
          canvas.toggleAttribute("data-hide-prices", location.zoom < 7.6);
        },
        onStateChanged: (state) => {
          if (failed || loaded) return;
          const tiles = state.getLayerState(`${YMapDefaultSchemeLayer.defaultProps.source}:ground`, "tile");
          if (tiles?.tilesLoaded > 0) {
            loaded = true;
            clearTimeout(timer);
            // Refit once the raster layer can apply fractional zoom, as on reset.
            map.setLocation({ bounds });
            setupPicker(section, map, bounds, zones);
            fallback.hidden = true;
            controls.hidden = false;
            section.setAttribute("aria-busy", "false");
            section.dataset.mapState = "ready";
          }
        },
      }));
      map.addChild(new YMapDefaultSchemeLayer());
      map.addChild(new YMapDefaultFeaturesLayer());
      for (const [index, zone] of zones.entries()) {
        const row = section.querySelector(`[data-zone="${zone.id}"]`);
        const color = getComputedStyle(row).getPropertyValue("--zone").trim();
        map.addChild(new YMapFeature({
          id: zone.id,
          geometry: { type: "Polygon", coordinates: zoneRings(zones, index) },
          style: { fill: `${color}2b`, stroke: [{ color, width: 1.75 }] },
          properties: { name: zone.name },
        }));
      }
      for (const button of controls.querySelectorAll("[data-map-zoom]")) {
        button.addEventListener("click", () => {
          map?.setLocation({ zoom: Math.max(6, Math.min(18, map.zoom + Number(button.dataset.mapZoom))) });
        });
      }
    } catch {
      // Do not log the provider error: it may contain the API key/request URL.
      fail();
    }
  }

  // Load the third-party API only when the delivery block approaches the viewport.
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        observer.disconnect();
        init();
      }
    }, { rootMargin: "240px" });
    observer.observe(section);
  } else {
    init();
  }
}
