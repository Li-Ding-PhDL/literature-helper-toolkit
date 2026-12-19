import fs from 'node:fs';
import {summarize} from './汇总.mjs';
import path from 'node:path';
import readline from 'node:readline/promises';
const { chromium } = await import(process.argv[3]);
const ask = readline.createInterface({input:process.stdin,output:process.stdout});
const titles=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const url=new URL(process.env.SCHOLAR_URL || await ask.question('粘贴学校 ScholarHub 搜索页面的网址：'));
if(url.protocol!=='https:') throw Error('请输入 HTTPS 网页地址');
if(url.hostname==='spis.hnlat.com' && url.pathname==='/' && !url.searchParams.has('type')){
 url.searchParams.set('type','routine');
 console.log('ScholarHub 已切换到常规检索入口。');
}
const emails=[...new Set((process.env.SCHOLAR_MAIL || await ask.question('接收文献的 QQ 邮箱：')).trim().toLowerCase().split(/[\s,，;；]+/))];
if(!emails.every(e=>/^[\w.+-]+@qq\.com$/i.test(e))) throw Error('请检查 QQ 邮箱');
let email=emails[0];
const ctx=await chromium.launchPersistentContext(path.join(process.env.LOCALAPPDATA,'ScholarHub助手','浏览器'),{channel:'msedge',headless:false});
const outcomes=[];
const searchLabels=/^(搜文章|搜索文章|检索文章|搜索|检索)$/;
const noResults=/暂无搜索结果|未找到相关文献|没有找到相关结果|未检索到相关/;

function readRecords(file){
 if(!fs.existsSync(file))return [];
 const records=[];
 for(const [index,line] of fs.readFileSync(file,'utf8').replace(/^\uFEFF/u,'').split(/\r?\n/u).entries()){
  if(!line.trim())continue;
  try{
   try{records.push(JSON.parse(line));}
   catch{
    const legacy=line.replace(/(?<=\})\\n(?=\s*\{|\s*$)/gu,'\n');
    if(legacy===line)throw Error('无效记录');
    records.push(...legacy.split('\n').filter(part=>part.trim()).map(part=>JSON.parse(part)));
   }
  }catch{throw Error(file+' 第 '+(index+1)+' 行无法读取，已暂停以免重复提交。');}
 }
 return records;
}

async function searchControls(page){
 if(new URL(page.url()).hostname==='spis.hnlat.com'){
  const box=page.getByPlaceholder('请输入关键词',{exact:true}).filter({visible:true}).first();
  await box.waitFor({timeout:12000});
  return {box};
 }
 const buttons=page.locator('button.ant-input-search-button').or(page.getByText(searchLabels,{exact:true})).filter({visible:true});
 await buttons.first().waitFor({timeout:8000});
 for(const button of await buttons.all()){
  const box=button.locator('xpath=ancestor::*[.//input[not(@type) or @type="text" or @type="search"]][1]')
   .locator('input:not([type]):visible,input[type=text]:visible,input[type=search]:visible');
  if(await box.count()===1 && await box.isEditable())return {button,box};
 }
 throw Error('找不到与搜索按钮对应的唯一可编辑搜索框');
}

async function rankedResults(page){
 const cards=page.locator('.spis-article-list-r article.article').filter({visible:true})
  .filter({has:page.locator('.d-t[title]')});
 const deadline=Date.now()+25000;
 do{
  if(await cards.first().isVisible())return cards;
  if(await page.getByText(noResults).filter({visible:true}).first().isVisible())return null;
  await new Promise(resolve=>setTimeout(resolve,250));
 }while(Date.now()<deadline);
 throw Error('未找到文献结果列表，且平台未明确提示无结果');
}

async function selectResult(cards){
 for(let index=0;index<Math.min(await cards.count(),2);index++){
  const card=cards.nth(index);
  const heading=card.locator('.d-t[title]');
  const resultTitle=(await heading.getAttribute('title')).replace(/^\s*\d+\s*、\s*/u,'').trim();
  const help=card.locator('.action-button.delivery').filter({visible:true,hasText:/^文献求助$/});
  const hasHelp=await help.count()===1 && await help.isEnabled() &&
   !await help.evaluate(element=>!!element.closest('.disabled,.is-disabled,[disabled],[aria-disabled=true]'));
  if(hasHelp)return {card,resultTitle,rank:index+1,help};
 }
}

