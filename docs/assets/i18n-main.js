import { fieldTranslations } from './i18n-fields.js';
import { modelTranslations, modelPatterns } from './i18n-model.js';

const languageKey = 'flowscope.language';
const supported = ['zh', 'en'];
const requested = new URL(location.href).searchParams.get('lang');
function savedLanguage() {
  try { return localStorage.getItem(languageKey); } catch { return null; }
}
let language = [requested, savedLanguage()].find(value => supported.includes(value)) || 'zh';
const extra = {
  'FlowScope 3D · 深海智人流场世界模型':'FlowScope 3D · SEALIEN flow field world model',
  '七章网页视角影片':'Seven-chapter web-view film',
  '流场数据':'Flow data','使用滚轮缩放':'Scroll to zoom','三维视图':'3D view','加载中':'Loading',
  '场景参数':'Scene parameters','本地展示':'Local exhibit','候选技术路线':'Candidate architecture',
  '切换正交/透视视角':'Toggle orthographic / perspective view','透视':'Perspective',
  '切换为正交视角':'Switch to orthographic','三维透视投影':'3D perspective projection',
  '实时 3D 模式':'Live 3D','实时 WebGL · 完整三维交互 · 设备性能较高时使用':'Interactive WebGL rendering for higher-performance devices',
  '切回流畅播放':'Switch to video','拖动旋转 · 滚轮缩放':'Drag to rotate · scroll to zoom',
  '▶ 从头播放':'▶ Replay','↻ 从头播放':'↻ Replay','▶ 播放体场':'▶ Play field','继续体场':'Resume field',
  '从头播放':'Replay','暂停体场':'Pause field','播放体场':'Play field','暂停讲解':'Pause tour',
  '旁白关':'Voice off','暂停':'Pause','继续讲解':'Resume tour','播放':'Play','重播':'Replay',
  '选择时刻':'Choose time','体场':'flow field','三维尾流':'3D wake','测点':'Probe',
  '缓存实值':'cached value','真实 C04 统计':'C04 statistics','真实 C04':'C04',
  '对应输入格点':'Input grid cells','对应输入':'Input grid','追踪格点':'Tracked cell',
  '源 CFD':'source CFD','权重 raw':'raw weights','壁面通量由紧邻固体的网格面近似；固体区执行硬掩码。':'Wall flux is estimated on faces adjacent to solid cells. A hard mask is applied inside the solid.',
  '真实归档':'CFD archive','展向涡量':'Spanwise vorticity','流向速度':'Streamwise velocity','横流速度':'Cross-stream velocity','展向速度':'Spanwise velocity','压力':'Pressure',
  '有效流体':'Valid fluid','无量纲':'dimensionless','合成':'Synthetic','误差':'Error','纵轴':'Vertical axis',
  '45 秒 · 七章配音':'45 seconds · seven narrated chapters','45 秒 · 七章配音 ↗':'45 seconds · seven narrated chapters ↗',
  '45 秒 · 七章网页实录':'45-second guided website tour','网页视角':'Website view',
  '已载入':'Loaded','旁白':'Narration','WebGL2 · 自适应轻量显示':'WebGL2 · adaptive quality','WebGL2 · 自适应低负载显示':'WebGL2 · low-load rendering',
  '请双击同目录的 Start FlowScope.cmd。启动器会打开本地网页并加载三维资源。':'Open Start FlowScope.cmd in this folder to launch the local site and load its 3D resources.'
};
const dict = {...fieldTranslations, ...modelTranslations, ...extra};
const han = /[\u3400-\u9fff]/;
const esc = s => s.replace(/[.*+?^\x24{}()|[\]\\]/g, '\\$&');
const keys = Object.keys(dict).filter(k=>han.test(k));
const commonFragments = new RegExp(keys.sort((a,b)=>b.length-a.length).map(esc).join('|'), 'gu');
const numeric = /[+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?/gi;
const templated = new Map();
for (const source of keys) {
  const digits = source.match(numeric);
  if (!digits || digits.join('|') !== dict[source].match(numeric)?.join('|')) continue;
  const signature = source.replace(numeric,'\u0001');
  if (!templated.has(signature)) templated.set(signature,dict[source].split(numeric));
}
const memo = new Map();
function english(source) {
  if (!han.test(source)) return source;
  const exact = dict[source];
  if (typeof exact === 'string') return exact;
  if (memo.has(source)) return memo.get(source);
  const key = source.trim();
  let result = dict[key];
  if (!result && /\d/.test(key)) {
    const parts = templated.get(key.replace(numeric,'\u0001'));
    if (parts) {
      const values = key.match(numeric);
      result=parts.map((text,i)=>text+(values[i]||'')).join('');
    }
  }
  if (!result) {
    result=key;
    for(const [pattern,replacement] of modelPatterns) result=result.replace(pattern,replacement);
    if(han.test(result)) result=result.replace(commonFragments,word=>dict[word]);
  }
  result=source.replace(key,()=>result);
  if (memo.size>2048) memo.clear();
  memo.set(source,result);
  return result;
}
export function sceneText(text) {
  return language === 'en' && typeof text==='string' ? english(text) : text;
}
const attrNames=['aria-label','title','placeholder','alt'];
const remembered = new WeakMap();
const ignore='script,style,textarea,[data-language-toggle],[contenteditable="true"]';
function localize(node,attribute) {
  const current=attribute?node.getAttribute(attribute):node.data;
  if (current===null || current===undefined) return;
  const record=remembered.get(node);
  const previous=record?.get(attribute);
  const source=previous && previous.rendered===current?previous.source:current;
  const rendered=sceneText(source);
  if (rendered===current) return;
  if (!record) remembered.set(node,new Map());
  remembered.get(node).set(attribute,{source,rendered});
  if(attribute) node.setAttribute(attribute,rendered);
  else {
    const option=node.parentElement;
    if (option?.tagName==='OPTION' && !option.hasAttribute('value')) option.value=option.value;
    node.data=rendered;
  }
}
function visit(node) {
  if(node.nodeType===3) {
    if (node.parentElement && !node.parentElement.closest(ignore)) localize(node,null);
    return;
  }
  if(node.nodeType!==1 || node.closest(ignore)) return;
  for(const key of attrNames) if(node.hasAttribute(key)) localize(node,key);
  for(let child=node.firstChild;child;child=child.nextSibling) visit(child);
}
const observer=new MutationObserver(changes=>{
  for(const change of changes) {
    if (change.type==='childList') for(const node of change.addedNodes) visit(node);
    else if(change.type==='characterData') visit(change.target);
    else if(!change.target.closest(ignore)) localize(change.target,change.attributeName);
  }
});
const toggle=document.querySelector('[data-language-toggle]');
function applyLanguage() {
  observer.disconnect();
  document.documentElement.lang=language==='en'?'en':'zh-CN';
  document.title=language==='en'?dict['FlowScope 3D · 深海智人流场世界模型']:'FlowScope 3D · 深海智人流场世界模型';
  toggle.textContent=language==='en'?'中文':'English';
  toggle.lang=language==='en'?'zh-CN':'en';
  toggle.setAttribute('aria-label',language==='en'?'Switch to Chinese':'切换为英文');
  visit(document.body);
  if(language==='en') observer.observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:attrNames});
  try {localStorage.setItem(languageKey,language);} catch {}
}
toggle.addEventListener('click',()=>{
  language=language==='en'?'zh':'en';
  const next=new URL(location.href);
  next.searchParams.set('lang',language);
  history.replaceState(history.state,'',next);
  applyLanguage();
  window.dispatchEvent(new Event('flowscope-language-change'));
});
document.addEventListener('click',event=>{
  const link=event.target.closest?.('a[href]');
  if (!link) return;
  const dest=new URL(link.href,location.href);
  if(dest.origin!==location.origin || !/\/(?:film|index)\.html$/.test(dest.pathname)) return;
  dest.searchParams.set('lang',language);
  link.href=dest.href;
},true);
applyLanguage();

