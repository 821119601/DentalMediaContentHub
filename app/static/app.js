const $=s=>document.querySelector(s);
let articles=[],topics=[],healthState={},allSkills=[],clinicProfile=null,clinicDrafts=[],knowledgeItems=[];
let currentWorkspace='tob',currentOpenArticle=null,currentClinicDraft=null;
let selectedTocSkill='toc_moments_leads',selectedSpeakerRole='医生本人';
let toastTimer=null,currentPreviewHtml='',currentTheme='dental_teal',currentPreviewTab='wechat',currentVisualPlan=null;

const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const isHttpUrl=u=>/^https?:\/\//i.test(String(u||'').trim());
let STYLE_LABELS={industry_deep:'行业深扒',clinic_math:'诊所算账',decision_pitfalls:'决策避坑',policy_digest:'政策与热点速递'};
let THEME_LIST=[{id:'dental_teal',name:'商业青绿'},{id:'biz_obsidian',name:'36氪黑金'},{id:'editorial_minimal',name:'杂志极简'}];
const SPEAKER_ROLES=['医生本人','店长·客服','门诊官号'];
const TOC_SAMPLES={
  toc_moments_leads:{input:'天气转冷，最近诊室里好几位患者都是喝冷水酸痛才来检查，结果一拍片发现已经有中度楔状缺损或隐裂。',extra:'希望发在晚间朋友圈，温和提醒大家刷牙别太用力、有冷热敏感早点检查，结尾轻互动。'},
  toc_clinic_strength:{input:'我们门诊所有治疗都是独立单间诊室，而且初诊拍片后医生会把不同方案和费用明细当面讲清，确认后再开始治疗。',extra:'面向怕看牙、担心被隐形加价的附近小区居民。'},
  toc_patient_edu:{input:'患者高频提问：洗牙会不会把牙缝越洗越大，或者把牙釉质洗坏？',extra:'写给第一次打算洗牙的年轻患者，通俗安心。'},
  toc_public_script:{input:'为什么很多人牙疼忍一忍就不疼了，反而更危险？（从牙髓炎到牙髓坏死）',extra:'输出 45 秒抖音/视频号口播脚本，带镜头和道具提示。'},
  toc_review_pr:{input:'预约了下午三点洗牙，结果到店等了快半小时才轮到，洁牙过程有点酸，前台也没提前说要等这么久，体验一般。',extra:'真实情况：前一位老人拔牙出血多处理了 20 分钟，前台交接疏忽没及时告知等候时间。希望诚恳致歉、解释原因并体现后续改进与跟进诚意。'}
};

function toast(msg){const t=$('#toast');t.textContent=msg;t.classList.add('show');if(toastTimer)clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove('show'),3400)}
async function withProgress(button,action){if(!button)return action();if(button.disabled)return;const original=button.innerHTML;button.disabled=true;button.setAttribute('aria-busy','true');button.textContent='处理中，请稍候…';try{return await action()}catch(e){toast(e.message||String(e))}finally{button.disabled=false;button.removeAttribute('aria-busy');button.innerHTML=original}}
function formatApiError(d,status){if(!d||!d.detail)return `请求失败 (${status})`;if(typeof d.detail==='string')return d.detail;if(Array.isArray(d.detail))return d.detail.map(e=>`${(e.loc||[]).slice(-1)[0]||'参数'}：${e.msg||'格式有误'}`).join('；');return `请求失败 (${status})`}
async function api(url,opts={}){const r=await fetch(url,{headers:{'Content-Type':'application/json',...(opts.headers||{})},...opts});if(!r.ok){let d={};try{d=await r.json()}catch{}throw Error(formatApiError(d,r.status))}if(r.status===204)return null;return r.json()}

function switchWorkspace(ws,skipNav=false){
  currentWorkspace=ws==='toc'?'toc':'tob';
  document.querySelectorAll('.ws-btn').forEach(b=>b.classList.toggle('active',b.dataset.ws===currentWorkspace));
  $('#nav-tob').classList.toggle('active',currentWorkspace==='tob');
  $('#nav-toc').classList.toggle('active',currentWorkspace==='toc');
  if($('#dailyRunBtn'))$('#dailyRunBtn').style.display=currentWorkspace==='tob'?'':'none';
  if(!skipNav)navigate(currentWorkspace==='tob'?'overview':'clinic-studio');
}

function navigate(page){
  const tobPages=['overview','research','topics','articles','equipment','editorial-brain','report'];
  const tocPages=['clinic-studio','clinic-drafts','clinic-profile'];
  if(tocPages.includes(page)&&currentWorkspace!=='toc')switchWorkspace('toc',true);
  if(tobPages.includes(page)&&currentWorkspace!=='tob')switchWorkspace('tob',true);
  document.querySelectorAll('.page').forEach(x=>x.classList.remove('active'));
  const target=$('#page-'+page);
  if(target)target.classList.add('active');
  document.querySelectorAll('.nav').forEach(x=>x.classList.toggle('active',x.dataset.page===page));
  const meta={
    overview:['TO B · 牙科行业媒体工作台','内容总览'],
    research:['TO B · 牙科行业媒体工作台','对标研究'],
    viral:['TO B · 牙科行业媒体工作台','爆款雷达'],
    topics:['TO B · 牙科行业媒体工作台','选题管理'],
    articles:['TO B · 牙科行业媒体工作台','文章审核'],
    equipment:['TO B · 牙科行业媒体工作台','二手设备合集'],
    'editorial-brain':['TO B · 牙科行业媒体工作台','偏好与知识库'],
    report:['TO B · 牙科行业媒体工作台','运营报告'],
    'clinic-studio':['TO C · 门诊工坊','场景快写'],
    'clinic-drafts':['TO C · 门诊工坊','门诊文案库'],
    'clinic-profile':['TO C · 门诊工坊','门诊档案'],
    skills:['系统 · Skills 引擎','Skills 管理中心'],
    config:['系统 · 管理员','系统配置']
  }[page]||['内容中台','工作台'];
  if($('#pageEyebrow'))$('#pageEyebrow').textContent=meta[0];
  if($('#pageTitle'))$('#pageTitle').textContent=meta[1];
  if($('#dailyRunBtn'))$('#dailyRunBtn').style.display=tobPages.includes(page)?'':'none';
  if(page==='research')loadResearch();
  if(page==='viral')loadViralPage();
  if(page==='topics')loadTopics();
  if(page==='articles')loadArticles();
  if(page==='equipment')loadEquipmentPage();
  if(page==='editorial-brain')loadEditorialBrain();
  if(page==='report')loadReport();
  if(page==='clinic-studio')loadClinicStudio();
  if(page==='clinic-drafts')loadClinicDrafts();
  if(page==='clinic-profile')loadClinicProfilePage();
  if(page==='skills')loadSkillsPage();
  if(page==='config')loadConfigPage();
}
document.querySelectorAll('.nav').forEach(b=>b.onclick=()=>navigate(b.dataset.page));
function refreshActivePage(){
  if($('#page-research')?.classList.contains('active'))loadResearch();
  if($('#page-topics')?.classList.contains('active'))loadTopics();
  if($('#page-articles')?.classList.contains('active'))loadArticles();
  if($('#page-equipment')?.classList.contains('active'))loadEquipmentPage();
  if($('#page-editorial-brain')?.classList.contains('active'))loadEditorialBrain();
  if($('#page-report')?.classList.contains('active'))loadReport();
  if($('#page-clinic-drafts')?.classList.contains('active'))loadClinicDrafts();
  if($('#page-skills')?.classList.contains('active'))loadSkillsPage();
}

function badge(text){
  let cls=(text==='已核实'||text==='已批准'||text==='成功'||text==='已推送草稿箱'||text==='已更新草稿'||text==='通过'||text==='已启用')?'green'
    :(text==='需修改'||text==='需修订'||text==='失败'||text==='生成失败'||text==='推送失败'||text==='有红线词'||text==='已停用')?'red':'amber';
  return `<span class="badge ${cls}">${esc(text)}</span>`;
}
function syncStyleLabels(h){
  if(h&&Array.isArray(h.writing_styles)&&h.writing_styles.length){
    const next={};
    h.writing_styles.forEach(s=>{next[s.id]=s.label});
    STYLE_LABELS=next;
  }
  if(h&&Array.isArray(h.themes)&&h.themes.length){
    THEME_LIST=h.themes.map(t=>({id:t.id,name:t.name,subtitle:t.subtitle||'',dark:!!t.dark}));
  }
}
function styleSelectHtml(idPrefix,selected='industry_deep'){
  const entries=Object.entries(STYLE_LABELS);
  const activeKey=STYLE_LABELS[selected]?selected:(entries[0]?entries[0][0]:'industry_deep');
  return `<select id="${idPrefix}" class="style-select" onclick="event.stopPropagation()">${entries.map(([k,v])=>`<option value="${esc(k)}" ${activeKey===k?'selected':''}>${esc(v)}</option>`).join('')}</select>`;
}
function topicCard(t){return `<div class="topic-card"><div class="topic-title">${esc(t.title)}</div><div class="article-meta"><span>${esc(t.category)}</span><span>选题分 ${t.score}</span></div><div class="topic-foot"><span class="badge">${esc(t.status)}</span><div class="topic-actions">${styleSelectHtml('topicStyle-'+t.id)}<button class="small-button" onclick="event.stopPropagation();deleteTopic(${t.id})">删除</button><button class="small-button green" onclick="event.stopPropagation();withProgress(this,()=>generateTopic(${t.id}))">生成文章 →</button></div></div></div>`}
function articleCard(a){return `<div class="article-card" onclick="openArticle(${a.id})"><div><div class="article-title">${esc(a.title)}</div><div class="article-meta"><span>${new Date(a.created_at).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})}</span><span>${a.ai_mode==='mock'?'Mock 初稿':'AI 初稿'}</span><span>${esc(STYLE_LABELS[a.writing_style]||a.writing_style||'行业深扒')}</span><span>${a.sources.length} 条来源</span>${a.revisions_count>1?`<span>第 ${a.revisions_count} 稿</span>`:''}</div></div><div class="badges">${badge(a.status)}${badge(a.fact_check_status)}${a.wechat_push_status&&a.wechat_push_status!=='未推送'?badge(a.wechat_push_status):''}</div></div>`}

function jumpToNeedsRevision(){
  navigate('articles');
  const filter=$('#articleFilter');
  if(filter){filter.value='需修改';loadArticles()}
}

async function loadAll(){
  try{
    const [h,ts,as]=await Promise.all([api('/api/health'),api('/api/topics'),api('/api/articles')]);
    healthState=h;syncStyleLabels(h);topics=ts;articles=as;
    $('#aiStatus').textContent=h.ai_mode==='mock'?'Mock 模式':`AI 就绪 · ${h.ai_model||'已配置'}`;
    if($('#appVersion')&&h.app_version)$('#appVersion').textContent='AI 内容中台 · '+h.app_version;
    $('#today').textContent=new Date().toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric',weekday:'long'});
    const _now=new Date(),_wd=['周日','周一','周二','周三','周四','周五','周六'][_now.getDay()];
    if($('#mastDateNum'))$('#mastDateNum').textContent=String(_now.getMonth()+1).padStart(2,'0')+'.'+String(_now.getDate()).padStart(2,'0');
    if($('#mastDateMeta'))$('#mastDateMeta').textContent=_wd+' · '+_now.toLocaleDateString('zh-CN',{month:'long',day:'numeric'});
    const revCount=typeof h.needs_revision_count==='number'?h.needs_revision_count:as.filter(a=>a.status==='需修改').length;
    const banner=$('#needsRevisionBanner');
    if(banner){
      if(revCount>0){
        banner.style.display='flex';
        banner.innerHTML=`<span><strong>待返修提醒：</strong>当前有 <strong>${revCount}</strong> 篇被打回的「需修改」文章等待定向 AI 返修回流。</span><button class="small-button green" onclick="jumpToNeedsRevision()">立即处理退回文章 →</button>`;
      }else{
        banner.style.display='none';
        banner.innerHTML='';
      }
    }
    $('#stats').innerHTML=`<div class="stat"><div class="stat-label">选题池</div><div class="stat-value">${ts.length}</div><div class="stat-note">持续积累行业问题</div></div><div class="stat"><div class="stat-label">文章初稿</div><div class="stat-value">${as.length}</div><div class="stat-note">AI 辅助，人工作最终判断</div></div><div class="stat"><div class="stat-label">待审核 / 需修改</div><div class="stat-value">${as.filter(a=>a.status==='待审核').length} / ${revCount}</div><div class="stat-note">退回稿可一键定向返修</div></div><div class="stat"><div class="stat-label">Skills / 知识口径</div><div class="stat-value">${h.skills_enabled_count||0} / ${h.knowledge_enabled_count||0}</div><div class="stat-note">持续喂养越用越懂行业</div></div>`;
    $('#recentArticles').innerHTML=as.length?as.slice(0,4).map(articleCard).join(''):'<div class="empty">还没有文章初稿。可以从选题生成，或点击“今日自动生成两篇”。</div>';
    $('#homeTopics').innerHTML=ts.filter(t=>t.status==='待选择').slice(0,4).map(topicCard).join('')||'<div class="empty">选题池暂时为空，添加一些题目吧。</div>';
  }catch(e){toast(e.message)}
}
async function loadTopics(){topics=await api('/api/topics');$('#topicList').innerHTML=topics.map(topicCard).join('')||'<div class="empty">暂无选题。</div>'}
async function syncHotTopics(){try{const d=await api('/api/hotlist/sync',{method:'POST'});toast(`热榜同步完成：新增 ${d.created} 条（重复跳过 ${d.skipped_duplicates} 条，状态「热点待选」不占每日自动名额）`);loadTopics()}catch(e){toast('热榜拉取失败：'+e.message)}}
async function loadArticles(){articles=await api('/api/articles'+($('#articleFilter')?.value?`?status=${encodeURIComponent($('#articleFilter').value)}`:''));$('#articleList').innerHTML=articles.map(articleCard).join('')||'<div class="empty">暂无文章。</div>'}

function openTopicModal(){$('.modal-card').classList.remove('wide');$('#modalTitle').textContent='新建选题';$('#modalBody').innerHTML=`<form id="topicForm"><div class="field"><label>选题标题</label><input name="title" required placeholder="例如：诊所如何建立稳定的复诊提醒流程？"></div><div class="split"><div class="field"><label>内容栏目</label><select name="category"><option>诊所经营管理</option><option>行业资讯与趋势</option><option>患者运营</option><option>医疗质量管理</option><option>设备与供应链</option><option>人才与团队</option><option>经营管理工具</option></select></div><div class="field"><label>选题评分（0–100）</label><input name="score" type="number" min="0" max="100" value="75"></div></div><div class="field"><label>文章切入角度</label><textarea name="angle" placeholder="希望文章回答什么问题，提供什么可执行价值？"></textarea></div><button class="button button-primary">保存选题</button></form>`;$('#topicForm').onsubmit=async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));d.score=Number(d.score);try{await api('/api/topics',{method:'POST',body:JSON.stringify(d)});closeModal();toast('选题已保存');await loadTopics();await loadAll()}catch(err){toast(err.message)}};$('#modal').classList.add('open')}
async function deleteTopic(id){if(!confirm('删除这个选题？'))return;try{await api('/api/topics/'+id,{method:'DELETE'});toast('选题已删除');loadTopics();loadAll()}catch(e){toast(e.message)}}
async function generateTopic(id){const styleEl=$('#topicStyle-'+id);const writing_style=styleEl?styleEl.value:'industry_deep';try{toast('正在按商业媒体规范与主编偏好生成初稿…');const a=await api('/api/ai/generate',{method:'POST',body:JSON.stringify({topic_id:id,writing_style})});toast('文章初稿已生成，请核实事实与来源');await loadAll();await loadTopics();await openArticle(a.id)}catch(e){toast(e.message)}}
async function runDaily(){try{toast('每日生成任务运行中…');const result=await api('/api/jobs/daily/run',{method:'POST'});await loadAll();refreshActivePage();toast(`${result.status}: ${result.details||'任务完成'}`)}catch(e){toast(e.message)}}
function closeModal(){$('#modal').classList.remove('open');$('.modal-card').classList.remove('wide')}

// ==================== Compliance & Humanize Helpers ====================

function renderComplianceBox(report){
  if(!report||!report.status)return '';
  const cls=report.status==='有红线词'?'risk-high':report.status==='需关注'?'risk-medium':'risk-ok';
  const hits=(report.hits||[]).map(h=>`<div class="compliance-hit"><strong>[${esc(h.category)}] 命中「${esc(h.term)}」</strong><div style="opacity:.85">上下文：${esc(h.snippet)}</div><div>建议：${esc(h.suggestion)}</div></div>`).join('');
  const aiHits=(report.ai_findings||[]).map(f=>`<div class="compliance-hit"><strong>[AI 语义复核]</strong> ${esc(f.risk||'')}${f.quote?`<div>原句：${esc(f.quote)}</div>`:''}${f.rewrite?`<div>建议改写：${esc(f.rewrite)}</div>`:''}</div>`).join('');
  return `<div class="compliance-box ${cls}"><div><strong>合规体检：${esc(report.status)}</strong> · ${esc(report.summary||'')}</div>${hits}${aiHits}</div>`;
}

async function copyPlainText(text,msg='已复制到剪贴板！'){
  try{await navigator.clipboard.writeText(text);toast(msg);return}catch{}
  const ta=document.createElement('textarea');ta.value=text;ta.style.cssText='position:fixed;left:-9999px';document.body.appendChild(ta);ta.select();document.execCommand('copy');document.body.removeChild(ta);toast(msg);
}

// ==================== V3.1 Editorial Brain (Profile & Knowledge Base) ====================

async function loadEditorialBrain(){
  try{
    const [ep,items,h]=await Promise.all([api('/api/editorial/profile'),api('/api/knowledge'),api('/api/health')]);
    healthState=h;knowledgeItems=items;
    const badgeEl=$('#modelRoutingBadge');
    if(badgeEl){
      if(h.ai_model_pro&&h.ai_model_pro!==h.ai_model){
        badgeEl.textContent=`双模型路由：常规 ${h.ai_model} / 深度 ${h.ai_model_pro}`;
      }else{
        badgeEl.textContent=`当前模型：${h.ai_model||'Mock'}（可在 .env 配置 AI_MODEL_PRO 开启双模型）`;
      }
    }
    const form=$('#editorialProfileForm');
    if(form){
      ['editor_name','focus_lens','preferred_tone','banned_phrases','evidence_standard','learned_rules'].forEach(k=>{
        if(form.elements[k])form.elements[k].value=ep[k]||'';
      });
      form.onsubmit=async e=>{
        e.preventDefault();
        const d=Object.fromEntries(new FormData(e.target));
        try{
          await api('/api/editorial/profile',{method:'PUT',body:JSON.stringify(d)});
          toast('主编偏好档案已保存！后续 To B 写稿与返修将自动注入');
        }catch(err){toast(err.message)}
      };
    }
    const list=$('#knowledgeList');
    if(list){
      list.innerHTML=items.map(k=>`<div class="skill-card ${k.enabled?'':'disabled'}">
        <div class="skill-card-head">
          <div><strong>${esc(k.title)}</strong><div class="article-meta" style="margin-top:4px"><span>${esc(k.category)}</span><span>关键词：${esc(k.keywords||'通用')}</span></div></div>
          ${badge(k.enabled?'已启用':'已停用')}
        </div>
        <p class="skill-card-desc">${esc(k.content)}</p>
        <div class="skill-card-foot">
          <span style="font-size:12px;color:var(--faint)">${esc(k.source_note||'主编沉淀口径')}</span>
          <div class="topic-actions">
            <button class="small-button" onclick="toggleKnowledge(${k.id},${!k.enabled})">${k.enabled?'停用':'启用'}</button>
            <button class="small-button green" onclick="openEditKnowledgeModal(${k.id})">编辑</button>
            <button class="small-button" onclick="deleteKnowledge(${k.id})">删除</button>
          </div>
        </div>
      </div>`).join('')||'<div class="empty">知识库为空，点击右上角「＋ 新增行业口径」开始沉淀。</div>';
    }
  }catch(e){toast(e.message)}
}

