#!/usr/bin/env python3
"""Build a read-only, self-contained TASDS project Control Center."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from engine import load_tasks
from orchestrate import audit_project
from quality import build_report, load_events

VERSION = "1.0"
unused risk orderHTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>TASDS Control Center</title>
<style>
:root{--ink:#172333;--muted:#718096;--line:#e6ebf1;--paper:#f5f7fa;--panel:#fff;--nav:#142338;--nav2:#1d344d;--teal:#198878;--teal2:#dff4ef;--blue:#3868a6;--blue2:#e9f1fc;--red:#bf4c52;--red2:#fdebed;--amber:#a96a14;--amber2:#fff4df;--shadow:0 10px 28px rgba(20,35,56,.055)}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.shell{min-height:100vh;display:grid;grid-template-columns:230px minmax(0,1fr)}
.sidebar{background:var(--nav);color:#dbe5ef;padding:26px 17px;display:flex;flex-direction:column;gap:32px}
.brand{display:flex;align-items:center;gap:12px;padding:0 9px}.brand-mark{width:34px;height:34px;border-radius:10px;background:#2f9e8c;display:grid;place-items:center;color:white;font-weight:800;font-size:16px}.brand-name{font-size:15px;font-weight:750;letter-spacing:.04em}.brand-sub{font-size:10px;color:#91a5b9;letter-spacing:.15em}
.nav-label{color:#7890a7;text-transform:uppercase;letter-spacing:.14em;font-size:10px;padding:0 11px;margin-bottom:8px}.nav{display:grid;gap:5px}.nav a{color:#b8c7d5;text-decoration:none;padding:10px 12px;border-radius:9px;display:flex;gap:11px;align-items:center;font-size:13px}.nav a:hover,.nav a.active{color:white;background:var(--nav2)}.nav-ico{width:17px;text-align:center;color:#72c5b4}
.side-note{margin-top:auto;border:1px solid #344b63;border-radius:11px;padding:13px;color:#a9bbcb;font-size:11px}.side-note strong{display:block;color:#e8f1f6;font-size:12px;margin-bottom:5px}
main{min-width:0;padding:27px clamp(18px,3vw,42px) 46px;max-width:1800px;width:100%;margin:0 auto}
.topbar{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:26px}.crumb{color:var(--muted);font-size:12px}.top-actions{display:flex;align-items:center;gap:10px}.readonly{font-size:11px;border:1px solid #d5e7e3;color:#277c70;background:#edf8f5;border-radius:20px;padding:6px 11px;font-weight:650}.stamp{font-size:11px;color:var(--muted)}
.heading{display:flex;justify-content:space-between;gap:18px;align-items:flex-end;margin-bottom:22px}.eyebrow{font-size:11px;text-transform:uppercase;letter-spacing:.14em;color:var(--teal);font-weight:750}.heading h1{font-size:26px;letter-spacing:-.035em;margin:5px 0 5px}.subline{color:var(--muted);font-size:13px}.project-meta{display:flex;gap:7px;flex-wrap:wrap;margin-top:10px}.chip{border:1px solid var(--line);border-radius:6px;background:#fff;color:#627185;font-size:10px;padding:4px 8px}
.btn{border:1px solid #d8e1e8;background:#fff;border-radius:8px;padding:8px 12px;color:#31445a;font-size:12px;font-weight:650;cursor:pointer}.btn:hover{border-color:#9ccfc5;color:#167d70}
.metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:13px;margin:20px 0}.metric{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px 17px;box-shadow:var(--shadow);min-width:0}.metric-label{color:var(--muted);font-size:11px;font-weight:650}.metric-value{font-size:26px;font-weight:760;letter-spacing:-.04em;margin:6px 0 1px;font-variant-numeric:tabular-nums}.metric-foot{font-size:10px;color:#8290a0}.metric-risk .metric-value{font-size:20px;letter-spacing:0}
.section{margin-top:22px}.section-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:12px}.section-head h2{font-size:15px;margin:0;letter-spacing:-.015em}.section-head p{font-size:11px;color:var(--muted);margin:3px 0 0}.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow)}
.stage-panel{padding:18px 17px}.stages{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px}.stage{position:relative;border:1px solid var(--line);border-radius:9px;padding:12px 10px;min-width:0}.stage-code{font-size:12px;font-weight:800}.stage-name{font-size:10px;color:#5d6c7c;margin:5px 0 9px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.stage-state{font-size:10px;font-weight:750;display:flex;align-items:center;gap:5px}.dot{width:6px;height:6px;border-radius:50%;background:#a6b2be;display:inline-block}.state-PASS .dot{background:#269b87}.state-BLOCKED .dot{background:#d15a5f}.state-PENDING .dot,.state-NOT_ASSESSED .dot,.state-DOCUMENTED .dot{background:#c58b32}.stage.state-PASS{background:#f3fbf8;border-color:#d3eee5}.stage.state-BLOCKED{background:#fff8f8;border-color:#f3d9dc}.stage-note{margin-top:12px;font-size:10px;color:var(--muted)}
.two-col{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(300px,.85fr);gap:15px}.panel-pad{padding:17px}
.quality-wrap{display:flex;align-items:center;gap:24px}.ring{width:116px;height:116px;border-radius:50%;display:grid;place-items:center;flex-shrink:0;background:conic-gradient(var(--teal) 0 var(--score-angle),#e9eef2 var(--score-angle) 100%)}.ring-inner{width:91px;height:91px;background:#fff;border-radius:50%;display:grid;place-items:center;text-align:center}.ring-num{font-size:26px;font-weight:800;letter-spacing:-.05em;line-height:1}.ring-caption{font-size:9px;color:var(--muted);margin-top:4px}.quality-copy{min-width:0}.quality-copy strong{display:block;font-size:13px}.quality-copy p{font-size:11px;color:var(--muted);margin:5px 0 10px}.risk-pill{display:inline-flex;border-radius:20px;padding:5px 9px;font-size:10px;font-weight:800;letter-spacing:.05em}.risk-LOW{background:var(--teal2);color:#167566}.risk-MEDIUM{background:var(--amber2);color:#94600e}.risk-HIGH{background:#ffeadc;color:#a34d15}.risk-CRITICAL{background:var(--red2);color:#ad333b}.risk-UNKNOWN{background:#eef1f4;color:#657386}
.gate-list{display:grid;gap:10px}.gate-row{display:grid;grid-template-columns:35px 1fr auto;gap:8px;align-items:center;font-size:11px}.gate-code{font-weight:800;color:#52677c}.gate-bar{height:7px;border-radius:10px;background:#edf1f4;overflow:hidden}.gate-fill{height:100%;border-radius:10px;background:#2c9a87}.gate-fill.blocked{background:#d05b62}.gate-state{font-size:10px;color:#718096;font-weight:700}
.usage-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}.usage{border:1px solid var(--line);border-radius:9px;padding:12px}.usage .v{font-size:18px;font-weight:760;font-variant-numeric:tabular-nums}.usage .l{font-size:10px;color:var(--muted);margin-top:4px}.usage .s{font-size:9px;color:#93a0ad;margin-top:2px}
.content-grid{display:grid;grid-template-columns:minmax(0,1.45fr) minmax(280px,.8fr);gap:15px}.table-panel{overflow:hidden}.table-tools{padding:13px 15px;border-bottom:1px solid var(--line);display:flex;gap:8px;flex-wrap:wrap}.field{border:1px solid var(--line);border-radius:7px;background:white;padding:8px 10px;font-size:11px;color:#44556a;outline:none}.field:focus{border-color:#86c8bb}.field.search{min-width:160px;flex:1}
table{width:100%;border-collapse:collapse;text-align:left}th{padding:10px 13px;background:#f8fafb;color:#8190a0;font-size:10px;font-weight:700;white-space:nowrap}td{padding:12px 13px;border-top:1px solid #edf1f4;font-size:11px;vertical-align:middle}tbody tr:hover{background:#fbfdfd}.task-title{font-weight:700;color:#23374b}.task-id{color:#8291a0;font-size:9px;margin-top:2px}.state-tag{display:inline-flex;padding:4px 7px;border-radius:5px;font-size:9px;font-weight:750;background:#eef2f6;color:#657486}.state-tag.succeeded{background:#e5f5ef;color:#1b7c6b}.state-tag.failed,.state-tag.blocked{background:#fdebed;color:#ad3d46}.state-tag.running{background:#e9f1fc;color:#376ba9}.small-score{font-weight:800;font-variant-numeric:tabular-nums}.empty{padding:26px;color:var(--muted);text-align:center;font-size:11px}
.repair-list{display:grid;gap:9px}.repair{border:1px solid var(--line);border-left:3px solid #d19b47;border-radius:8px;padding:11px}.repair.critical{border-left-color:#c64f58}.repair.high{border-left-color:#cf8744}.repair-top{display:flex;justify-content:space-between;gap:8px;align-items:center}.repair-id{font-size:10px;font-weight:750}.repair-level{font-size:9px;font-weight:800;color:#9c641b}.repair.critical .repair-level{color:#b33d46}.repair p{margin:6px 0 0;font-size:10px;color:#667587;line-height:1.55}
.bottom-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:15px}.activity{display:grid;gap:0}.event{display:grid;grid-template-columns:12px minmax(0,1fr) auto;gap:9px;padding:10px 0;border-bottom:1px solid #eef1f4}.event:last-child{border:0}.event-dot{width:7px;height:7px;border-radius:50%;background:#62ae9c;margin-top:5px}.event-text{font-size:11px;font-weight:650}.event-sub{font-size:9px;color:#8a97a5;margin-top:3px}.event-time{font-size:9px;color:#91a0ad;white-space:nowrap}
.coverage{display:grid;gap:12px}.cover-row{display:grid;grid-template-columns:70px 1fr 36px;gap:9px;align-items:center;font-size:10px}.cover-label{color:#607184}.cover-track{height:7px;border-radius:8px;background:#edf1f4;overflow:hidden}.cover-fill{height:100%;background:#4b9b91;border-radius:8px}.cover-val{text-align:right;font-variant-numeric:tabular-nums;color:#607184}
.footer{margin-top:25px;padding:13px 0;border-top:1px solid var(--line);display:flex;justify-content:space-between;gap:15px;color:#8a98a6;font-size:10px}.notice{margin-top:13px;border:1px solid #f0e2c7;background:#fffaf1;border-radius:8px;padding:10px 12px;font-size:10px;color:#866222}
@media(max-width:1100px){.shell{grid-template-columns:190px 1fr}.metrics{grid-template-columns:repeat(3,1fr)}.stages{grid-template-columns:repeat(4,1fr)}}
@media(max-width:780px){.shell{display:block}.sidebar{display:none}main{padding:18px 14px 32px}.heading{display:block}.heading .btn{margin-top:13px}.two-col,.content-grid,.bottom-grid{grid-template-columns:1fr}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.stages{grid-template-columns:repeat(2,1fr)}.usage-grid{grid-template-columns:repeat(2,1fr)}.quality-wrap{gap:15px}.table-panel{overflow-x:auto}table{min-width:650px}.footer{display:block}.stamp{display:none}}
</style>
</head>
<body>
<div class="shell">
<aside class="sidebar">
  <div class="brand"><div class="brand-mark">T</div><div><div class="brand-name">TASDS</div><div class="brand-sub">CONTROL CENTER</div></div></div>
  <div><div class="nav-label">Workspace</div><nav class="nav">
    <a class="active" href="#overview"><span class="nav-ico">◈</span>项目总览</a>
    <a href="#stages"><span class="nav-ico">◎</span>阶段门禁</a>
    <a href="#tasks"><span class="nav-ico">▤</span>任务管理</a>
    <a href="#quality"><span class="nav-ico">◉</span>质量与风险</a>
    <a href="#activity"><span class="nav-ico">⌁</span>运行事件</a>
  </nav></div>
  <div class="side-note"><strong>只读控制台</strong>本页面展示本地快照，不会调用 Agent、修改代码、合并分支或部署服务。</div>
</aside>
<main>
  <div class="topbar"><div class="crumb">TASDS <span aria-hidden="true">/</span> Project Workspace <span aria-hidden="true">/</span> Overview</div><div class="top-actions"><span class="readonly">● READ ONLY</span><span class="stamp" id="generatedAt"></span></div></div>
  <section id="overview">
    <div class="heading"><div><div class="eyebrow">Project Control Plane</div><h1 id="projectName">项目驾驶舱</h1><div class="subline" id="projectDescription">统一查看项目进度、任务执行与交付质量</div><div class="project-meta" id="projectMeta"></div></div><button class="btn" id="downloadJson">导出当前快照 JSON ↓</button></div>
    <div class="metrics" id="metrics"></div>
  </section>
  <section class="section" id="stages"><div class="section-head"><div><h2>工程阶段与质量门禁</h2><p>G0–G6 工程生命周期；未被系统记录的人工批准不会自动推断</p></div></div><div class="panel stage-panel"><div class="stages" id="stagesGrid"></div><div class="stage-note">G0 展示项目上下文资料是否存在；G1–G3 来自需求追踪结构审计；G4–G5 来自执行证据审计；G6 保留人工发布审批。</div></div></section>
  <section class="section two-col" id="quality">
    <div class="panel panel-pad"><div class="section-head"><div><h2>交付证据成熟度</h2><p>衡量可追踪交付证据完整度，不代表代码无缺陷</p></div></div><div class="quality-wrap" id="qualityOverview"></div></div>
    <div class="panel panel-pad"><div class="section-head"><div><h2>门禁状态</h2><p>阶段审计结果及阻塞项数量</p></div></div><div class="gate-list" id="gateList"></div></div>
  </section>
  <section class="section"><div class="section-head"><div><h2>Agent 资源消耗与运行效率</h2><p>未上报的指标以“未提供”显示，不会被当作零消耗</p></div></div><div class="usage-grid" id="usageGrid"></div></section>
  <section class="section content-grid" id="tasks">
    <div class="panel table-panel"><div class="section-head" style="padding:15px 15px 0"><div><h2>TASK 任务队列</h2><p id="taskCaption">执行状态、责任角色与门禁结果</p></div></div><div class="table-tools"><input class="field search" id="taskSearch" type="search" placeholder="搜索任务 ID、名称或角色"><select class="field" id="riskFilter"><option value="">全部风险</option><option>CRITICAL</option><option>HIGH</option><option>MEDIUM</option><option>LOW</option></select><select class="field" id="statusFilter"><option value="">全部状态</option><option value="succeeded">已通过</option><option value="blocked">被阻塞</option><option value="failed">执行失败</option><option value="running">执行中</option><option value="pending">待执行</option><option value="not_dispatched">未派发</option></select></div><table><thead><tr><th>TASK / 名称</th><th>责任角色</th><th>状态</th><th>证据指数</th><th>风险</th><th>门禁</th></tr></thead><tbody id="taskRows"></tbody></table><div class="empty" id="taskEmpty" hidden>没有符合条件的任务</div></div>
    <div class="panel panel-pad"><div class="section-head"><div><h2>风险与修复清单</h2><p>由 G4/G5 阻塞项生成，修复动作需负责人确认</p></div></div><div class="repair-list" id="repairList"></div></div>
  </section>
  <section class="section bottom-grid" id="activity">
    <div class="panel panel-pad"><div class="section-head"><div><h2>Agent 运行事件</h2><p>来自 .tasds/runtime/events.jsonl</p></div></div><div class="activity" id="activityList"></div></div>
    <div class="panel panel-pad"><div class="section-head"><div><h2>需求追踪覆盖率</h2><p>PRD → 设计 → 任务 → 测试 → 验收</p></div></div><div class="coverage" id="coverageList"></div></div>
  </section>
  <div class="notice" id="boundaryNote"></div>
  <div class="footer"><span>TASDS · Turing AI Software Development Standard</span><span id="snapshotPath"></span></div>
</main>
</div>
<script id="snapshot" type="application/json">__SNAPSHOT__</script>
<script>
(function(){
"use strict";
const data=JSON.parse(document.getElementById("snapshot").textContent);
const byId=(id)=>document.getElementById(id);
const node=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=String(text);return el;};
const fmt=(v,digits)=>v===null||v===undefined?"未提供":Number(v).toLocaleString("zh-CN",{maximumFractionDigits:digits===undefined?2:digits});
const percent=(v)=>v===null||v===undefined?"—":Math.round(v*100)+"%";
const riskLabel={CRITICAL:"严重",HIGH:"高",MEDIUM:"中",LOW:"低",UNKNOWN:"未知"};
const statusLabel={succeeded:"已通过",blocked:"被阻塞",failed:"执行失败",running:"执行中",pending:"待执行",not_dispatched:"未派发",PASS:"通过",BLOCKED:"阻塞",PENDING:"待审批",DOCUMENTED:"资料已登记",NOT_ASSESSED:"未评估"};
byId("generatedAt").textContent="快照生成于 "+data.generated_at;
byId("projectName").textContent=data.project.name;
byId("projectDescription").textContent=data.project.description||"TASDS 项目工程与 Agent 交付控制台";
[data.project.version,data.project.owner,data.project.profile,data.git_commit?("Commit "+data.git_commit.slice(0,7)):null].filter(Boolean).forEach(x=>byId("projectMeta").appendChild(node("span","chip",x)));
function metric(label,value,foot,cls){const e=node("div","metric "+(cls||""));e.append(node("div","metric-label",label),node("div","metric-value",value),node("div","metric-foot",foot));return e;}
byId("metrics").append(
 metric("TASK 总量",data.summary.task_count,"当前项目机器可读任务合同"),
 metric("已完成",data.summary.succeeded,data.summary.completion_rate+" 完成率"),
 metric("待处理 / 阻塞",data.summary.open,data.summary.blocked+" 项阻塞 · "+data.summary.failed+" 项失败"),
 metric("交付证据指数",data.summary.score===null?"N/A":data.summary.score+"/100","项目平均成熟度"),
 metric("项目风险",riskLabel[data.summary.risk]||data.summary.risk,"规则分级 · "+data.summary.risk,"metric-risk")
);
data.stages.forEach(s=>{
 const e=node("div","stage state-"+s.status);e.append(node("div","stage-code",s.code),node("div","stage-name",s.name));
 const st=node("div","stage-state");st.append(node("span","dot"),document.createTextNode(statusLabel[s.status]||s.status));e.append(st);
 byId("stagesGrid").append(e);
});
const score=data.summary.score;
const q=byId("qualityOverview");
const ring=node("div","ring");ring.style.setProperty("--score-angle",(score===null?0:score)+"%");
const inner=node("div","ring-inner");inner.append(node("div","ring-num",score===null?"N/A":score),node("div","ring-caption","EVIDENCE / 100"));ring.append(inner);q.append(ring);
const qc=node("div","quality-copy");qc.append(node("strong","",score===null?"暂无可评估数据":"交付证据成熟度 "+score+" / 100"));
qc.append(node("p","",data.summary.task_count+" 个 TASK · "+data.summary.succeeded+" 个 G4/G5 双门禁通过"));
qc.append(node("span","risk-pill risk-"+data.summary.risk,"风险等级 "+(riskLabel[data.summary.risk]||data.summary.risk)));q.append(qc);
const gateNames={G1:"需求定义",G2:"设计覆盖",G3:"追踪完整",G4:"代码审查",G5:"测试验收",G6:"发布批准"};
data.gates.forEach(g=>{
 const row=node("div","gate-row");row.append(node("div","gate-code",g.code));
 const mid=node("div","");mid.append(node("div","",gateNames[g.code]||g.name));
 const bar=node("div","gate-bar");const fill=node("div","gate-fill"+(g.status==="BLOCKED"?" blocked":""));fill.style.width=g.status==="PASS"?"100%":g.status==="BLOCKED"?"18%":"0%";bar.append(fill);mid.append(bar);row.append(mid);
 row.append(node("div","gate-state",(statusLabel[g.status]||g.status)+(g.blockers.length?" · "+g.blockers.length+"项":"")));byId("gateList").append(row);
});
const tel=data.telemetry;
[
 ["Prompt Tokens",fmt(tel.prompt_tokens,0),tel.prompt_tokens_reported_tasks+" 个 TASK 上报"],
 ["Completion Tokens",fmt(tel.completion_tokens,0),tel.completion_tokens_reported_tasks+" 个 TASK 上报"],
 ["Total Tokens",fmt(tel.total_tokens,0),tel.total_tokens_reported_tasks+" 个 TASK 上报"],
 ["模型费用",tel.cost_usd===null?"未提供":"$"+fmt(tel.cost_usd,6),tel.cost_reported_tasks+" 个 TASK 上报"],
].forEach(item=>{const e=node("div","usage");e.append(node("div","v",item[1]),node("div","l",item[0]),node("div","s",item[2]));byId("usageGrid").append(e);});
const usageDuration=node("div","usage");usageDuration.append(node("div","v",tel.model_duration_ms===null?"未提供":fmt(tel.model_duration_ms)+" ms"),node("div","l","模型侧耗时"),node("div","s",tel.duration_reported_tasks+" 个 TASK 上报"));byId("usageGrid").append(usageDuration);
const eventSummary=node("div","usage");eventSummary.append(node("div","v",data.events.count),node("div","l","运行事件"),node("div","s",data.events.malformed_line_numbers.length+" 条损坏记录"));byId("usageGrid").append(eventSummary);
const riskSummary=node("div","usage");riskSummary.append(node("div","v",data.summary.risk_counts.CRITICAL||0),node("div","l","严重风险 TASK"),node("div","s","需人工检查路径越界及权限问题"));byId("usageGrid").append(riskSummary);
const taskSearch=byId("taskSearch"),riskFilter=byId("riskFilter"),statusFilter=byId("statusFilter");
function drawTasks(){
 const query=taskSearch.value.trim().toLowerCase(),risk=riskFilter.value,status=statusFilter.value;
 const shown=data.tasks.filter(t=>(!risk||t.risk===risk)&&(!status||t.runtime_status===status)&&(!query||(t.task_id+" "+t.title+" "+t.owner_role).toLowerCase().includes(query)));
 const target=byId("taskRows");target.replaceChildren();
 shown.forEach(t=>{
  const tr=node("tr"),title=node("td","");title.append(node("div","task-title",t.title),node("div","task-id",t.task_id));
  const gates=t.G4+"/"+t.G5;tr.append(title,node("td","",t.owner_role),node("td","").appendChild(node("span","state-tag "+t.runtime_status,statusLabel[t.runtime_status]||t.runtime_status)).parentElement,node("td","small-score",t.score),node("td","").appendChild(node("span","risk-pill risk-"+t.risk,riskLabel[t.risk]||t.risk)).parentElement,node("td","",gates));
  target.append(tr);
  const detail=node("tr");const td=node("td","");td.colSpan=6;
  const d=node("details","");d.append(node("summary","", "查看任务详情 · REQ "+(t.requirement_ids.join(", ")||"—")+" · AC "+(t.acceptance_criteria.join(", ")||"—")));
  const p=node("p","", "Commit: "+(t.commit_sha||"未记录")+" · 文件变更: "+t.changed_files_count+" · 必需测试通过率: "+(t.required_test_pass_rate===null?"未提供":percent(t.required_test_pass_rate))+" · AC 覆盖: "+percent(t.acceptance_pass_rate));
  d.append(p);
  if(t.blockers.length){const ul=node("ul","");t.blockers.forEach(x=>ul.append(node("li","",x)));d.append(ul);}
  td.append(d);detail.append(td);target.append(detail);
 });
 byId("taskEmpty").hidden=shown.length>0;
 byId("taskCaption").textContent="显示 "+shown.length+" / "+data.tasks.length+" 个任务 · 状态与门禁来自审计快照";
}
[taskSearch,riskFilter,statusFilter].forEach(el=>el.addEventListener("input",drawTasks));drawTasks();
const repairs=data.repairs.slice(0,12);
if(!repairs.length)byId("repairList").append(node("div","empty","当前快照没有 G4/G5 阻塞项"));
repairs.forEach(r=>{const e=node("div","repair "+r.severity.toLowerCase());const top=node("div","repair-top");top.append(node("div","repair-id",r.task_id+" · "+r.gate),node("div","repair-level",r.severity));e.append(top,node("p","",r.blocker),node("p","",r.recommended_action));byId("repairList").append(e);});
const events=data.events.recent;
if(!events.length)byId("activityList").append(node("div","empty","暂无 Runtime 事件记录"));
events.forEach(ev=>{
 const e=node("div","event");e.append(node("span","event-dot"));
 const main=node("div","");main.append(node("div","event-text",ev.event_type+(ev.task_id?" · "+ev.task_id:"")),node("div","event-sub",(ev.status||"")+" "+(ev.branch||"")));e.append(main,node("div","event-time",ev.timestamp||""));byId("activityList").append(e);
});
const labels={acceptance_criteria:"验收标准",design:"设计覆盖",tasks:"任务覆盖",tests:"测试覆盖",acceptance:"验收覆盖"};
Object.keys(data.coverage).forEach(key=>{
 const c=data.coverage[key];const row=node("div","cover-row");row.append(node("div","cover-label",labels[key]||key));
 const track=node("div","cover-track");const fill=node("div","cover-fill");fill.style.width=(c.ratio*100)+"%";track.append(fill);row.append(track,node("div","cover-val",c.covered+"/"+c.total));byId("coverageList").append(row);
});
byId("boundaryNote").textContent="数据边界：该页面是生成时刻的本地静态快照，不会实时刷新。评分仅衡量交付证据成熟度；风险等级不是安全扫描结论。G6 发布审批需由授权负责人单独完成。";
byId("snapshotPath").textContent=data.project.path;
byId("downloadJson").addEventListener("click",()=>{
 const blob=new Blob([JSON.stringify(data,null,2)],{type:"application/json"});
 const url=URL.createObjectURL(blob);const a=node("a");a.href=url;a.download="tasds-control-center-snapshot.json";a.click();URL.revokeObjectURL(url);
});
})();
</script>
</body>
</html>
"""


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def find_project_metadata(root):
    for path in (root / ".tasds" / "project.json", root / "project.json"):
        value = read_json(path)
        if isinstance(value, dict):
            return value, str(path.relative_to(root))
    return {}, None


