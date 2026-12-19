export function summarize(statuses,total){
 const counts={'求助提交成功（待平台投递）':0,'未搜到':0,'搜到但无法求助':0,'已有求助记录':0,'待核查':0};
 for(const status of statuses){
  if(status==='平台确认求助成功')counts['求助提交成功（待平台投递）']++;
  else if(status==='搜不到：平台无结果')counts['未搜到']++;
  else if(['搜到但平台不支持求助','搜到但求助按钮不可用'].includes(status))counts['搜到但无法求助']++;
  else if(status.startsWith('已有求助提交记录'))counts['已有求助记录']++;
  else counts['待核查']++;
 }
 return ['【本次检索统计】共 '+total+' 篇（按题目去重）',...Object.entries(counts).map(([label,n])=>label+'：'+n+' 篇'),'未完成处理：'+(total-statuses.length)+' 篇'].join('\n');
}