function openNewKnowledgeModal(){
  $('.modal-card').classList.remove('wide');
  $('#modalTitle').textContent='新增口腔行业口径 / 私有知识';
  $('#modalBody').innerHTML=`<form id="knowledgeForm">
    <div class="split">
      <div class="field"><label>口径标题</label><input name="title" required placeholder="例如：种植牙集采后利润结构变化"></div>
      <div class="field"><label>分类</label><select name="category"><option>政策口径</option><option>经营模型</option><option>行业数据</option><option>医疗合规</option><option>供应链与设备</option></select></div>
    </div>
    <div class="field"><label>触发关键词（逗号分隔，写稿命中时自动注入模型）</label><input name="keywords" placeholder="例如：集采,种植,毛利,耗材,客单价"></div>
    <div class="field"><label>口径正文（事实、公式、判断边界或政策要点）</label><textarea name="content" class="long" required placeholder="输入你希望模型在写此类话题时严格遵守的行业事实或分析口径…"></textarea></div>
    <div class="field"><label>来源或备注（可选）</label><input name="source_note" placeholder="例如：医保局文件 / 行业一线调研"></div>
    <button type="submit" class="button button-primary">保存到知识库</button>
  </form>`;
  $('#knowledgeForm').onsubmit=async e=>{
    e.preventDefault();
    const d=Object.fromEntries(new FormData(e.target));
    try{await api('/api/knowledge',{method:'POST',body:JSON.stringify(d)});closeModal();toast('行业口径已添加');await loadEditorialBrain();await loadAll()}catch(err){toast(err.message)}
  };
  $('#modal').classList.add('open');
}

function openEditKnowledgeModal(id){
  const k=knowledgeItems.find(x=>x.id===id);
  if(!k)return;
  $('.modal-card').classList.remove('wide');
  $('#modalTitle').textContent='编辑行业口径';
  const cats=['政策口径','经营模型','行业数据','医疗合规','供应链与设备'];
  $('#modalBody').innerHTML=`<form id="editKnowledgeForm">
    <div class="split">
      <div class="field"><label>口径标题</label><input name="title" value="${esc(k.title)}" required></div>
      <div class="field"><label>分类</label><select name="category">${cats.map(c=>`<option ${k.category===c?'selected':''}>${c}</option>`).join('')}</select></div>
    </div>
    <div class="field"><label>触发关键词</label><input name="keywords" value="${esc(k.keywords)}"></div>
    <div class="field"><label>口径正文</label><textarea name="content" class="long" required>${esc(k.content)}</textarea></div>
    <div class="field"><label>来源或备注</label><input name="source_note" value="${esc(k.source_note)}"></div>
    <button type="submit" class="button button-primary">保存更新</button>
  </form>`;
  $('#editKnowledgeForm').onsubmit=async e=>{
    e.preventDefault();
    const d=Object.fromEntries(new FormData(e.target));
    try{await api('/api/knowledge/'+id,{method:'PATCH',body:JSON.stringify(d)});closeModal();toast('行业口径已更新');await loadEditorialBrain()}catch(err){toast(err.message)}
  };
  $('#modal').classList.add('open');
}

async function toggleKnowledge(id,enabled){
  try{await api('/api/knowledge/'+id,{method:'PATCH',body:JSON.stringify({enabled})});toast(enabled?'已启用口径':'已停用口径');await loadEditorialBrain();await loadAll()}catch(e){toast(e.message)}
}
async function deleteKnowledge(id){
  if(!confirm('确认删除这条行业知识口径？'))return;
  try{await api('/api/knowledge/'+id,{method:'DELETE'});toast('已删除');await loadEditorialBrain();await loadAll()}catch(e){toast(e.message)}
}

// ==================== V3.1 Local HD Commercial Visual Cards (<canvas>) ====================

const VISUAL_PALETTES={
  dental_teal:{bg:'#0f3d36',bg2:'#1a5e52',cardBg:'#f6faf8',ink:'#142622',sub:'#4b665f',accent:'#1f7a68',lightAccent:'#daf0e9',onDark:'#ffffff',onDarkSub:'#cce4dc',border:'#d6e6e0'},
  biz_obsidian:{bg:'#12161d',bg2:'#202733',cardBg:'#f7f8fa',ink:'#151922',sub:'#525b68',accent:'#c99b49',lightAccent:'#f5ecd9',onDark:'#ffffff',onDarkSub:'#cfd7e3',border:'#e0e4eb'},
  editorial_minimal:{bg:'#2d1e1a',bg2:'#4a2e26',cardBg:'#faf7f4',ink:'#241b18',sub:'#695954',accent:'#8f3f31',lightAccent:'#f4e3de',onDark:'#ffffff',onDarkSub:'#e8d6d0',border:'#e8ddd8'}
};

function wrapCanvasText(ctx,text,maxWidth,maxLines){
  const lines=[];
  let cur='';
  const chars=Array.from(String(text||'').replace(/\s+/g,' ').trim());
  for(let i=0;i<chars.length;i++){
    const ch=chars[i];
    const test=cur+ch;
    if(ctx.measureText(test).width>maxWidth&&cur){
      lines.push(cur);
      cur=ch;
      if(lines.length>=maxLines-1){
        let rest=cur+chars.slice(i+1).join('');
        while(rest.length>1&&ctx.measureText(rest+'…').width>maxWidth)rest=rest.slice(0,-1);
        if(ctx.measureText(cur+chars.slice(i+1).join('')).width>maxWidth)lines.push(rest+'…');
        else lines.push(cur+chars.slice(i+1).join(''));
        return lines;
      }
    }else{
      cur=test;
    }
  }
  if(cur)lines.push(cur);
  return lines;
}

function drawRoundedRect(ctx,x,y,w,h,r){
  ctx.beginPath();
  ctx.moveTo(x+r,y);ctx.lineTo(x+w-r,y);ctx.quadraticCurveTo(x+w,y,x+w,y+r);
  ctx.lineTo(x+w,y+h-r);ctx.quadraticCurveTo(x+w,y+h,x+w-r,y+h);
  ctx.lineTo(x+r,y+h);ctx.quadraticCurveTo(x,y+h,x,y+h-r);
  ctx.lineTo(x,y+r);ctx.quadraticCurveTo(x,y,x+r,y);ctx.closePath();
}

function renderVisualCardCanvas(canvas,card,themeId){
  if(!canvas||!card)return;
  const pal=VISUAL_PALETTES[themeId]||VISUAL_PALETTES.dental_teal;
  const dpr=2;
  const W=card.width||900,H=card.height||500;
  canvas.width=W*dpr;canvas.height=H*dpr;
  const ctx=canvas.getContext('2d');
  ctx.scale(dpr,dpr);
  const sans='"Microsoft YaHei","PingFang SC","Noto Sans SC","Helvetica Neue",sans-serif';
  const serif='"Songti SC","SimSun","STSong",Georgia,serif';

  if(card.id==='cover'){
    const grad=ctx.createLinearGradient(0,0,W,H);
    grad.addColorStop(0,pal.bg);grad.addColorStop(1,pal.bg2);
    ctx.fillStyle=grad;ctx.fillRect(0,0,W,H);
    // Architectural accent circles & grid lines
    ctx.strokeStyle='rgba(255,255,255,0.08)';ctx.lineWidth=1.5;
    ctx.beginPath();ctx.arc(W-90,70,180,0,Math.PI*2);ctx.stroke();
    ctx.beginPath();ctx.arc(W-90,70,115,0,Math.PI*2);ctx.stroke();
    ctx.fillStyle=pal.accent;ctx.fillRect(54,48,44,4);
    ctx.fillStyle=pal.onDarkSub;ctx.font=`600 17px ${sans}`;
    ctx.fillText(card.eyebrow||'牙科经营者内参',110,56);
    ctx.fillStyle=pal.onDark;ctx.font=`700 40px ${sans}`;
    const hLines=wrapCanvasText(ctx,card.headline,W-120,2);
    hLines.forEach((line,i)=>ctx.fillText(line,54,128+i*56));
    ctx.fillStyle=pal.onDarkSub;ctx.font=`400 20px ${sans}`;
    const sLines=wrapCanvasText(ctx,card.subtitle||'',W-120,2);
    const subY=128+hLines.length*56+18;
    sLines.forEach((line,i)=>ctx.fillText(line,54,subY+i*30));
    ctx.fillStyle='rgba(255,255,255,0.45)';ctx.font=`600 13px ${sans}`;
    ctx.fillText(card.footer||'DENTAL BUSINESS INSIGHT',54,H-28);
  }else if(card.id==='takeaways'){
    ctx.fillStyle=pal.cardBg;ctx.fillRect(0,0,W,H);
    // Top header band
    ctx.fillStyle=pal.bg;ctx.fillRect(0,0,W,126);
    ctx.fillStyle=pal.lightAccent;ctx.font=`600 15px ${sans}`;
    ctx.fillText(card.eyebrow||'一图看懂 · 核心经营判断',48,44);
    ctx.fillStyle=pal.onDark;ctx.font=`700 28px ${sans}`;
    const tLines=wrapCanvasText(ctx,card.headline||'',W-96,1);
    ctx.fillText(tLines[0]||'',48,92);
    // Numbered points
    const pts=card.points||[];
    let y=156;
    const rowH=Math.min(84,Math.floor((H-196)/Math.max(pts.length,1)));
    pts.forEach((pt,idx)=>{
      drawRoundedRect(ctx,44,y,W-88,rowH-12,12);
      ctx.fillStyle='#ffffff';ctx.fill();
      ctx.strokeStyle=pal.border;ctx.lineWidth=1.2;ctx.stroke();
      // Number pill
      drawRoundedRect(ctx,62,y+16,42,36,8);
      ctx.fillStyle=pal.lightAccent;ctx.fill();
      ctx.fillStyle=pal.accent;ctx.font=`700 18px ${sans}`;
      ctx.fillText(`0${idx+1}`,72,y+40);
      // Point text
      ctx.fillStyle=pal.ink;ctx.font=`500 19px ${sans}`;
      const pLines=wrapCanvasText(ctx,pt,W-190,2);
      pLines.forEach((ln,li)=>ctx.fillText(ln,120,y+(pLines.length===1?40:30+li*24)));
      y+=rowH;
    });
    ctx.fillStyle=pal.sub;ctx.font=`500 13px ${sans}`;
    ctx.fillText(card.footer||'牙科经营者内参',48,H-20);
  }else{
    // Quote card 4:3
    ctx.fillStyle=pal.cardBg;ctx.fillRect(0,0,W,H);
    drawRoundedRect(ctx,36,36,W-72,H-72,18);
    ctx.fillStyle='#ffffff';ctx.fill();
    ctx.strokeStyle=pal.border;ctx.lineWidth=2;ctx.stroke();
    ctx.fillStyle=pal.accent;ctx.fillRect(76,76,6,34);
    ctx.fillStyle=pal.accent;ctx.font=`700 19px ${sans}`;
    ctx.fillText(card.eyebrow||'本期锐评',96,100);
    // Giant quote mark
    ctx.fillStyle=pal.lightAccent;ctx.font=`700 140px ${serif}`;
    ctx.fillText('“',68,245);
    ctx.fillStyle=pal.ink;ctx.font=`600 32px ${sans}`;
    const qLines=wrapCanvasText(ctx,card.quote||'',W-176,5);
    qLines.forEach((ln,i)=>ctx.fillText(ln,88,268+i*54));
    ctx.strokeStyle=pal.border;ctx.lineWidth=1;
    ctx.beginPath();ctx.moveTo(88,H-126);ctx.lineTo(W-88,H-126);ctx.stroke();
    ctx.fillStyle=pal.sub;ctx.font=`500 18px ${sans}`;
    ctx.fillText(card.source||'',88,H-84);
    ctx.fillStyle=pal.accent;ctx.font=`700 15px ${sans}`;
    const fTxt=card.footer||'牙科经营者内参';
    ctx.fillText(fTxt,W-88-ctx.measureText(fTxt).width,H-84);
  }
}

async function copyCanvasPng(canvasId){
  const canvas=document.getElementById(canvasId);
  if(!canvas){toast('未找到图片画布');return}
  try{
    const blob=await new Promise(res=>canvas.toBlob(res,'image/png'));
    if(!blob)throw Error('生成 PNG 失败');
    if(navigator.clipboard&&window.ClipboardItem){
      await navigator.clipboard.write([new ClipboardItem({'image/png':blob})]);
      toast('已复制高清 PNG 图片！去公众号编辑器按 Ctrl+V 粘贴，微信会自动上传托管');
      return;
    }
    throw Error('当前浏览器不支持图片剪贴板 API');
  }catch(e){
    toast('浏览器未授权复制图片，请点击旁边的「下载 PNG」后拖入公众号编辑器');
  }
}

function downloadCanvasPng(canvasId,filename){
  const canvas=document.getElementById(canvasId);
  if(!canvas)return;
  const a=document.createElement('a');
  a.href=canvas.toDataURL('image/png');
  a.download=filename||'dental-card.png';
  a.click();
  toast('已开始下载 PNG 图片');
}

async function copyImageUrlPng(url){
  try{
    const resp=await fetch(url);
    const blob=await resp.blob();
    if(navigator.clipboard&&window.ClipboardItem){
      await navigator.clipboard.write([new ClipboardItem({'image/png':blob})]);
      toast('已复制 AI 封面图片！去公众号编辑器 Ctrl+V 粘贴即可');
      return;
    }
    throw Error('不支持图片剪贴板');
  }catch{
    toast('请点击「下载 PNG」后拖入公众号编辑器');
  }
}

function switchPreviewTab(tab,articleId){
  currentPreviewTab=tab==='visuals'?'visuals':'wechat';
  document.querySelectorAll('.preview-tab').forEach(b=>b.classList.toggle('active',b.dataset.tab===currentPreviewTab));
  const wechatPane=$('#paneWechatPreview'),visPane=$('#paneVisualsStudio');
  if(wechatPane)wechatPane.style.display=currentPreviewTab==='wechat'?'':'none';
  if(visPane)visPane.style.display=currentPreviewTab==='visuals'?'':'none';
  if(currentPreviewTab==='visuals'&&articleId)loadArticleVisuals(articleId,currentTheme);
}

async function loadArticleVisuals(id,theme){
  const box=$('#visualCardsContainer');
  if(!box)return;
  box.innerHTML='<div class="empty">正在提取文章要点并渲染高清商业配图卡…</div>';
  try{
    const plan=await api(`/api/articles/${id}/visuals/plan?theme=${encodeURIComponent(theme||currentTheme)}`,{method:'POST'});
    currentVisualPlan=plan;
    const cardsHtml=(plan.cards||[]).map(c=>`<div class="visual-card-box">
      <div class="visual-card-head"><strong>${esc(c.label)}</strong><span style="color:#7d8b86">${c.width}×${c.height} @2x</span></div>
      <canvas id="visualCanvas-${esc(c.id)}"></canvas>
      <div class="visual-card-actions">
        <button class="small-button green" onclick="copyCanvasPng('visualCanvas-${esc(c.id)}')">一键复制图片（贴公众号）</button>
        <button class="small-button" onclick="downloadCanvasPng('visualCanvas-${esc(c.id)}','article-${id}-${esc(c.id)}.png')">下载 PNG</button>
      </div>
    </div>`).join('');
    const aiGallery=(plan.ai_images||[]).map(img=>`<div class="visual-card-box"><div class="visual-card-head"><strong>外部 AI 封面图</strong><span style="color:#7d8b86">${esc(img.filename)}</span></div><img src="${esc(img.url)}" alt="AI 封面"><div class="visual-card-actions"><button class="small-button green" onclick="copyImageUrlPng('${esc(img.url)}')">复制图片</button><a class="small-button" href="${esc(img.url)}" download="${esc(img.filename)}">下载 PNG</a></div></div>`).join('');
    const aiBox=`<div class="ai-cover-box">
      <strong>✦ 可选：外部 AI 插画封面生成</strong>
      <div style="color:#5d706a;margin-top:4px">${plan.image_api_configured?'外部生图 API 已就绪，可调整下方英文/中文提示词后生成专属封面。':'上方 3 张本地商业配图卡已免费就绪。如需 AI 插画封面，可在「系统配置」页开启生图接口并填写 KEY。'}</div>
      ${plan.ai_prompt_template?`<div style="margin:6px 0 2px;color:#5d706a;font-size:12.5px">提示词模板：<strong>${esc(plan.ai_prompt_template_label||plan.ai_prompt_template)}</strong> ｜ 视觉母题：<strong>${esc(plan.ai_prompt_motif||'-')}</strong>${plan.ai_prompt_keywords&&plan.ai_prompt_keywords.length?` ｜ 内容关键词：${esc(plan.ai_prompt_keywords.join('、'))}`:''}</div>`:''}
      <textarea id="aiCoverPromptInput">${esc(plan.ai_cover_prompt||'')}</textarea>
      <button class="small-button green" onclick="withProgress(this,()=>generateArticleAiCover(${id}))">调用外部生图 API 生成封面</button>
    </div>${aiGallery}`;
    box.innerHTML=cardsHtml+aiBox;
    (plan.cards||[]).forEach(c=>renderVisualCardCanvas(document.getElementById('visualCanvas-'+c.id),c,plan.theme));
  }catch(e){
    box.innerHTML=`<div class="empty">${esc(e.message)}</div>`;
  }
}

async function generateArticleAiCover(id){
  const custom_prompt=$('#aiCoverPromptInput')?.value||'';
  try{
    toast('正在调用外部 AI 生图接口生成封面…');
    await api(`/api/articles/${id}/visuals/ai-cover`,{method:'POST',body:JSON.stringify({custom_prompt,theme:currentTheme})});
    toast('AI 封面已生成并保存到本地！');
    await loadArticleVisuals(id,currentTheme);
  }catch(e){toast(e.message)}
}

// ==================== To B Article Modal (V3.1 Closed-Loop Revision + Rollback + Prefs) ====================