try {
 const page=ctx.pages()[0]||await ctx.newPage();
 await page.goto(url.href);
 if(process.env.SCHOLAR_URL) console.log('WAIT_LOGIN');
 await ask.question(process.env.SCHOLAR_URL?'':'请在浏览器登录并进入搜索页，阅读并同意平台求助条款后按回车：');
 const log='处理记录.jsonl';
 const key=t=>t.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,'');
 const history=readRecords(log).filter(x=>emails.includes(String(x.email).toLowerCase()));
 const ledger='求助提交计数.jsonl';
 const attempts=readRecords(ledger);
 const day=t=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date(t));
 const used=e=>[...attempts,...history.filter(x=>!x.quotaLedger&&['平台确认求助成功','已点击提交，需查平台记录'].includes(x.status))].filter(x=>String(x.email).toLowerCase()===e&&day(x.time)===day(Date.now())).length;
 const report=(title,status,detail={})=>{
  outcomes.push(status);
  console.log(status+' ｜ '+title);
  fs.appendFileSync(log,JSON.stringify({title,email,status,...detail,quotaLedger:true,time:new Date().toISOString()})+'\n');
 };
 let controls;
 try{controls=await searchControls(page);}
 catch(e){throw Error('搜索入口不可用。请确认 Edge 已登录并进入搜文章页面。'+e.message.split('\n')[0]);}
 for(const title of titles){
  const prior=history.filter(x=>x.title&&key(x.title)===key(title));
  if(prior.some(x=>x.status==='平台确认求助成功'||x.status==='已点击提交，需查平台记录')||attempts.some(x=>emails.includes(x.email)&&key(x.title)===key(title))){report(title,'已有求助提交记录，跳过');continue;}
  console.log('搜索中 ｜ '+title);
  let status='待核查',stage='搜索入口',detail={},selection;
  try{
   const {button,box}=controls;
   await box.fill(title,{timeout:8000});
   if(!button || await button.evaluate(element=>element.classList.contains('ant-input-search-button'))){
    await box.press('Enter',{timeout:8000});
   }else{
    await button.click({timeout:8000});
   }
   stage='检查前两条搜索结果';
   const cards=await rankedResults(page);
   if(!cards){status='搜不到：平台无结果';}
   else if(!(selection=await selectResult(cards))){
    status='搜到但求助按钮不可用';
    console.log('前两条结果没有可用的求助入口。');
   }else{
    const {card,resultTitle,rank,help}=selection;
    detail={rank,resultTitle};
    console.log('选择第 '+rank+' 条结果 ｜ '+resultTitle);
    if(attempts.some(x=>emails.includes(x.email)&&key(x.resultTitle||x.title)===key(resultTitle)) ||
     history.some(x=>['平台确认求助成功','已点击提交，需查平台记录'].includes(x.status) &&
      (x.resultTitle||x.title) && key(x.resultTitle||x.title)===key(resultTitle))){
     status='已有求助提交记录，跳过';
    }else{
     stage='打开并核对求助窗口';
     const dialog=card.locator('.spis-delivery-modal .modal-container').filter({visible:true});
     if(!await dialog.isVisible())await help.click({timeout:5000});
     const field=dialog.getByPlaceholder('请输入文献接收邮箱',{exact:true});
     await field.waitFor({timeout:7000});
     if(!key(await dialog.innerText()).includes(key(resultTitle)))throw Error('求助窗口题名与选中的搜索结果不一致');
     stage='填写求助信息';
     const available=emails.find(e=>used(e)<50);
     if(!available){console.log('配置邮箱今日额度均已用完；当前篇及后续题目留待下次。');break;}
     email=available;
     if(await field.inputValue()!==email)await field.fill(email);
     const terms=dialog.locator('label.reason-checkbox');
     const checkbox=terms.locator('input[type=checkbox]');
     if(!await checkbox.isChecked())await terms.click({timeout:4000});
     if(!await checkbox.isChecked())throw Error('求助条款勾选未生效');
     const submit=dialog.getByRole('button',{name:'确定',exact:true});
     await submit.click({trial:true,timeout:5000});
     const attempt={title,resultTitle,rank,email,time:new Date().toISOString()};
     fs.appendFileSync(ledger,JSON.stringify(attempt)+'\n');attempts.push(attempt);
     stage='等待平台确认提交';
     status='已点击提交，需查平台记录';
     await submit.click({timeout:5000});
     await page.getByText(/求助成功|提交成功/).filter({visible:true}).first().waitFor({timeout:7000});
     status='平台确认求助成功';
     console.log('平台已受理。应助完成后由平台投递到所填 QQ 邮箱。');
    }
   }
  }catch(e){
   if(await page.getByText(/今日.{0,12}(次数已用完|已达上限)|达到.{0,8}求助上限|求助次数.{0,6}上限/).filter({visible:true}).first().isVisible().catch(()=>false)){
    report(title,'平台提示额度上限，待核查',detail);console.log('平台已提示限制，本次停止。');break;
   }
   if(status==='待核查' && await page.getByText(/暂不支持文献求助|该文献无法求助|该文献暂不支持求助/).filter({visible:true}).first().isVisible().catch(()=>false))status='搜到但平台不支持求助';
   detail={...detail,stage,reason:String(e.message).split('\n')[0]};
   console.log('失败阶段：'+stage+' ｜ '+detail.reason);
  }
  report(title,status,detail);
  if(detail?.stage==='搜索入口'){
   console.log('搜索入口操作失败，本次停止。请检查是否仍在已登录的搜索页。');
   break;
  }
  // Discard old results and confirmation messages before the next title.
  if(title!==titles.at(-1)){
   await page.goto(url.href);
   controls=await searchControls(page);
  }
 }
}finally{const summary=summarize(outcomes,titles.length);console.log(summary);try{fs.writeFileSync('最近一次检索统计.txt',summary,'utf8');}finally{await ctx.close();ask.close();}}
