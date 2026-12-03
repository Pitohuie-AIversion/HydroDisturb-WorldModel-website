const files = new Map();

function loadPart(url) {
  if (!files.has(url)) {
    const pending = fetch(url).then(response => {
      if (!response.ok) throw new Error("Video data could not be loaded");
      return response.blob();
    });
    files.set(url, pending);
    pending.catch(() => files.delete(url));
  }
  return files.get(url);
}

export async function loadMovie(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error("Video manifest could not be loaded");
  const { parts, spans, bytes } = await response.json();
  const sources = await Promise.all(parts.map(name => loadPart(new URL(name, response.url).href)));
  // Both narrations share the recorded video samples. For English, interleave
  // those samples with its audio and container data in original MP4 byte order.
  const payload = spans
    ? spans.map(([source, start, end]) => sources[source].slice(start, end))
    : sources;
  const movie = new Blob(payload, { type: "video/mp4" });
  if (!movie.size || movie.size !== bytes) throw new Error("Incomplete video");
  return movie;
}