async function loadArticlePreview(id,theme){
  currentTheme=theme||currentTheme||'dental_teal';
  try{
    const p=await api(`/api/articles/${id}/preview?theme=${encodeURIComponent(currentTheme)}`);
    currentPreviewHtml=p.copy_html||p.fragment_html;
    const screen=$('#phonePreviewScreen');
    if(screen)screen.innerHTML=p.fragment_html;
    document.querySelectorAll('.theme-pill[data-theme]').forEach(btn=>btn.classList.toggle('active',btn.dataset.theme===currentTheme));
    const activeFlavor=(typeof currentOpenArticle==='object'&&currentOpenArticle&&currentOpenArticle.id===id)?(currentOpenArticle.layout_flavor||''):(p.flavor||'');
    const fbox=$('#flavorPills');
    if(fbox)fbox.innerHTML=flavorPillsHtml(id,activeFlavor);
    const dl=$('#exportHtmlLink');
    if(dl)dl.href=`/api/articles/${id}/export.html?theme=${encodeURIComponent(currentTheme)}&flavor=${encodeURIComponent(activeFlavor)}`;
  }catch(e){toast(e.message)}
}
async function switchTheme(id,theme){
  try{
    await api('/api/articles/'+id,{method:'PATCH',body:JSON.stringify({layout_theme:theme})});
    await loadArticlePreview(id,theme);
    if(currentPreviewTab==='visuals')await loadArticleVisuals(id,theme);
  }catch(e){toast(e.message)}
}
function applyCandidateTitle(idx){const text=(currentOpenArticle&&currentOpenArticle.title_candidates)?currentOpenArticle.title_candidates[idx]:'';const input=$('#editTitle');if(input&&text){input.value=text;toast('已填入主标题，点击“保存修改并刷新预览”生效')}}

async function copyWeChatHtml(){
  if(!currentPreviewHtml){toast('预览尚未加载完成');return}
  try{
    if(navigator.clipboard&&window.ClipboardItem){
      const htmlBlob=new Blob([currentPreviewHtml],{type:'text/html'});
      const textBlob=new Blob([$('#phonePreviewScreen')?.innerText||''],{type:'text/plain'});
      await navigator.clipboard.write([new ClipboardItem({'text/html':htmlBlob,'text/plain':textBlob})]);
      toast('已复制公众号富文本！去公众号编辑器直接 Ctrl+V 粘贴即可');
      return;
    }
  }catch{}
  const box=document.createElement('div');box.style.cssText='position:fixed;left:-9999px;top:0;opacity:0;';box.innerHTML=currentPreviewHtml;document.body.appendChild(box);
  const range=document.createRange();range.selectNodeContents(box);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);document.execCommand('copy');sel.removeAllRanges();document.body.removeChild(box);
  toast('已复制公众号富文本！去公众号编辑器直接 Ctrl+V 粘贴即可');
}

async function pushWeChatDraft(id){try{toast('正在推送至微信公众号草稿箱…');const res=await api(`/api/articles/${id}/wechat/draft`,{method:'POST',body:JSON.stringify({theme:currentTheme})});toast(res.action==='updated'?'已更新公众号草稿箱中的对应草稿':'已成功推送到公众号草稿箱！');await refreshOpen(id)}catch(e){toast(e.message)}}
async function saveIfEdited(id,a){const t=$('#editTitle'),d=$('#editDigest'),m=$('#editMarkdown');if(!t||!d||!m)return;if(t.value!==a.title||d.value!==a.digest||m.value!==a.markdown){await api('/api/articles/'+id,{method:'PATCH',body:JSON.stringify({title:t.value,digest:d.value,markdown:m.value})})}}

async function runArticleRevise(id){
  const feedback=($('#reviewNote')?.value||'').trim();
  if(!feedback){
    toast('请先在下方「审核备注」填写具体的退回修改意见，再触发定向 AI 返修');
    $('#reviewNote')?.focus();
    return;
  }
  try{
    if(currentOpenArticle)await saveIfEdited(id,currentOpenArticle);
    toast('正在结合退回意见、主编偏好与知识库执行定向返修（原稿已自动存档）…');
    const res=await api(`/api/articles/${id}/actions/revise`,{method:'POST',body:JSON.stringify({feedback,apply:true})});
    toast('已完成定向返修并回流「待审核」！不满意可一键恢复上一稿');
    await loadAll();refreshActivePage();
    await openArticle(id);
    const panel=$('#articleActionPanel');
    const prevRev=(res.article&&res.article.revisions||[]).find(r=>r.change_reason==='AI 返修前存档');
    if(panel){
      panel.innerHTML=`<div class="diff-box"><h4>✦ 定向 AI 返修已完成并自动回流「待审核」</h4><div class="diff-summary">${esc(res.revision_summary||'已按意见完成修改')}</div><div class="modal-actions" style="margin-bottom:0">${prevRev?`<button class="button" onclick="restoreArticleRevision(${id},${prevRev.id})">↩ 不满意？撤销刚才的返修（恢复第 ${prevRev.version_no} 稿）</button>`:''}<button class="button" onclick="$('#articleActionPanel').innerHTML=''">知道了</button></div></div>`;
    }
  }catch(e){toast(e.message)}
}

async function restoreArticleRevision(articleId,revId){
  if(!confirm('确认恢复到此历史版本？（当前内容会自动存档，不会丢失）'))return;
  try{
    await api(`/api/articles/${articleId}/revisions/${revId}/restore`,{method:'POST'});
    toast('已成功恢复到所选历史版本！');
    await refreshOpen(articleId);
  }catch(e){toast(e.message)}
}

async function extractArticlePrefs(id){
  try{
    if(currentOpenArticle)await saveIfEdited(id,currentOpenArticle);
    toast('正在对比初稿与你修改后的终稿，提炼个人写作偏好…');
    const res=await api(`/api/articles/${id}/actions/extract-preferences`,{method:'POST'});
    const rulesText=(res.rules||[]).map((r,i)=>`${i+1}. ${r}`).join('\n');
    const box=$('#articleActionPanel');
    if(box){
      box.innerHTML=`<div class="diff-box"><h4>✦ 从本次改稿提炼出的主编偏好（确认后写入偏好档案）</h4><textarea id="extractedPrefsText" class="diff-textarea" style="min-height:110px">${esc(rulesText)}</textarea><div class="modal-actions" style="margin-bottom:0"><button class="button button-primary" onclick="appendExtractedPrefs()">写入主编偏好档案</button><button class="button" onclick="$('#articleActionPanel').innerHTML=''">关闭</button></div></div>`;
    }
  }catch(e){toast(e.message)}
}

async function appendExtractedPrefs(){
  const addText=($('#extractedPrefsText')?.value||'').trim();
  if(!addText)return;
  try{
    const ep=await api('/api/editorial/profile');
    const merged=[ep.learned_rules||'',addText].filter(Boolean).join('\n');
    await api('/api/editorial/profile',{method:'PUT',body:JSON.stringify({...ep,learned_rules:merged})});
    $('#articleActionPanel').innerHTML='';
    toast('已写入「主编偏好档案」！后续写稿与返修将自动遵守这些习惯');
  }catch(e){toast(e.message)}
}

async function runArticleHumanize(id){
  const text=$('#editMarkdown')?.value||'';
  try{
    toast('正在按去 AI 味规范精修（不覆盖原稿）…');
    const res=await api(`/api/articles/${id}/actions/humanize`,{method:'POST',body:JSON.stringify({text})});
    const box=$('#articleActionPanel');
    if(box){
      box.innerHTML=`<div class="diff-box"><h4>✦ 去 AI 味精修对比（请核对数字与专业限定词后再采用）</h4><div class="diff-summary">${esc(res.changes_summary)}</div><textarea id="humanizedCandidate" class="diff-textarea">${esc(res.polished)}</textarea><div class="modal-actions" style="margin-bottom:0"><button class="button button-primary" onclick="adoptArticleHumanized()">确认采用精修版</button><button class="button" onclick="$('#articleActionPanel').innerHTML=''">放弃</button></div></div>`;
    }
  }catch(e){toast(e.message)}
}
function adoptArticleHumanized(){
  const cand=$('#humanizedCandidate')?.value;
  if(cand&&$('#editMarkdown')){$('#editMarkdown').value=cand;$('#articleActionPanel').innerHTML='';toast('已填入正文编辑框，点击“保存修改并刷新预览”生效')}
}
async function runArticleCompliance(id){
  const text=`${$('#editTitle')?.value||''}\n${$('#editDigest')?.value||''}\n${$('#editMarkdown')?.value||''}`;
  try{
    toast('正在执行口腔医疗合规硬扫描 + AI 语义复核…');
    const rep=await api(`/api/articles/${id}/actions/compliance`,{method:'POST',body:JSON.stringify({text})});
    const box=$('#articleActionPanel');
    if(box)box.innerHTML=renderComplianceBox(rep);
  }catch(e){toast(e.message)}
}
async function promoteArticleToExample(id){
  if(!currentOpenArticle)return;
  const slug=currentOpenArticle.writing_style||'industry_deep';
  const title=($('#editTitle')?.value||currentOpenArticle.title).slice(0,80);
  const sample=($('#editMarkdown')?.value||currentOpenArticle.markdown).slice(0,1800);
  if(sample.length<20){toast('正文太短，无法设为标杆范文');return}
  try{
    await api(`/api/skills/${encodeURIComponent(slug)}/examples`,{method:'POST',body:JSON.stringify({title,sample_text:sample,note:'来自已审核/精修文章定稿'})});
    toast(`已加入「${STYLE_LABELS[slug]||slug}」标杆范文库，下次生成将自动学习此语感`);
  }catch(e){toast(e.message)}
}

async function openArticle(id){
  let a;
  try{a=await api('/api/articles/'+id)}catch(e){a=articles.find(x=>x.id===id);if(!a){toast(e.message);return}}
  currentOpenArticle=a;
  currentTheme=a.layout_theme||'dental_teal';
  currentPreviewTab='wechat';
  $('.modal-card').classList.add('wide');
  $('#modalTitle').textContent='文章编辑、定向返修、排版与配图';
  const candidatesHtml=(a.title_candidates&&a.title_candidates.length>1)?`<div class="field"><label>备选网感标题（点击即可填入主标题）</label><div class="title-candidates">${a.title_candidates.map((c,idx)=>`<button type="button" class="cand-chip" onclick="applyCandidateTitle(${idx})">${esc(c)}</button>`).join('')}</div></div>`:'';
  const reviewsHtml=a.reviews&&a.reviews.length?`<div class="section-head"><div><h2>审核与返修记录</h2></div></div><div class="review-history">${a.reviews.map(r=>`<div class="review-item"><strong>${esc(r.action)}</strong> · ${esc(r.reviewer)} · ${r.created_at?new Date(r.created_at).toLocaleString('zh-CN'):''}${r.note?' — '+esc(r.note):''}</div>`).join('')}</div>`:'';
  const revs=a.revisions||[];
  const revisionsHtml=revs.length?`<div class="section-head"><div><h2>历史版本与一键回滚（共 ${a.revisions_count||revs.length} 稿）</h2><p>每次手动保存、AI 返修与回滚前都会自动留档，随时可还原到任意一稿。</p></div></div><div class="rev-list">${revs.map(r=>`<div class="rev-row"><div><strong>第 ${r.version_no} 稿 · ${esc(r.change_reason||'历史存档')}</strong><small>${r.created_at?new Date(r.created_at).toLocaleString('zh-CN'):''}${r.review_note_ref?' ｜ 意见：'+esc(r.review_note_ref.slice(0,40)):''}</small></div><button class="small-button" onclick="restoreArticleRevision(${a.id},${r.id})">恢复此版本</button></div>`).join('')}</div>`:'';
  const wechatHint=healthState.wechat_configured?`官方草稿箱 API 已就绪（状态：${esc(a.wechat_push_status||'未推送')}）`:`个人未认证号请直接用右侧「一键复制公众号排版」与「配图与封面卡」粘贴；认证号配好 .env 后可启用推送`;
  const needsRevBanner=a.status==='需修改'?`<div class="rev-alert" style="margin:0 0 12px"><span><strong>当前为退回待修状态：</strong>${esc(a.review_note||'请在下方填写修改意见')}</span><button class="small-button green" onclick="withProgress(this,()=>runArticleRevise(${a.id}))">✦ 按意见一键 AI 返修</button></div>`:'';
  const aud=a.audits||{};
  const auditBadges=(aud.zhuque?`<span class="badge ${aud.zhuque.verdict==='通过'?'green':'red'}">AI味 ${(aud.zhuque.max_conf*100).toFixed(0)}%</span>`:'')+(aud.quality?`<span class="badge ${aud.quality.verdict==='通过'?'green':'amber'}">质量 ${aud.quality.max_conf}</span>`:'');
  $('#modalBody').innerHTML=`<div class="studio-grid">
    <div class="studio-editor">
      ${needsRevBanner}
      <div class="article-meta">${badge(a.status)}${badge(a.fact_check_status)}${auditBadges}<span>技能：${esc(STYLE_LABELS[a.writing_style]||a.writing_style||'行业深扒')}</span><span>模型：${esc(a.ai_mode)}</span><span>版本：${a.revisions_count||1} 稿</span></div>
      ${candidatesHtml}
      <div class="field"><label>主标题</label><input id="editTitle" value="${esc(a.title)}"></div>
      <div class="field"><label>导语摘要</label><textarea id="editDigest">${esc(a.digest)}</textarea></div>
      <div class="field"><label>Markdown 正文</label><textarea class="long" id="editMarkdown">${esc(a.markdown)}</textarea></div>
      <div class="modal-actions">
        <button class="button button-primary" onclick="saveArticle(${a.id})">保存修改并刷新预览</button>
        <button class="button" onclick="withProgress(this,()=>runArticleRevise(${a.id}))">✦ 按意见 AI 返修</button>
        <button class="button" onclick="withProgress(this,()=>runArticleHumanize(${a.id}))">✦ 去 AI 味对比精修</button>
        <button class="button" onclick="withProgress(this,()=>runArticleCompliance(${a.id}))">⚑ 医疗合规自查</button>
        <button class="button" onclick="withProgress(this,()=>runArticleZhuque(${a.id}))">◉ AI 味体检</button>
        <button class="button" onclick="withProgress(this,()=>runArticleQuality(${a.id}))">✦ 质量体检</button>
        <button class="button" onclick="promoteArticleToExample(${a.id})">★ 设为标杆范文</button>
        <button class="button" onclick="withProgress(this,()=>extractArticlePrefs(${a.id}))">✦ 提炼改稿偏好</button>
      </div>
      <div id="articleAuditPanel"></div>
      <div id="articleActionPanel"></div>
      <div class="modal-actions">
        <button class="button" onclick="factCheck(${a.id},'已核实')">标记已核实</button>
        <button class="button" onclick="factCheck(${a.id},'需修订')">需修订</button>
        <button class="button" onclick="addSource(${a.id})">＋ 添加来源</button>
      </div>
      <div class="section-head"><div><h2>来源记录</h2><p>AI 不会自动编造来源；请核验一手资料后再批准。</p></div></div>
      <div id="sources">${a.sources.map(s=>`<div class="source-row"><strong>${esc(s.title)}</strong> ${badge(s.verification_status)}<div>${esc(s.publisher)} ${s.published_at?'· '+esc(s.published_at):''}</div>${isHttpUrl(s.url)?`<a href="${esc(s.url)}" target="_blank" rel="noreferrer">${esc(s.url)}</a>`:(s.url?`<span>${esc(s.url)}</span>`:'')}<div>${esc(s.note)}</div></div>`).join('')||'<div class="empty">还没有来源记录</div>'}</div>
      <div class="field"><label>审核备注 / 退回修改意见（填写后可直接点击「按意见 AI 返修」）</label><input id="reviewNote" value="${esc(a.review_note||'')}" placeholder="例如：把第二段改犀利些，补充单椅月产值测算，删除空泛铺垫"></div>
      <div class="modal-actions">
        <button class="button button-primary" onclick="doReview(${a.id},'批准')">批准文章</button>
        <button class="button" onclick="doReview(${a.id},'退回')">退回修改</button>
        <button class="button" onclick="doReview(${a.id},'撤回批准')">撤回批准</button>
      </div>
      <div class="wechat-bar">
        <span>${wechatHint}</span>
        <button class="small-button green" onclick="withProgress(this,()=>pushWeChatDraft(${a.id}))">推送至公众号草稿箱</button>
      </div>
      ${revisionsHtml}
      ${reviewsHtml}
    </div>
    <div class="studio-preview">
      <div class="preview-tabs">
        <button type="button" class="preview-tab active" data-tab="wechat" onclick="switchPreviewTab('wechat',${a.id})">手机端排版预览</button>
        <button type="button" class="preview-tab" data-tab="visuals" onclick="switchPreviewTab('visuals',${a.id})">配图与封面卡（直贴公众号）</button>
      </div>
      <div class="preview-toolbar">
        <strong style="font-size:13px">版式骨架</strong>
        <div class="theme-pills" id="flavorPills">${flavorPillsHtml(a.id, a.layout_flavor||'')}</div>
        <button class="small-button" onclick="withProgress(this,()=>smartMatchStyle(${a.id}))">✦ 智能搭配</button>
      </div>
      <div class="preview-toolbar">
        <strong style="font-size:13px">配色主题</strong>
        <div class="theme-pills">${themePillsHtml(a.id)}</div>
      </div>
      <div id="styleRecommendBox"></div>
      <div id="paneWechatPreview">
        <div class="phone-frame">
          <div class="phone-bar"><span>公众号图文预览 · 375px</span><span>内联样式 100% 兼容</span></div>
          <div id="phonePreviewScreen" class="phone-screen"><div class="empty">正在渲染公众号排版…</div></div>
        </div>
        <div class="preview-actions">
          <button class="button button-primary" onclick="copyWeChatHtml()">一键复制公众号排版</button>
          <a id="exportHtmlLink" class="button" href="/api/articles/${a.id}/export.html?theme=${encodeURIComponent(currentTheme)}" download>导出终版 HTML</a>
          <a class="button" href="/api/articles/${a.id}/export.md" download>导出 Markdown</a>
          <button class="button" onclick="openSvgCardPanel(${a.id})">✦ SVG 互动卡（100 风格）</button>
        </div>
        <div id="svgCardPanel"></div>
      </div>
      <div id="paneVisualsStudio" style="display:none">
        <div id="visualCardsContainer" class="visual-stack"></div>
      </div>
    </div>
  </div>`;
  $('#modal').classList.add('open');
  await loadArticlePreview(a.id,currentTheme);
}

async function saveArticle(id){try{await api('/api/articles/'+id,{method:'PATCH',body:JSON.stringify({title:$('#editTitle').value,digest:$('#editDigest').value,markdown:$('#editMarkdown').value,layout_theme:currentTheme})});toast('文章已保存，旧版已自动留档，预览已更新');await refreshOpen(id)}catch(e){toast(e.message)}}
async function factCheck(id,status){try{if(currentOpenArticle)await saveIfEdited(id,currentOpenArticle);await api(`/api/articles/${id}/fact-check`,{method:'PATCH',body:JSON.stringify({status})});toast(`事实核查状态：${status}`);await refreshOpen(id)}catch(e){toast(e.message)}}
async function doReview(id,action){try{if(currentOpenArticle)await saveIfEdited(id,currentOpenArticle);await api(`/api/articles/${id}/review`,{method:'POST',body:JSON.stringify({action,note:$('#reviewNote').value})});toast(`文章已${action}`);await refreshOpen(id)}catch(e){toast(e.message)}}
async function refreshOpen(id){await loadAll();refreshActivePage();await openArticle(id)}
async function addSource(id){const title=prompt('来源标题（必填）');if(!title)return;const url=prompt('来源链接（http/https，可留空）')||'';const publisher=prompt('发布机构（可留空）')||'';const note=prompt('摘要或核查备注（可留空）')||'';try{if(currentOpenArticle)await saveIfEdited(id,currentOpenArticle);await api(`/api/articles/${id}/sources`,{method:'POST',body:JSON.stringify({title,url,publisher,note})});toast('来源已添加，请打开链接核验');await refreshOpen(id)}catch(e){toast(e.message)}}

