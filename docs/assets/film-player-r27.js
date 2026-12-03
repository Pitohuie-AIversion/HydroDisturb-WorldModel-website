import { loadMovie } from "./film-source-r27.js";

const byId = id => document.getElementById(id);
const video = byId("film");
const nav = document.querySelector("nav");
const params = new URLSearchParams(location.search);
const chapterIds = ["wake", "encoder", "latent", "decoder", "temporal", "fm", "rollout"];
const requestedEdition = params.get("edition");
const edition = requestedEdition === "full" || ["r16", "r17"].includes(params.get("v"))
  ? "full" : requestedEdition === "compact" ? "compact" : "web";
const fileBase = {
  web: "./media/flowscope-webview-r26-4k",
  compact: "./media/flowscope-30s-4k",
  full: "./library/flowscope-demo"
}[edition];
const copy = {
  zh: {
    project: "流场世界模型", title: "七章展示影片 · 深海智人 FlowScope 3D", explore: "进入互动展示 ↗",
    editions: {web: "45 秒 · 网页视角 4K", compact: "30 秒 · 4K 紧凑版", full: "完整讲解 · 5 分 33 秒"},
    chapters: ["涡脱落", "空间编码", "潜空间", "物理解码", "双轨时空", "FM 推演", "滚动对照"],
    nav: "影片章节", video: "流场世界模型七章展示影片", loading: "正在载入影片…",
    failed: "影片载入失败，请刷新后重试。", prompt: "点击播放即可听到旁白。",
    download: "下载影片", subs: "下载中文字幕", audio: "下载完整讲解旁白", script: "逐镜旁白稿",
    chapter: (n, label) => "第 " + n + " 章　" + label,
  },
  en: {
    project: "Flow Field World Model", title: "Seven-chapter film · SEALIEN FlowScope 3D", explore: "Open interactive exhibit ↗",
    editions: {web: "45 s · 4K website walkthrough", compact: "30 s · 4K overview", full: "Full walkthrough · 5 min 33 s"},
    chapters: ["Vortex shedding", "Spatial encoding", "Latent space", "Physical decoding", "Clean and Query streams", "Flow matching", "Rollout comparison"],
    nav: "Film chapters", video: "FlowScope model walkthrough", loading: "Loading film…",
    failed: "The film could not load. Refresh to try again.", prompt: "Press Play to start the narration.",
    download: "Download film", subs: "Download English subtitles", audio: "Download Mandarin narration", script: "Narration script (Chinese)",
    chapter: (n, label) => "Chapter " + n + " · " + label,
  },
};
const storageKey = "flowscope.language";
let preference;
try { preference = localStorage.getItem(storageKey); } catch {}
let lang = [params.get("lang"), preference].find(value => value === "en" || value === "zh") || "zh";
let starts = edition === "web" ? [0,8,12,16,21,26,38] : [0,8,10.5,13,15.5,18,26];
let current = chapterFromHash();
let notice = "loading";
let pendingPosition = null;
let shouldPlay = params.has("play");
let selectedUrl = "";
let generation = 0;
const cache = new Map();
const tracks = {zh: byId("captions-zh"), en: byId("captions-en")};
for (const [key, element] of Object.entries(tracks)) {
  element.src = fileBase + (key === "en" ? ".en.vtt" : ".vtt");
}

