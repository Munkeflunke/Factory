// Run only in a disposable, network-disabled container with /review.json mounted.
const fs = require('node:fs');
const http = require('node:http');
const assert = require('node:assert/strict');
const workflow = require('/review.json');
assert.equal(workflow.active, false);
// CLI execution requires a manual entry point. No schedule runs in this test.
Object.assign(workflow.nodes[0], {type:'n8n-nodes-base.manualTrigger',typeVersion:1,parameters:{}});
for (const node of workflow.nodes) {
  const p = node.parameters;
  if (!p.url) continue;
  assert.ok(!node.credentials);
  p.url = p.url.replace(/https:\/\/api\.(github|openai)\.com|http:\/\/host\.docker\.internal:8788/,
                        'http://127.0.0.1:9911');
  assert.match(p.url, /^=?http:\/\/127\.0\.0\.1:9911\//);
  p.authentication = 'none';
}
fs.writeFileSync('/tmp/fixture.json', JSON.stringify(workflow));
const sha = 'a'.repeat(40), base='b'.repeat(40);
const repo = {full_name:'owner/repo'};
const pr = {number:8,state:'open',user:{login:'app[bot]'},body:'<!-- factory-runner-pr -->',
  base:{ref:process.env.FACTORY_BASE_BRANCH||'main',repo,sha:base},head:{ref:'issue-7',repo,sha}};
const issue = {number:7,state:'open',user:{login:'human'},labels:[{name:'Your QA'}]};
let calls=0, posts=0, heads=0, checks=0;
function reply(method,path,body) {
  switch(path.replace('/repos/owner/repo/','/')){
    case '/pulls': return [pr];
    case '/issues/7': checks++; return issue;
    case '/pulls/8': heads++; return pr;
    case '/v1/reviews/prepare':
      assert.deepEqual(body.pulls,[{pr:8,issue:7,sha,base}]);
      if(body.preview)return {pr:8,issue:7,sha,base};
      return {claim:'fixture',pr:8,issue:7,sha,base,request:{model:body.model}};
    case '/v1/responses':
      assert.equal(body.model,'fixture');
      calls++;
      return {status:'completed',output:[{type:'message',content:[{type:'output_text',text:'{"findings":[]}'}]}]};
    case '/v1/reviews/render':
      assert.deepEqual(body.report,{findings:[]});
      return {pr:8,comment:'<!-- factory-advisory:'+sha+' -->'};
    case '/issues/8/comments':
      if(method==='GET') return [];
      assert.equal(body.body,'<!-- factory-advisory:'+sha+' -->');
      posts++;
      return {id:123};
    case '/v1/reviews/receipt':
      assert.deepEqual(body,{claim:'fixture',comment_id:123});
      assert.deepEqual([checks,heads,calls,posts],[2,2,1,1]);
      fs.writeFileSync('/tmp/passed','Two issue checks, two head checks, one simulated model call, one simulated comment and receipt.\n');
      return {posted:true};
    default: throw Error('Unexpected request');
  }
}
http.createServer(async(req,res)=>{
  let text='';
  for await (const chunk of req) text+=chunk;
  const path=new URL(req.url,'http://localhost').pathname;
  console.log(req.method,path);
  const data=reply(req.method,path,text?JSON.parse(text):null);
  res.setHeader('content-type','application/json');
  res.end(JSON.stringify(data));
}).listen(9911,'127.0.0.1');