// ==================== To C Clinic Studio ====================

async function loadClinicStudio(){
  try{
    const [profile,skills]=await Promise.all([api('/api/clinic/profile'),api('/api/skills?workspace=toc&category=create&enabled_only=true')]);
    clinicProfile=profile;
    const tocSkills=skills.filter(s=>s.workspace==='toc'||s.workspace==='shared');
    if(!tocSkills.some(s=>s.slug===selectedTocSkill)&&tocSkills.length)selectedTocSkill=tocSkills[0].slug;
    $('#clinicProfileBanner').innerHTML=`<div><strong>当前门诊档案：${esc(profile.name)}${profile.city?' · '+esc(profile.city):''}</strong><small>优势特征：${esc((profile.advantages||'未填写').slice(0,85))}</small></div><button class="button" onclick="navigate('clinic-profile')">编辑门诊档案 →</button>`;
    $('#tocSceneGrid').innerHTML=tocSkills.map(s=>`<button type="button" class="scene-card ${s.slug===selectedTocSkill?'active':''}" onclick="selectTocScene('${esc(s.slug)}')"><strong>${esc(s.title)}</strong><small>${esc(s.description)}</small></button>`).join('')||'<div class="empty">暂无已启用的 To C 场景 Skill，请前往 Skills 管理中心启用。</div>';
    renderSpeakerPills();
    updateTocInputPrompt();
  }catch(e){toast(e.message)}
}
function selectTocScene(slug){
  selectedTocSkill=slug;
  document.querySelectorAll('.scene-card').forEach(c=>c.classList.toggle('active',c.getAttribute('onclick')?.includes(`'${slug}'`)));
  updateTocInputPrompt();
}
function renderSpeakerPills(){
  const box=$('#speakerRolePills');
  if(!box)return;
  box.innerHTML=SPEAKER_ROLES.map(r=>`<button type="button" class="theme-pill ${r===selectedSpeakerRole?'active':''}" onclick="selectSpeakerRole('${esc(r)}')">${esc(r)}</button>`).join('');
}
function selectSpeakerRole(role){selectedSpeakerRole=role;renderSpeakerPills()}
function updateTocInputPrompt(){
  const lbl=$('#tocInputLabel'),ta=$('#tocUserInput');
  if(!lbl||!ta)return;
  const labels={
    toc_moments_leads:['3. 输入今天想聊的口腔细节 / 痛点场景','例如：最近换季冷热敏感的患者特别多，想温和提醒大家早点检查…'],
    toc_clinic_strength:['3. 输入想重点展现的门诊特色或细节','例如：独立诊室、术前透明报价、数字化口扫、一人一机一消毒…'],
    toc_patient_edu:['3. 输入患者高频疑问或需要科普的诊疗项目','例如：洗牙会不会让牙缝变大？拔完智齿 24 小时内要注意什么？'],
    toc_public_script:['3. 输入短视频/小红书核心选题或病例切入点','例如：牙疼忍一忍就不疼了，为什么反而更危险？'],
    toc_review_pr:['3. 粘贴美团 / 抖音 / 大众点评的差评原文','直接粘贴患者差评原文，在下方补充客观事实或想表达的诚意…']
  }[selectedTocSkill]||['3. 输入核心场景 / 素材','请简述你想面向患者表达的核心内容…'];
  lbl.textContent=labels[0];
  ta.placeholder=labels[1];
}
function fillClinicSample(){
  const sample=TOC_SAMPLES[selectedTocSkill]||TOC_SAMPLES.toc_moments_leads;
  if($('#tocUserInput'))$('#tocUserInput').value=sample.input;
  if($('#tocExtraContext'))$('#tocExtraContext').value=sample.extra;
  toast('已填入示例素材，可直接点击生成体验效果');
}

async function generateClinicDraft(){
  const user_input=($('#tocUserInput')?.value||'').trim();
  const extra_context=($('#tocExtraContext')?.value||'').trim();
  if(user_input.length<2){toast('请先输入核心场景、患者问题或差评原文');return}
  try{
    toast('正在结合门诊档案与 Skill 生成患者向成品文案…');
    const draft=await api('/api/clinic/generate',{method:'POST',body:JSON.stringify({skill_slug:selectedTocSkill,speaker_role:selectedSpeakerRole,user_input,extra_context})});
    currentClinicDraft=draft;
    renderClinicResult(draft);
    toast('已生成成品文案并完成口腔合规硬扫描');
  }catch(e){toast(e.message)}
}

function renderClinicResult(d){
  currentClinicDraft=d;
  const box=$('#tocResultCard');
  if(!box)return;
  box.innerHTML=`<div class="toc-result-head"><div><strong>${esc(d.scene_label||d.skill_slug)}</strong> <span class="badge">${esc(d.speaker_role)}</span> ${badge(d.compliance_status||'未检查')}</div><button class="small-button green" onclick="copyPlainText($('#tocOutputText').value,'已复制文案！可直接粘贴到朋友圈/点评/提词器')">一键复制全文</button></div>
    <div class="field" style="margin-top:0"><label>标题 / 记录名</label><input id="tocOutputTitle" value="${esc(d.title)}"></div>
    <div class="field"><label>成品文案（可直接修改，保存时自动重扫合规词）</label><textarea id="tocOutputText" class="toc-output">${esc(d.content)}</textarea></div>
    <div class="modal-actions">
      <button class="button button-primary" onclick="saveClinicDraft(${d.id})">保存修改</button>
      <button class="button" onclick="withProgress(this,()=>humanizeClinicDraft(${d.id}))">✦ 去 AI 味对比</button>
      <button class="button" onclick="withProgress(this,()=>complianceClinicDraft(${d.id}))">⚑ 深度合规复核</button>
      <button class="button" onclick="promoteClinicDraftToExample(${d.id})">★ 设为标杆范文</button>
    </div>
    <div id="tocActionPanel">${renderComplianceBox(d.compliance_report)}</div>`;
}

async function saveClinicDraft(id){
  try{
    const updated=await api(`/api/clinic/drafts/${id}`,{method:'PATCH',body:JSON.stringify({title:$('#tocOutputTitle').value,content:$('#tocOutputText').value})});
    renderClinicResult(updated);
    toast('已保存修改并重新完成合规扫描');
  }catch(e){toast(e.message)}
}
async function humanizeClinicDraft(id){
  const text=$('#tocOutputText')?.value||'';
  try{
    toast('正在去 AI 味润色（保留事实与医学严谨度）…');
    const res=await api(`/api/clinic/drafts/${id}/actions/humanize`,{method:'POST',body:JSON.stringify({text})});
    const panel=$('#tocActionPanel');
    if(panel){
      panel.innerHTML=`<div class="diff-box"><h4>✦ 去 AI 味精修对比</h4><div class="diff-summary">${esc(res.changes_summary)}</div><textarea id="tocHumanizedCand" class="diff-textarea">${esc(res.polished)}</textarea><div class="modal-actions" style="margin-bottom:0"><button class="button button-primary" onclick="adoptClinicHumanized()">采用精修版</button><button class="button" onclick="$('#tocActionPanel').innerHTML=renderComplianceBox(currentClinicDraft?.compliance_report)">放弃</button></div></div>`;
    }
  }catch(e){toast(e.message)}
}
function adoptClinicHumanized(){
  const val=$('#tocHumanizedCand')?.value;
  if(val&&$('#tocOutputText')){$('#tocOutputText').value=val;$('#tocActionPanel').innerHTML='';toast('已填入成品框，请点击“保存修改”同步合规扫描')}
}
async function complianceClinicDraft(id){
  const text=$('#tocOutputText')?.value||'';
  try{
    toast('正在执行口腔违禁词硬扫描 + AI 语义复核…');
    const rep=await api(`/api/clinic/drafts/${id}/actions/compliance`,{method:'POST',body:JSON.stringify({text})});
    if(currentClinicDraft){currentClinicDraft.compliance_status=rep.status;currentClinicDraft.compliance_report=rep}
    const panel=$('#tocActionPanel');
    if(panel)panel.innerHTML=renderComplianceBox(rep);
    toast(`合规复核完成：${rep.status}`);
  }catch(e){toast(e.message)}
}
async function promoteClinicDraftToExample(id){
  if(!currentClinicDraft)return;
  const slug=currentClinicDraft.skill_slug;
  const title=($('#tocOutputTitle')?.value||currentClinicDraft.title).slice(0,80);
  const sample=($('#tocOutputText')?.value||currentClinicDraft.content).slice(0,1800);
  if(sample.length<20){toast('文案太短，无法设为标杆范文');return}
  try{
    await api(`/api/skills/${encodeURIComponent(slug)}/examples`,{method:'POST',body:JSON.stringify({title,sample_text:sample,note:`来自 To C ${currentClinicDraft.speaker_role} 满意定稿`})});
    toast('已加入该 Skill 的标杆范文库，后续生成会自动参考此口吻');
  }catch(e){toast(e.message)}
}

async function loadClinicDrafts(){
  try{
    const [drafts,skills]=await Promise.all([
      api('/api/clinic/drafts'+buildClinicDraftQuery()),
      api('/api/skills?workspace=toc&category=create')
    ]);
    clinicDrafts=drafts;
    const sel=$('#clinicDraftSceneFilter');
    if(sel&&sel.options.length<=1){
      skills.filter(s=>s.workspace==='toc').forEach(s=>{const opt=document.createElement('option');opt.value=s.slug;opt.textContent=s.title;sel.appendChild(opt)});
    }
    $('#clinicDraftList').innerHTML=drafts.map(d=>`<div class="article-card" onclick="openClinicDraftInStudio(${d.id})"><div><div class="article-title">${esc(d.title)}</div><div class="article-meta"><span>${new Date(d.created_at).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'})}</span><span>${esc(d.scene_label||d.skill_slug)}</span><span>${esc(d.speaker_role)}</span><span>${d.ai_mode==='mock'?'Mock':'AI'}</span></div></div><div class="badges">${badge(d.compliance_status||'未检查')}<button class="small-button" onclick="event.stopPropagation();deleteClinicDraft(${d.id})">删除</button></div></div>`).join('')||'<div class="empty">还没有保存的门诊文案。去「场景快写」生成第一条吧。</div>';
  }catch(e){toast(e.message)}
}
function buildClinicDraftQuery(){
  const p=new URLSearchParams();
  if($('#clinicDraftSceneFilter')?.value)p.set('skill_slug',$('#clinicDraftSceneFilter').value);
  if($('#clinicDraftRoleFilter')?.value)p.set('speaker_role',$('#clinicDraftRoleFilter').value);
  const qs=p.toString();
  return qs?'?'+qs:'';
}
async function openClinicDraftInStudio(id){
  try{
    const d=await api('/api/clinic/drafts/'+id);
    selectedTocSkill=d.skill_slug;
    selectedSpeakerRole=d.speaker_role||'医生本人';
    navigate('clinic-studio');
    setTimeout(()=>{
      if($('#tocUserInput'))$('#tocUserInput').value=d.user_input||'';
      if($('#tocExtraContext'))$('#tocExtraContext').value=d.extra_context||'';
      renderClinicResult(d);
    },80);
  }catch(e){toast(e.message)}
}
async function deleteClinicDraft(id){if(!confirm('删除这条门诊文案？'))return;try{await api('/api/clinic/drafts/'+id,{method:'DELETE'});toast('已删除');loadClinicDrafts()}catch(e){toast(e.message)}}

async function loadClinicProfilePage(){
  try{
    const p=await api('/api/clinic/profile');
    clinicProfile=p;
    const form=$('#clinicProfileForm');
    if(!form)return;
    ['name','city','specialties','advantages','doctor_personas','tone_notes'].forEach(k=>{if(form.elements[k])form.elements[k].value=p[k]||''});
    form.onsubmit=async e=>{
      e.preventDefault();
      const d=Object.fromEntries(new FormData(e.target));
      try{await api('/api/clinic/profile',{method:'PUT',body:JSON.stringify(d)});toast('门诊档案已保存！To C 工坊将自动融入你的门诊特色')}catch(err){toast(err.message)}
    };
  }catch(e){toast(e.message)}
}

// ==================== Admin Skills Management Center ====================

async function loadSkillsPage(){
  try{
    const ws=$('#skillWorkspaceFilter')?.value||'';
    const items=await api('/api/skills'+(ws?`?workspace=${encodeURIComponent(ws)}`:''));
    allSkills=items;
    const wsNames={tob:'To B 行业内参',toc:'To C 门诊工坊',shared:'全区通用动作'};
    const catNames={create:'主创作',action:'后处理动作'};
    $('#skillsGrid').innerHTML=items.map(s=>`<div class="skill-card ${s.enabled?'':'disabled'}">
      <div class="skill-card-head">
        <div><strong>${esc(s.title)}</strong><div class="article-meta" style="margin-top:4px"><span>${esc(s.slug)}</span><span>${esc(wsNames[s.workspace]||s.workspace)}</span><span>${esc(catNames[s.category]||s.category)}</span></div></div>
        ${badge(s.enabled?'已启用':'已停用')}
      </div>
      <p class="skill-card-desc">${esc(s.description||'无简介')}</p>
      <div class="skill-card-foot">
        <span style="font-size:12px;color:var(--faint)">标杆范文：${s.examples_count||0} 篇${s.has_backup?' · 可撤销':''}${s.source_ref?' · '+esc(s.source_ref):''}</span>
        <div class="topic-actions">
          <button class="small-button" onclick="toggleSkillEnabled('${esc(s.slug)}',${!s.enabled})">${s.enabled?'停用':'启用'}</button>
          <button class="small-button green" onclick="openSkillModal('${esc(s.slug)}')">编辑指令 / 范文</button>
          ${s.builtin?'':`<button class="small-button" onclick="deleteCustomSkill('${esc(s.slug)}')">删除</button>`}
        </div>
      </div>
    </div>`).join('')||'<div class="empty">当前筛选条件下没有 Skill。</div>';
  }catch(e){toast(e.message)}
}

async function toggleSkillEnabled(slug,enabled){
  try{await api(`/api/skills/${encodeURIComponent(slug)}`,{method:'PATCH',body:JSON.stringify({enabled})});toast(enabled?'已启用 Skill':'已停用 Skill');await loadSkillsPage();await loadAll()}catch(e){toast(e.message)}
}
async function deleteCustomSkill(slug){
  if(!confirm(`确认删除自定义 Skill「${slug}」及其关联范文？`))return;
  try{await api(`/api/skills/${encodeURIComponent(slug)}`,{method:'DELETE'});toast('已删除 Skill');await loadSkillsPage();await loadAll()}catch(e){toast(e.message)}
}
async function revertSkillAction(slug){
  if(!confirm('确认将此 Skill 指令撤销恢复到上一次保存前的版本？'))return;
  try{
    await api(`/api/skills/${encodeURIComponent(slug)}/revert`,{method:'POST'});
    toast('已撤销并恢复到上一版 Skill 指令！');
    await openSkillModal(slug);
    await loadSkillsPage();
    await loadAll();
  }catch(e){toast(e.message)}
}

async function openSkillModal(slug){
  try{
    const s=await api(`/api/skills/${encodeURIComponent(slug)}`);
    $('.modal-card').classList.add('wide');
    $('#modalTitle').textContent=`Skill 配置与标杆范文 · ${s.title}`;
    const examplesHtml=(s.examples||[]).map(ex=>`<div class="example-item"><div style="display:flex;justify-content:space-between;align-items:center"><strong>${esc(ex.title)}</strong><button class="small-button" onclick="deleteSkillExample('${esc(s.slug)}',${ex.id})">删除</button></div>${ex.note?`<div style="color:#7c8a85;margin-top:3px">${esc(ex.note)}</div>`:''}<pre>${esc(ex.sample_text)}</pre></div>`).join('')||'<div class="empty">暂无标杆范文。添加 1–2 篇人工满意定稿，可显著提升模型贴合度。</div>';
    $('#modalBody').innerHTML=`<div class="split">
      <div>
        <form id="editSkillForm">
          <div class="split">
            <div class="field"><label>显示名称</label><input name="title" value="${esc(s.title)}" required></div>
            <div class="field"><label>归属工作区</label><select name="workspace"><option value="tob" ${s.workspace==='tob'?'selected':''}>To B 行业内参</option><option value="toc" ${s.workspace==='toc'?'selected':''}>To C 门诊工坊</option><option value="shared" ${s.workspace==='shared'?'selected':''}>全区通用动作</option></select></div>
          </div>
          <div class="field"><label>一句话简介</label><input name="description" value="${esc(s.description)}"></div>
          <div class="field"><label>SKILL.md 指令正文（保存前自动生成 .bak 备份，随时可撤销）</label><textarea name="body" class="long" required>${esc(s.body)}</textarea></div>
          <div class="modal-actions">
            <button type="submit" class="button button-primary">保存 Skill 指令</button>
            ${s.has_backup?`<button type="button" class="button" onclick="revertSkillAction('${esc(s.slug)}')">↩ 撤销到上次保存</button>`:''}
          </div>
        </form>
      </div>
      <div>
        <div class="section-head" style="margin-top:0"><div><h2>标杆范文库（Few-shot 调教）</h2><p>调用此 Skill 时自动注入最新 2 篇范文供模型学习语感</p></div></div>
        <div id="skillExamplesList">${examplesHtml}</div>
        <form id="addExampleForm" style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
          <div class="field"><label>新增范文标题</label><input name="title" required placeholder="例如：高赞差评回复范本 / 满意商业深扒定稿"></div>
          <div class="field"><label>调教备注（可选）</label><input name="note" placeholder="例如：学习这种克制诚恳的语气和短句节奏"></div>
          <div class="field"><label>范文正文（20–6000 字）</label><textarea name="sample_text" required placeholder="粘贴你最满意的一段或一整篇定稿…"></textarea></div>
          <button type="submit" class="button button-primary">＋ 添加标杆范文</button>
        </form>
      </div>
    </div>`;
    $('#editSkillForm').onsubmit=async e=>{
      e.preventDefault();
      const d=Object.fromEntries(new FormData(e.target));
      try{await api(`/api/skills/${encodeURIComponent(s.slug)}`,{method:'PATCH',body:JSON.stringify(d)});toast('Skill 指令已保存（旧版已备份，随时可撤销）');await openSkillModal(s.slug);await loadSkillsPage();await loadAll()}catch(err){toast(err.message)}
    };
    $('#addExampleForm').onsubmit=async e=>{
      e.preventDefault();
      const d=Object.fromEntries(new FormData(e.target));
      try{await api(`/api/skills/${encodeURIComponent(s.slug)}/examples`,{method:'POST',body:JSON.stringify(d)});toast('标杆范文已添加');await openSkillModal(s.slug);await loadSkillsPage()}catch(err){toast(err.message)}
    };
    $('#modal').classList.add('open');
  }catch(e){toast(e.message)}
}
async function deleteSkillExample(slug,exampleId){
  try{await api(`/api/skills/${encodeURIComponent(slug)}/examples/${exampleId}`,{method:'DELETE'});toast('已删除范文');await openSkillModal(slug);await loadSkillsPage()}catch(e){toast(e.message)}
}

