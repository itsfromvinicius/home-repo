const { document } = globalThis;

const naMesa = () => [...document.querySelectorAll(".papel video, #app .capa")];
export function guardarVideos() {
  const antes = naMesa().map((video) => ({ video, tocando: !video.paused && !video.ended }));
  return () => {
    for (const novo of naMesa()) {
      const onde = antes.findIndex((a) => a.video.src === novo.src);
      if (onde < 0) continue;
      const [velho] = antes.splice(onde, 1);
      novo.replaceWith(velho.video);
      if (velho.tocando) velho.video.play().catch(() => {});
    }
  };
}