def git_head(root):
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=str(root), text=True, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=3, check=False,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def stage_data(root, traceability, quality):
    context_candidates = [
        root / "PROJECT-CONTEXT.md", root / "project-context.md",
        root / "docs" / "PROJECT-CONTEXT.md", root / ".tasds" / "project.json",
        root / "project.json",
    ]
    context_file = next((p for p in context_candidates if p.is_file()), None)
    stages = [{
        "code": "G0", "name": "项目初始化", "status": "DOCUMENTED" if context_file else "NOT_ASSESSED",
        "blockers": 0, "basis": str(context_file.relative_to(root)) if context_file else "未发现项目上下文文件",
    }]
    for code in ("G1", "G2", "G3"):
        gate = traceability["gates"][code]
        stages.append({
            "code": code, "name": {"G1": "需求定义", "G2": "设计覆盖", "G3": "追踪完整"}[code],
            "status": gate["status"], "blockers": len(gate["blockers"]), "basis": "需求追踪结构审计",
        })
    for code in ("G4", "G5"):
        gate_status = quality["gates"][code]
        blockers = quality["gates"][code + "_blockers"]
        stages.append({
            "code": code, "name": {"G4": "代码审查", "G5": "测试验收"}[code],
            "status": gate_status, "blockers": blockers, "basis": "执行证据审计",
        })
    stages.append({
        "code": "G6", "name": "发布批准", "status": "PENDING",
        "blockers": 0, "basis": "必须由授权负责人单独批准；控制台不推断批准",
    })
    return stages