function openNewSkillModal(){
  $('.modal-card').classList.remove('wide');
  $('#modalTitle').textContent='新建自定义 Skill';
  $('#modalBody').innerHTML=`<form id="newSkillForm">
    <div class="split">
      <div class="field"><label>英文标识（slug，如 toc_implant_faq）</label><input name="slug" required placeholder="仅限英文、数字、下划线"></div>
      <div class="field"><label>中文名称</label><input name="title" required placeholder="例如：种植牙术后回访话术"></div>
    </div>
    <div class="split">
      <div class="field"><label>归属工作区</label><select name="workspace"><option value="toc">To C 门诊工坊</option><option value="tob">To B 行业内参</option><option value="shared">全区通用动作</option></select></div>
      <div class="field"><label>技能类型</label><select name="category"><option value="create">主创作 Skill</option><option value="action">后处理动作</option></select></div>
    </div>
    <div class="field"><label>一句话简介</label><input name="description" placeholder="说明适用场景与输出效果"></div>
    <div class="field"><label>指令正文（Markdown）</label><textarea name="body" class="long" required placeholder="# 写作目标&#10;...&#10;## 结构规范&#10;1. ..."></textarea></div>
    <button type="submit" class="button button-primary">创建并启用</button>
  </form>`;
  $('#newSkillForm').onsubmit=async e=>{
    e.preventDefault();
    const d=Object.fromEntries(new FormData(e.target));
    try{await api('/api/skills',{method:'POST',body:JSON.stringify(d)});closeModal();toast('自定义 Skill 已创建');await loadSkillsPage();await loadAll()}catch(err){toast(err.message)}
  };
  $('#modal').classList.add('open');
}

function openImportSkillModal(){
  $('.modal-card').classList.remove('wide');
  $('#modalTitle').textContent='导入标准 SKILL.md（兼容 GitHub 开源格式）';
  $('#modalBody').innerHTML=`<form id="importSkillForm">
    <div class="field"><label>从本地选择 .md / SKILL.md 文件（可选）</label><input type="file" id="skillFileInput" accept=".md,.txt"></div>
    <div class="split">
      <div class="field"><label>自定义标识（留空则自动读取 frontmatter name）</label><input name="slug" placeholder="例如：my_copywriting"></div>
      <div class="field"><label>导入到哪个工作区</label><select name="workspace"><option value="toc">To C 门诊工坊</option><option value="tob">To B 行业内参</option><option value="shared">全区通用动作</option></select></div>
    </div>
    <div class="field"><label>SKILL.md 完整内容</label><textarea id="importSkillText" name="raw_markdown" class="long" required placeholder="---&#10;name: my-skill&#10;description: ...&#10;---&#10;# 指令正文"></textarea></div>
    <button type="submit" class="button button-primary">立即导入</button>
  </form>`;
  $('#skillFileInput').onchange=async e=>{
    const file=e.target.files&&e.target.files[0];
    if(file){$('#importSkillText').value=await file.text();toast(`已载入文件 ${file.name}`)}
  };
  $('#importSkillForm').onsubmit=async e=>{
    e.preventDefault();
    const d=Object.fromEntries(new FormData(e.target));
    if(!d.slug)delete d.slug;
    try{await api('/api/skills/import',{method:'POST',body:JSON.stringify(d)});closeModal();toast('SKILL.md 导入成功！');await loadSkillsPage();await loadAll()}catch(err){toast(err.message)}
  };
  $('#modal').classList.add('open');
}

// ==================== Report & Research ====================

async function loadReport(){try{const r=await api('/api/reports/operations'),jobs=await api('/api/jobs');$('#reportContent').innerHTML=`<div class="report-grid"><div class="report-box">To B 选题总量<strong>${r.topics_total}</strong></div><div class="report-box">To B 文章初稿<strong>${r.articles_total}</strong></div><div class="report-box">To C 门诊文案<strong>${r.clinic_drafts_total||0}</strong></div><div class="report-box">待审核文章<strong>${r.pending_review}</strong></div><div class="report-box">退回待返修<strong>${r.needs_revision||0}</strong></div><div class="report-box">已批准文章<strong>${r.approved}</strong></div><div class="report-box">核查未完成<strong>${r.fact_check_incomplete}</strong></div><div class="report-box">研究卡片数<strong>${r.research_cards}</strong></div><div class="report-box">本月搜索额度<strong>${r.search_credits_used} / ${r.search_credit_limit}</strong></div></div><div class="recommendations"><strong>运营建议</strong><ul>${r.recommendations.map(x=>`<li>${esc(x)}</li>`).join('')}</ul><small>生成时间：${new Date(r.generated_at).toLocaleString('zh-CN')}</small></div>`;$('#jobs').innerHTML=jobs.map(j=>`<div class="job"><strong>${esc(j.job_name)}</strong> ${badge(j.status)}<div>${esc(j.details)}</div><small>${j.started_at?new Date(j.started_at).toLocaleString('zh-CN'):''}</small></div>`).join('')||'<div class="empty">还没有任务记录</div>'}catch(e){toast(e.message)}}

const rs={related:"相关",irrelevant:"不相关",duplicate:"重复",verify:"需核实",manual:"手动补充"};
async function loadResearch(){try{const [cards,runs,sources,h]=await Promise.all([api('/api/research/cards'),api('/api/research/runs?limit=5'),api('/api/research/sources'),api('/api/health')]);healthState=h;syncStyleLabels(h);const mode=h.search_mode==='mock'?'Mock 演示':h.search_configured?`Tavily（本月已用 ${h.search_monthly_credits_used}/${h.search_monthly_credit_limit}）`:'Tavily（未配置密钥）';$('#researchStatus').textContent=`检索模式：${mode}${runs.length?' ｜ 最近一次：'+runs[0].status+' '+(runs[0].details||''):''}`;$('#researchSources').innerHTML=sources.map(x=>`<span class="source-chip">${esc(x.name)} · ${x.enabled?'已启用':'已停用'} <button onclick="togglePublisher(${x.id},${!x.enabled})">${x.enabled?'停用':'启用'}</button></span>`).join('');$('#researchCards').innerHTML=cards.map(c=>`<article class="research-card"><div class="research-top"><div><span class="eyebrow">${esc(c.category)} · 评分 ${esc(c.score)}</span><h3>${esc(c.title)}</h3></div>${badge(c.status)}</div><div class="research-grid"><div><strong>为什么现在值得关注</strong><p>${esc(c.why_now)}</p></div><div><strong>同类内容覆盖</strong><p>${esc(c.peer_coverage)}</p></div><div><strong>可补充的独立角度</strong><p>${esc(c.gap_angle)}</p></div><div><strong>原创价值</strong><p>${esc(c.original_value)}</p></div></div><div class="source-list">${c.results.map(r=>`<div class="research-source"><div>${isHttpUrl(r.url)?`<a href="${esc(r.url)}" target="_blank" rel="noreferrer">${esc(r.title)}</a>`:`<strong>${esc(r.title)}</strong>`}<small>${r.source_scope==='benchmark'?'对标媒体':'全网补充'} · ${esc(r.publisher)} · ${esc(r.published_at||'发布时间未知')}${r.is_mock?' · Mock':''}</small><p>${esc(r.summary)}</p></div><select onchange="updateResearchResult(${r.id},this.value)">${[rs.related,rs.irrelevant,rs.duplicate,rs.verify,rs.manual].map(v=>`<option ${r.result_status===v?'selected':''}>${esc(v)}</option>`).join('')}</select></div>`).join('')||'<div class="empty">暂无可用来源，请先手动补充公开来源后再起稿。</div>'}</div><div class="research-foot"><span>${esc(c.fact_check_notes)}</span><div>${c.article_id?`<button class="small-button green" onclick="openArticle(${c.article_id})">打开文章草稿</button>`:`${styleSelectHtml('cardStyle-'+c.id)}<button class="small-button" onclick="addManualResearchSource(${c.id})">补充来源</button><button class="small-button green" onclick="withProgress(this,()=>generateFromResearch(${c.id}))">基于此卡片生成</button>`}</div></div><small>注明出处不等于自动获得转载或改编许可。</small></article>`).join('')||'<div class="empty">还没有研究卡片，点击上方按钮开始对标研究。</div>'}catch(e){toast(e.message)}}
async function runResearch(mode){try{toast('研究任务已启动，请等待按钮状态恢复…');const run=await api('/api/research/runs',{method:'POST',body:JSON.stringify(mode?{mode}:{})});toast(`${run.status}: ${run.details||'完成'}`);await loadResearch();await loadAll()}catch(e){toast(e.message)}}
async function updateResearchResult(id,status){try{await api(`/api/research/results/${id}`,{method:'PATCH',body:JSON.stringify({result_status:status})});toast('来源状态已更新');await loadResearch()}catch(e){toast(e.message)}}
async function addManualResearchSource(id){const title=prompt('来源文章标题');if(!title)return;const url=prompt('公开文章链接（http/https）');if(!url)return;const publisher=prompt('媒体或公众号','好的牙')||'';const published_at=prompt('发布时间（可留空）','')||'';const summary=prompt('填写短摘要或备注，请勿粘贴全文','')||'';try{await api(`/api/research/cards/${id}/sources`,{method:'POST',body:JSON.stringify({title,url,publisher,published_at,summary,note:'运营者手动补充，发布前请核实原文'})});toast('来源已添加');await loadResearch()}catch(e){toast(e.message)}}
async function generateFromResearch(id){const styleEl=$('#cardStyle-'+id);const writing_style=styleEl?styleEl.value:'industry_deep';try{toast('正在按商业媒体规范与主编偏好生成初稿…');const a=await api(`/api/research/cards/${id}/generate`,{method:'POST',body:JSON.stringify({writing_style})});toast('文章初稿已生成，请核实事实与来源');await loadAll();await loadResearch();await openArticle(a.id)}catch(e){toast(e.message)}}
async function togglePublisher(id,enabled){try{await api(`/api/research/sources/${id}`,{method:'PATCH',body:JSON.stringify({enabled})});await loadResearch()}catch(e){toast(e.message)}}
async function addResearchPublisher(){const name=prompt('媒体名称');if(!name)return;const official_url=prompt('官网链接（可留空）','')||'';const domains=prompt('域名（多个用英文逗号分隔）','')||'';const aliases=prompt('检索别名（多个用英文逗号分隔）','')||'';try{await api('/api/research/sources',{method:'POST',body:JSON.stringify({name,platform:'牙科行业媒体/公众号',official_url,domains:domains.split(',').map(x=>x.trim()).filter(Boolean),aliases:aliases.split(',').map(x=>x.trim()).filter(Boolean)})});toast('来源媒体已添加');await loadResearch()}catch(e){toast(e.message)}}


// ==================== V3.2.0 Second-Hand Equipment Catalog Studio ====================

const EQ_DEFAULT_TRUST='一手源头实拍 | 支持工程师远程验机 | 全国物流与移机对接';
const EQ_DEFAULT_CONTACT='添加企微发编号（如 YY-01）看高清验机视频 ｜ 全国设备报修移机 ｜ 高价收倒闭/升级诊所设备·免费估残值·原店代清';
const EQ_STATUS_LIST=['现货直出','整店清退','特价尾货','已出(背书)'];

let eqCatalogs=[];
let eqPasteTarget=null;
let eqPreviewTimer=null;
let eqState={
  id:null,
  title:'',
  intro:'',
  layout_theme:'dental_teal',
  show_summary_table:true,
  group_by_category:true,
  trust_bar:EQ_DEFAULT_TRUST,
  contact_text:EQ_DEFAULT_CONTACT,
  qr_image_url:'',
  items:[]
};

function eqRenumberItems(){
  eqState.items.forEach((it,i)=>{it.code=`YY-${String(i+1).padStart(2,'0')}`});
}

function setEqPasteTarget(target){
  eqPasteTarget=target;
  const zone=$('#eqPasteZone'),title=$('#eqPasteModeTitle'),desc=$('#eqPasteModeDesc'),cancelBtn=$('#eqCancelReplaceBtn');
  if(!zone||!title||!desc)return;
  if(target==='qr'){
    zone.classList.add('replace-mode');
    title.textContent='🎯 当前为替换模式：按 Ctrl+V 将替换【底部企微二维码】';
    desc.textContent='在微信右键复制您的企微名片二维码后，直接按 Ctrl+V 即可完成替换。';
    if(cancelBtn)cancelBtn.style.display='';
  }else if(typeof target==='number'&&eqState.items[target]){
    const code=eqState.items[target].code||`YY-${String(target+1).padStart(2,'0')}`;
    zone.classList.add('replace-mode');
    title.textContent=`🎯 当前为替换模式：按 Ctrl+V 将替换【${code} 产品实拍图】`;
    desc.textContent='在微信右键复制新图片后直接按 Ctrl+V 替换；替换完成后会自动切回新建模式。';
    if(cancelBtn)cancelBtn.style.display='';
  }else{
    zone.classList.remove('replace-mode');
    title.textContent='微信复制图片后，直接在本页按 Ctrl+V 粘贴建卡';
    desc.textContent='默认模式：每粘贴 1 张图自动压缩并新建 1 张设备卡（支持连续粘贴）；点击某张卡片配图框或企微二维码框后再按 Ctrl+V 即为替换模式。';
    if(cancelBtn)cancelBtn.style.display='none';
  }
  renderEqQrBox();
  document.querySelectorAll('.eq-thumb-box').forEach((el,i)=>el.classList.toggle('selected',eqPasteTarget===i));
}

function compressImageFileToJpegDataUrl(file,maxWidth=1080,quality=0.82){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onerror=()=>reject(new Error('读取剪贴板图片失败'));
    reader.onload=()=>{
      const img=new Image();
      img.onerror=()=>reject(new Error('解析剪贴板图片失败'));
      img.onload=()=>{
        let w=img.naturalWidth||img.width;
        let h=img.naturalHeight||img.height;
        if(w>maxWidth){h=Math.round(h*(maxWidth/w));w=maxWidth}
        const canvas=document.createElement('canvas');
        canvas.width=w;canvas.height=h;
        const ctx=canvas.getContext('2d');
        ctx.fillStyle='#ffffff';
        ctx.fillRect(0,0,w,h);
        ctx.drawImage(img,0,0,w,h);
        resolve(canvas.toDataURL('image/jpeg',quality));
      };
      img.src=reader.result;
    };
    reader.readAsDataURL(file);
  });
}

async function handleEquipmentImagePaste(file){
  try{
    toast('正在压缩并保存微信粘贴图片…');
    const dataUrl=await compressImageFileToJpegDataUrl(file,1080,0.82);
    const saved=await api('/api/equipment/images/paste',{method:'POST',body:JSON.stringify({data_url:dataUrl})});
    if(eqPasteTarget==='qr'){
      eqState.qr_image_url=saved.url;
      setEqPasteTarget(null);
      renderEqQrBox();
      scheduleEqPreview(true);
      toast('企微二维码已粘贴更新！');
      return;
    }
    if(typeof eqPasteTarget==='number'&&eqState.items[eqPasteTarget]){
      const code=eqState.items[eqPasteTarget].code;
      eqState.items[eqPasteTarget].image_url=saved.url;
      setEqPasteTarget(null);
      renderEqItems();
      scheduleEqPreview(true);
      toast(`已替换 ${code} 的产品实拍图！`);
      return;
    }
    eqState.items.push({
      code:`YY-${String(eqState.items.length+1).padStart(2,'0')}`,
      product:'',
      brand:'',
      model:'',
      year_condition:'',
      status:'现货直出',
      fuzzy_price:'私信询底价',
      comment:'',
      image_url:saved.url
    });
    eqRenumberItems();
    renderEqItems();
    scheduleEqPreview(true);
    toast(`已压缩并新建 ${eqState.items[eqState.items.length-1].code} 设备卡（可继续 Ctrl+V 连续粘贴）`);
  }catch(e){toast(e.message)}
}

document.addEventListener('paste',async e=>{
  const page=$('#page-equipment');
  if(!page||!page.classList.contains('active'))return;
  const cd=e.clipboardData||window.clipboardData;
  if(!cd||!cd.items)return;
  let imageFile=null;
  for(const item of cd.items){
    if(item.kind==='file'&&item.type&&item.type.startsWith('image/')){
      imageFile=item.getAsFile();
      break;
    }
  }
  if(!imageFile)return;
  e.preventDefault();
  await handleEquipmentImagePaste(imageFile);
});

function fuzzPriceTextLocal(raw){
  const s=String(raw||'').trim();
  if(!s)return '私信询底价';
  if(/[Xx档多私信询价面议+左右以内起]/.test(s))return s;
  const cleaned=s.replace(/[,，¥￥元\s]/g,'');
  const mWan=cleaned.match(/^(\d+(?:\.\d+)?)[万wW]$/);
  if(mWan){
    const val=parseFloat(mWan[1]);
    if(!(val>0))return '私信询底价';
    if(val>=10)return `${Math.floor(val)}万+档`;
    const fl=Math.floor(val*10)/10;
    return Number.isInteger(fl)?`${fl}万档`:`${fl.toFixed(1)}万档`;
  }
  const mNum=cleaned.match(/^(\d+(?:\.\d+)?)$/);
  if(!mNum)return s;
  const val=parseFloat(mNum[1]);
  if(!(val>0))return '私信询底价';
  if(val>=10000){
    const wan=Math.floor(val/1000)/10;
    if(wan>=10)return `${Math.floor(wan)}万+档`;
    return Number.isInteger(wan)?`${wan}万档`:`${wan.toFixed(1)}万档`;
  }
  if(val>=1000){
    const k=Math.floor(val/1000);
    return (val%1000)>=150?`${k}千多`:`${k*1000}+档`;
  }
  if(val>=100)return `${Math.floor(val/100)*100}+档`;
  return '百元内';
}

function fuzzEqItemPrice(idx){
  const it=eqState.items[idx];
  if(!it)return;
  const next=fuzzPriceTextLocal(it.fuzzy_price);
  it.fuzzy_price=next;
  const inp=document.getElementById(`eqPrice-${idx}`);
  if(inp)inp.value=next;
  scheduleEqPreview(true);
  toast(`已转换为模糊报价：${next}`);
}

function updateEqItem(idx,field,value){
  if(!eqState.items[idx])return;
  eqState.items[idx][field]=value;
  scheduleEqPreview(false);
}

function moveEqItem(idx,delta){
  const target=idx+delta;
  if(target<0||target>=eqState.items.length)return;
  const tmp=eqState.items[idx];
  eqState.items[idx]=eqState.items[target];
  eqState.items[target]=tmp;
  eqRenumberItems();
  if(eqPasteTarget===idx)eqPasteTarget=target;
  else if(eqPasteTarget===target)eqPasteTarget=idx;
  renderEqItems();
  scheduleEqPreview(true);
}

