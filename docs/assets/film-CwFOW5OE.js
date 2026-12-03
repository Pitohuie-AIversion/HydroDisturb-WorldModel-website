import{l as loadMovie}from"./film-media-Bh_CR0Ya.js";
const video=document.querySelector("#film");
const nav=document.querySelector("nav");
const status=document.querySelector("#status");
const chapters=["wake","encoder","latent","decoder","temporal","fm","rollout"];
const labels=["涡脱落","空间编码","潜空间","物理解码","双轨时空","FM 推演","滚动对照"];
const params=new URLSearchParams(location.search);
const mode=params.get("edition");
const full=mode==="full"||["r16","r17"].includes(params.get("v"));
const compact=mode==="compact";
const web=!full&&!compact;
const playlist=full?"./library/flowscope-demo.parts.json":compact?"./media/flowscope-30s-4k.parts.json":"./media/flowscope-webview-r26-4k.parts.json";
const captions=full?"./library/flowscope-demo.vtt":compact?"./media/flowscope-30s-4k.vtt":"./media/flowscope-webview-r26-4k.vtt";
const shortStarts=[0,8,10.5,13,15.5,18,26];
const webStarts=[0,8,12,16,21,26,38];
const download=document.querySelector("#download-film");
const edition=document.querySelector("#edition");
const other=document.querySelector("#other-edition");
const track=document.querySelector("#captions");
let starts=[];
let current=-1;
let objectUrl="";
function timeLabel(seconds){return Math.floor(seconds/60)+":"+String(Math.floor(seconds%60)).padStart(2,"0");}
function updateChapter(index){
  if(current===index)return;
  current=index;
  [...nav.children].forEach((button,i)=>i===index?button.setAttribute("aria-current","step"):button.removeAttribute("aria-current"));
  document.querySelector("#explore").href="./index.html#"+chapters[index];
  if(web){other.href="./film.html?edition=compact";other.textContent="30 秒 · 4K 紧凑版";}
  else{other.href="./film.html";other.textContent="网页视角全流程 · 45 秒 · 4K";}
  status.textContent="第 "+(index+1)+" 章　"+labels[index];
}
function seekChapter(index){
  if(!starts.length)return;
  video.currentTime=starts[index];
  updateChapter(index);
}
function hashChapter(){const i=chapters.indexOf(location.hash.slice(1));return i<0?0:i;}
async function start(){
  if(full){
    const response=await fetch("./assets/guide.json?v=r16");
    if(!response.ok)throw new Error("影片章节读取失败");
    starts=(await response.json()).starts;
  }else starts=web?webStarts:shortStarts;
  starts.forEach((start,index)=>{
    const button=document.createElement("button");
    button.type="button";
    button.textContent=labels[index];
    const time=document.createElement("span");
    time.textContent=timeLabel(start);
    button.prepend(time);
    button.onclick=()=>{history.replaceState(null,"","#"+chapters[index]);seekChapter(index);video.play().catch(()=>{});};
    nav.append(button);
  });
  const editionText=full?"原版完整讲解 · 1080p":compact?"30 秒 · 4K 紧凑版":"45 秒 · 网页视角 4K";
  edition.textContent=editionText;
  document.title="七章网页视角影片 · 深海智人 FlowScope 3D";
  track.src=captions;
  document.querySelector("#subtitle-file").href=captions;
  document.querySelector("#audio-file").hidden=!full;
  document.querySelector("#narration-file").hidden=!full;
  download.download=full?"FlowScope-完整讲解.mp4":web?"FlowScope-网页视角-4K.mp4":"FlowScope-30秒-4K.mp4";
  other.textContent=web?"30 秒 · 4K 紧凑版":"网页视角全流程 · 45 秒 · 4K";
  updateChapter(hashChapter());
  video.addEventListener("loadedmetadata",()=>{
    const selected=track.track;
    for(const item of video.textTracks)if(item!==selected&&(item.kind==="captions"||item.kind==="subtitles"))item.mode="disabled";
    seekChapter(hashChapter());
    if(params.has("play"))video.play().catch(()=>{status.textContent="点击播放即可听到中文旁白";});
  },{once:true});
  video.addEventListener("play",()=>{current=-1;});
  video.addEventListener("timeupdate",()=>updateChapter(Math.max(0,starts.filter((start)=>start<=video.currentTime+.002).length-1)));
  video.addEventListener("error",()=>{status.textContent="影片读取失败，可点击「下载影片」使用本地播放器观看。";});
  objectUrl=URL.createObjectURL(await loadMovie(playlist));
  video.src=objectUrl;
  download.href=objectUrl;
  download.hidden=false;
  if(params.has("download"))download.click();
}
start().catch(()=>{status.textContent="影片载入失败，请刷新后重试。";});
window.addEventListener("pagehide",()=>{if(!objectUrl)return;URL.revokeObjectURL(objectUrl);});