function chapterFromHash() {
  return Math.max(0, chapterIds.indexOf(location.hash.slice(1)));
}
function localUrl(relativePath) {
  const url = new URL(relativePath, location.href);
  url.searchParams.set("lang", lang);
  url.hash = chapterIds[current];
  return url.href;
}
function timeLabel(time) {
  return Math.floor(time / 60) + ":" + String(Math.floor(time % 60)).padStart(2, "0") + (time % 1 === 0.5 ? ".5" : "");
}
function updateChapter(index) {
  current = index;
  [...nav.children].forEach((button, i) => {
    if (i === current) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
  });
  byId("status").textContent = notice ? copy[lang][notice] : copy[lang].chapter(current + 1, copy[lang].chapters[current]);
  byId("explore").href = localUrl("./index.html");
  for (const key of ["web", "compact", "full"]) {
    const link = byId("edition-" + key);
    link.hidden = key === edition;
    link.href = localUrl(key === "web" ? "./film.html" : "./film.html?edition=" + key);
  }
}
function applyTracks() {
  for (const track of video.textTracks) {
    if (track.kind === "captions" || track.kind === "subtitles") {
      track.mode = track === tracks[lang].track ? "showing" : "disabled";
    }
  }
}
function renderLanguage() {
  const t = copy[lang];
  document.documentElement.lang = lang === "en" ? "en" : "zh-CN";
  document.title = t.title;
  byId("project-name").textContent = t.project;
  byId("edition").textContent = t.editions[edition];
  byId("explore").textContent = t.explore;
  byId("language").textContent = lang === "en" ? "中文" : "English";
  byId("language").lang = lang === "en" ? "zh-CN" : "en";
  byId("language").setAttribute("aria-label", lang === "en" ? "切换到中文" : "Switch to English");
  byId("download-film").textContent = t.download;
  byId("subtitle-file").textContent = t.subs;
  byId("subtitle-file").href = tracks[lang].src;
  byId("audio-file").textContent = t.audio;
  byId("narration-file").textContent = t.script;
  for (const key of ["web", "compact", "full"]) byId("edition-" + key).textContent = t.editions[key];
  nav.setAttribute("aria-label", t.nav);
  video.setAttribute("aria-label", t.video);
  [...nav.children].forEach((button, i) => { button.lastChild.textContent = t.chapters[i]; });
  applyTracks();
  updateChapter(current);
}
function jump(index, play) {
  if (video.readyState >= 1 && pendingPosition === null) {
    video.currentTime = starts[index];
    if (play) video.play().catch(() => {});
  } else {
    pendingPosition = starts[index];
    if (play) shouldPlay = true;
  }
  updateChapter(index);
}
async function selectMovie() {
  const request = ++generation;
  const independentAudio = edition === "web" && lang === "en";
  const manifest = fileBase + (independentAudio ? ".en.parts.json" : ".parts.json");
  let pending = cache.get(manifest);
  if (!pending) {
    pending = loadMovie(manifest).then(blob => URL.createObjectURL(blob));
    cache.set(manifest, pending);
    pending.catch(() => cache.delete(manifest));
  }
  try {
    const url = await pending;
    if (request !== generation) return;
    byId("download-film").download = "FlowScope-" + edition + (independentAudio ? "-EN" : "-ZH") + ".mp4";
    byId("download-film").href = url;
    byId("download-film").hidden = false;
    if (url === selectedUrl) {
      notice = "";
      updateChapter(current);
      return;
    }
    if (selectedUrl && video.readyState >= 1 && pendingPosition === null) {
      pendingPosition = video.currentTime;
      shouldPlay = !video.paused && !video.ended;
    }
    if (pendingPosition === null) pendingPosition = starts[current];
    selectedUrl = url;
    video.src = url;
  } catch {
    if (request !== generation) return;
    notice = "failed";
    updateChapter(current);
  }
}
video.addEventListener("loadedmetadata", () => {
  if (video.currentSrc !== selectedUrl) return;
  video.currentTime = pendingPosition ?? starts[current];
  pendingPosition = null;
  notice = "";
  applyTracks();
  updateChapter(current);
  if (shouldPlay) video.play().catch(() => {
    if (video.paused) { notice = "prompt"; updateChapter(current); }
  });
  if (params.has("download")) {
    byId("download-film").click();
    params.delete("download");
  }
});
video.addEventListener("timeupdate", () => {
  if (pendingPosition !== null || !video.readyState) return;
  const index = Math.max(0, starts.filter(start => start <= video.currentTime + 0.002).length - 1);
  if (index !== current) updateChapter(index);
});
video.addEventListener("play", () => { notice = ""; updateChapter(current); });
video.addEventListener("error", () => { notice = "failed"; updateChapter(current); });
function setLanguage(next, syncUrl) {
  lang = next;
  try { localStorage.setItem(storageKey, next); } catch {}
  if (syncUrl) {
    const url = new URL(location.href);
    url.searchParams.set("lang", next);
    history.replaceState(null, "", url);
  }
  renderLanguage();
  selectMovie();
}
byId("language").onclick = () => setLanguage(lang === "en" ? "zh" : "en", true);
window.addEventListener("hashchange", () => jump(chapterFromHash(), false));
window.addEventListener("pagehide", event => {
  if (!event.persisted) for (const promise of cache.values()) promise.then(URL.revokeObjectURL.bind(URL)).catch(() => {});
});
async function start() {
  byId("audio-file").hidden = edition !== "full";
  byId("narration-file").hidden = edition !== "full";
  video.style.aspectRatio = edition === "web" ? "3840 / 2960" : "16 / 9";
  if (edition !== "web") video.poster = "./assets/film-poster.jpg";
  if (edition === "full") {
    const response = await fetch("./assets/guide.json?v=r16");
    if (!response.ok) throw Error();
    starts = (await response.json()).starts;
  }
  starts.forEach((time, i) => {
    const button = document.createElement("button");
    button.type = "button";
    const stamp = document.createElement("span");
    stamp.textContent = timeLabel(time);
    button.append(stamp, document.createTextNode(""));
    button.onclick = () => {
      history.replaceState(null, "", "#" + chapterIds[i]);
      jump(i, true);
    };
    nav.append(button);
  });
  setLanguage(lang, false);
}
renderLanguage();
start().catch(() => { notice = "failed"; updateChapter(current); });