function deleteEqItem(idx){
  if(!eqState.items[idx])return;
  eqState.items.splice(idx,1);
  eqRenumberItems();
  if(eqPasteTarget===idx)setEqPasteTarget(null);
  renderEqItems();
  scheduleEqPreview(true);
}

function addEmptyEquipmentCard(){
  eqState.items.push({
    code:`YY-${String(eqState.items.length+1).padStart(2,'0')}`,
    product:'',
    brand:'',
    model:'',
    year_condition:'',
    status:'现货直出',
    fuzzy_price:'私信询底价',
    comment:'',
    image_url:''
  });
  eqRenumberItems();
  renderEqItems();
  scheduleEqPreview(true);
}

function clearEqQrImage(){
  eqState.qr_image_url='';
  renderEqQrBox();
  scheduleEqPreview(true);
}

function renderEqQrBox(){
  const box=$('#eqQrBox');
  if(!box)return;
  box.classList.toggle('selected',eqPasteTarget==='qr');
  if(eqState.qr_image_url){
    box.innerHTML=`<img src="${esc(eqState.qr_image_url)}" alt="企微二维码">`;
  }else{
    box.innerHTML='<span class="eq-qr-placeholder">点击此处选中，再按 Ctrl+V 粘贴企微二维码</span>';
  }
}

function renderEqItems(){
  const list=$('#eqItemsList'),cnt=$('#eqCountBadge');
  if(cnt)cnt.textContent=`${eqState.items.length} 台`;
  if(!list)return;
  if(!eqState.items.length){
    list.innerHTML='<div class="empty">还没有设备卡片。直接从微信复制产品实拍图，切回本页按 <strong>Ctrl+V</strong> 即可秒建第一张卡片！</div>';
    return;
  }
  list.innerHTML=eqState.items.map((it,idx)=>`<div class="eq-item-card">
    <div class="eq-item-head">
      <div style="display:flex;align-items:center;gap:8px">
        <span class="badge green">${esc(it.code)}</span>
        <strong style="font-size:13px">${esc([it.product||'待选品类',it.brand,it.model].filter(Boolean).join(' · '))}</strong>
      </div>
      <div class="topic-actions">
        <button type="button" class="small-button" onclick="moveEqItem(${idx},-1)" ${idx===0?'disabled':''}>↑ 上移</button>
        <button type="button" class="small-button" onclick="moveEqItem(${idx},1)" ${idx===eqState.items.length-1?'disabled':''}>↓ 下移</button>
        <button type="button" class="small-button" onclick="deleteEqItem(${idx})">删除</button>
      </div>
    </div>
    <div class="eq-item-body">
      <div class="eq-thumb-box ${eqPasteTarget===idx?'selected':''}" onclick="setEqPasteTarget(${idx})" title="点击选中后 Ctrl+V 替换此图">
        ${it.image_url?`<img src="${esc(it.image_url)}" alt="${esc(it.code)}"><span class="eq-thumb-hint">点此 Ctrl+V 换图</span>`:'<span>点此选中后<br>Ctrl+V 粘贴实拍图</span>'}
      </div>
      <div>
        <div class="eq-fields-grid">
          <div class="field"><label>1. 产品（必填，可下拉或手输）</label><input list="eqProductPresets" value="${esc(it.product)}" oninput="updateEqItem(${idx},'product',this.value)" placeholder="CBCT / 牙片宝 / 口扫"></div>
          <div class="field"><label>2. 品牌</label><input value="${esc(it.brand)}" oninput="updateEqItem(${idx},'brand',this.value)" placeholder="西诺德 / 怡友 / 菲森"></div>
          <div class="field"><label>3. 型号</label><input value="${esc(it.model)}" oninput="updateEqItem(${idx},'model',this.value)" placeholder="i600 / Ray98 / U600"></div>
          <div class="field"><label>4. 年份成色</label><input value="${esc(it.year_condition)}" oninput="updateEqItem(${idx},'year_condition',this.value)" placeholder="2022年 · 9成新"></div>
          <div class="field"><label>5. 状态</label><select onchange="updateEqItem(${idx},'status',this.value)">${EQ_STATUS_LIST.map(st=>`<option ${it.status===st?'selected':''}>${st}</option>`).join('')}</select></div>
          <div class="field"><label>6. 模糊化价格</label><div class="eq-price-wrap"><input id="eqPrice-${idx}" value="${esc(it.fuzzy_price)}" oninput="updateEqItem(${idx},'fuzzy_price',this.value)" placeholder="4.X万 / 3千多"><button type="button" class="small-button" onclick="fuzzEqItemPrice(${idx})" title="将精确数字自动转为模糊询盘价">模糊化</button></div></div>
        </div>
        <div class="field" style="margin:8px 0 0"><label>实盘一句话点评（可选，留空点「一键整理排序」自动补全）</label><input value="${esc(it.comment)}" oninput="updateEqItem(${idx},'comment',this.value)" placeholder="例如：支持工程师远程验机，含移机校准对接"></div>
      </div>
    </div>
  </div>`).join('');
}

function syncEqMetaInputsFromState(){
  if($('#eqTitle'))$('#eqTitle').value=eqState.title||'';
  if($('#eqTrustBar'))$('#eqTrustBar').value=eqState.trust_bar||EQ_DEFAULT_TRUST;
  if($('#eqIntro'))$('#eqIntro').value=eqState.intro||'';
  if($('#eqShowSummary'))$('#eqShowSummary').checked=eqState.show_summary_table!==false;
  if($('#eqGroupByCat'))$('#eqGroupByCat').checked=eqState.group_by_category!==false;
  if($('#eqContactText'))$('#eqContactText').value=eqState.contact_text||EQ_DEFAULT_CONTACT;
  document.querySelectorAll('[data-eq-theme]').forEach(b=>b.classList.toggle('active',b.dataset.eqTheme===eqState.layout_theme));
  renderEqQrBox();
  renderEqItems();
}

function onEqMetaChange(){
  eqState.title=$('#eqTitle')?.value||'';
  eqState.trust_bar=$('#eqTrustBar')?.value||EQ_DEFAULT_TRUST;
  eqState.intro=$('#eqIntro')?.value||'';
  eqState.show_summary_table=Boolean($('#eqShowSummary')?.checked);
  eqState.group_by_category=Boolean($('#eqGroupByCat')?.checked);
  eqState.contact_text=$('#eqContactText')?.value||EQ_DEFAULT_CONTACT;
  scheduleEqPreview(false);
}

function switchEqTheme(theme){
  eqState.layout_theme=theme;
  document.querySelectorAll('[data-eq-theme]').forEach(b=>b.classList.toggle('active',b.dataset.eqTheme===theme));
  scheduleEqPreview(true);
}
let showEqDarkThemes=false;
function renderEqThemePills(){
  const box=$('#eqThemePills');if(!box)return;
  const dark=THEME_LIST.filter(t=>t.dark);
  const shown=showEqDarkThemes?THEME_LIST:THEME_LIST.filter(t=>!t.dark);
  box.innerHTML=shown.map(t=>`<button type="button" class="theme-pill ${t.id===(eqState.layout_theme||'dental_teal')?'active':''}" data-eq-theme="${esc(t.id)}" onclick="switchEqTheme('${esc(t.id)}')" title="${esc(t.subtitle||'')}">${esc(t.name)}${t.dark?' · 暗':''}</button>`).join('')
    +(dark.length?`<button type="button" class="small-button" onclick="showEqDarkThemes=!showEqDarkThemes;renderEqThemePills()">${showEqDarkThemes?'收起暗色':'暗色主题 '+dark.length}</button>`:'');
}

function eqPayload(includeCopyHtml=false){
  return {
    title:eqState.title||'',
    intro:eqState.intro||'',
    layout_theme:eqState.layout_theme||'dental_teal',
    show_summary_table:Boolean(eqState.show_summary_table),
    group_by_category:Boolean(eqState.group_by_category),
    trust_bar:eqState.trust_bar||EQ_DEFAULT_TRUST,
    contact_text:eqState.contact_text||EQ_DEFAULT_CONTACT,
    qr_image_url:eqState.qr_image_url||'',
    items:eqState.items.map((it,idx)=>({
      code:it.code||`YY-${String(idx+1).padStart(2,'0')}`,
      product:(it.product||'').trim()||'口腔设备',
      brand:(it.brand||'').trim(),
      model:(it.model||'').trim(),
      year_condition:(it.year_condition||'').trim(),
      status:it.status||'现货直出',
      fuzzy_price:(it.fuzzy_price||'').trim()||'私信询底价',
      comment:(it.comment||'').trim(),
      image_url:it.image_url||''
    })),
    include_copy_html:includeCopyHtml
  };
}

function scheduleEqPreview(immediate=false){
  if(eqPreviewTimer)clearTimeout(eqPreviewTimer);
  eqPreviewTimer=setTimeout(()=>refreshEqPreview(),immediate?10:260);
}

async function refreshEqPreview(){
  const screen=$('#eqPreviewScreen');
  if(!screen)return;
  try{
    const res=await api('/api/equipment/preview',{method:'POST',body:JSON.stringify(eqPayload(false))});
    screen.innerHTML=res.fragment_html;
  }catch(e){
    screen.innerHTML=`<div class="empty">${esc(e.message)}</div>`;
  }
}

async function polishEquipmentCatalog(){
  if(!eqState.items.length){toast('请先粘贴图片或新增至少 1 张设备卡片');return}
  try{
    toast('正在按高价值品类自动排序并整理文案…');
    const res=await api('/api/equipment/polish',{method:'POST',body:JSON.stringify({title:eqState.title,intro:eqState.intro,items:eqPayload(false).items})});
    eqState.title=res.title;
    eqState.intro=res.intro;
    eqState.items=res.items;
    syncEqMetaInputsFromState();
    await refreshEqPreview();
    toast(res.ai_mode==='rule'?'已完成品类排序、已出沉底与编号重排！':'已完成排序并通过 AI 润色导语与实盘点评！');
  }catch(e){toast(e.message)}
}

async function copyEquipmentWeChatHtml(){
  try{
    toast('正在打包内联图片并写入剪贴板…');
    const res=await api('/api/equipment/preview',{method:'POST',body:JSON.stringify(eqPayload(true))});
    const html=res.copy_html||res.fragment_html;
    if(!html){toast('暂无可复制内容');return}
    try{
      if(navigator.clipboard&&window.ClipboardItem){
        const htmlBlob=new Blob([html],{type:'text/html'});
        const textBlob=new Blob([$('#eqPreviewScreen')?.innerText||''],{type:'text/plain'});
        await navigator.clipboard.write([new ClipboardItem({'text/html':htmlBlob,'text/plain':textBlob})]);
        toast('已复制带图公众号排版！去公众号编辑器直接 Ctrl+V 粘贴即可');
        return;
      }
    }catch{}
    const box=document.createElement('div');box.style.cssText='position:fixed;left:-9999px;top:0;opacity:0;';box.innerHTML=html;document.body.appendChild(box);
    const range=document.createRange();range.selectNodeContents(box);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);document.execCommand('copy');sel.removeAllRanges();document.body.removeChild(box);
    toast('已复制带图公众号排版！去公众号编辑器直接 Ctrl+V 粘贴即可');
  }catch(e){toast(e.message)}
}

async function renderEqCatalogSelect(){
  const sel=$('#eqCatalogSelect');
  if(!sel)return;
  sel.innerHTML=`<option value="">${eqState.id?'— 切换历史期数 —':'当前草稿（未保存期数）'}</option>`+eqCatalogs.map(c=>`<option value="${c.id}" ${eqState.id===c.id?'selected':''}>#${c.id} ${esc(c.title)}（${c.items_count}台）</option>`).join('');
}

async function loadEquipmentPage(){
  try{
    eqCatalogs=await api('/api/equipment/catalogs');
    await renderEqCatalogSelect();
    renderEqThemePills();
    syncEqMetaInputsFromState();
    setEqPasteTarget(eqPasteTarget);
    await refreshEqPreview();
  }catch(e){toast(e.message)}
}

async function loadSelectedEquipmentCatalog(idVal){
  if(!idVal)return;
  try{
    const c=await api(`/api/equipment/catalogs/${idVal}`);
    eqState={
      id:c.id,
      title:c.title,
      intro:c.intro,
      layout_theme:c.layout_theme||'dental_teal',
      show_summary_table:c.show_summary_table,
      group_by_category:c.group_by_category,
      trust_bar:c.trust_bar||EQ_DEFAULT_TRUST,
      contact_text:c.contact_text||EQ_DEFAULT_CONTACT,
      qr_image_url:c.qr_image_url||'',
      items:c.items||[]
    };
    setEqPasteTarget(null);
    syncEqMetaInputsFromState();
    await renderEqCatalogSelect();
    await refreshEqPreview();
    toast(`已载入历史期数：${c.title}`);
  }catch(e){toast(e.message)}
}

function newEquipmentCatalog(){
  const keepQr=eqState.qr_image_url;
  const keepContact=eqState.contact_text;
  const keepTrust=eqState.trust_bar;
  eqState={
    id:null,
    title:'',
    intro:'',
    layout_theme:eqState.layout_theme||'dental_teal',
    show_summary_table:true,
    group_by_category:true,
    trust_bar:keepTrust||EQ_DEFAULT_TRUST,
    contact_text:keepContact||EQ_DEFAULT_CONTACT,
    qr_image_url:keepQr||'',
    items:[]
  };
  setEqPasteTarget(null);
  syncEqMetaInputsFromState();
  renderEqCatalogSelect();
  refreshEqPreview();
  toast('已新建空白期数（已自动保留您的企微二维码与转化文案）');
}

function cloneEquipmentCatalog(){
  eqState={
    ...eqState,
    id:null,
    title:eqState.title?`${eqState.title}（新期模板）`:'',
    items:eqState.items.map(it=>({...it}))
  };
  setEqPasteTarget(null);
  syncEqMetaInputsFromState();
  renderEqCatalogSelect();
  refreshEqPreview();
  toast('已复制当前期为新模板，修改后点击「保存本期」即可存为新期数');
}

async function saveEquipmentCatalog(){
  try{
    const body=eqPayload(false);
    delete body.include_copy_html;
    let saved;
    if(eqState.id){
      saved=await api(`/api/equipment/catalogs/${eqState.id}`,{method:'PATCH',body:JSON.stringify(body)});
      toast('本期二手设备合集已更新保存！');
    }else{
      saved=await api('/api/equipment/catalogs',{method:'POST',body:JSON.stringify(body)});
      toast(`已保存为新期数 #${saved.id}！`);
    }
    eqState={
      id:saved.id,
      title:saved.title,
      intro:saved.intro,
      layout_theme:saved.layout_theme,
      show_summary_table:saved.show_summary_table,
      group_by_category:saved.group_by_category,
      trust_bar:saved.trust_bar,
      contact_text:saved.contact_text,
      qr_image_url:saved.qr_image_url,
      items:saved.items||[]
    };
    eqCatalogs=await api('/api/equipment/catalogs');
    await renderEqCatalogSelect();
    syncEqMetaInputsFromState();
  }catch(e){toast(e.message)}
}

async function deleteEquipmentCatalog(){
  if(!eqState.id){toast('当前草稿尚未保存，无需删除');return}
  if(!confirm(`确认删除历史期数「${eqState.title}」？`))return;
  try{
    await api(`/api/equipment/catalogs/${eqState.id}`,{method:'DELETE'});
    toast('已删除该期合集');
    newEquipmentCatalog();
    eqCatalogs=await api('/api/equipment/catalogs');
    await renderEqCatalogSelect();
  }catch(e){toast(e.message)}
}

async function exportEquipmentHtml(){
  try{
    if(!eqState.id){
      await saveEquipmentCatalog();
    }else{
      const body=eqPayload(false);
      delete body.include_copy_html;
      await api(`/api/equipment/catalogs/${eqState.id}`,{method:'PATCH',body:JSON.stringify(body)});
    }
    if(!eqState.id)return;
    const url=`/api/equipment/catalogs/${eqState.id}/export.html?theme=${encodeURIComponent(eqState.layout_theme||'dental_teal')}`;
    const a=document.createElement('a');
    a.href=url;a.download=`equipment-catalog-${eqState.id}.html`;
    a.click();
    toast('已开始导出独立 HTML（已内嵌所有高清实拍图）');
  }catch(e){toast(e.message)}
}

// ==================== V3.3 System Config Page (Multi-provider / Models / Image / Search / Hotlist) ====================

let showDarkThemes=false;
const FLAVOR_META=[{id:'',name:'跟随主题'},{id:'classic',name:'经典徽章'},{id:'magazine',name:'杂志刊头'},{id:'terminal',name:'终端代码'},{id:'zen',name:'极简留白'}];
function flavorPillsHtml(articleId,current){
  current=current||'';
  return FLAVOR_META.map(f=>`<button type="button" class="theme-pill ${current===f.id?'active':''}" onclick="withProgress(this,()=>switchFlavor(${articleId},'${f.id}'))">${f.name}</button>`).join('');
}
async function switchFlavor(id,flavor){
  await api('/api/articles/'+id,{method:'PATCH',body:JSON.stringify({layout_flavor:flavor})});
  if(currentOpenArticle&&currentOpenArticle.id===id)currentOpenArticle.layout_flavor=flavor;
  const box=$('#flavorPills');if(box)box.innerHTML=flavorPillsHtml(id,flavor);
  await loadArticlePreview(id,currentTheme);
  toast(flavor?'版式骨架已切换并保存':'已改为跟随主题默认版式');
}
async function smartMatchStyle(id){
  const rec=await api(`/api/articles/${id}/style/recommend`);
  const p=rec.primary;
  const box=$('#styleRecommendBox');
  if(box)box.innerHTML=`<div class="diff-box" style="margin:8px 0">
    <h4>✦ 智能搭配（内容识别：${esc(rec.bucket)}类）</h4>
    <div style="color:#5d706a;margin:6px 0">${esc(p.reason)}</div>
    <div style="margin:8px 0"><button class="button button-primary" onclick="withProgress(this,()=>applyStyleCombo(${id},'${esc(p.theme)}','${esc(p.flavor)}'))">采用主推荐：${esc(p.theme)} × ${esc(p.flavor)}</button></div>
    <div style="display:flex;gap:6px;flex-wrap:wrap">${(rec.alternates||[]).map(al=>`<button class="small-button" title="${esc(al.reason)}" onclick="withProgress(this,()=>applyStyleCombo(${id},'${esc(al.theme)}','${esc(al.flavor)}'))">备选：${esc(al.theme)} × ${esc(al.flavor)}</button>`).join('')}</div>
  </div>`;
  toast('已根据内容生成搭配建议，确认后应用');
}
async function applyStyleCombo(id,theme,flavor){
  await api('/api/articles/'+id,{method:'PATCH',body:JSON.stringify({layout_theme:theme,layout_flavor:flavor})});
  if(currentOpenArticle&&currentOpenArticle.id===id){currentOpenArticle.layout_theme=theme;currentOpenArticle.layout_flavor=flavor}
  currentTheme=theme;
  const fbox=$('#flavorPills');if(fbox)fbox.innerHTML=flavorPillsHtml(id,flavor);
  const rbox=$('#styleRecommendBox');if(rbox)rbox.innerHTML='';
  document.querySelectorAll('.theme-pill[data-theme]').forEach(btn=>btn.classList.toggle('active',btn.dataset.theme===theme));
  await loadArticlePreview(id,theme);
  toast('已应用搭配：'+theme+' × '+flavor+'（刷新后仍在）');
}