def compact_event(event):
    return {
        key: event.get(key) for key in (
            "timestamp", "event_type", "task_id", "status", "branch", "duration_seconds",
            "g4_status", "g5_status", "commit_sha",
        ) if event.get(key) is not None
    }


def build_snapshot(project_dir):
    root = project_dir.expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}")
    tasks = load_tasks(root)
    quality = build_report(root)
    try:
        traceability = audit_project(root)
    except (ValueError, OSError) as exc:
        traceability = {
            "coverage": {key: {"covered": 0, "total": 0, "ratio": 0}
                         for key in ("acceptance_criteria", "design", "tasks", "tests", "acceptance")},
            "gates": {code: {"status": "BLOCKED", "blockers": [str(exc)]} for code in ("G1", "G2", "G3")},
        }
    metadata, metadata_path = find_project_metadata(root)
    task_meta = {task["task_id"]: task for task in tasks}
    audit_rows = {task["task_id"]: task for task in quality["tasks"]}
    state = read_json(root / ".tasds" / "runtime" / "state.json") or {"tasks": {}}
    state_map = state.get("tasks", {}) if isinstance(state, dict) else {}
    repairs_by_task = {}
    for repair in quality["repair_items"]:
        repairs_by_task.setdefault(repair["task_id"], []).append(repair["blocker"])

    task_rows = []
    for task_id in sorted(task_meta):
        task = task_meta[task_id]
        audit_row = audit_rows[task_id]
        state_item = state_map.get(task_id, {}) if isinstance(state_map, dict) else {}
        if not isinstance(state_item, dict):
            state_item = {}
        task_rows.append({
            **audit_row,
            "owner_role": task.get("owner_role", "未分配"),
            "requirement_ids": task.get("requirement_ids", []),
            "acceptance_criteria": task.get("acceptance_criteria", []),
            "blockers": repairs_by_task.get(task_id, []),
            "dependencies": task.get("depends_on", []),
        })

    events, malformed = load_events(root / ".tasds" / "runtime" / "events.jsonl")
    event_counts = quality["events"]
    recent = [compact_event(item) for item in events[-30:][::-1]]
    telemetry = quality["telemetry"]
    risk_counts = {name: sum(1 for item in task_rows if item["risk"] == name)
                   for name in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")}
    succeeded = sum(1 for item in task_rows if item["G4"] == "PASS" and item["G5"] == "PASS")
    failed = sum(1 for item in task_rows if item["runtime_status"] == "failed")
    blocked = sum(1 for item in task_rows if item["runtime_status"] == "blocked"
                  or item["risk"] in ("HIGH", "CRITICAL"))
    open_count = max(0, len(task_rows) - succeeded)
    score = quality["overall_evidence_maturity_score"]
    project_name = metadata.get("project_name") or metadata.get("name") or root.name
    description = metadata.get("description") or metadata.get("summary") or ""
    return {
        "snapshot_version": VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": {
            "name": project_name, "description": description,
            "version": metadata.get("version"), "owner": metadata.get("owner"),
            "profile": metadata.get("profile") or metadata.get("product_type"),
            "path": str(root), "metadata_file": metadata_path,
        },
        "git_commit": git_head(root),
        "summary": {
            "task_count": len(task_rows), "succeeded": succeeded, "failed": failed,
            "blocked": blocked, "open": open_count,
            "completion_rate": (str(round(succeeded / len(task_rows) * 100)) + "%") if task_rows else "0%",
            "score": score, "risk": quality["project_risk"], "risk_counts": risk_counts,
        },
        "stages": stage_data(root, traceability, quality),
        "gates": [
            {"code": code, "name": gate["name"], "status": gate["status"],
             "blockers": gate["blockers"]}
            for code, gate in [
                ("G1", {"name": "需求定义", **traceability["gates"]["G1"]}),
                ("G2", {"name": "设计覆盖", **traceability["gates"]["G2"]}),
                ("G3", {"name": "追踪完整", **traceability["gates"]["G3"]}),
                ("G4", {"name": "代码审查", "status": quality["gates"]["G4"],
                        "blockers": [str(quality["gates"]["G4_blockers"])] if quality["gates"]["G4_blockers"] else []}),
                ("G5", {"name": "测试验收", "status": quality["gates"]["G5"],
                        "blockers": [str(quality["gates"]["G5_blockers"])] if quality["gates"]["G5_blockers"] else []}),
                ("G6", {"name": "发布批准", "status": "PENDING", "blockers": []}),
            ]
        ],
        "tasks": task_rows,
        "telemetry": telemetry,
        "events": {"count": event_counts["count"], "malformed_line_numbers": malformed,
                   "recent": recent},
        "coverage": traceability["coverage"],
        "repairs": quality["repair_items"],
        "limitations": quality["limitations"] + traceability.get("limitations", []),
    }


def render_html(snapshot):
    payload = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    payload = payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    payload = payload.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return HTML.replace("__SNAPSHOT__", payload)


def build(project_dir, output_dir):
    snapshot = build_snapshot(project_dir)
    output = output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    html_path = output / "index.html"
    json_path = output / "snapshot.json"
    html_path.write_text(render_html(snapshot), encoding="utf-8")
    json_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return snapshot, html_path, json_path


def main():
    parser = argparse.ArgumentParser(description="Build a static, read-only TASDS Control Center.")
    parser.add_argument("command", choices=("build",))
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/tasds-control-center"))
    args = parser.parse_args()
    try:
        snapshot, html_path, json_path = build(args.project_dir, args.output_dir)
        print(f"Control Center: {html_path}")
        print(f"Snapshot JSON: {json_path}")
        print(f"TASKs: {snapshot['summary']['task_count']}; risk: {snapshot['summary']['risk']}")
        print("Read-only static dashboard generated; no Agent, merge, or deployment action was triggered.")
        return 0
    except (OSError, ValueError) as exc:
        print(f"TASDS Control Center error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