// ==================== V3.3 SVG 互动卡片（wechat-mp-svg，100 风格） ====================

let svgStylesCache=null;
async function openSvgCardPanel(id){
  if(!svgStylesCache)svgStylesCache=await api('/api/svg/styles');
  const groups={};
  svgStylesCache.forEach(s=>{(groups[s.family||'其他']=groups[s.family||'其他']||[]).push(s)});
  const box=$('#svgCardPanel');
  if(box)box.innerHTML=`<div class="diff-box" style="margin-top:8px">
    <h4>✦ SVG 互动卡片（100 风格 · 公众号白名单合规 · 粘贴不掉样式）</h4>
    <div class="field"><label>选择风格（20 个构图原型家族，按文章内容自动替换文案）</label>
    <select id="svgStyleSelect">${Object.entries(groups).map(([fam,arr])=>`<optgroup label="${esc(fam)}">${arr.map(s=>`<option value="${esc(s.id)}">${esc(s.id)} · ${esc(s.name)}｜${esc(s.tagline)}</option>`).join('')}</optgroup>`).join('')}</select></div>
    <div class="modal-actions"><button class="button button-primary" onclick="withProgress(this,()=>generateSvgCard(${id}))">✦ 按文章内容生成卡片</button>
    <span style="color:#6a7975;font-size:12px;align-self:center">动画在微信内播放，老客户端自动降级为静态版式</span></div>
    <div id="svgCardResult"></div></div>`;
}
async function generateSvgCard(id){
  const styleId=$('#svgStyleSelect')?.value||'001';
  const res=await api(`/api/articles/${id}/actions/svg-card`,{method:'POST',body:JSON.stringify({style_id:styleId})});
  const box=$('#svgCardResult');
  if(box)box.innerHTML=`<div style="margin-top:10px;border:1px solid #dce9e4;border-radius:10px;padding:10px;background:#fff">
    <iframe srcdoc="${esc(res.svg)}" style="width:100%;height:460px;border:0" title="SVG 卡片预览"></iframe></div>
    <div class="modal-actions"><button class="button button-primary" onclick="copySvgCardCode()">复制 SVG 代码（去公众号编辑器 Ctrl+V 粘贴）</button>
    <span style="color:#6a7975;font-size:12px;align-self:center">生成：${esc(res.ai_mode)} ｜ 风格 ${esc(res.style_id)}</span></div>
    <textarea id="svgCardCode" style="display:none">${esc(res.svg)}</textarea>`;
}
function copySvgCardCode(){
  const t=$('#svgCardCode');if(!t)return;
  t.style.display='';t.select();document.execCommand('copy');t.style.display='none';
  toast('SVG 代码已复制：到公众号编辑器正文直接 Ctrl+V 粘贴');
}
function themePillsHtml(articleId){
  const dark=THEME_LIST.filter(t=>t.dark);
  const shown=showDarkThemes?THEME_LIST:THEME_LIST.filter(t=>!t.dark);
  const pills=shown.map(t=>`<button type="button" class="theme-pill ${t.id===currentTheme?'active':''}" data-theme="${t.id}" onclick="switchTheme(${articleId},'${t.id}')" title="${esc(t.subtitle||'')}">${esc(t.name)}${t.dark?' · 暗':''}</button>`).join('');
  const toggle=dark.length?`<button type="button" class="small-button" onclick="toggleDarkThemes(${articleId})">${showDarkThemes?'收起暗色':'暗色主题 '+dark.length}</button>`:'';
  return pills+toggle;
}
function toggleDarkThemes(articleId){showDarkThemes=!showDarkThemes;const box=document.querySelector('.preview-toolbar .theme-pills');if(box)box.innerHTML=themePillsHtml(articleId)}

let configState=null,cfgProviders=[];
function cfgSecretHint(mask,fieldName){return mask&&mask.set?`已配置（尾号 ${esc(mask.tail)}) · 留空保持不变`:`${fieldName}未配置`}

async function loadConfigPage(){
  try{
    configState=await api('/api/config');
    cfgProviders=(configState.ai_providers||[]).map(p=>({...p}));
    renderConfigPage();
  }catch(e){$('#configRoot').innerHTML=`<div class="empty">${esc(e.message)}</div>`}
}

function cfgCard(title,body,footnote=''){
  return `<div class="eq-meta-card" style="margin-bottom:18px"><h3 style="margin:0 0 12px 0">${title}</h3>${body}${footnote?`<small style="color:#6a7975;display:block;margin-top:10px">${footnote}</small>`:''}</div>`;
}

function cfgProviderCard(p,idx){
  return `<div class="config-provider-card" data-idx="${idx}" style="border:1px solid #dce9e4;border-radius:10px;padding:12px 14px;margin:10px 0;background:#fbfdfc">
    <div class="field" style="margin-top:0"><label>供应商名称</label><input id="cfgPName-${idx}" value="${esc(p.name||'')}" placeholder="例如 DeepSeek / 硅基流动 / OpenAI"></div>
    <div class="field"><label>Base URL（OpenAI 兼容根地址）</label><input id="cfgPBase-${idx}" value="${esc(p.base_url||'')}" placeholder="https://api.deepseek.com/v1"></div>
    <div class="field"><label>API Key（${p.key_set?`已配置，尾号 ${esc(p.key_tail)}`:'未配置'}；留空保持不变）</label><input type="password" id="cfgPKey-${idx}" placeholder="${p.key_set?'••••••••':''}"></div>
    <div class="field"><label>默认模型（拉取后从列表选择）</label><input id="cfgPModel-${idx}" value="${esc(p.model||'')}" list="cfgPModels-${idx}" placeholder="gpt-4o-mini / deepseek-chat…"><datalist id="cfgPModels-${idx}">${(p.models||[]).map(m=>`<option value="${esc(m)}">`).join('')}</datalist></div>
    <div class="toolbar-actions" style="margin-top:6px">
      <button class="small-button" onclick="withProgress(this,()=>fetchProviderModelsUI(${idx}))">⇣ 拉取模型列表</button>
      <button class="small-button green" onclick="withProgress(this,()=>activateProviderByIdx(${idx}))">✓ 启用此供应商</button>
      <button class="small-button" onclick="removeProvider(${idx})">删除</button>
      ${p.active?'<span class="badge green">当前启用</span>':''}
      ${p.models&&p.models.length?`<span style="color:#6a7975;font-size:12px;margin-left:6px">已拉取 ${p.models.length} 个模型</span>`:''}
    </div>
  </div>`;
}

function cfgProviderSection(c){
  const canAdopt=c.ai_base_url&&!/^https:\/\/api\.openai\.com\/v1\/?$/.test(c.ai_base_url.trim());
  const adoptBanner=(cfgProviders.length===0&&canAdopt)
    ?`<div style="margin:10px 0;padding:10px 14px;background:#eef7f3;border:1px dashed #2d9282;border-radius:8px;font-size:13px">检测到你已保存生效配置（${esc(c.ai_base_url)}）但供应商列表为空。
      <button class="small-button green" style="margin-left:6px" onclick="withProgress(this,adoptCurrentProvider)">一键收编为供应商卡片</button></div>`
    :'';
  const listHtml=cfgProviders.map((p,i)=>cfgProviderCard(p,i)).join('')||'<div class="empty">还没有供应商。可点击上方“一键收编”，或点「＋ 添加供应商」手动新建。</div>';
  return `<h4 style="margin:18px 0 4px 0">供应商列表（可配置多家，一键切换）</h4>${adoptBanner}<div id="cfgProviderList">${listHtml}</div>
    <div class="toolbar-actions" style="margin-top:8px"><button class="button" onclick="addProvider()">＋ 添加供应商</button><button class="button button-primary" onclick="withProgress(this,saveProviders)">保存供应商列表</button></div>`;
}

function renderConfigPage(){
  // 重渲染前先收回 DOM 里未保存的编辑，防止覆盖丢失
  if(document.getElementById('cfgProviderList'))syncProviderEdits();
  const c=configState;
  const aiBody=`
    <div class="field" style="margin-top:0"><label>运行模式</label><select id="cfgAiMode"><option value="mock" ${c.ai_mode!=='openai'?'selected':''}>mock 演示（不调用外部模型）</option><option value="openai" ${c.ai_mode==='openai'?'selected':''}>openai（调用下方接口）</option></select></div>
    <div class="field"><label>生效 Base URL</label><input id="cfgAiBaseUrl" value="${esc(c.ai_base_url||'')}" placeholder="https://api.deepseek.com/v1"></div>
    <div class="field"><label>生效 API Key（${cfgSecretHint(c.ai_api_key_set?{set:true,tail:c.ai_api_key_tail}:null,'AI')}）</label><input type="password" id="cfgAiKey" placeholder="留空 = 保持当前 Key 不变"></div>
    <div class="field"><label>日常快模型（检索分析 / To C 快写 / 合规复核）</label><input id="cfgAiModel" value="${esc(c.ai_model||'')}" list="cfgMainModels" placeholder="gpt-4o-mini"><datalist id="cfgMainModels"></datalist></div>
    <div class="field"><label>Pro 强模型（To B 深度长文与返修；留空沿用日常模型）</label><input id="cfgAiModelPro" value="${esc(c.ai_model_pro||'')}" list="cfgMainModels" placeholder="可选"></div>
    <div class="toolbar-actions" style="margin-top:8px"><button class="button button-primary" onclick="withProgress(this,saveAiConfig)">保存 AI 配置</button><button class="button" onclick="withProgress(this,fetchMainModels)">⇣ 从生效 Base URL 拉取模型</button></div>
    ${cfgProviderSection(c)}`;
  const imageBody=`
    <label class="eq-check" style="display:flex;align-items:center;gap:6px;margin:0 0 10px 0"><input type="checkbox" id="cfgImgEnabled" ${c.image_api_enabled?'checked':''}> 启用外部 AI 生图接口（OpenAI 兼容 /images/generations，如硅基流动 Flux/Kolors）</label>
    <div class="field"><label>生图 Base URL</label><input id="cfgImgBase" value="${esc(c.image_api_base_url||'')}" placeholder="https://api.openai.com/v1"></div>
    <div class="field"><label>生图 API Key（${cfgSecretHint(c.image_api_key_set?{set:true,tail:c.image_api_key_tail}:null,'生图')}）</label><input type="password" id="cfgImgKey" placeholder="留空 = 保持不变"></div>
    <div class="field"><label>生图模型</label><input id="cfgImgModel" value="${esc(c.image_model||'')}" placeholder="gpt-image-1 / Kwai-Kolors/Kolors / black-forest-labs/FLUX.1-schnell"></div>
    <div class="field"><label>尺寸</label><select id="cfgImgSize">${['1792x1024','1024x1024','1024x1792'].map(s=>`<option ${c.image_size===s?'selected':''}>${s}</option>`).join('')}</select></div>
    <div class="toolbar-actions" style="margin-top:8px"><button class="button button-primary" onclick="withProgress(this,saveImageConfig)">保存生图配置</button></div>`;
  const searchBody=`
    <div class="field" style="margin-top:0"><label>检索模式</label><select id="cfgSearchMode"><option value="mock" ${c.search_mode!=='tavily'?'selected':''}>mock 演示</option><option value="tavily" ${c.search_mode==='tavily'?'selected':''}>tavily 联网检索</option></select></div>
    <div class="field"><label>Tavily API 地址</label><input id="cfgSearchUrl" value="${esc(c.search_api_url||'')}" placeholder="https://api.tavily.com/search"></div>
    <div class="field"><label>Tavily API Key（${cfgSecretHint(c.search_api_key_set?{set:true,tail:c.search_api_key_tail}:null,'Tavily')}）</label><input type="password" id="cfgSearchKey" placeholder="留空 = 保持不变"></div>
    <div class="toolbar-actions" style="margin-top:8px"><button class="button button-primary" onclick="withProgress(this,saveSearchConfig)">保存检索配置</button></div>`;
  const hotBody=`
    <div class="field" style="margin-top:0"><label>热榜模式</label><select id="cfgHotMode">${['off','mock','api'].map(m=>`<option value="${m}" ${c.hotlist_mode===m?'selected':''}>${m==='off'?'off 关闭':m==='mock'?'mock 演示数据':'api 调用自部署实例'}</option>`).join('')}</select></div>
    <div class="field"><label>服务类型</label><select id="cfgHotProvider"><option value="dailyhot" ${c.hotlist_provider!=='newsnow'?'selected':''}>DailyHotApi（端口 6688）</option><option value="newsnow" ${c.hotlist_provider==='newsnow'?'selected':''}>newsnow（端口 3001）</option></select></div>
    <div class="field"><label>实例地址</label><input id="cfgHotBase" value="${esc(c.hotlist_api_base_url||'')}"></div>
    <div class="field"><label>来源（逗号分隔，如 36kr,thepaper,zhihu）</label><input id="cfgHotSources" value="${esc(c.hotlist_sources||'')}"></div>
    <div class="field"><label>单次灌入选题上限（1-50）</label><input type="number" id="cfgHotMax" value="${esc(c.hotlist_sync_max_items||10)}" min="1" max="50"></div>
    <div class="toolbar-actions" style="margin-top:8px"><button class="button button-primary" onclick="withProgress(this,saveHotlistConfig)">保存热榜配置</button></div>`;
  const zhuqueBody=`
    <div class="field" style="margin-top:0"><label>朱雀检测接口地址（腾讯云 EdgeOne Makers）</label><input id="cfgZhuqueUrl" value="${esc(c.zhuque_api_url||'')}" placeholder="https://ai-gateway.edgeone.link/v1/providers/zhuque-text/classify"></div>
    <div class="field"><label>API Key（${c.zhuque_api_key_set?`已配置，尾号 ${esc(c.zhuque_api_key_tail)}`:'未配置：将使用 Mock 启发式估计（仅演示闭环）'}；留空保持不变）</label><input type="password" id="cfgZhuqueKey" placeholder="${c.zhuque_api_key_set?'••••••••':''}"></div>
    <div class="split">
      <div class="field"><label>交付线阈值（最高片段 AIGC 值 ≤ 此值即通过，0.05–0.95）</label><input id="cfgZhuqueThreshold" type="number" step="0.05" min="0.05" max="0.95" value="${esc(c.zhuque_threshold!=null?c.zhuque_threshold:0.7)}"></div>
      <div class="field"><label>发布门</label><label class="eq-check" style="margin-top:8px"><input type="checkbox" id="cfgZhuqueGate" ${c.zhuque_gate?'checked':''}> 批准前必须通过 AI 味体检</label></div>
    </div>
    <div class="toolbar-actions" style="margin-top:8px"><button class="button button-primary" onclick="withProgress(this,saveZhuqueConfig)">保存朱雀配置</button></div>`;
  const qualityBody=`
    <label class="eq-check" style="display:flex;align-items:center;gap:7px;margin:0 0 12px"><input type="checkbox" id="cfgQualityGate" ${c.quality_gate?'checked':''}> 开启发布门：批准前必须通过质量体检（钩子/节奏/具体度/AI 味全部过线）</label>
    <div class="toolbar-actions"><button class="button button-primary" onclick="withProgress(this,saveQualityConfig)">保存质量门配置</button></div>`;
  $('#configRoot').innerHTML=
    cfgCard('🤖 AI 写作模型 · 多供应商',aiBody,'保存后立即生效；正在生成中的任务不受影响。模型列表来自各供应商的 /models 接口。')+
    cfgCard('🎨 生图接口（Image 协议）',imageBody,'用于文章「商业配图」面板的 AI 插画封面；不开启也可使用免费本地信息卡。')+
    cfgCard('🔍 Tavily 联网检索',searchBody,'对标研究与全网补充搜索的数据源；密钥在 Tavily 控制台创建。')+
    cfgCard('📈 热榜旁路（选题灌入）',hotBody,'需按部署文档先 docker 部署 DailyHotApi 或 newsnow 实例。')+
    cfgCard('◉ AI 味体检 · 朱雀检测（发布门可选）',zhuqueBody,'朱雀逐片段返回 AIGC 值（0–1）；最高片段 ≤ 交付线即通过。密钥在腾讯云 EdgeOne Makers 控制台创建（每月 50 万 token 免费额度）。未配置密钥时用 Mock 启发式估计，仅演示闭环。')+
    cfgCard('✦ 质量体检 · 发布门（可选）',qualityBody,'按主编标准对每篇成品做四维体检：开头钩子 / 行文节奏 / 细节具体度 / AI 味；「批准」前可强制要求全部过线。');
  cfgProviders.forEach(p=>{if(p.models&&p.models.length&&!document.getElementById('cfgMainModels').options.length)fillDatalist('cfgMainModels',p.models)});
}
function fillDatalist(id,models){const el=document.getElementById(id);if(el)el.innerHTML=(models||[]).map(m=>`<option value="${esc(m)}">`).join('')}

function syncProviderEdits(){
  // 把页面上正在编辑的供应商输入收回到状态里，避免任何重渲染把未保存的输入冲掉
  cfgProviders.forEach((p,i)=>{
    const el=id=>document.getElementById(`cfgP${id}-${i}`);
    const nameEl=el('Name'),baseEl=el('Base'),keyEl=el('Key'),modelEl=el('Model');
    if(nameEl)p.name=nameEl.value.trim();
    if(baseEl)p.base_url=baseEl.value.trim();
    if(modelEl)p.model=modelEl.value.trim();
    if(keyEl&&keyEl.value)p.api_key=keyEl.value;
  });
}

function readProviderInputs(idx){
  const p=cfgProviders[idx]||{};
  const nameEl=document.getElementById(`cfgPName-${idx}`),baseEl=document.getElementById(`cfgPBase-${idx}`),keyEl=document.getElementById(`cfgPKey-${idx}`),modelEl=document.getElementById(`cfgPModel-${idx}`);
  return {
    ...p,
    id:p.id||`p_${Date.now().toString(36)}${idx}`,
    name:nameEl?nameEl.value.trim():p.name,
    base_url:baseEl?baseEl.value.trim():p.base_url,
    key_input:keyEl?keyEl.value:'',
    model:modelEl?modelEl.value.trim():p.model,
  };
}

async function saveProviders(){
  if(!cfgProviders.length){
    // 空列表保存不再假装成功：能收编就收编，否则给出明确指引
    const base=($('#cfgAiBaseUrl')?.value||configState?.ai_base_url||'').trim();
    if(base&&/^https?:\/\//i.test(base)){return adoptCurrentProvider()}
    toast('供应商列表为空：请先点「＋ 添加供应商」，或填好上方生效配置后点“一键收编”');return;
  }
  const payload=cfgProviders.map((_,i)=>{const r=readProviderInputs(i);return {id:r.id,name:r.name,base_url:r.base_url,api_key:r.key_input,model:r.model,models:r.models||[]}});
  if(payload.some(p=>p.base_url&&!/^https?:\/\//i.test(p.base_url))){toast('供应商 Base URL 必须以 http(s):// 开头');return}
  configState=await api('/api/config',{method:'PUT',body:JSON.stringify({ai_providers:payload})});
  cfgProviders=(configState.ai_providers||[]).map(p=>({...p}));
  // 把本次输入过的密钥暂存在本地状态里，供后续“拉取模型/启用”复用（界面永不回显完整密钥）
  payload.forEach(s=>{const t=cfgProviders.find(x=>x.id===s.id);if(t&&s.api_key)t._lastKey=s.api_key});
  toast('供应商列表已保存到数据库（空 Key 自动继承原值）');
  renderConfigPage();
}

async function adoptCurrentProvider(){
  configState=await api('/api/config/providers/adopt-current',{method:'POST'});
  cfgProviders=(configState.ai_providers||[]).map(p=>({...p}));
  renderConfigPage();
  toast('已把当前生效配置收编为供应商卡片（密钥保存在服务端，不会回显）');
}

function addProvider(){if(cfgProviders.length>=8){toast('最多 8 个供应商');return}cfgProviders.push({id:'',name:'',base_url:'',api_key:'',models:[],model:''});renderConfigPage()}
function removeProvider(idx){cfgProviders.splice(idx,1);renderConfigPage()}

async function fetchProviderModelsUI(idx){
  syncProviderEdits();
  const r=readProviderInputs(idx);
  if(!r.base_url){toast('请先填写该供应商的 Base URL');return}
  const key=r.key_input||r._lastKey||'';
  const d=await api('/api/config/models',{method:'POST',body:JSON.stringify({base_url:r.base_url,api_key:key})});
  cfgProviders[idx].models=d.models||[];
  if(!cfgProviders[idx].model&&d.models&&d.models.length)cfgProviders[idx].model=d.models[0];
  toast(`已拉取 ${d.models.length} 个模型`);
  renderConfigPage();
}

async function fetchMainModels(){
  const base=$('#cfgAiBaseUrl').value.trim(),key=$('#cfgAiKey').value;
  const d=await api('/api/config/models',{method:'POST',body:JSON.stringify({base_url:base,api_key:key})});
  fillDatalist('cfgMainModels',d.models);
  toast(`已拉取 ${d.models.length} 个模型，请在模型输入框选择`);
}

async function activateProviderByIdx(idx){
  try{
    syncProviderEdits();
    const payload=cfgProviders.map((p,i)=>{const r=readProviderInputs(i);return {id:r.id,name:r.name,base_url:r.base_url,api_key:r.key_input||p._lastKey||'',model:r.model,models:r.models||[]}});
    if(payload.some(p=>p.base_url&&!/^https?:\/\//i.test(p.base_url))){toast('供应商 Base URL 必须以 http(s):// 开头');return}
    if(!payload[idx]||!payload[idx].base_url){toast('请先填写该供应商的 Base URL');return}
    // 先保存当前全部编辑（新建卡片会拿到稳定 id），再启用
    configState=await api('/api/config',{method:'PUT',body:JSON.stringify({ai_providers:payload})});
    const savedId=(configState.ai_providers||[])[idx]&&configState.ai_providers[idx].id;
    if(!savedId){toast('保存供应商失败，请重试');return}
    payload.forEach(s=>{const t=(configState.ai_providers||[]).find(x=>x.id===s.id);if(t&&s.api_key)t._lastKey=s.api_key});
    configState=await api(`/api/config/providers/${encodeURIComponent(savedId)}/activate`,{method:'POST'});
    cfgProviders=(configState.ai_providers||[]).map(p=>({...p}));
    renderConfigPage();
    toast('已保存并启用该供应商：Base URL / Key / 模型已按 openai 模式生效（刷新后仍在）');
  }catch(e){toast(e.message)}
}

async function saveAiConfig(){
  const payload={ai_mode:$('#cfgAiMode').value,ai_base_url:$('#cfgAiBaseUrl').value.trim(),ai_model:$('#cfgAiModel').value.trim(),ai_model_pro:$('#cfgAiModelPro').value.trim()};
  const key=$('#cfgAiKey').value;
  if(key)payload.ai_api_key=key;
  configState=await api('/api/config',{method:'PUT',body:JSON.stringify(payload)});
  toast('AI 配置已保存并立即生效');
  renderConfigPage();
}

async function saveImageConfig(){
  const payload={image_api_enabled:$('#cfgImgEnabled').checked,image_api_base_url:$('#cfgImgBase').value.trim(),image_model:$('#cfgImgModel').value.trim(),image_size:$('#cfgImgSize').value};
  const key=$('#cfgImgKey').value;
  if(key)payload.image_api_key=key;
  configState=await api('/api/config',{method:'PUT',body:JSON.stringify(payload)});
  toast('生图配置已保存并立即生效');
  renderConfigPage();
}

async function saveSearchConfig(){
  const payload={search_mode:$('#cfgSearchMode').value,search_api_url:$('#cfgSearchUrl').value.trim()};
  const key=$('#cfgSearchKey').value;
  if(key)payload.search_api_key=key;
  configState=await api('/api/config',{method:'PUT',body:JSON.stringify(payload)});
  toast('Tavily 检索配置已保存并立即生效');
  renderConfigPage();
}

async function saveHotlistConfig(){
  const payload={hotlist_mode:$('#cfgHotMode').value,hotlist_provider:$('#cfgHotProvider').value,hotlist_api_base_url:$('#cfgHotBase').value.trim(),hotlist_sources:$('#cfgHotSources').value.trim(),hotlist_sync_max_items:Number($('#cfgHotMax').value||10)};
  configState=await api('/api/config',{method:'PUT',body:JSON.stringify(payload)});
  toast('热榜配置已保存并立即生效');
  renderConfigPage();
}

/* ==================== P0 发布链体检：朱雀 + 质量门 ==================== */
async function saveZhuqueConfig(){
  const payload={zhuque_api_url:$('#cfgZhuqueUrl').value.trim(),zhuque_threshold:Number($('#cfgZhuqueThreshold').value||0.7),zhuque_gate:$('#cfgZhuqueGate').checked};
  const key=$('#cfgZhuqueKey').value;
  if(key)payload.zhuque_api_key=key;
  configState=await api('/api/config',{method:'PUT',body:JSON.stringify(payload)});
  toast('朱雀配置已保存并立即生效');
  renderConfigPage();
}
async function saveQualityConfig(){
  configState=await api('/api/config',{method:'PUT',body:JSON.stringify({quality_gate:$('#cfgQualityGate').checked})});
  toast('质量门配置已保存并立即生效');
  renderConfigPage();
}
function confBar(conf){
  const pct=Math.max(2,Math.min(100,Math.round(conf*100)));
  const color=conf<0.5?'var(--success)':(conf<0.99?'var(--warn)':'var(--danger)');
  return `<span class="conf-bar"><i style="width:${pct}%;background:${color}"></i></span><b style="color:${color}">${conf.toFixed(2)}</b>`;
}
function renderZhuqueReport(r){
  const segs=(r.segments||[]).filter(s=>s.order>0).map(s=>`<div class="audit-seg"><span class="audit-seg-text">${esc(s.text||'')}</span>${confBar(s.conf)}<span class="chip">${esc(s.verdict||'')}</span></div>`).join('');
  return `<div class="diff-box ${r.verdict==='通过'?'':'audit-warn'}"><h4>◉ AI 味体检（${esc(r.mode)}）· ${r.verdict==='通过'?'通过':'需改写'}</h4>
    <div class="diff-summary">${esc(r.summary||'')}</div>
    <div class="audit-segs">${segs||'<div class="empty">无片段数据</div>'}</div></div>`;
}
function renderQualityReport(r){
  const dims=Object.entries(r.scores||{}).map(([k,v])=>{
    const label={hook:'开头钩子',rhythm:'行文节奏',specificity:'细节具体度',ai_flavor:'AI 味'}[k]||k;
    const color=v>=6?'var(--success)':'var(--danger)';
    return `<div class="audit-seg"><span class="audit-seg-text">${label}</span><span class="conf-bar"><i style="width:${Math.max(4,v*10)}%;background:${color}"></i></span><b style="color:${color}">${v}</b></div>`;
  }).join('');
  const issues=(r.issues||[]).map(i=>`<div class="compliance-hit"><strong>[${esc({hook:'钩子',rhythm:'节奏',specificity:'具体度',ai_flavor:'AI味'}[i.dimension]||i.dimension)}·${esc(i.severity||'中')}]</strong> ${esc(i.fix||'')}${i.quote?`<div style="opacity:.75">原文：${esc(i.quote)}</div>`:''}</div>`).join('');
  return `<div class="diff-box"><h4>✦ 质量体检（${esc(r.mode)}）· ${r.verdict==='通过'?'通过':'需打磨'}</h4>
    <div class="diff-summary">${esc(r.summary||'')}</div>
    <div class="audit-segs">${dims}</div>${issues?`<div class="audit-issues">${issues}</div>`:''}</div>`;
}
async function runArticleZhuque(id){
  const box=$('#articleAuditPanel');
  if(box)box.innerHTML='<div class="empty">正在调用朱雀逐片段检测（长文约需 10–30 秒）…</div>';
  const res=await api(`/api/articles/${id}/actions/zhuque`,{method:'POST',body:'{}'});
  if(box)box.innerHTML=renderZhuqueReport(res.report)+(res.report.verdict==='通过'?'':`<div class="modal-actions"><button class="button button-primary" onclick="withProgress(this,()=>runArticleZhuqueRewrite(${id}))">◉ 按高分片段定向改写</button></div>`);
  currentOpenArticle=await api('/api/articles/'+id);
  toast(res.report.verdict==='通过'?'AI 味体检通过':`AI 味体检：${res.report.summary}`);
}
async function runArticleZhuqueRewrite(id){
  const box=$('#articleAuditPanel');
  if(box)box.innerHTML='<div class="empty">正在按高分片段定向改写（改写后自动复测，约需 1–2 分钟）…</div>';
  const res=await api(`/api/articles/${id}/actions/zhuque-rewrite`,{method:'POST',body:'{}'});
  if(!res.applied){if(box)box.innerHTML=`<div class="diff-box"><h4>◉ 无需改写</h4><div class="diff-summary">${esc(res.message||'')}</div></div>`;return res}
  const edit=$('#editMarkdown');
  if(edit)edit.value=res.article.markdown;
  currentOpenArticle=res.article;
  if(box)box.innerHTML=`<div class="diff-box"><h4>◉ 朱雀定向改写完成（自动回流待复核）</h4><div class="diff-summary">${esc(res.changes_summary||'')}</div>
    <div class="diff-summary">改写前：最高 ${(res.before.max_conf*100).toFixed(0)}% ｜ 改写后：最高 ${(res.after.max_conf*100).toFixed(0)}%（交付线 ${(res.after.threshold*100).toFixed(0)}%）</div>
    ${renderZhuqueReport(res.after)}
    <div class="modal-actions" style="margin-bottom:0"><button class="button" onclick="restoreLatestRevision(${id})">↩ 不满意？撤销本次改写</button><button class="button button-primary" onclick="$('#articleAuditPanel').innerHTML='';$('#articleActionPanel').innerHTML=''">知道了</button></div></div>`;
  toast(`朱雀改写完成：${(res.before.max_conf*100).toFixed(0)}% → ${(res.after.max_conf*100).toFixed(0)}%`);
  await loadArticlePreview(id);
  return res;
}
async function runArticleQuality(id){
  const box=$('#articleAuditPanel');
  if(box)box.innerHTML='<div class="empty">正在按主编标准做四维质量体检…</div>';
  const res=await api(`/api/articles/${id}/actions/quality`,{method:'POST',body:'{}'});
  const fixable=res.report.verdict!=='通过'&&(res.report.issues||[]).length;
  if(box)box.innerHTML=renderQualityReport(res.report)+(fixable?`<div class="modal-actions"><button class="button button-primary" onclick="withProgress(this,()=>runArticleQualityFix(${id}))">✦ 按体检意见一键返修</button></div>`:'');
  currentOpenArticle=await api('/api/articles/'+id);
  toast(res.report.verdict==='通过'?'质量体检通过':'质量体检：'+res.report.summary);
}
async function runArticleQualityFix(id){
  const box=$('#articleAuditPanel');
  if(box)box.innerHTML='<div class="empty">正在按体检问题清单定向返修（完成后自动复检）…</div>';
  const res=await api(`/api/articles/${id}/actions/quality-fix`,{method:'POST',body:'{}'});
  const edit=$('#editMarkdown');
  if(edit)edit.value=res.article.markdown;
  currentOpenArticle=res.article;
  if(box)box.innerHTML=`<div class="diff-box"><h4>✦ 质量返修完成（自动复检）</h4><div class="diff-summary">${esc(res.changes_summary||'')}</div>
    <div class="diff-summary">返修前：${esc(res.before.verdict)} ｜ 复检后：${esc(res.after.verdict)}（最低分 ${res.after.low_score}）</div>
    ${renderQualityReport(res.after)}
    <div class="modal-actions" style="margin-bottom:0"><button class="button" onclick="restoreLatestRevision(${id})">↩ 不满意？撤销本次返修</button><button class="button button-primary" onclick="$('#articleAuditPanel').innerHTML=''">知道了</button></div></div>`;
  toast('质量返修完成：'+res.after.verdict);
  await loadArticlePreview(id);
  return res;
}
async function restoreLatestRevision(id){
  const revs=(currentOpenArticle&&currentOpenArticle.revisions)||[];
  const latest=revs[0];
  if(!latest){toast('没有可撤销的历史版本');return}
  try{await api(`/api/articles/${id}/revisions/${latest.id}/restore`,{method:'POST',body:'{}'});toast('已恢复上一版本');openArticle(id)}catch(e){toast(e.message)}
}

/* ==================== P1 爆款雷达（对标采集库） ==================== */
let viralCache=[],viralCategories=[];
async function loadViralPage(){
  try{
    const [items,cats]=await Promise.all([api('/api/viral'),api('/api/viral/categories')]);
    viralCache=items;
    if(Array.isArray(cats)&&cats.length)viralCategories=cats;
    renderViralCards();
  }catch(e){toast(e.message)}
}
async function syncViralNow(){
  const res=await api('/api/viral/sync',{method:'POST',body:'{}'});
  toast(res.mode==='mock'?`Mock 演示：新增 ${res.created} 条演示爆款（配置 Tavily 后采集真实对标文章）`:`爆款雷达采集完成：新增 ${res.created} 条`);
  if(res.errors&&res.errors.length)toast(res.errors[0]);
  await loadViralPage();
}
function renderViralCards(){
  const kw=($('#viralSearch')?.value||'').trim();
  const list=viralCache.filter(x=>!kw||(x.title||'').toLowerCase().includes(kw.toLowerCase())||(x.summary||'').toLowerCase().includes(kw.toLowerCase()));
  $('#viralList').innerHTML=list.map(x=>{
    const a=x.analysis||{};
    const analysisHtml=a.hook_pattern?`<div class="research-grid" style="margin-top:10px">
      <div><strong>钩子模式</strong><p>${esc(a.hook_pattern)}</p></div>
      <div><strong>标题公式</strong><p>${esc(a.title_formula)}</p></div>
      ${a.why_hot?`<div><strong>为什么有流量</strong><p>${esc(a.why_hot)}</p></div>`:''}
      ${a.angle_for_dental?`<div><strong>可借鉴角度</strong><p>${esc(a.angle_for_dental)}</p></div>`:''}
    </div>`:'';
    const cats=viralCategories.length?viralCategories:['诊所经营管理','行业资讯与趋势','患者运营','医疗质量管理','设备与供应链','人才与团队','经营管理工具'];
    return `<div class="research-card">
      <div class="research-top"><div><span class="eyebrow">${esc(x.publisher||'全网')} · ${esc(x.published_at||'时间未知')}${x.is_mock?' · Mock':''}</span><h3>${esc(x.title)}</h3></div>${badge(x.status==='已转选题'?'已推送草稿箱':(x.status==='已分析'?'已更新草稿':'待选择'))}</div>
      <p style="font-size:13.5px;color:var(--muted);margin:0 0 4px">${esc(x.summary||'')}</p>
      ${analysisHtml}
      <div class="research-foot">
        <span>${x.status==='已转选题'?`已转选题（选题 #${x.topic_id}）`:'可转入选题池，或生成仿写骨架供写稿参考'}</span>
        <div>
          ${x.url?`<a class="small-button" href="${esc(x.url)}" target="_blank" rel="noreferrer">原文</a>`:''}
          <button class="small-button" onclick="withProgress(this,()=>viralSkeletonShow(${x.id}))">仿写骨架</button>
          <button class="small-button" onclick="withProgress(this,()=>analyzeViralItem(${x.id}))">${a.hook_pattern?'重新分析':'AI 分析'}</button>
          <select id="viralCat-${x.id}" class="style-select">${cats.map(c=>`<option ${c==='诊所经营管理'?'selected':''}>${c}</option>`).join('')}</select>
          <button class="small-button green" onclick="withProgress(this,()=>viralToTopicAction(${x.id}))">转入选题池 →</button>
        </div>
      </div>
    </div>`;
  }).join('')||'<div class="empty">库里还没有采集条目。点击右上角「采集对标爆款」开始，或在系统配置里接好 Tavily 后采集真实文章。</div>';
}
async function analyzeViralItem(id){
  const item=await api(`/api/viral/${id}/analyze`,{method:'POST',body:'{}'});
  const idx=viralCache.findIndex(x=>x.id===id);
  if(idx>=0)viralCache[idx]=item;
  renderViralCards();
  toast('已完成流量规律与结构分析');
}
async function viralToTopicAction(id){
  const sel=document.getElementById('viralCat-'+id);
  const res=await api(`/api/viral/${id}/to-topic`,{method:'POST',body:JSON.stringify({category:sel?sel.value:'诊所经营管理'})});
  const idx=viralCache.findIndex(x=>x.id===id);
  if(idx>=0)viralCache[idx]=res.item;
  renderViralCards();
  toast(`已转入选题池：${res.title}`);
}
async function viralSkeletonShow(id){
  const sk=await api(`/api/viral/${id}/skeleton`,{method:'POST',body:'{}'});
  const idx=viralCache.findIndex(x=>x.id===id);
  const box=document.querySelector(`#viralSkeletonBox`);
  if(box)box.innerHTML=`<div class="diff-box"><h4>仿写骨架 · 只借结构不抄内容</h4>
    <div class="diff-summary"><strong>标题公式：</strong>${esc(sk.title_formula||'')}<br><strong>钩子模式：</strong>${esc(sk.hook_pattern||'')}</div>
    <pre style="white-space:pre-wrap;font:13px/1.8 inherit;background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px;margin:8px 0">${esc(sk.skeleton_markdown)}</pre>
    <div class="diff-summary">${esc(sk.usage_note||'')}</div>
    <div class="modal-actions" style="margin-bottom:0"><button class="button" onclick="document.getElementById('viralSkeletonBox').innerHTML=''">收起</button></div></div>`;
  box&&box.scrollIntoView({behavior:'smooth',block:'nearest'});
  toast('仿写骨架已生成');
}

loadAll();
